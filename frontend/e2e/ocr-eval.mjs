// OCR evaluation: renders the synthetic letters (e2e/ocr/letters.mjs) as images under six conditions, plus one
// two-page PDF per language, reads each with the same on-device reader the complaint form uses (in headless Chrome),
// fills the fields with the server's rules, and reports field-level accuracy per language and condition.
//
//   node e2e/ocr-eval.mjs [--no-build] [--only=en|hi|kn] [--limit=N]
//
// Results: ../reports/ocr-eval.json and a table on the console. Rendered images go to e2e/ocr/out (not committed).
import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { launchChrome, sleep, startStack } from './harness.mjs'
import { FIELDS, LETTERS } from './ocr/letters.mjs'

const HERE = dirname(fileURLToPath(import.meta.url))
const OUT = join(HERE, 'ocr', 'out')
const REPORT = join(HERE, '..', '..', 'reports', 'ocr-eval.json')
const arg = (name) => process.argv.find((a) => a.startsWith(`--${name}=`))?.split('=')[1]
const only = arg('only')
const limit = Number(arg('limit') ?? 10)
const HARD = ['phone photo', 'rotated 90°', 'low light', 'skewed 6°', 'handwriting-style']
const W = 1240
const H = 1754

const FONT = { en: "'Times New Roman', serif", hi: "'Nirmala UI', sans-serif", kn: "'Nirmala UI', sans-serif" }
const HAND_FONT = { en: "'Segoe Script', 'Ink Free', cursive", hi: "'Nirmala UI', sans-serif", kn: "'Nirmala UI', sans-serif" }
const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;')

/** Page HTML for one letter in one condition. */
function pageHtml(letter, condition, seed) {
  let rnd = seed
  const rand = () => { rnd = (rnd * 9301 + 49297) % 233280; return rnd / 233280 }
  const hand = condition === 'handwriting-style'
  const text = hand
    ? letter.text.split('\n').map((line) => line.split(' ').map((w) =>
      `<span style="display:inline-block;transform:translateY(${(rand() * 6 - 3).toFixed(1)}px) rotate(${(rand() * 5 - 2.5).toFixed(1)}deg)">${esc(w)}</span>`).join(' ')).join('\n')
    : esc(letter.text)
  const sheet = {
    printed: '',
    'phone photo': 'transform:rotate(2.5deg) scale(0.93);filter:blur(0.7px) contrast(0.8);',
    'rotated 90°': '',
    'low light': 'filter:brightness(0.45) contrast(0.8) blur(0.4px);',
    'skewed 6°': 'transform:rotate(-6deg) scale(0.9);',
    'handwriting-style': 'filter:blur(0.35px);',
  }[condition]
  const shade = condition === 'phone photo' ? 'background:linear-gradient(115deg,#6b6b66 0%,#b9b6ad 35%,#e8e4da 70%,#9d9a90 100%);'
    : condition === 'low light' ? 'background:#1d1d1b;' : 'background:#fff;'
  const noise = condition === 'low light' || condition === 'phone photo'
    ? `<svg style="position:fixed;inset:0;width:100%;height:100%;opacity:.28;mix-blend-mode:multiply" xmlns="http://www.w3.org/2000/svg"><filter id="n"><feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" seed="${seed}"/></filter><rect width="100%" height="100%" filter="url(#n)"/></svg>` : ''
  return `<!doctype html><html><head><meta charset="utf-8"><style>
    html,body{margin:0;width:${W}px;height:${H}px;overflow:hidden;${shade}}
    .p{position:absolute;inset:40px;background:#fdfcf8;padding:90px 100px;box-sizing:border-box;${sheet}}
    pre{margin:0;white-space:pre-wrap;font-family:${hand ? HAND_FONT[letter.lang] : FONT[letter.lang]};font-size:${hand && letter.lang === 'en' ? 26 : 24}px;line-height:1.55;color:${hand ? '#1d2a6b' : '#111'}}
  </style></head><body><div class="p"><pre>${text}</pre></div>${noise}</body></html>`
}

function pdfHtml(letter) {
  const lines = letter.text.split('\n')
  const half = Math.ceil(lines.length / 2)
  const block = (part) => `<pre>${esc(part.join('\n'))}</pre>`
  return `<!doctype html><html><head><meta charset="utf-8"><style>
    @page{size:A4;margin:25mm}body{margin:0}pre{white-space:pre-wrap;font-family:${FONT[letter.lang]};font-size:15pt;line-height:1.6}
    .b{break-after:page}</style></head><body><div class="b">${block(lines.slice(0, half))}</div>${block(lines.slice(half))}</body></html>`
}

