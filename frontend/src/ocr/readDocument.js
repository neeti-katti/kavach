// Reads a complaint page (photo, scan or PDF) into text, on this device. No case text leaves the browser here.
//
//   1. Pages: an image is one page; a PDF is rendered page by page with pdf.js (at most MAX_PAGES), in order.
//   2. Clean-up per page: resize so text is large enough, grayscale, stretch the contrast, lift a dark photo,
//      and remove speckle noise when the photo is grainy.
//   3. Reading: Tesseract (Kannada + Hindi + English together) with automatic deskew. A page that reads badly is
//      tried turned a quarter, half and three-quarter turn, and the best reading is kept (photos taken sideways).
//   4. Every word comes back with Tesseract's confidence (0-100), so the form can say which fields need checking.
//
// The optional server reader (Google Cloud Vision) lives in serverRead(); it is used only when the person ticks it.
import { api } from '../api'

// The reader writes the Kannada anusvara (ಂ) as the Kannada digit zero (೦), which looks the same. After a Kannada
// letter or vowel sign it is the anusvara ("ತ೦ದೆ" -> "ತಂದೆ"); after a digit or space it stays a zero.
export const anusvara = (s) => s.replace(/([\u0c95-\u0cb9\u0cbe-\u0ccc])\u0ce6/g, '$1\u0c82')

export const MAX_PAGES = 10
const TARGET_LONG_SIDE = 2400
const MIN_WIDTH = 1500
const RETRY_BELOW = 55        // mean word confidence below which the other orientations are tried

export const isPdf = (mime, dataUrl) => mime === 'application/pdf' || dataUrl?.startsWith('data:application/pdf')

async function dataUrlBytes(dataUrl) {
  return new Uint8Array(await (await fetch(dataUrl)).arrayBuffer())
}

// One promise for every caller, resolved only once the worker is set: calls that overlapped while pdf.js was still
// loading used to get the module without a worker ("No GlobalWorkerOptions.workerSrc specified").
let pdfjs = null
function loadPdfjs() {
  pdfjs ??= Promise.all([import('pdfjs-dist'), import('pdfjs-dist/build/pdf.worker.min.mjs?url')]).then(([lib, worker]) => {
    lib.GlobalWorkerOptions.workerSrc = worker.default
    return lib
  }).catch((e) => { pdfjs = null; throw e })
  return pdfjs
}

/** PDF pages as canvases, in order, at about TARGET_LONG_SIDE pixels on the long side. */
export async function pdfPages(dataUrl, max = MAX_PAGES) {
  const lib = await loadPdfjs()
  const doc = await lib.getDocument({ data: await dataUrlBytes(dataUrl), isEvalSupported: false }).promise
  const pages = []
  for (let n = 1; n <= Math.min(doc.numPages, max); n++) {
    const page = await doc.getPage(n)
    const base = page.getViewport({ scale: 1 })
    const viewport = page.getViewport({ scale: TARGET_LONG_SIDE / Math.max(base.width, base.height) })
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(viewport.width)
    canvas.height = Math.round(viewport.height)
    const ctx = canvas.getContext('2d')
    ctx.fillStyle = '#fff'
    ctx.fillRect(0, 0, canvas.width, canvas.height)
    await page.render({ canvasContext: ctx, viewport }).promise
    pages.push(canvas)
  }
  return { pages, total: doc.numPages }
}

async function imagePage(dataUrl) {
  const img = await createImageBitmap(await (await fetch(dataUrl)).blob(), { imageOrientation: 'from-image' })
  const canvas = document.createElement('canvas')
  canvas.width = img.width
  canvas.height = img.height
  canvas.getContext('2d').drawImage(img, 0, 0)
  img.close()
  return canvas
}

function median3(gray, w, h) {
  const out = new Uint8ClampedArray(gray.length)
  const v = new Array(9)
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let k = 0
      for (let dy = -1; dy <= 1; dy++) {
        const yy = Math.min(h - 1, Math.max(0, y + dy)) * w
        for (let dx = -1; dx <= 1; dx++) v[k++] = gray[yy + Math.min(w - 1, Math.max(0, x + dx))]
      }
      v.sort((a, b) => a - b)
      out[y * w + x] = v[4]
    }
  }
  return out
}

