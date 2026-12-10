import { useEffect, useState } from 'react'
import { Copy, KeyRound, MailPlus, UserPlus, Users, XCircle } from 'lucide-react'
import { api } from '../../api'
import { useToast } from '../../components/toast'
import { Button, Card, CardHeader, EmptyState, Field, Modal, PageHeader, Skeleton, StatusPill, Table, inputClass } from '../../components/ui'
import { ROLE_NAMES, fmtTime } from '../police/common'
import { usePoll } from './common'

const STATE_TONE = { open: 'info', used: 'ok', revoked: 'neutral', expired: 'neutral' }
const EMPTY = { role: 'officer', display_name: '', badge: '', gender: 'F', station_id: '', child_trained: false }

// Staff join only through one-time invite links made here. The link is shown once; Kavach keeps only its hash.
export default function AccountsPage() {
  const toast = useToast()
  const [staff, reloadStaff] = usePoll('/admin/staff', 10000)
  const [invites, reloadInvites] = usePoll('/admin/invites', 10000)
  const [stations, setStations] = useState([])
  const [form, setForm] = useState(null)
  const [link, setLink] = useState(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => { api('/admin/stations').then(setStations).catch(() => {}) }, [])
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }))

  async function create() {
    setBusy(true)
    try {
      const body = { ...form, badge: form.badge || null, station_id: form.role === 'security' ? null : form.station_id || null }
      const r = await api('/admin/invites', { method: 'POST', body })
      setForm(null)
      setLink({ url: r.link, name: body.display_name, hours: r.expires_in_hours })
      reloadInvites()
    } catch (e) { toast(e.message, 'error') } finally { setBusy(false) }
  }
  async function revoke(i) {
    try { await api(`/admin/invites/${i.id}/revoke`, { method: 'POST', body: {} }); toast('Invite revoked.', 'success'); reloadInvites() } catch (e) { toast(e.message, 'error') }
  }
  async function reenrol(u) {
    try {
      const r = await api(`/admin/staff/${u.id}/reenrol`, { method: 'POST', body: {} })
      setLink({ url: r.link, name: u.display_name, hours: r.expires_in_hours, reenrol: true })
    } catch (e) { toast(e.message, 'error') }
  }
  async function copy() {
    try { await navigator.clipboard.writeText(link.url); toast('Link copied.', 'success') } catch { toast('Copy failed. Select the link and copy it.', 'error') }
  }

  return (
    <div className="flex flex-col gap-8">
      <PageHeader eyebrow="Security" title="Accounts" actions={<Button icon={UserPlus} onClick={() => setForm(EMPTY)}>Invite staff</Button>}>
        Officers, supervisors and security admins join only through a one-time invite link. Send the link through an official channel;
        it works once and expires.
      </PageHeader>

      <Card>
        <CardHeader icon={MailPlus} title="Invites" subtitle="Open, used, revoked and expired invite links" />
        {!invites ? <div className="p-6"><Skeleton className="h-10" /></div> : (
          <Table rows={invites} empty={<p className="px-6 py-5 text-sm text-faint">No invites yet.</p>} columns={[
            { key: 'name', label: 'Person', render: (i) => <span className="text-text">{i.display_name}</span> },
            { key: 'role', label: 'Role', render: (i) => <span className="text-muted">{ROLE_NAMES[i.role]}</span> },
            { key: 'station', label: 'Station', render: (i) => <span className="text-muted">{i.station_id ?? '—'}</span> },
            { key: 'state', label: 'State', render: (i) => <StatusPill tone={STATE_TONE[i.state]}>{i.state}</StatusPill> },
            { key: 'exp', label: 'Expires', render: (i) => <span className="text-faint">{fmtTime(i.expires_at)}</span> },
            { key: 'act', label: '', render: (i) => i.state === 'open' && <Button size="sm" variant="ghost" icon={XCircle} onClick={() => revoke(i)}>Revoke</Button> },
          ]} />
        )}
      </Card>

      <Card>
        <CardHeader icon={Users} title="Staff accounts" />
        {!staff ? <div className="p-6"><Skeleton className="h-10" /></div> : (
          <Table rows={staff} empty={<EmptyState icon={Users} title="No staff accounts yet" />} columns={[
            { key: 'name', label: 'Name', render: (u) => <span className="text-text">{u.display_name}</span> },
            { key: 'user', label: 'Username', render: (u) => <span className="font-mono text-muted">{u.username}</span> },
            { key: 'badge', label: 'Badge', render: (u) => <span className="font-mono text-muted">{u.badge ?? '—'}</span> },
            { key: 'role', label: 'Role', render: (u) => <span className="text-muted">{ROLE_NAMES[u.role]}</span> },
            { key: 'station', label: 'Station', render: (u) => <span className="text-muted">{u.station_id ?? '—'}</span> },
            { key: 'pk', label: 'Passkeys', render: (u) => <span className="text-muted">{u.passkeys}</span> },
            { key: 'state', label: '', render: (u) => u.locked && <StatusPill tone="danger">locked</StatusPill> },
            { key: 'act', label: '', render: (u) => <Button size="sm" variant="ghost" icon={KeyRound} onClick={() => reenrol(u)}>New device link</Button> },
          ]} />
        )}
      </Card>

      <Modal open={!!form} title="Invite staff" onClose={() => setForm(null)}
        actions={<><Button variant="ghost" onClick={() => setForm(null)}>Cancel</Button>
          <Button icon={MailPlus} disabled={busy || !form?.display_name || (form?.role !== 'security' && !form?.station_id)} onClick={create}>Create link</Button></>}>
        {form && (
          <div className="flex flex-col gap-4">
            <Field label="Role" id="ac-role">
              <select id="ac-role" className={inputClass} value={form.role} onChange={set('role')}>
                <option value="officer">Investigating officer</option><option value="supervisor">Station supervisor</option><option value="security">Security admin</option>
              </select>
            </Field>
            <Field label="Name with rank" id="ac-name"><input id="ac-name" className={inputClass} value={form.display_name} onChange={set('display_name')} placeholder="SI Farah Khan" /></Field>
            <div className="grid grid-cols-2 gap-4">
              <Field label="Badge" id="ac-badge"><input id="ac-badge" className={inputClass} value={form.badge} onChange={set('badge')} placeholder="KA-4777" /></Field>
              <Field label="Gender" id="ac-gender">
                <select id="ac-gender" className={inputClass} value={form.gender} onChange={set('gender')}><option value="F">Woman</option><option value="M">Man</option><option value="X">Other</option></select>
              </Field>
            </div>
            {form.role !== 'security' && (
              <Field label="Station" id="ac-station">
                <select id="ac-station" className={inputClass} value={form.station_id} onChange={set('station_id')}>
                  <option value="">Choose…</option>
                  {stations.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
              </Field>
            )}
            {form.role === 'officer' && (
              <label className="flex items-center gap-3 text-sm text-text"><input type="checkbox" checked={form.child_trained} onChange={set('child_trained')} />Trained for child cases</label>
            )}
          </div>
        )}
      </Modal>

      <Modal open={!!link} title="Invite link" onClose={() => setLink(null)}
        actions={<><Button variant="ghost" onClick={() => setLink(null)}>Done</Button><Button icon={Copy} onClick={copy}>Copy link</Button></>}>
        {link && (
          <>
            <p>Send this link to <span className="font-semibold text-text">{link.name}</span>. It works once and expires in {link.hours} hours.</p>
            {link.reenrol && <p className="mt-2">For a lost or replaced device: it sets up a passkey on the new device and stops the old ones. Confirm who is asking before sending it.</p>}
            <p className="mt-3 rounded-xl border border-line bg-ink/60 p-3 font-mono text-xs break-all text-text">{link.url}</p>
            <p className="mt-3 text-faint">This is the only time the link is shown. If it is lost, revoke it and make a new one.</p>
          </>
        )}
      </Modal>
    </div>
  )
}
