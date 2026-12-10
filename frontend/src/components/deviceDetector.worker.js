// Runs the device detector off the main thread, so the screen stays smooth on a computer without a fast GPU.
// Model: YOLOv8n trained on Open Images V7 (Ultralytics, AGPL-3.0), served from this site (public/models) and run
// with ONNX Runtime Web in WebAssembly. Frames arrive as ImageData; only the best score and its class come back.
// Detection never sends frames anywhere.
import * as ort from 'onnxruntime-web/wasm'
import wasmUrl from 'onnxruntime-web/ort-wasm-simd-threaded.wasm?url'
import mjsUrl from 'onnxruntime-web/ort-wasm-simd-threaded.mjs?url'

const MODEL_URL = '/models/device-detector-480.onnx'
const SIZE = 480
// Open Images class index -> what the officer is told. Glasses and watches are left out: the model cannot tell
// smart glasses or a smartwatch from ordinary ones, and officers wear glasses.
const DEVICES = { 339: 'phone', 516: 'tablet', 82: 'camera', 48: 'binoculars' }

let session = null
const canvas = new OffscreenCanvas(SIZE, SIZE)
const ctx = canvas.getContext('2d', { willReadFrequently: true })

async function init() {
  try {
    ort.env.wasm.wasmPaths = { wasm: wasmUrl, mjs: mjsUrl }
    ort.env.wasm.numThreads = 1 // threads need cross-origin isolation; one thread in a worker is enough
    session = await ort.InferenceSession.create(MODEL_URL, { executionProviders: ['wasm'], graphOptimizationLevel: 'all' })
    self.postMessage({ type: 'ready', backend: 'wasm' })
  } catch (e) {
    self.postMessage({ type: 'error', message: String(e?.message ?? e) })
  }
}
init()

function toTensor(image) {
  // Letterbox: keep the aspect ratio, pad with grey, as the model was trained.
  const scale = Math.min(SIZE / image.width, SIZE / image.height)
  const w = Math.round(image.width * scale)
  const h = Math.round(image.height * scale)
  const src = new OffscreenCanvas(image.width, image.height)
  src.getContext('2d').putImageData(image, 0, 0)
  ctx.fillStyle = 'rgb(114,114,114)'
  ctx.fillRect(0, 0, SIZE, SIZE)
  ctx.drawImage(src, 0, 0, image.width, image.height, Math.floor((SIZE - w) / 2), Math.floor((SIZE - h) / 2), w, h)
  const px = ctx.getImageData(0, 0, SIZE, SIZE).data
  const plane = SIZE * SIZE
  const data = new Float32Array(3 * plane)
  for (let i = 0; i < plane; i++) {
    data[i] = px[i * 4] / 255
    data[plane + i] = px[i * 4 + 1] / 255
    data[2 * plane + i] = px[i * 4 + 2] / 255
  }
  return new ort.Tensor('float32', data, [1, 3, SIZE, SIZE])
}

self.onmessage = async ({ data }) => {
  if (data?.type !== 'frame') return
  if (!session) { self.postMessage({ type: 'result', score: 0, device: null, ms: 0 }); return }
  const t0 = performance.now()
  let score = 0
  let device = null
  try {
    const out = await session.run({ [session.inputNames[0]]: toTensor(data.frame) })
    const t = out[session.outputNames[0]] // [1, 4 + classes, anchors]: box, then one score per class
    const anchors = t.dims[2]
    for (const [cls, label] of Object.entries(DEVICES)) {
      const row = (4 + Number(cls)) * anchors
      for (let a = 0; a < anchors; a++) {
        const s = t.data[row + a]
        if (s > score) { score = s; device = label }
      }
    }
  } catch { /* a bad frame; the next one will do */ }
  self.postMessage({ type: 'result', score, device, ms: Math.round(performance.now() - t0), backend: 'wasm' })
}
