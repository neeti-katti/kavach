// Browser test harness: builds the web app, runs the API (serving that build) on a throwaway database, loads the demo
// story, and drives headless Chrome over the DevTools protocol. Same approach as reports/tools.mjs; no extra packages.
import { spawn, spawnSync } from 'node:child_process'
import { existsSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const HERE = dirname(fileURLToPath(import.meta.url))
export const ROOT = resolve(HERE, '..', '..')
const FRONTEND = join(ROOT, 'frontend')
const BACKEND = join(ROOT, 'backend')
export const PYTHON = process.env.KAVACH_PYTHON
  || join(BACKEND, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const CHROME = process.env.CHROME || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'
const CALL_TIMEOUT_MS = 90_000

function killTree(proc) {
  if (!proc || proc.exitCode !== null) return
  if (process.platform === 'win32') spawnSync('taskkill', ['/PID', String(proc.pid), '/T', '/F'], { stdio: 'ignore' })
  else proc.kill()
}

/** Build (optional), start the API on a random port with its own data and keys, and load the demo story. */
export async function startStack({ build = true, env: extra = {} } = {}) {
  if (build || !existsSync(join(FRONTEND, 'dist', 'index.html'))) {
    const r = spawnSync('npm run build', { cwd: FRONTEND, shell: true, stdio: 'inherit' })
    if (r.status !== 0) throw new Error('web app build failed')
  }
  const work = mkdtempSync(join(tmpdir(), 'kv-e2e-'))
  const port = 8800 + Math.floor(Math.random() * 150)
  // The browser opens the app at localhost (passkeys refuse an IP address as the site); the API helper uses 127.0.0.1.
  const base = `http://localhost:${port}`
  const apiBase = `http://127.0.0.1:${port}`
  const env = {
    ...process.env, PORT: String(port), KAVACH_API_BASE: `${apiBase}/api`, PUBLIC_URL: base,
    // The kavach_test database of the local Postgres (docker compose up -d db); it is emptied and re-seeded.
    DATABASE_URL: process.env.KAVACH_TEST_DATABASE_URL || 'postgresql+psycopg://kavach_app:kavach_app_dev@localhost:5433/kavach_test',
    MIGRATION_DATABASE_URL: process.env.KAVACH_TEST_OWNER_URL || 'postgresql+psycopg://kavach_owner:kavach_owner_dev@localhost:5433/kavach_test',
    KAVACH_VAULT_KEY: '', KAVACH_LOOKUP_KEY: '', KAVACH_EVIDENCE_KEY: '', KAVACH_KEYS_DIR: join(work, 'keys'), DEMO_MODE: '1',
    KAVACH_FRONTEND_DIST: join(FRONTEND, 'dist'), KAVACH_DEMO_MODE: '1', KAVACH_LOAD_DEMO: '0',
    ...extra,
  }
  const server = spawn(PYTHON, ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(port)], { cwd: BACKEND, env, stdio: 'ignore' })
  const stop = () => { killTree(server); try { rmSync(work, { recursive: true, force: true }) } catch { /* files still held */ } }
  try {
    let up = false
    for (let i = 0; i < 120 && !up; i++) {
      try { up = (await fetch(`${apiBase}/api/health`)).ok } catch { await sleep(250) }
    }
    if (!up) throw new Error('API did not start')
    const demo = spawnSync(PYTHON, ['-m', 'app.demo'], { cwd: BACKEND, env, encoding: 'utf8' })
    if (demo.status !== 0) throw new Error(`demo loader failed: ${demo.stderr}`)
  } catch (e) { stop(); throw e }

  const api = async (path, { method, body, token } = {}) => {
    const headers = { 'Content-Type': 'application/json', 'User-Agent': 'kavach-e2e/1.0' }
    if (token) headers.Authorization = `Bearer ${token}`
    const init = { method: method ?? (body ? 'POST' : 'GET'), headers, body: body ? JSON.stringify(body) : undefined }
    // One retry on a network error: Node can reuse a keep-alive connection at the moment the server closes it (uvicorn
    // closes idle connections after 5 s), and the request then fails before reaching the server.
    const res = await fetch(`${apiBase}/api${path}`, init).catch(() => sleep(200).then(() => fetch(`${apiBase}/api${path}`, init)))
    const data = await res.json().catch(() => null)
    return { status: res.status, data }
  }
  const login = async (username) => {
    const s = (await api('/auth/staff/login', { body: { username, password: 'kavach@123' } })).data
    const v = (await api('/auth/verify', { body: { challenge_id: s.challenge_id, code: s.demo_code } })).data
    if (['officer', 'supervisor'].includes(v.user.role)) await api('/police/camera/heartbeat', { body: { detector: 'ready' }, token: v.token })
    return v.token
  }
  const survivor = async (phone = '9000000001') => {
    const s = (await api('/auth/survivor/start', { body: { phone } })).data
    return (await api('/auth/verify', { body: { challenge_id: s.challenge_id, code: s.demo_code } })).data.token
  }
  return { base, api, login, survivor, stop, work }
}

/** Headless Chrome with a fake camera; returns DevTools helpers. */
export async function launchChrome(extraFlags = []) {
  const port = 9400 + Math.floor(Math.random() * 500)
  const profile = mkdtempSync(join(tmpdir(), 'kv-chrome-'))
  const proc = spawn(CHROME, ['--headless=new', '--disable-gpu', '--hide-scrollbars', `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
    // A fake camera (test pattern), but no auto-accept flag: permission is set per origin with setCamera(), so a test
    // can also block the camera.
    '--no-first-run', '--no-default-browser-check', '--use-fake-device-for-media-stream',
    '--autoplay-policy=no-user-gesture-required', ...extraFlags, 'about:blank'], { stdio: 'ignore' })
  let target
  for (let i = 0; i < 75 && !target; i++) {
    await sleep(200)
    try { target = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find((t) => t.type === 'page') } catch { /* not up yet */ }
  }
  if (!target) { killTree(proc); throw new Error('Headless Chrome did not start') }
  const browserWs = (await (await fetch(`http://127.0.0.1:${port}/json/version`)).json()).webSocketDebuggerUrl
  const connect = async (url) => {
    const ws = new WebSocket(url)
    await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej })
    let seq = 0
    const pending = new Map()
    const listeners = new Map()
    ws.onmessage = (ev) => {
      const m = JSON.parse(ev.data)
      if (m.id && pending.has(m.id)) {
        const { res, rej } = pending.get(m.id)
        pending.delete(m.id)
        m.error ? rej(new Error(m.error.message)) : res(m.result)
      } else if (m.method) (listeners.get(m.method) ?? []).forEach((fn) => fn(m.params))
    }
    const send = (method, params = {}) => new Promise((res, rej) => {
      const id = ++seq
      const timer = setTimeout(() => { pending.delete(id); rej(new Error(`${method} timed out`)) }, CALL_TIMEOUT_MS)
      pending.set(id, { res: (v) => { clearTimeout(timer); res(v) }, rej: (e) => { clearTimeout(timer); rej(e) } })
      ws.send(JSON.stringify({ id, method, params }))
    })
    const on = (method, fn) => listeners.set(method, [...(listeners.get(method) ?? []), fn])
    return { ws, send, on }
  }
  const page = await connect(target.webSocketDebuggerUrl)
  const browser = await connect(browserWs)
  await page.send('Page.enable')
  await page.send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false })

  const evaluate = async (expression) => {
    const r = await page.send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text)
    return r.result?.value
  }
  const waitFor = async (expression, timeout = 20_000, label = expression) => {
    const until = Date.now() + timeout
    for (;;) {
      try { if (await evaluate(expression)) return } catch { /* page navigating */ }
      if (Date.now() > until) throw new Error(`timed out waiting for: ${label}`)
      await sleep(150)
    }
  }
  const navigate = async (url, settle = 400) => { await page.send('Page.navigate', { url }); await sleep(settle) }
  /** Open the app signed in with `token`, the way the app stores a session (this tab's sessionStorage). */
  const openAs = async (base, token, path) => {
    await navigate(`${base}/`)
    await waitFor('document.readyState === "complete"')
    await evaluate(`sessionStorage.clear(); ${token ? `sessionStorage.setItem('kv_session', ${JSON.stringify(token)})` : ''}`)
    await navigate(`${base}${path}`)
  }
  const typeText = async (text, delay = 12) => {
    for (const ch of text) { await page.send('Input.insertText', { text: ch }); await sleep(delay) }
  }
  const pdf = async () => {
    const r = await page.send('Page.printToPDF', { printBackground: true, transferMode: 'ReturnAsStream', paperWidth: 8.27, paperHeight: 11.69 })
    const chunks = []
    for (;;) {
      const part = await page.send('IO.read', { handle: r.stream, size: 1 << 20 })
      chunks.push(Buffer.from(part.data, part.base64Encoded ? 'base64' : 'utf8'))
      if (part.eof) break
    }
    await page.send('IO.close', { handle: r.stream })
    return Buffer.concat(chunks)
  }
  /** A built-in fingerprint reader that always says yes (Chrome's virtual authenticator). */
  const addPasskeyDevice = async () => {
    await page.send('WebAuthn.enable', { enableUI: false })
    return (await page.send('WebAuthn.addVirtualAuthenticator', { options: { protocol: 'ctap2', transport: 'internal',
      hasResidentKey: true, hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true } })).authenticatorId
  }
  /** Allow or block the camera for a site, as the person would in the address bar. */
  const setCamera = (origin, setting) => browser.send('Browser.setPermission', { permission: { name: 'camera' }, setting, origin })
  const close = async () => {
    try { page.ws.close(); browser.ws.close() } catch { /* ignore */ }
    killTree(proc)
    await sleep(600)
    try { rmSync(profile, { recursive: true, force: true }) } catch { /* Chrome may still hold files */ }
  }
  return { send: page.send, on: page.on, browserSend: browser.send, evaluate, waitFor, navigate, openAs, typeText, pdf, setCamera, addPasskeyDevice, close }
}

/** Runs named checks in order and prints PASS/FAIL lines; returns the number of failures. */
export async function runChecks(title, checks) {
  console.log(`\n${title}`)
  let failed = 0
  for (const [name, fn] of checks) {
    const t0 = Date.now()
    try {
      const note = await fn()
      console.log(`  PASS  ${name}${note ? `  (${note})` : ''}  [${((Date.now() - t0) / 1000).toFixed(1)} s]`)
    } catch (e) {
      failed++
      console.log(`  FAIL  ${name}\n        ${e.message}`)
    }
  }
  console.log(`${checks.length - failed}/${checks.length} checks passed`)
  return failed
}

export function assert(ok, message) { if (!ok) throw new Error(message) }
