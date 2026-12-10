import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { AlarmClock, Baby, Inbox, Siren, UserCheck, UserRoundPlus, Users } from 'lucide-react'
import { api } from '../../api'
import { useToast } from '../../components/toast'
import { Button, Card, CardHeader, CaseId, CountdownChip, EmptyState, Field, Modal, PageHeader, Skeleton, StatusPill, Table, inputClass } from '../../components/ui'
import { fmtTime } from './common'

const RULES = [
  'Officers at the station for the incident pin code, on duty',
  'Women officers first',
  'For a child survivor, officers trained for child cases first',
  'Fewest open cases, then whoever was assigned longest ago',
  'Not accepted within 2 minutes (2 hours in real use): escalated to you, and the Cyber Cell is alerted',
  'An officer who let a case time out is never offered that case again',
]

export default function Allocation() {
  const toast = useToast()
  const [cases, setCases] = useState(null)
  const [officers, setOfficers] = useState(null)
  const [queue, setQueue] = useState(null)
  const [pick, setPick] = useState(null) // { case, officerId, reason }
  const load = useCallback(() => {
    api('/police/cases').then(setCases).catch(() => setCases([]))
    api('/police/officers').then(setOfficers).catch(() => setOfficers([]))
    api('/police/queue').then(setQueue).catch(() => setQueue([]))
  }, [])
  useEffect(() => { load() }, [load])

  const eligible = (c) => (officers ?? []).filter((o) => o.on_duty && !o.locked && !c.timed_out.some((m) => m.officer_id === o.id))
  async function reassign() {
    try {
      await api(`/police/cases/${pick.case.id}/reassign`, { method: 'POST', body: { officer_id: Number(pick.officerId), reason: pick.reason } })
      toast(`${pick.case.id} reassigned.`, 'success')
      setPick(null)
      load()
    } catch (e) { toast(e.message, 'error') }
  }

  const columns = [
    { key: 'id', label: 'Case number', render: (c) => <Link to={`/police/cases/${c.id}`} className="hover:text-gold-soft"><CaseId>{c.id}</CaseId></Link> },
    { key: 'officer', label: 'Assigned to', render: (c) => <span className="whitespace-nowrap text-text">{c.officer?.display_name ?? '—'}</span> },
    { key: 'why', label: 'Why this officer', render: (c) => <span className="block min-w-[220px] text-xs text-muted">{c.allocation_reason}</span> },
    { key: 'accept', label: 'Acceptance', render: (c) => (c.accepted ? <StatusPill tone="ok">Accepted</StatusPill>
      : c.escalated ? <StatusPill tone="alert">Escalated</StatusPill>
        : c.accept_by ? <CountdownChip expiresAt={c.accept_by} /> : '—') },
    { key: 'flags', label: '', render: (c) => (
      <span className="flex gap-2">
        {c.urgent && <Siren size={16} className="text-[#FFB4B5]" aria-label="Urgent" />}
        {c.is_child && <Baby size={16} className="text-gold-soft" aria-label="Child survivor" />}
      </span>
    ) },
    { key: 'updated', label: 'Updated', render: (c) => <span className="text-faint">{fmtTime(c.updated_at)}</span> },
  ]

  return (
    <div className="flex flex-col gap-8">
      <PageHeader eyebrow="Supervisor" title="Allocation">
        Every complaint at your station, who it went to and why. Open a case to reassign it.
      </PageHeader>
      {queue?.length > 0 && (
        <Card className="border-danger/40">
          <CardHeader icon={AlarmClock} title="Not accepted in time" subtitle="Reassign these now. The officer can still accept until you do." />
          <Table rows={queue} columns={[
            { key: 'id', label: 'Case number', render: (c) => <Link to={`/police/cases/${c.id}`} className="hover:text-gold-soft"><CaseId>{c.id}</CaseId></Link> },
            { key: 'flags', label: '', render: (c) => (
              <span className="flex gap-2">
                {c.urgent && <Siren size={16} className="text-[#FFB4B5]" aria-label="Urgent" />}
                {c.is_child && <Baby size={16} className="text-gold-soft" aria-label="Child survivor" />}
              </span>
            ) },
            { key: 'missed', label: 'Not accepted by', render: (c) => <span className="text-[#FFB4B5]">{c.timed_out.map((m) => m.display_name).join(', ')}</span> },
            { key: 'due', label: 'Deadline was', render: (c) => <span className="text-faint">{fmtTime(c.accept_by)}</span> },
            { key: 'act', label: '', render: (c) => <Button size="sm" icon={UserRoundPlus} onClick={() => setPick({ case: c, officerId: '', reason: '' })}>Reassign</Button> },
          ]} />
        </Card>
      )}
      <Card>
        <CardHeader icon={Inbox} title="Station cases" />
        {!cases ? <div className="p-6"><Skeleton className="h-10" /></div> : (
          <Table columns={columns} rows={cases} empty={<EmptyState icon={Inbox} title="No complaints at your station yet" />} />
        )}
      </Card>
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
          <Card>
            <CardHeader icon={Users} title="Officers" subtitle="Open cases decide who is next" />
            {!officers ? <div className="p-6"><Skeleton className="h-10" /></div> : (
              <ul className="flex flex-col gap-2 p-4">
                {officers.map((o) => (
                  <li key={o.id} className="flex items-center justify-between gap-3 rounded-xl border border-line-soft bg-white/[.02] px-4 py-3">
                    <span>
                      <span className="block text-sm font-medium text-text">{o.display_name}</span>
                      <span className="block text-xs text-faint">{o.badge}{o.gender === 'F' ? ' · woman officer' : ''}{o.child_trained ? ' · child-trained' : ''}</span>
                    </span>
                    <span className="flex items-center gap-2">
                      <span className="font-display text-2xl text-text">{o.open_cases}</span>
                      <StatusPill tone={o.on_duty && !o.locked ? 'ok' : 'neutral'}>{o.locked ? 'Locked' : o.on_duty ? 'On duty' : 'Off duty'}</StatusPill>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card>
            <CardHeader icon={UserCheck} title="How cases are allocated" />
            <ol className="flex list-decimal flex-col gap-2 py-4 pr-6 pl-11 text-sm text-muted">
              {RULES.map((r) => <li key={r}>{r}</li>)}
            </ol>
          </Card>
      </div>
      <Modal open={!!pick} title={pick ? `Reassign ${pick.case.id}` : ''} onClose={() => setPick(null)}
        actions={<><Button variant="ghost" onClick={() => setPick(null)}>Cancel</Button>
          <Button icon={UserRoundPlus} disabled={!pick?.officerId || (pick?.reason ?? '').trim().length < 10} onClick={reassign}>Reassign</Button></>}>
        {pick && (
          <div className="flex flex-col gap-4">
            <Field label="New officer" id="rq-officer" hint="Officers who let this case time out are not listed.">
              <select id="rq-officer" className={inputClass} value={pick.officerId} onChange={(e) => setPick({ ...pick, officerId: e.target.value })}>
                <option value="">Choose…</option>
                {eligible(pick.case).map((o) => <option key={o.id} value={o.id}>{o.display_name} · {o.open_cases} open{o.gender === 'F' ? ' · woman officer' : ''}{o.child_trained ? ' · child-trained' : ''}</option>)}
              </select>
            </Field>
            <Field label="Reason" id="rq-reason" hint="At least 10 characters. Recorded in the audit log.">
              <input id="rq-reason" className={inputClass} value={pick.reason} onChange={(e) => setPick({ ...pick, reason: e.target.value })} placeholder="Not accepted in time" />
            </Field>
          </div>
        )}
      </Modal>
    </div>
  )
}