/** Resize, grayscale, contrast stretch, brighten dark photos, despeckle grainy ones. Returns a new canvas and notes. */
export function preprocess(source) {
  const long = Math.max(source.width, source.height)
  let scale = TARGET_LONG_SIDE / long
  if (source.width * scale < MIN_WIDTH && source.width < source.height) scale = MIN_WIDTH / source.width
  scale = Math.min(scale, 3)
  const w = Math.round(source.width * scale)
  const h = Math.round(source.height * scale)
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const ctx = canvas.getContext('2d', { willReadFrequently: true })
  ctx.imageSmoothingQuality = 'high'
  ctx.drawImage(source, 0, 0, w, h)
  const image = ctx.getImageData(0, 0, w, h)
  const px = image.data
  let gray = new Uint8ClampedArray(w * h)
  const hist = new Uint32Array(256)
  let sum = 0
  for (let i = 0; i < gray.length; i++) {
    const g = (0.299 * px[i * 4] + 0.587 * px[i * 4 + 1] + 0.114 * px[i * 4 + 2]) | 0
    gray[i] = g
    hist[g]++
    sum += g
  }
  const mean = sum / gray.length
  // Grain: how often a pixel differs sharply from its right-hand neighbour on a sample of rows.
  let jumps = 0
  let samples = 0
  for (let y = 0; y < h; y += 7) for (let x = 1; x < w; x++) { samples++; if (Math.abs(gray[y * w + x] - gray[y * w + x - 1]) > 40) jumps++ }
  const grainy = jumps / samples > 0.08
  if (grainy) gray = median3(gray, w, h)
  // Contrast: stretch the 1st-99th percentile to full range; lift dark photos with a gamma curve.
  const pct = (p) => { let acc = 0; const want = gray.length * p; for (let v = 0; v < 256; v++) { acc += hist[v]; if (acc >= want) return v } return 255 }
  // A page with little writing has under 1% ink, so both percentiles can be paper-white: keep the range at least 96
  // levels wide, or the stretch turns the whole page black.
  const hi = pct(0.99)
  const lo = Math.max(0, Math.min(pct(0.01), hi - 96))
  const dark = mean < 110
  const gamma = dark ? 0.6 : 1
  const lut = new Uint8ClampedArray(256)
  for (let v = 0; v < 256; v++) lut[v] = 255 * Math.pow(Math.min(1, Math.max(0, (v - lo) / (hi - lo))), gamma)
  for (let i = 0; i < gray.length; i++) {
    const g = lut[gray[i]]
    px[i * 4] = px[i * 4 + 1] = px[i * 4 + 2] = g
    px[i * 4 + 3] = 255
  }
  ctx.putImageData(image, 0, 0)
  return { canvas, notes: { scale: +scale.toFixed(2), dark, grainy } }
}

function rotate(canvas, quarterTurns) {
  const out = document.createElement('canvas')
  const odd = quarterTurns % 2 === 1
  out.width = odd ? canvas.height : canvas.width
  out.height = odd ? canvas.width : canvas.height
  const ctx = out.getContext('2d')
  ctx.translate(out.width / 2, out.height / 2)
  ctx.rotate((quarterTurns * Math.PI) / 2)
  ctx.drawImage(canvas, -canvas.width / 2, -canvas.height / 2)
  return out
}

function wordsOf(data) {
  const words = []
  for (const b of data.blocks ?? []) for (const p of b.paragraphs) for (const l of p.lines) for (const wd of l.words) {
    const t = anusvara(wd.text.trim())
    if (t) words.push({ t, c: Math.round(wd.confidence) })
  }
  return words
}

const meanConf = (words) => (words.length ? words.reduce((a, w) => a + w.c * w.t.length, 0) / Math.max(1, words.reduce((a, w) => a + w.t.length, 0)) : 0)

async function recognise(worker, canvas) {
  const { data } = await worker.recognize(canvas, { rotateAuto: true }, { text: true, blocks: true })
  const words = wordsOf(data)
  return { text: anusvara(data.text).replace(/\n{3,}/g, '\n\n').trim(), words, conf: meanConf(words) }
}

/** Pages of a document (image or PDF data URL) as canvases. */
export async function pagesOf(dataUrl) {
  if (isPdf(null, dataUrl)) return pdfPages(dataUrl)
  return { pages: [await imagePage(dataUrl)], total: 1 }
}

/**
 * Read a document on this device. Returns { text, words: [{t, c}], confidence (0-100), pages, rotated, notes }.
 * onProgress(fraction) is called while reading.
 */
export async function readDocument(dataUrl, { onProgress = () => {} } = {}) {
  const { pages, total } = await pagesOf(dataUrl)
  const { createWorker } = await import('tesseract.js')
  let current = 0
  const worker = await createWorker('kan+hin+eng', 1, {
    cacheMethod: 'none',
    logger: (m) => { if (m.status === 'recognizing text') onProgress((current + m.progress) / pages.length) },
  })
  const texts = []
  const words = []
  const rotated = []
  const notes = []
  try {
    await worker.setParameters({ preserve_interword_spaces: '1' })
    for (current = 0; current < pages.length; current++) {
      const { canvas, notes: n } = preprocess(pages[current])
      let best = await recognise(worker, canvas)
      let turns = 0
      if (best.conf < RETRY_BELOW || best.text.length < 40) {
        for (const q of [1, 2, 3]) {
          const r = await recognise(worker, rotate(canvas, q))
          if (r.conf * Math.sqrt(r.text.length + 1) > best.conf * Math.sqrt(best.text.length + 1)) { best = r; turns = q }
        }
      }
      texts.push(best.text)
      words.push(...best.words)
      rotated.push(turns * 90)
      notes.push(n)
    }
  } finally {
    await worker.terminate()
  }
  onProgress(1)
  return { text: texts.join('\n\n').trim(), words, confidence: Math.round(meanConf(words)), pages: pages.length, totalPages: total, rotated, notes, engine: 'device' }
}

/** Optional: read with the server's OCR service (Google Cloud Vision). Sends each page image to a third party. */
export async function serverRead(dataUrl, { onProgress = () => {} } = {}) {
  const { pages, total } = await pagesOf(dataUrl)
  const texts = []
  const words = []
  for (let i = 0; i < pages.length; i++) {
    onProgress(i / pages.length)
    const r = await api('/survivor/ocr', { method: 'POST', body: { image: pages[i].toDataURL('image/jpeg', 0.9), consent: true } })
    texts.push(r.text)
    words.push(...r.words)
  }
  onProgress(1)
  return { text: texts.join('\n\n').trim(), words, confidence: Math.round(meanConf(words)), pages: pages.length, totalPages: total, rotated: [], notes: [], engine: 'server' }
}
