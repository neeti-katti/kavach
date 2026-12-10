// Evidence capture for the camera guard. Nothing is kept or sent unless a device is detected.
//
// While the camera is on, the last PRE_MS of video is held in memory as small frames (a ring buffer; older frames are
// dropped). When a detection opens an evidence slot on the server, those frames and the following ones (until the
// device has left view, at most POST_MS) are drawn onto a canvas at FPS and recorded with MediaRecorder as a WebM
// clip, together with a JPEG still of the frame with the highest confidence. Both are sent once, to the slot.
import { api } from '../api'

const FPS = 5
const PRE_MS = 5000
const POST_MS = 10000
const MIN_POST_MS = 2000
const GONE_MS = 3000           // the device counts as gone after this long without a detection
const W = 320
const H = 240
const MIME = 'video/webm;codecs=vp8'

export const canRecordEvidence = () => typeof MediaRecorder !== 'undefined' && MediaRecorder.isTypeSupported?.(MIME)
  && typeof HTMLCanvasElement !== 'undefined' && 'captureStream' in HTMLCanvasElement.prototype && typeof createImageBitmap === 'function'

const toBase64 = (blob) => new Promise((resolve, reject) => {
  const r = new FileReader()
  r.onload = () => resolve(String(r.result).split(',', 2)[1] ?? '')
  r.onerror = reject
  r.readAsDataURL(blob)
})

export function createEvidenceRecorder({ onDone } = {}) {
  const ring = []
  let event = null
  let grabbing = false
  const peak = document.createElement('canvas')

  /** Called about FPS times a second with the live <video>. */
  async function addFrame(video) {
    if (grabbing || !video || video.readyState < 2 || !video.videoWidth) return
    grabbing = true
    try {
      const frame = { t: Date.now(), bmp: await createImageBitmap(video, { resizeWidth: W, resizeHeight: H }), queued: false }
      ring.push(frame)
      if (event?.live) { frame.queued = true; event.queue.push(frame) }
      while (ring.length && frame.t - ring[0].t > PRE_MS) {
        const old = ring.shift()
        if (!old.queued) old.bmp.close()
      }
    } catch { /* a dropped frame */ } finally { grabbing = false }
  }

  function keepPeak(score, source) {
    if (!event || score <= event.peakScore || !source?.width && !source?.videoWidth) return
    peak.width = source.videoWidth || source.width
    peak.height = source.videoHeight || source.height
    peak.getContext('2d').drawImage(source, 0, 0, peak.width, peak.height)
    event.peakScore = score
  }

  /** A device was seen (again). `source` is the frame the detector scored, or the live video. */
  function seen(score, source) {
    if (!event) return
    event.lastSeen = Date.now()
    keepPeak(score, source)
  }

  /** The server opened an evidence slot for this detection: start the clip from the frames already held. */
  function start(evidenceId, score, source) {
    if (event || !canRecordEvidence()) return false
    const canvas = document.createElement('canvas')
    canvas.width = W
    canvas.height = H
    const ctx = canvas.getContext('2d')
    const stream = canvas.captureStream(0)
    const track = stream.getVideoTracks()[0]
    const chunks = []
    const rec = new MediaRecorder(stream, { mimeType: MIME, videoBitsPerSecond: 600_000 })
    rec.ondataavailable = (e) => { if (e.data?.size) chunks.push(e.data) }
    const now = Date.now()
    event = { id: evidenceId, queue: ring.map((f) => { f.queued = true; return f }), live: true, startedAt: now, lastSeen: now, peakScore: -1 }
    keepPeak(score, source)
    rec.start(1000)
    const timer = setInterval(() => {
      const f = event.queue.shift()
      if (f) {
        ctx.drawImage(f.bmp, 0, 0, W, H)
        f.bmp.close()
        track.requestFrame?.()
      }
      const t = Date.now()
      if (event.live && (t - event.startedAt >= POST_MS || (t - event.startedAt >= MIN_POST_MS && t - event.lastSeen >= GONE_MS))) event.live = false
      if (!event.live && !event.queue.length) {
        clearInterval(timer)
        rec.onstop = () => finish(new Blob(chunks, { type: 'video/webm' }))
        rec.stop()
      }
    }, 1000 / FPS)
    return true
  }

  async function finish(clip) {
    const ev = event
    try {
      const still = await new Promise((resolve) => peak.toBlob(resolve, 'image/jpeg', 0.85))
      await api(`/police/camera/evidence/${ev.id}`, { method: 'POST', body: { still: await toBase64(still), clip: await toBase64(clip) } })
      onDone?.({ ok: true, id: ev.id, clipBytes: clip.size })
    } catch (e) {
      onDone?.({ ok: false, id: ev.id, error: e.message })
    } finally {
      event = null
    }
  }

  function stop() {
    ring.splice(0).forEach((f) => { if (!f.queued) f.bmp.close() })
  }

  return { addFrame, start, seen, stop, recording: () => !!event }
}