// ---------- scoring ----------
const DIGITS = { '०': 0, '१': 1, '२': 2, '३': 3, '४': 4, '५': 5, '६': 6, '७': 7, '८': 8, '९': 9, '೦': 0, '೧': 1, '೨': 2, '೩': 3, '೪': 4, '೫': 5, '೬': 6, '೭': 7, '೮': 8, '೯': 9 }
const norm = (s) => String(s ?? '').replace(/[०-९೦-೯]/g, (d) => DIGITS[d]).replace(/[‌‍़]/g, '').toLowerCase()
  .replace(/[\s.,'’\-–:।|]+/g, ' ').trim()
const tokens = (s) => norm(s).split(' ').filter(Boolean)
const LOOSE = new Set(['address', 'school_or_workplace', 'accused'])

function tokenF1(a, b) {
  const x = tokens(a)
  const y = tokens(b)
  if (!x.length || !y.length) return 0
  const pool = [...y]
  let hit = 0
  for (const t of x) { const i = pool.indexOf(t); if (i >= 0) { hit++; pool.splice(i, 1) } }
  const p = hit / x.length
  const r = hit / y.length
  return p + r ? (2 * p * r) / (p + r) : 0
}

function similarity(a, b) {
  const s = norm(a)
  const t = norm(b)
  if (!s.length && !t.length) return 1
  const prev = new Array(t.length + 1).fill(0).map((_, i) => i)
  for (let i = 1; i <= s.length; i++) {
    let diag = prev[0]
    prev[0] = i
    for (let j = 1; j <= t.length; j++) {
      const tmp = prev[j]
      prev[j] = Math.min(prev[j] + 1, prev[j - 1] + 1, diag + (s[i - 1] === t[j - 1] ? 0 : 1))
      diag = tmp
    }
  }
  return 1 - prev[t.length] / Math.max(s.length, t.length)
}

function score(letter, r) {
  const got = { ...r.identity, ...Object.fromEntries(Object.entries(r.incident).map(([k, v]) => [`incident.${k}`, v])), accused: r.accused }
  const fields = {}
  for (const f of FIELDS) {
    const want = letter.truth[f]
    fields[f] = LOOSE.has(f) ? tokenF1(got[f], want) >= 0.8 : norm(got[f]) === norm(want)
  }
  return { fields, got, account: similarity(r.narrative, letter.body) }
}

// ---------- run ----------
const stack = await startStack({ build: !process.argv.includes('--no-build') })
const chrome = await launchChrome()
const results = []
const t0 = Date.now()
try {
  mkdirSync(OUT, { recursive: true })
  const { evaluate, waitFor, navigate, send, openAs, pdf } = chrome
  const letters = LETTERS.filter((l) => (!only || l.lang === only) && Number(l.id.slice(3)) <= limit)

  // 1. Render every image (and a PDF per language) in a blank page.
  const jobs = []
  await send('Emulation.setDeviceMetricsOverride', { width: W, height: H, deviceScaleFactor: 1, mobile: false })
  for (const [n, letter] of letters.entries()) {
    const i = Number(letter.id.slice(3)) - 1
    for (const condition of ['printed', HARD[i % HARD.length]]) {
      const rotated = condition === 'rotated 90°'
      await navigate(`data:text/html;charset=utf-8,${encodeURIComponent(pageHtml(letter, condition, 17 + n))}`, 250)
      await sleep(150)
      const jpeg = condition !== 'printed'
      const shot = await send('Page.captureScreenshot', { format: jpeg ? 'jpeg' : 'png', quality: jpeg ? 72 : undefined, captureBeyondViewport: false })
      let data = `data:image/${jpeg ? 'jpeg' : 'png'};base64,${shot.data}`
      if (rotated) {
        data = await evaluate(`(async () => { const img = new Image(); img.src = ${JSON.stringify(data)}; await img.decode();
          const c = document.createElement('canvas'); c.width = img.height; c.height = img.width; const x = c.getContext('2d');
          x.translate(c.width / 2, c.height / 2); x.rotate(Math.PI / 2); x.drawImage(img, -img.width / 2, -img.height / 2);
          return c.toDataURL('image/jpeg', 0.8) })()`)
      }
      const file = `${letter.id}-${condition.replace(/[^a-z0-9]+/gi, '-')}.${jpeg ? 'jpg' : 'png'}`
      writeFileSync(join(OUT, file), Buffer.from(data.split(',')[1], 'base64'))
      jobs.push({ letter, condition, data, file })
    }
    if (i === 0) {
      await send('Emulation.clearDeviceMetricsOverride')
      await navigate(`data:text/html;charset=utf-8,${encodeURIComponent(pdfHtml(letter))}`, 300)
      const bytes = await pdf()
      writeFileSync(join(OUT, `${letter.id}-two-page.pdf`), bytes)
      jobs.push({ letter, condition: 'PDF, 2 pages', data: `data:application/pdf;base64,${bytes.toString('base64')}`, file: `${letter.id}-two-page.pdf` })
      await send('Emulation.setDeviceMetricsOverride', { width: W, height: H, deviceScaleFactor: 1, mobile: false })
    }
  }
  await send('Emulation.clearDeviceMetricsOverride')
  console.log(`Rendered ${jobs.length} documents in ${((Date.now() - t0) / 1000).toFixed(0)} s`)

  // 2. Read each with the form's own reader, then fill the fields with the server's rules.
  const token = await stack.survivor()
  await openAs(stack.base, token, '/survivor/new')
  await waitFor('typeof window.kavachReadDocument === "function"', 30_000, 'reader on the complaint page')
  for (const job of jobs) {
    const start = Date.now()
    await evaluate(`window.__job = null; window.kavachReadDocument(${JSON.stringify(job.data)})
      .then((r) => { window.__job = { ok: true, text: r.text, words: r.words, confidence: r.confidence, rotated: r.rotated, pages: r.pages } })
      .catch((e) => { window.__job = { ok: false, error: String(e && e.message || e) } }); 1`)
    await waitFor('window.__job !== null', 600_000, `reading ${job.file}`)
    const read = await evaluate('window.__job')
    const ms = Date.now() - start
    if (!read.ok) { results.push({ id: job.letter.id, lang: job.letter.lang, condition: job.condition, error: read.error }); console.log(`  ${job.file}: ERROR ${read.error}`); continue }
    let res
    for (let tries = 0; tries < 20; tries++) {
      res = await stack.api('/survivor/extract', { body: { text: read.text || '-', words: read.words.slice(0, 8000) }, token })
      if (res.status !== 429) break
      await sleep(5000)  // the API's per-person rate limit; the evaluation reads many pages in a row
    }
    if (res.status !== 200) throw new Error(`extract for ${job.file}: ${res.status} ${JSON.stringify(res.data).slice(0, 300)}`)
    const ex = res.data
    const s = score(job.letter, ex)
    const right = Object.values(s.fields).filter(Boolean).length
    results.push({ id: job.letter.id, lang: job.letter.lang, condition: job.condition, ms, confidence: read.confidence, rotated: read.rotated,
      pages: read.pages, text: read.text, fields: s.fields, account_similarity: +s.account.toFixed(3), low_confidence: ex.low_confidence ?? [],
      wrong: Object.fromEntries(FIELDS.filter((f) => !s.fields[f]).map((f) => [f, { want: job.letter.truth[f], got: s.got[f] ?? null }])) })
    console.log(`  ${job.file.padEnd(34)} ${String(right).padStart(2)}/${FIELDS.length} fields  conf ${String(read.confidence).padStart(3)}  account ${(s.account * 100).toFixed(0)}%  ${(ms / 1000).toFixed(1)} s`)
  }
} finally {
  await chrome.close()
  stack.stop()
}

// 3. Summary.
const groups = {}
for (const r of results) {
  const cond = r.condition === 'printed' ? 'printed' : r.condition.startsWith('PDF') ? 'PDF' : 'hard'
  for (const key of [`${r.lang}|all`, `${r.lang}|${cond}`, `all|${cond}`, 'all|all']) {
    const g = (groups[key] ??= { docs: 0, errors: 0, right: 0, total: 0, account: 0, perField: Object.fromEntries(FIELDS.map((f) => [f, 0])), ms: 0 })
    g.docs++
    if (r.error) { g.errors++; g.total += FIELDS.length; continue }
    g.right += Object.values(r.fields).filter(Boolean).length
    g.total += FIELDS.length
    g.account += r.account_similarity
    g.ms += r.ms
    for (const f of FIELDS) if (r.fields[f]) g.perField[f]++
  }
}
const pct = (a, b) => (b ? `${((100 * a) / b).toFixed(0)}%` : '-')
console.log('\nField accuracy (share of fields filled correctly)')
console.log('language  condition  documents  fields  account text  avg time')
for (const [key, g] of Object.entries(groups).sort()) {
  const [lang, cond] = key.split('|')
  console.log(`${lang.padEnd(9)} ${cond.padEnd(10)} ${String(g.docs).padStart(9)}  ${pct(g.right, g.total).padStart(6)}  ${pct(g.account, g.docs - g.errors).padStart(12)}  ${(g.ms / Math.max(1, g.docs - g.errors) / 1000).toFixed(1).padStart(6)} s`)
}
const all = groups['all|all']
if (all) {
  console.log('\nPer field, all documents:')
  for (const f of FIELDS) console.log(`  ${f.padEnd(20)} ${pct(all.perField[f], all.docs)}`)
}
mkdirSync(dirname(REPORT), { recursive: true })
writeFileSync(REPORT, JSON.stringify({ generated: new Date().toISOString(), engine: 'tesseract.js 7 (kan+hin+eng), on device', groups, results }, null, 2))
console.log(`\nWrote ${REPORT}`)
setTimeout(() => process.exit(0), 500)
