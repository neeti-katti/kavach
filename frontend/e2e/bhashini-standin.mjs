// Runs the API for a local review with English translation switched on, against a stand-in for Bhashini on this
// machine (nothing is sent to the real service). The stand-in does NOT translate: it returns the text it was sent,
// prefixed "[Stand-in, not a translation]", so the screens can be reviewed. The case sheet names it "Bhashini stand-in".
//
//   node e2e/bhashini-standin.mjs        (API on port 8000 with reload, stand-in on port 8790)
import { spawn } from 'node:child_process'
import { createServer } from 'node:http'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const BACKEND = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'backend')
const PORT = 8790

createServer((req, res) => {
  let body = ''
  req.on('data', (d) => { body += d })
  req.on('end', () => {
    const p = JSON.parse(body || '{}')
    const out = req.url.startsWith('/config')
      ? { pipelineResponseConfig: [{ taskType: 'translation', config: [{ serviceId: 'stand-in', language: { sourceLanguage: p.pipelineTasks[0].config.language.sourceLanguage, targetLanguage: 'en' } }] }],
          pipelineInferenceAPIEndPoint: { callbackUrl: `http://127.0.0.1:${PORT}/compute`, inferenceApiKey: { name: 'Authorization', value: 'stand-in' } } }
      : { pipelineResponse: [{ taskType: 'translation', output: p.inputData.input.map((i) => ({ source: i.source, target: i.source ? `[Stand-in, not a translation] ${i.source}` : '' })) }] }
    console.log(`stand-in: ${req.url} (${body.length} bytes)`)
    res.writeHead(200, { 'Content-Type': 'application/json' })
    res.end(JSON.stringify(out))
  })
}).listen(PORT, '127.0.0.1', () => console.log(`Bhashini stand-in on http://127.0.0.1:${PORT}`))

const python = join(BACKEND, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const api = spawn(python, ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000', '--reload', '--reload-dir', join(BACKEND, 'app')], {
  cwd: BACKEND,
  stdio: 'inherit',
  env: { ...process.env, TRANSLATION_PROVIDER: 'bhashini', BHASHINI_USER_ID: 'stand-in', BHASHINI_API_KEY: 'stand-in',
    BHASHINI_CONFIG_URL: `http://127.0.0.1:${PORT}/config` },
})
const stop = () => { api.kill(); process.exit(0) }
process.on('SIGINT', stop)
process.on('SIGTERM', stop)
api.on('exit', (code) => process.exit(code ?? 0))
