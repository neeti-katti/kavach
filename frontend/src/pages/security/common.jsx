import { useCallback, useEffect, useRef, useState } from 'react'
import { AlarmClock, Ban, Camera, Check, FileWarning, Fingerprint, KeyRound, Lock, LockOpen, Play, Radar, Siren, Waves } from 'lucide-react'
import { api, apiBlobUrl } from '../../api'
import { Button, EmptyState, Modal, StatusPill } from '../../components/ui'
import { fmtTime } from '../police/common'

export const KIND = {
  canary: { label: 'Decoy case opened', icon: FileWarning },
  decoy: { label: 'Decoy endpoint hit', icon: Radar },
  honey_login: { label: 'Honey credentials used', icon: KeyRound },
  idor: { label: 'Wrong-case attempt', icon: Ban },
  rate_limit: { label: 'Request flood', icon: Waves },
  camera: { label: 'Camera guard', icon: Camera },
  passkey: { label: 'Passkey refused', icon: Fingerprint },
  not_accepted: { label: 'Case not accepted', icon: AlarmClock },
}
export const SEVERITY = { critical: 'alert', high: 'danger', medium: 'warn', low: 'neutral' }

/** Polls an endpoint every `ms` while the page is open. */
export function usePoll(path, ms = 2000) {
  const [data, setData] = useState(null)
  const timer = useRef(null)
  const load = useCallback(() => api(path).then(setData).catch(() => {}), [path])
  useEffect(() => {
    load()
    timer.current = setInterval(load, ms)
    return () => clearInterval(timer.current)
  }, [load, ms])
  return [data, load]
}

const DEVICE_LABEL = { phone: 'Phone', tablet: 'Tablet', camera: 'Camera', binoculars: 'Binoculars' }

/** The still and clip captured when a device was seen. Opening either is recorded in the audit log. */
function Evidence({ ev, actor, page, onChange }) {
  const [thumb, setThumb] = useState(null)
  const [clip, setClip] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (ev.status !== 'stored') return undefined
    let url = null
    let gone = false
    apiBlobUrl(`/security/evidence/${ev.id}/still`).then((u) => { url = u; if (gone) URL.revokeObjectURL(u); else setThumb(u) }).catch((e) => setError(e.message))
    return () => { gone = true; if (url) URL.revokeObjectURL(url) }
  }, [ev.id, ev.status])
  async function play() {
    try { setClip(await apiBlobUrl(`/security/evidence/${ev.id}/clip`)) } catch (e) { setError(e.message) }
  }
  function closeClip() { URL.revokeObjectURL(clip); setClip(null) }
  async function hold(held) {
    setBusy(true)
    try { await api(`/security/evidence/${ev.id}/hold`, { method: 'POST', body: { held } }); onChange?.() } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  const facts = `${DEVICE_LABEL[ev.device] ?? ev.device}${ev.confidence != null ? ` · ${Math.round(ev.confidence * 100)}%` : ''}`
  if (ev.status !== 'stored') {
    const why = { awaiting: 'Evidence on its way from the officer\'s browser…', missing: 'No evidence arrived for this detection.', deleted: 'Evidence deleted after the retention period.' }[ev.status]
    return <p className="mt-2 text-xs text-faint" data-evidence={ev.status}>{facts} · {why}</p>
  }
  return (
    <div className="mt-3 flex flex-wrap items-start gap-4 rounded-xl border border-line-soft bg-white/[.02] p-3" data-evidence="stored">
      <button type="button" onClick={play} className="group relative h-[90px] w-[120px] shrink-0 overflow-hidden rounded-lg bg-black ring-1 ring-gold/30" aria-label="Play the evidence clip">
        {thumb && <img src={thumb} alt="Still at highest confidence" className="h-full w-full object-cover" data-evidence-still />}
        <span className="absolute inset-0 grid place-items-center bg-black/30 opacity-80 group-hover:opacity-100"><Play size={26} className="text-white" aria-hidden /></span>
      </button>
      <div className="min-w-0 flex-1 text-xs leading-relaxed text-faint">
        <p className="text-sm text-text">{facts}{ev.clip_ms ? ` · ${(ev.clip_ms / 1000).toFixed(1)} s clip` : ''}</p>
        {actor && <p>{actor.display_name}{actor.badge ? ` (${actor.badge})` : ''}{page ? <> · <span className="font-mono">{page}</span></> : ''}</p>}
        <p>Captured {fmtTime(ev.created_at)} · {ev.held ? 'Held: kept until released' : `Deleted automatically ${fmtTime(ev.delete_at)}`}</p>
        {error && <p className="text-[#FFB4B5]">{error}</p>}
      </div>
      <Button size="sm" variant="secondary" icon={ev.held ? LockOpen : Lock} disabled={busy} onClick={() => hold(!ev.held)}>{ev.held ? 'Release hold' : 'Hold'}</Button>
      <Modal open={!!clip} title={`Evidence: ${facts}`} onClose={closeClip} actions={<Button variant="secondary" onClick={closeClip}>Close</Button>}>
        {clip && <video src={clip} controls autoPlay muted playsInline className="w-full rounded-lg bg-black" data-evidence-clip />}
        <p className="mt-3 text-xs text-faint">This view is recorded in the audit log.</p>
      </Modal>
    </div>
  )
}

