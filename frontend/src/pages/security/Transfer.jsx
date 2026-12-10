import { useState } from 'react'
import { ArrowRightLeft, Search } from 'lucide-react'
import { api } from '../../api'
import { useToast } from '../../components/toast'
import { Button, Card, CardHeader, Field, PageHeader, StatusPill, inputClass } from '../../components/ui'

// The Cyber Cell can move a case to another officer at its station (for example when an officer is under
// investigation). It sees the case number, station and officers only, never the complaint or the survivor.
export default function TransferPage() {
  const toast = useToast()
  const [caseId, setCaseId] = useState('')
  const [opts, setOpts] = useState(null)
  const [officerId, setOfficerId] = useState('')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)

  async function find(e) {
    e.preventDefault()
    setOpts(null)
    try { setOpts(await api(`/security/cases/${encodeURIComponent(caseId.trim().toUpperCase())}/transfer`)); setOfficerId(''); setReason('') } catch (err) { toast(err.message, 'error') }
  }
  async function transfer() {
    setBusy(true)
    try {
      const r = await api(`/security/cases/${opts.id}/transfer`, { method: 'POST', body: { officer_id: Number(officerId), reason } })
      toast(`${opts.id} transferred to ${r.to.display_name}. ${r.moved.length} request${r.moved.length === 1 ? '' : 's'} moved with it.`, 'success')
      setOpts(null)
      setCaseId('')
    } catch (err) { toast(err.message, 'error') } finally { setBusy(false) }
  }

  return (
    <div className="flex flex-col gap-8">
      <PageHeader eyebrow="Security" title="Transfer a case">
        Move a case to another officer at its station, at any stage before it is sealed. The current officer loses it at once; open and
        pending identity requests move with their remaining time. You see no case details here.
      </PageHeader>
      <Card>
        <CardHeader icon={Search} title="Find the case" />
        <form onSubmit={find} className="flex flex-wrap items-end gap-3 p-6">
          <div className="min-w-[260px] flex-1"><Field label="Case number" id="tr-case">
            <input id="tr-case" className={inputClass} value={caseId} onChange={(e) => setCaseId(e.target.value)} placeholder="KV-2026-BLR-0007" />
          </Field></div>
          <Button type="submit" variant="secondary" icon={Search} disabled={!caseId.trim()}>Find</Button>
        </form>
      </Card>
      {opts && (
        <Card>
          <CardHeader icon={ArrowRightLeft} title={opts.id} subtitle={opts.station.name} />
          <div className="flex flex-col gap-4 p-6">
            <p className="text-sm text-muted">Now with: <span className="text-text">{opts.officer ? `${opts.officer.display_name} (${opts.officer.badge})` : 'nobody'}</span>
              {opts.sealed && <span className="ml-2"><StatusPill tone="neutral">Sealed: a supervisor must reopen it first</StatusPill></span>}</p>
            <Field label="New officer" id="tr-officer">
              <select id="tr-officer" className={inputClass} value={officerId} onChange={(e) => setOfficerId(e.target.value)} disabled={opts.sealed}>
                <option value="">Choose…</option>
                {opts.officers.filter((o) => o.id !== opts.officer?.id).map((o) => <option key={o.id} value={o.id}>{o.display_name} ({o.badge}){o.on_duty ? '' : ' · off duty'}</option>)}
              </select>
            </Field>
            <Field label="Reason" id="tr-reason" hint="At least 10 characters. Recorded in the audit log and shown to the new officer.">
              <input id="tr-reason" className={inputClass} value={reason} onChange={(e) => setReason(e.target.value)} disabled={opts.sealed} />
            </Field>
            <div><Button icon={ArrowRightLeft} disabled={busy || opts.sealed || !officerId || reason.trim().length < 10} onClick={transfer}>Transfer</Button></div>
          </div>
        </Card>
      )}
    </div>
  )
}
