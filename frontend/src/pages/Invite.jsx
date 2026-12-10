import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowRight, CheckCircle2, UserPlus } from 'lucide-react'
import { api } from '../api'
import { createPasskey } from '../webauthn'
import { HeroScene } from '../components/art'
import { LogoTile } from '../components/Logo'
import { Button, Field, Skeleton, inputClass } from '../components/ui'

const ROLE_NAMES = { officer: 'Investigating officer', supervisor: 'Station supervisor', security: 'Security admin (Cyber Cell)' }

// Staff accounts are created only from a one-time invite link made by the security admin.
export default function Invite() {
  const { token } = useParams()
  const [invite, setInvite] = useState(undefined)
  const [error, setError] = useState('')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(null)

  useEffect(() => {
    api(`/invites/${encodeURIComponent(token)}`).then(setInvite).catch((e) => { setInvite(null); setError(e.message) })
  }, [token])

  async function submit(e) {
    e.preventDefault()
    setError('')
    if (!invite.reenrol && password !== confirm) { setError('The two passwords do not match.'); return }
    setBusy(true)
    try {
      const path = `/invites/${encodeURIComponent(token)}`
      const step = await api(`${path}/accept`, { method: 'POST', body: invite.reenrol ? {} : { username, password } })
      const credential = await createPasskey(step.options) // the device asks for fingerprint, face or PIN
      const r = await api(`${path}/passkey`, { method: 'POST', body: { challenge_id: step.challenge_id, credential } })
      setDone(r.username)
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }

  return (
    <div className="relative min-h-full overflow-hidden">
      <HeroScene className="absolute inset-0 h-full w-full" height={900} chakraX={0.6} chakraY={0.3} chakraSize={1.55} />
      <div className="absolute inset-0 bg-gradient-to-r from-bg via-bg/85 to-bg/40" aria-hidden />
      <div className="relative z-10 flex min-h-full flex-col items-center gap-8 px-6 py-12">
        <LogoTile size={96} />
        <div className="card-glow w-full max-w-[520px] rounded-3xl border border-gold/25 p-7 backdrop-blur-md sm:p-9">
          {invite === undefined && <Skeleton className="h-40" />}
          {invite === null && (
            <>
              <h1 className="font-display text-2xl font-semibold text-text">Invite link not valid</h1>
              <p role="alert" className="mt-3 text-sm text-muted">{error}</p>
              <p className="mt-3 text-sm text-muted">Ask your security admin for a new link.</p>
            </>
          )}
          {invite && done && (
            <>
              <CheckCircle2 size={36} className="text-india-green" aria-hidden />
              <h1 className="mt-3 font-display text-2xl font-semibold text-text">{invite.reenrol ? 'New passkey set up' : 'Account created'}</h1>
              <p className="mt-2 text-sm text-muted">Sign in as <span className="font-mono text-text">{done}</span> with your password and this device. This link no longer works.</p>
              <Link to="/" className="mt-6 inline-block"><Button iconRight={ArrowRight}>Go to sign in</Button></Link>
            </>
          )}
          {invite && !done && (
            <form onSubmit={submit} className="flex flex-col gap-5">
              <div>
                <p className="flex items-center gap-2 text-sm tracking-[.18em] text-gold-soft uppercase"><UserPlus size={16} aria-hidden />Kavach staff invite</p>
                <h1 className="mt-2 font-display text-2xl font-semibold text-text">{invite.display_name}</h1>
                <p className="mt-1 text-sm text-muted">
                  {ROLE_NAMES[invite.role]}{invite.station ? ` · ${invite.station}` : ''}{invite.badge ? ` · ${invite.badge}` : ''}
                </p>
                {invite.bootstrap && <p className="mt-3 text-sm text-muted">This is the first account of this deployment. It can invite everyone else.</p>}
                <p className="mt-3 text-sm text-muted">
                  {invite.reenrol ? 'Set up a passkey on this device. Your old passkeys stop working and any open sessions end.'
                    : 'Next, this device asks for your fingerprint, face or PIN to create a passkey. You will need it every time you sign in.'}
                </p>
              </div>
              {!invite.reenrol && <>
              <Field label="Username" id="inv-user" hint="Small letters, digits, dot or dash. You will sign in with it.">
                <input id="inv-user" className={inputClass} value={username} onChange={(e) => setUsername(e.target.value.toLowerCase())}
                  autoComplete="username" autoCapitalize="none" spellCheck={false} required minLength={3} maxLength={32} />
              </Field>
              <Field label="Password" id="inv-pass" hint="At least 12 characters. A short sentence only you would think of works well.">
                <input id="inv-pass" type="password" className={inputClass} value={password} onChange={(e) => setPassword(e.target.value)}
                  autoComplete="new-password" required minLength={12} maxLength={128} />
              </Field>
              <Field label="Password again" id="inv-pass2">
                <input id="inv-pass2" type="password" className={inputClass} value={confirm} onChange={(e) => setConfirm(e.target.value)}
                  autoComplete="new-password" required />
              </Field>
              </>}
              {error && <p role="alert" className="rounded-xl border border-danger/50 bg-danger/10 px-4 py-3 text-sm text-[#FFB4B5]">{error}</p>}
              <Button type="submit" disabled={busy} iconRight={ArrowRight}>{busy ? 'Waiting for your device…' : invite.reenrol ? 'Set up passkey' : 'Create my account'}</Button>
              <p className="text-xs text-faint">Link valid until {new Date(invite.expires_at).toLocaleString()}. It works once.</p>
            </form>
          )}
        </div>
      </div>
    </div>
  )
}