export function AlertFeed({ alerts, onResolve, limit, onChange }) {
  if (!alerts) return null
  const shown = limit ? alerts.slice(0, limit) : alerts
  if (!shown.length) return <EmptyState icon={Siren} title="All quiet">No decoy has been touched and no account is locked. Alerts appear here within two seconds of a tripwire firing.</EmptyState>
  return (
    <ul className="flex flex-col">
      {shown.map((a) => {
        const k = KIND[a.kind] ?? { label: a.kind, icon: Siren }
        const serious = !a.resolved && (a.severity === 'critical' || a.severity === 'high')
        return (
          <li key={a.id} className={`flex flex-wrap items-start gap-4 border-b border-line-soft px-6 py-4 last:border-0 ${serious ? 'bg-danger/[.06]' : ''} ${a.resolved ? 'opacity-55' : ''}`}>
            <span className={`grid h-10 w-10 shrink-0 place-items-center rounded-xl border ${serious ? 'border-danger/50 bg-danger/15 text-[#FFB4B5]' : 'border-line bg-white/[.03] text-gold'}`}><k.icon size={19} aria-hidden /></span>
            <div className="min-w-0 flex-1">
              <p className="flex flex-wrap items-center gap-2">
                <span className="font-semibold text-text">{k.label}</span>
                <StatusPill tone={SEVERITY[a.severity]}>{a.severity}</StatusPill>
                {a.resolved && <StatusPill tone="ok">resolved</StatusPill>}
              </p>
              <p className="mt-1 text-sm text-muted">{a.detail}</p>
              {a.evidence && <Evidence ev={a.evidence} actor={a.actor} page={a.target} onChange={onChange} />}
              <p className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-faint">
                {a.target && <span>Target <span className="font-mono text-muted">{a.target}</span></span>}
                {a.actor && <span>Account <span className="text-muted">{a.actor.display_name}{a.actor.badge ? ` (${a.actor.badge})` : ''}</span></span>}
                {a.ip && <span>From <span className="font-mono text-muted">{a.ip}</span>{a.ua ? ` · ${a.ua.slice(0, 48)}` : ''}</span>}
              </p>
            </div>
            <div className="flex items-center gap-3">
              <span className="text-xs whitespace-nowrap text-faint">{fmtTime(a.ts)}</span>
              {!a.resolved && onResolve && <Button size="sm" variant="secondary" icon={Check} onClick={() => onResolve(a)}>Resolve</Button>}
            </div>
          </li>
        )
      })}
    </ul>
  )
}
