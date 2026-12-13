// Baseline browser checks (camera guard, the reason box, the survivor screens, quick exit, the printed public copy).
//   node e2e/baseline.mjs            build the web app first
//   node e2e/baseline.mjs --no-build use the existing frontend/dist
import { spawnSync } from 'node:child_process'
import { createServer } from 'node:http'
import { writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { PYTHON, assert, launchChrome, runChecks, sleep, startStack } from './harness.mjs'

const REASON = 'Recording her statement at the station today'
// Identity values from the demo story's Hindi complaint (the sealed case with a released public copy).
const HINDI_IDENTITY = ['पूजा', 'शर्मा', 'रमेश', '9811122233', '9812345670', 'देव नगर', 'बी-41']

// A stand-in for Bhashini on this machine (the real service is never contacted by the checks): "translates" by
// prefixing [English] and keeps whatever it is sent, so the check can see exactly what left the server.
const bhashiniSeen = []
const bhashini = createServer((req, res) => {
  let body = ''
  req.on('data', (d) => { body += d })
  req.on('end', () => {
    const p = JSON.parse(body || '{}')
    bhashiniSeen.push(body)
    const port = bhashini.address().port
    const out = req.url.startsWith('/config')
      ? { pipelineResponseConfig: [{ taskType: 'translation', config: [{ serviceId: 'svc', language: { sourceLanguage: p.pipelineTasks[0].config.language.sourceLanguage, targetLanguage: 'en' } }] }],
          pipelineInferenceAPIEndPoint: { callbackUrl: `http://127.0.0.1:${port}/compute`, inferenceApiKey: { name: 'Authorization', value: 'local' } } }
      : { pipelineResponse: [{ taskType: 'translation', output: p.inputData.input.map((i) => ({ source: i.source, target: i.source ? `[English] ${i.source}` : '' })) }] }
    res.writeHead(200, { 'Content-Type': 'application/json' })
    res.end(JSON.stringify(out))
  })
})
await new Promise((r) => bhashini.listen(0, '127.0.0.1', r))
const stack = await startStack({ build: !process.argv.includes('--no-build'), env: {
  TRANSLATION_PROVIDER: 'bhashini', BHASHINI_USER_ID: 'local-test', BHASHINI_API_KEY: 'local-test',
  BHASHINI_CONFIG_URL: `http://127.0.0.1:${bhashini.address().port}/config`,
} })
const chrome = await launchChrome()
let failed = 1
try {
  const { base, api, login, survivor } = stack
  const { evaluate, waitFor, openAs, typeText, send, on, setCamera, addPasskeyDevice, navigate, pdf } = chrome
  const kavitha = await login('kavitha.rao')
  const caseA = (await api('/police/cases', { token: kavitha })).data.find((c) => c.is_child).id
  const bodyText = 'document.body.innerText'
  const LETTER = `To,\nThe Station House Officer,\nHebbal Police Station, Bengaluru.\n\nDate: 08/03/2026\n\nRespected Sir/Madam,\n\n` +
    `I, Ananya Gowda, aged 15, am writing this complaint. My father's name is Ramesh Gowda and my mother's name is Sunitha Gowda. ` +
    `I study at Government High School, Jayanagar. I live at No. 14, 2nd Main Road, Jayanagar, Bengaluru - 560041.`
  const LETTER_2 = `On March 5, 2026, at about 6 pm, I was standing near the bus stop in Hebbal when a man followed me. ` +
    `The man was about 30 years old, tall, with a beard and a red shirt.\n\nYours faithfully,\nAnanya Gowda`
  const upload = async (file) => {
    const { root } = await send('DOM.getDocument', {})
    const { nodeId } = await send('DOM.querySelector', { nodeId: root.nodeId, selector: '#f-scan' })
    await send('DOM.setFileInputFiles', { nodeId, files: [file] })
  }

  failed = await runChecks('Baseline browser checks', [
    ['Camera blocked: "Camera required" and no case numbers anywhere in the page', async () => {
      await setCamera(base, 'denied')
      await openAs(base, kavitha, '/police/cases')
      await waitFor(`${bodyText}.includes('Camera required')`, 15_000, '"Camera required" gate')
      assert(!(await evaluate("document.documentElement.outerHTML.includes('KV-2026')")), 'a case number is in the page')
    }],
    ['Allowing the camera brings the cases back by itself', async () => {
      assert(await evaluate(`${bodyText}.includes('Camera required')`), 'the gate was not showing before the change')
      await setCamera(base, 'granted')
      await waitFor(`${bodyText}.includes(${JSON.stringify(caseA)})`, 20_000, `case ${caseA} listed`)
    }],
    ['Phone sighting (simulated) blanks the screen at once and it comes back after ~4 s', async () => {
      const t = await evaluate(`(async () => {
        const t0 = performance.now()
        window.kavachSimulatePhone()
        const frame = () => new Promise((r) => setTimeout(r, 5))
        while (!document.body.innerText.includes('Screen hidden')) await frame()
        const hidden = performance.now() - t0
        while (document.body.innerText.includes('Screen hidden')) await new Promise((r) => setTimeout(r, 50))
        return { hidden, back: performance.now() - t0 }
      })()`)
      assert(t.hidden < 500, `screen hid after ${Math.round(t.hidden)} ms`)
      assert(t.back > 2900 && t.back < 8000, `screen came back after ${Math.round(t.back)} ms`)
      const alerts = (await api('/security/alerts', { token: await login('anita.desai') })).data
      assert(alerts.some((a) => a.kind === 'camera' && a.severity === 'high' && a.detail.includes('Kavitha Rao')), 'no HIGH camera alert')
      return `hidden in ${Math.round(t.hidden)} ms, back after ${(t.back / 1000).toFixed(1)} s, HIGH alert raised`
    }],
    ['Evidence: the simulated detection sends a real still and clip; only the Cyber Cell sees and plays them', async () => {
      await waitFor('!!window.kavachLastEvidence', 40_000, 'evidence upload')
      const sent = await evaluate('window.kavachLastEvidence')
      assert(sent.ok, `upload failed: ${sent.error}`)
      await waitFor("(window.kavachCameraStats?.() ?? {}).ms > 0", 60_000, 'device detector running')
      const stats = await evaluate('window.kavachCameraStats()')
      const kav = await login('kavitha.rao')
      assert((await api(`/security/evidence/${sent.id}/clip`, { token: kav })).status === 404, 'officer could open evidence')
      try {
        await openAs(base, await login('anita.desai'), '/security/alerts')
        await waitFor("[...document.querySelectorAll('img[data-evidence-still]')].some((i) => i.complete && i.naturalWidth > 0)", 20_000, 'evidence still')
        await evaluate("document.querySelector('[aria-label=\"Play the evidence clip\"]').click()")
        await waitFor("(document.querySelector('video[data-evidence-clip]')?.readyState ?? 0) >= 2", 20_000, 'clip playable')
        const v = await evaluate("(() => { const v = document.querySelector('video[data-evidence-clip]'); return { w: v.videoWidth, h: v.videoHeight } })()")
        const alert = (await api('/security/alerts', { token: await login('anita.desai') })).data.find((a) => a.evidence?.id === sent.id)
        assert(alert.evidence.status === 'stored' && alert.evidence.clip_ms >= 2500, `clip ${alert.evidence.clip_ms} ms`)
        return `${(sent.clipBytes / 1024).toFixed(0)} KB clip, ${(alert.evidence.clip_ms / 1000).toFixed(1)} s at ${v.w}x${v.h}; detector ${stats.ms} ms/frame (${stats.backend})`
      } finally {
        await openAs(base, kav, '/police/cases') // the next checks continue as the officer
      }
    }],
    ['Reveal reason box keeps a full sentence typed one key at a time', async () => {
      await chrome.navigate(`${base}/police/cases/${caseA}`)
      await waitFor("[...document.querySelectorAll('button')].some((b) => b.innerText.trim() === 'Request')", 20_000, 'Request button')
      await evaluate("[...document.querySelectorAll('button')].find((b) => b.innerText.trim() === 'Request').click()")
      await waitFor("!!document.getElementById('rv-reason')")
      await evaluate("document.getElementById('rv-reason').focus()")
      await typeText(REASON)
      await sleep(200)
      const r = await evaluate("({ value: document.getElementById('rv-reason').value, focused: document.activeElement?.id })")
      assert(r.value === REASON, `box holds ${JSON.stringify(r.value)}`)
      assert(r.focused === 'rv-reason', `focus moved to ${r.focused}`)
    }],
    ['Printed public copy: no identity in the PDF text, no author, no annotations', async () => {
      const neha = await login('neha.verma')
      const copy = (await api('/police/copies', { token: neha })).data.find((c) => c.status === 'released')
      await openAs(base, neha, `/print/copy/${copy.id}`)
      await waitFor(`${bodyText}.includes('First Information Report')`, 20_000, 'printable copy')
      const file = join(stack.work, 'copy.pdf')
      writeFileSync(file, await chrome.pdf())
      const py = spawnSync(PYTHON, ['-I', '-c', [
        'import json, sys, pypdf',
        'r = pypdf.PdfReader(sys.argv[1])',
        'text = "\\n".join(p.extract_text() or "" for p in r.pages)',
        'meta = {k: str(v) for k, v in (r.metadata or {}).items()}',
        'annots = sum(len(p.get("/Annots") or []) for p in r.pages)',
        'print(json.dumps({"text": text, "meta": meta, "annots": annots}))',
      ].join('\n'), file], { encoding: 'utf8' })
      assert(py.status === 0, `PDF read failed: ${py.stderr}`)
      const { text, meta, annots } = JSON.parse(py.stdout)
      assert(text.includes(copy.case_id), 'case number missing from the PDF text (extraction failed?)')
      for (const v of HINDI_IDENTITY) assert(!text.includes(v), `identity value in the PDF: ${v}`)
      assert(!('/Author' in meta), 'PDF has an author')
      assert(annots === 0, `PDF has ${annots} annotations`)
      return `${copy.case_id}, ${text.length} characters of text checked`
    }],
    ['The camera box can be dragged off a button, stays on screen, is remembered, and its demo link still works', async () => {
      const box = () => evaluate("(() => { const r = document.querySelector('[data-camera-box]').getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height } })()")
      const mouse = (type, x, y) => send('Input.dispatchMouseEvent', { type, x, y, button: 'left', buttons: type === 'mouseReleased' ? 0 : 1, clickCount: 1 })
      const drag = async (dx, dy) => {
        const b = await box(), x = b.x + 60, y = b.y + 30 // on the camera picture
        await mouse('mousePressed', x, y)
        for (let i = 1; i <= 8; i++) await mouse('mouseMoved', x + (dx * i) / 8, y + (dy * i) / 8)
        await mouse('mouseReleased', x + dx, y + dy)
        await sleep(100)
      }
      const neha = await login('neha.verma')
      await openAs(base, neha, '/police/cases')
      await waitFor("!!document.querySelector('[data-camera-box] video')?.videoWidth", 20_000, 'camera box')
      const home = await box()
      await drag(300, -250)
      const moved = await box()
      assert(Math.abs(moved.x - home.x - 300) < 3 && Math.abs(moved.y - home.y + 250) < 3, `moved by ${moved.x - home.x}, ${moved.y - home.y}`)
      // What was under the box can be reached again.
      assert(await evaluate(`!document.elementFromPoint(${home.x + 60}, ${home.y + 30})?.closest('[data-camera-box]')`), 'the old place is still covered')
      await drag(5000, 5000)
      const corner = await box()
      const view = await evaluate('({ w: innerWidth, h: innerHeight })')
      assert(corner.x + corner.w <= view.w && corner.y + corner.h <= view.h, 'the box left the screen')
      await chrome.navigate(`${base}/police/copies`)
      await waitFor("!!document.querySelector('[data-camera-box] video')?.videoWidth", 20_000, 'camera box after a reload')
      const again = await box()
      assert(Math.abs(again.x - corner.x) < 2 && Math.abs(again.y - corner.y) < 2, 'its place was not remembered')
      // The link inside the box is still a click, not a drag.
      const link = await evaluate("(() => { const r = [...document.querySelectorAll('[data-camera-box] button')].find((b) => b.innerText.includes('Simulate')).getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 } })()")
      await mouse('mousePressed', link.x, link.y)
      await mouse('mouseReleased', link.x, link.y)
      await waitFor(`${bodyText}.includes('Screen hidden')`, 3_000, 'simulate link')
      await waitFor(`!${bodyText}.includes('Screen hidden')`, 10_000, 'screen back')
      await evaluate("sessionStorage.removeItem('kv_camera_box')")
    }],
    ['Incomplete form: the officer can only send the copy for review; the supervisor must read it before releasing', async () => {
      const neha = await login('neha.verma')
      const hindi = (await api('/police/cases', { token: neha })).data.find((c) => c.language === 'hi')
      const button = (label) => `[...document.querySelectorAll('button')].find((b) => b.innerText.trim() === '${label}')`
      await openAs(base, neha, `/police/cases/${hindi.id}/copy`)
      await waitFor(`!!${button('Send for supervisor review')}`, 20_000, 'send for review')
      assert(!(await evaluate(`!!${button('Release public copy')}`)), 'the officer can still release it')
      assert((await evaluate(bodyText)).includes("Her form has no mother's name, school or workplace"), 'the reason is missing')
      await evaluate(`${button('Send for supervisor review')}.click()`)
      await waitFor("location.pathname === '/police/copies'", 10_000, 'copies page')
      await openAs(base, await login('vikram.singh'), '/police/approvals')
      await waitFor(`!!${button('Read copy')}`, 20_000, 'read copy')
      assert(!(await evaluate(`!!${button('Release')}`)), 'Release is offered before the copy was read')
      await evaluate(`${button('Read copy')}.click()`)
      await waitFor(`!!${button('Release')} && ${bodyText}.includes('नीली कमीज़')`, 10_000, 'copy text, then Release')
      const text = await evaluate(bodyText)
      for (const v of HINDI_IDENTITY) assert(!text.includes(v), `${v} shown to the supervisor`)
      await evaluate(`${button('Release')}.click()`)
      await waitFor(`${bodyText}.includes('None waiting')`, 10_000, 'released')
    }],
    ['Survivor screens switch between English, Hindi and Kannada; neutral tab title', async () => {
      await openAs(base, await survivor(), '/survivor/new')
      const h1 = "document.querySelector('h1')?.innerText"
      await waitFor(`${h1} === 'New complaint'`)
      for (const [title, heading] of [['हिंदी', 'नई शिकायत'], ['ಕನ್ನಡ', 'ಹೊಸ ದೂರು'], ['English', 'New complaint']]) {
        await evaluate(`document.querySelector('button[title=${JSON.stringify(title)}]').click()`)
        await waitFor(`${h1} === ${JSON.stringify(heading)}`, 5000, `heading "${heading}"`)
      }
      assert((await evaluate('document.title')) === 'Notes', 'tab title is not neutral')
    }],
    ['Esc is a quick exit: leaves for a neutral page and ends the session', async () => {
      const token = await survivor()
      await openAs(base, token, '/survivor')
      await waitFor(`${bodyText}.includes('Quick exit')`)
      // Answer the neutral page locally, so the test never contacts the real site.
      await send('Fetch.enable', { patterns: [{ urlPattern: 'https://www.google.com/*' }] })
      on('Fetch.requestPaused', (p) => send('Fetch.fulfillRequest', {
        requestId: p.requestId, responseCode: 200, responseHeaders: [{ name: 'Content-Type', value: 'text/html' }],
        body: Buffer.from('<html><body>weather</body></html>').toString('base64'),
      }).catch(() => {}))
      for (const type of ['keyDown', 'keyUp']) await send('Input.dispatchKeyEvent', { type, key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27 })
      await waitFor("location.href.startsWith('https://www.google.com/')", 10_000, 'neutral page')
      let status = 200
      for (let i = 0; i < 20 && status !== 401; i++) { status = (await api('/auth/me', { token })).status; if (status !== 401) await sleep(150) }
      assert(status === 401, 'the session is still open on the server')
      await send('Fetch.disable')
    }],
    ['Accounts: an invited officer sets up a passkey, then signs in with password and passkey', async () => {
      const clickButton = (label) => evaluate(`[...document.querySelectorAll('button')].find((b) => b.innerText.trim() === ${JSON.stringify(label)}).click()`)
      const fill = async (id, text) => { await evaluate(`document.getElementById(${JSON.stringify(id)}).focus()`); await typeText(text, 4) }
      const choose = (id, value) => evaluate(`(() => { const el = document.getElementById(${JSON.stringify(id)});
        Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(el, ${JSON.stringify(value)});
        el.dispatchEvent(new Event('change', { bubbles: true })) })()`)
      await openAs(base, await login('anita.desai'), '/security/accounts')
      await waitFor("[...document.querySelectorAll('button')].some((b) => b.innerText.trim() === 'Invite staff')", 15_000, 'Invite staff button')
      await clickButton('Invite staff')
      await waitFor("!!document.getElementById('ac-name')")
      await fill('ac-name', 'SI Farah Khan')
      await fill('ac-badge', 'KA-4777')
      await choose('ac-station', 'BLR-S')
      await clickButton('Create link')
      await waitFor(`${bodyText}.includes('/invite/')`, 10_000, 'invite link shown')
      const link = await evaluate("[...document.querySelectorAll('p')].map((p) => p.innerText).find((t) => t.includes('/invite/'))")
      const token = link.trim().split('/invite/')[1]
      await addPasskeyDevice()
      await openAs(base, null, `/invite/${token}`)
      await waitFor(`${bodyText}.includes('SI Farah Khan') && ${bodyText}.includes('Bengaluru South Police Station')`, 15_000, 'invite details')
      await fill('inv-user', 'farah.khan')
      await fill('inv-pass', 'monsoon kites over the lake')
      await fill('inv-pass2', 'monsoon kites over the lake')
      await clickButton('Create my account')
      await waitFor(`${bodyText}.includes('Account created')`, 15_000, '"Account created"')
      assert((await api(`/invites/${token}`)).status === 404, 'the link still works after use')
      // Sign in through the real screen: password, then the passkey (no code box appears).
      await openAs(base, null, '/')
      await waitFor("[...document.querySelectorAll('[role=tab]')].some((b) => b.innerText.includes('Police'))", 15_000, 'Police tab')
      await evaluate("[...document.querySelectorAll('[role=tab]')].find((b) => b.innerText.includes('Police')).click()")
      await waitFor("!!document.querySelector('input[autocomplete=username]')")
      await evaluate("document.querySelector('input[autocomplete=username]').focus()")
      await typeText('farah.khan', 4)
      await evaluate("document.querySelector('input[type=password]').focus()")
      await typeText('monsoon kites over the lake', 4)
      await evaluate("document.querySelector('input[type=password]').form.requestSubmit()")
      await waitFor("location.pathname.startsWith('/police')", 15_000, 'signed in to the police area')
      assert(!(await evaluate(`${bodyText}.includes('Verification code')`)), 'a code box appeared')
    }],
    ['Accept deadline: the overdue case is queued, the officer who missed it is not offered, reassigning clears it', async () => {
      const caseB = (await api('/police/cases', { token: await login('meena.iyer') })).data.find((c) => !c.is_child).id
      await openAs(base, await login('prakash.reddy'), '/police/allocation')
      await waitFor(`${bodyText}.includes('Not accepted in time') && ${bodyText}.includes(${JSON.stringify(caseB)})`, 20_000, 'queue with case B')
      await evaluate("[...document.querySelectorAll('button')].find((b) => b.innerText.trim() === 'Reassign').click()")
      await waitFor("!!document.getElementById('rq-officer')")
      const offered = await evaluate("[...document.getElementById('rq-officer').options].map((o) => o.text).join(' | ')")
      assert(!offered.includes('Meena'), `Meena was offered: ${offered}`)
      assert(offered.includes('Rohit'), `Rohit was not offered: ${offered}`)
      await evaluate(`(() => { const el = document.getElementById('rq-officer');
        const rohit = [...el.options].find((o) => o.text.includes('Rohit')).value;
        Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set.call(el, rohit);
        el.dispatchEvent(new Event('change', { bubbles: true })) })()`)
      await evaluate("document.getElementById('rq-reason').focus()")
      await typeText('SI Meena Iyer did not accept in time', 4)
      await evaluate("[...document.querySelectorAll('[role=dialog] button, button')].filter((b) => b.innerText.trim() === 'Reassign').pop().click()")
      await waitFor(`!${bodyText}.includes('Not accepted in time')`, 15_000, 'queue cleared')
      const alerts = (await api('/security/alerts', { token: await login('anita.desai') })).data
      assert(alerts.some((a) => a.kind === 'not_accepted' && a.target === caseB), 'no "Case not accepted" alert')
      return `${caseB} moved to SI Rohit Sharma`
    }],
    ['Transfer during an open reveal: the old officer\'s view closes, the new officer gets the banner and a category-and-area view', async () => {
      const kav = await login('kavitha.rao')
      const req = await api(`/police/cases/${caseA}/reveals`, { body: { field: 'name', task: 'record_statement', reason: 'Recording her statement at the station today' }, token: kav })
      await openAs(base, kav, `/police/cases/${caseA}`)
      await waitFor("[...document.querySelectorAll('button')].some((b) => b.innerText.trim() === 'Open')", 20_000, 'Open button')
      await evaluate("[...document.querySelectorAll('button')].find((b) => b.innerText.trim() === 'Open').click()")
      await waitFor(`${bodyText}.includes('Kavya Rao')`, 10_000, 'revealed value')
      const moved = await api(`/police/cases/${caseA}/transfer`, { body: { officer_id: (await api('/police/officers', { token: await login('prakash.reddy') })).data.find((o) => o.badge === 'KA-4518').id, reason: 'Taking the statement needs the day shift' }, token: await login('prakash.reddy') })
      assert(moved.status === 200, `transfer failed: ${moved.status}`)
      const t0 = Date.now()
      await waitFor(`!${bodyText}.includes('Kavya Rao')`, 8_000, 'revealed value removed after transfer')
      const closedIn = Date.now() - t0
      await openAs(base, await login('meena.iyer'), `/police/cases/${caseA}`)
      await waitFor(`${bodyText}.includes('Handed over') && ${bodyText}.includes('Accept the case to see the complaint')`, 20_000, 'banner and pre-accept view')
      const text = await evaluate(bodyText)
      assert(text.includes('Insp. Kavitha Rao (KA-4412)') && text.includes('keep running until you accept'), 'banner text incomplete')
      assert(!text.includes('Complaint, as police see it'), 'complaint shown before accepting')
      assert(text.toLowerCase().includes('handed-over requests'), 'running reveal clock not shown')
      return `view closed ${(closedIn / 1000).toFixed(1)} s after the transfer; reveal #${req.data.id} moved`
    }],
    ['An uploaded photo of a letter is filed without typing in any field: one review screen, then send', async () => {
      await sleep(60_000) // the checks so far come close to the flood limit (300 requests a minute from one client)
      const html = `<!doctype html><meta charset="utf-8"><style>body{margin:0;background:#fff}pre{margin:70px 90px;white-space:pre-wrap;font:22px/1.55 'Times New Roman'}</style><pre>${LETTER}\n\n${LETTER_2}</pre>`
      await send('Emulation.setDeviceMetricsOverride', { width: 1240, height: 1600, deviceScaleFactor: 1, mobile: false })
      await navigate(`data:text/html;charset=utf-8,${encodeURIComponent(html)}`, 400)
      const shot = await send('Page.captureScreenshot', { format: 'png' })
      await send('Emulation.clearDeviceMetricsOverride')
      const file = join(tmpdir(), 'kavach-e2e-letter.png')
      writeFileSync(file, Buffer.from(shot.data, 'base64'))
      const token = await survivor('9000000011')  // own number: sign-in codes are limited per number per hour
      await openAs(base, token, '/survivor/new')
      await waitFor("!!document.querySelector('#f-scan')", 20_000, 'file input')
      await upload(file)
      await waitFor("document.querySelector('#r-address')?.value.length > 5", 180_000, 'review screen filled from the photo')
      const name = await evaluate("document.querySelector('#r-name').value")
      assert(name === 'Ananya Gowda', `name read as ${JSON.stringify(name)}; page text starts ${JSON.stringify((await evaluate("document.querySelector('#r-narrative').value")).slice(0, 60))}`)
      const text = await evaluate(bodyText)
      assert(text.includes('Your complaint report') && text.includes('Check and send'), 'not the single review screen')
      assert(!(await evaluate("!!document.querySelector('#f-name') || !!document.querySelector('#f-narrative')")), 'typed steps shown')
      const got = await evaluate("({ phone: document.querySelector('#r-phone').value, pin: document.querySelector('#r-incidentPin').value, locality: document.querySelector('#r-locality').value, account: document.querySelector('#r-narrative').value })")
      assert(got.phone.length === 10 && got.pin === '560041' && got.locality === 'Hebbal' && got.account.startsWith('I, Ananya Gowda'), `report: ${JSON.stringify(got)}`)
      await evaluate("document.querySelector('#r-checked').click()")
      await waitFor("document.querySelector('[data-changes]')?.dataset.changes === '0'", 15_000, '"You did not change anything" summary')
      await evaluate("[...document.querySelectorAll('button')].find((b) => b.innerText.trim() === 'Send complaint').click()")
      await waitFor(`${bodyText}.includes('Your complaint has been sent')`, 30_000, 'complaint sent')
      const caseId = await evaluate("document.querySelector('.font-mono.text-3xl')?.innerText")
      const audit = (await api('/survivor/complaints', { token })).data.find((c) => c.id === caseId)
      assert(audit, `case ${caseId} not in her list`)
      return `${caseId} filed from a photo with no typing`
    }],
    ['Correcting one field on the review screen marks it, counts it, and the officer sees only its label', async () => {
      const token = await survivor('9000000012')
      await openAs(base, token, '/survivor/new')
      await waitFor("!!document.querySelector('#f-scan')", 20_000, 'file input')
      await upload(join(tmpdir(), 'kavach-e2e-letter.png'))
      await waitFor("document.querySelector('#r-address')?.value.length > 5", 180_000, 'review screen')
      await evaluate("document.querySelector('#r-address').focus(); document.querySelector('#r-address').select()")
      await typeText('No. 41, 2nd Main Road, Jayanagar, Bengaluru', 5)
      await waitFor("!!document.querySelector('[data-changed=\"address\"]')", 5_000, '"Changed by you" marker')
      await evaluate("document.querySelector('#r-checked').click()")
      await waitFor("document.querySelector('[data-changes]')?.dataset.changes === '1'", 15_000, 'one change counted')
      assert((await evaluate(bodyText)).includes('You changed 1 field: Address'), 'summary text')
      await evaluate("[...document.querySelectorAll('button')].find((b) => b.innerText.trim() === 'Send complaint').click()")
      await waitFor(`${bodyText}.includes('Your complaint has been sent')`, 30_000, 'complaint sent')
      const caseId = await evaluate("document.querySelector('.font-mono.text-3xl')?.innerText")
      const kav = await login('kavitha.rao')
      await api(`/police/cases/${caseId}/accept`, { body: {}, token: kav })
      await openAs(base, kav, `/police/cases/${caseId}`)
      await waitFor(`${bodyText}.includes('Corrected by survivor')`, 20_000, 'corrected marker on the case sheet')
      const sheet = await evaluate(bodyText)
      assert(sheet.includes('Address') && !sheet.includes('No. 41'), 'officer marker shows a value or no label')
      return `${caseId}: Address marked as corrected by survivor`
    }],
    ['A two-page PDF complaint dropped into the form fills the report on this device', async () => {
      const html = `<!doctype html><meta charset="utf-8"><style>@page{size:A4;margin:25mm}pre{white-space:pre-wrap;font:15pt 'Times New Roman'}</style>` +
        `<pre style="break-after:page">${LETTER}</pre><pre>${LETTER_2}</pre>`
      await navigate(`data:text/html;charset=utf-8,${encodeURIComponent(html)}`, 300)
      const file = join(tmpdir(), 'kavach-e2e-letter.pdf')
      writeFileSync(file, await pdf())
      await openAs(base, await survivor('9000000013'), '/survivor/new')
      await waitFor("!!document.querySelector('#f-scan')", 20_000, 'file input')
      await upload(file)
      try {
        await waitFor("document.querySelector('#r-address')?.value.length > 5", 180_000, 'report filled from both pages')
      } catch (e) {
        const worker = await evaluate("fetch([...performance.getEntriesByType('resource')].map((r) => r.name).find((n) => n.includes('pdf.worker')) || '/x').then((r) => r.status + ' ' + r.headers.get('content-type')).catch((x) => String(x))")
        throw new Error(`${e.message}; reader error ${await evaluate('window.kavachLastReadError')}; worker file now ${worker}`)
      }
      const name = await evaluate("document.querySelector('#r-name').value")
      assert(name === 'Ananya Gowda', `name read as ${JSON.stringify(name)}; account starts ${JSON.stringify((await evaluate("document.querySelector('#r-narrative').value")).slice(0, 60))}`)
      const conf = await evaluate("document.querySelector('[data-ocr-confidence]')?.dataset.ocrConfidence")
      assert(Number(conf) > 0 && (await evaluate(`${bodyText}.includes('2 pages, in order')`)), 'confidence or page count not shown')
      const got = await evaluate("({ age: document.querySelector('#r-age').value, father: document.querySelector('#r-father').value, place: document.querySelector('#r-place').value, accused: document.querySelector('#r-accused').value })")
      assert(got.age === '15' && got.father === 'Ramesh Gowda' && got.place === 'bus stop' && got.accused.includes('tall'), `report: ${JSON.stringify(got)}`)
      // The review screen in all three languages, then quick exit from it
      for (const [title, heading] of [['हिंदी', 'आपकी शिकायत रिपोर्ट'], ['ಕನ್ನಡ', 'ನಿಮ್ಮ ದೂರಿನ ವರದಿ'], ['English', 'Your complaint report']]) {
        await evaluate(`document.querySelector('button[title=${JSON.stringify(title)}]').click()`)
        await waitFor(`${bodyText}.includes(${JSON.stringify(heading)})`, 5000, `review heading "${heading}"`)
      }
      assert((await evaluate("document.querySelector('#r-name').value")) === 'Ananya Gowda', 'switching language lost the report')
      // The neutral page is answered locally (the quick-exit check's handler), so the test never contacts the real site.
      await send('Fetch.enable', { patterns: [{ urlPattern: 'https://www.google.com/*' }] })
      try {
        await send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27 })
        await send('Input.dispatchKeyEvent', { type: 'keyUp', key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27 })
        await waitFor("location.href.startsWith('https://www.google.com/') && document.body.innerText.includes('weather')", 10_000, 'quick exit from the review screen')
      } finally {
        await send('Fetch.disable')
      }
      return `read with ${conf}% confidence; three languages and quick exit on the review screen`
    }],
    ['Hindi complaint: the officer translates it to English (Bhashini stand-in); only the de-identified text is sent', async () => {
      const neha = await login('neha.verma')
      const hindi = (await api('/police/cases', { token: neha })).data.find((c) => c.language === 'hi')
      await openAs(base, neha, `/police/cases/${hindi.id}`)
      await waitFor(`${bodyText}.includes('Translate to English')`, 20_000, 'translate button')
      await evaluate("[...document.querySelectorAll('button')].find((b) => b.innerText.includes('Translate to English')).click()")
      await waitFor("document.querySelector('[data-showing]')?.dataset.showing === 'english'", 20_000, 'English shown')
      const text = await evaluate(bodyText)
      assert(text.includes('machine translation from Hindi by Bhashini') && text.includes('The original is the record'), 'translation label missing')
      const sent = bhashiniSeen.join(' ')
      for (const v of HINDI_IDENTITY) assert(!sent.includes(v), `${v} was sent to Bhashini`)
      await evaluate("[...document.querySelectorAll('button')].find((b) => b.innerText.trim() === 'Hindi').click()")
      await waitFor("document.querySelector('[data-showing]')?.dataset.showing === 'original'", 5_000, 'original shown')
      return `${hindi.id}: English shown, ${bhashiniSeen.length} calls to the stand-in, no identity in them`
    }],
    ['Typed path unchanged: no photo, type the complaint, review and send', async () => {
      await openAs(base, await survivor('9000000014'), '/survivor/new')
      try {
        await waitFor(`${bodyText}.includes('No photo? Type your complaint instead')`, 20_000, 'type-instead link')
      } catch (e) {
        throw new Error(`${e.message}; at ${await evaluate('location.href')}: ${JSON.stringify((await evaluate(bodyText)).slice(0, 300))}`)
      }
      await evaluate("[...document.querySelectorAll('button')].find((b) => b.innerText.includes('No photo? Type your complaint instead')).click()")
      await waitFor("!!document.querySelector('#f-name')", 10_000, 'About you step')
      await evaluate("[...document.querySelectorAll('button')].find((b) => b.innerText.includes('Fill sample details')).click()")
      const next = "[...document.querySelectorAll('button')].find((b) => b.innerText.trim() === 'Next').click()"
      await waitFor("document.querySelector('#f-name').value.length > 2", 5_000, 'sample details')
      await evaluate(next)
      await waitFor("!!document.querySelector('#f-narrative')", 10_000, 'What happened step')
      await evaluate("document.querySelector('#f-narrative').focus()")
      await typeText('A man followed me from the school gate and grabbed my arm near the bus stop.', 3)
      await evaluate(next)
      await waitFor("!!document.querySelector('#f-confirm')", 10_000, 'review step')
      await evaluate("document.querySelector('#f-confirm').click()")
      await evaluate("[...document.querySelectorAll('button')].find((b) => b.innerText.trim() === 'Send complaint').click()")
      await waitFor(`${bodyText}.includes('Your complaint has been sent')`, 30_000, 'typed complaint sent')
    }],
  ])
} finally {
  await chrome.close()
  stack.stop()
  bhashini.close()
}
setTimeout(() => process.exit(failed ? 1 : 0), 500) // open sockets can keep Node alive
