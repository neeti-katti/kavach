import { EyeOff, FileImage, PencilLine, RotateCcw, Send, Siren } from 'lucide-react'
import { TokenText } from '../../components/TokenText'
import { Button, Card, inputClass } from '../../components/ui'

const textareaClass = inputClass.replace('h-11', 'min-h-[96px] py-3 leading-relaxed')

/** Field values in one flat map ("incident.date", "accused", ...), whitespace collapsed, for spotting her changes. */
export function flatten(form) {
  const n = (v) => String(v ?? '').split(/\s+/).filter(Boolean).join(' ')
  const out = {}
  for (const [k, v] of Object.entries(form.identity)) if (k !== 'phone') out[k] = n(v)
  for (const [k, v] of Object.entries(form.incident)) out[`incident.${k}`] = n(v)
  out.accused = n(form.accused)
  out.narrative = n(form.narrative)
  return out
}

function Row({ t, label, k, error, children, wide, isChanged, isUnclear }) {
  return (
    <div className={`flex flex-col gap-1.5 ${wide ? 'md:col-span-2' : ''}`} data-field={k}>
      <span className="flex items-center gap-2 text-xs text-faint">
        {label}
        {isChanged && <span className="inline-flex items-center gap-1 rounded-full border border-gold/40 bg-gold/10 px-2 py-0.5 text-[11px] text-gold-soft" data-changed={k}><PencilLine size={11} aria-hidden />{t.changedMark}</span>}
      </span>
      {children}
      {error && <span className="text-xs text-[#FF9C9E]" role="alert">{error}</span>}
      {!error && isUnclear && !isChanged && <span className="text-xs text-[#F3C27A]" data-unclear={k}>{t.unclearField}</span>}
    </div>
  )
}

/**
 * The one screen for a complaint read from a page: the report made from it beside the original. Nothing has to be
 * typed; every field can be corrected in place. Fields she changed are marked; empty required ones are flagged here.
 */
export function ScanReview({ t, form, setForm, errors, machine, unclear, reading, preview, changes, confirmed, onConfirm, sending, sendError,
  onSend, onReread, onChangePhoto, busy }) {
  const now = flatten(form)
  const changed = (k) => machine && now[k] !== (machine[k] ?? '')
  const setId = (k) => (e) => setForm((f) => ({ ...f, identity: { ...f.identity, [k]: e.target.value } }))
  const setInc = (k) => (e) => setForm((f) => ({ ...f, incident: { ...f.incident, [k]: e.target.value } }))
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }))

  const input = (id, k, value, onChange, extra = {}) => (
    <input id={id} className={`${inputClass} ${errors[id.replace('r-', '')] ? 'border-danger/70' : ''}`} autoComplete="off" value={value} onChange={onChange} {...extra} />
  )
  const id = form.identity
  const inc = form.incident

  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
      <div className="flex flex-col gap-4 xl:col-span-5">
        <Card className="p-4 xl:sticky xl:top-4">
          <p className="mb-3 text-sm font-semibold text-text">{t.yourPage}</p>
          {form.scanPreview
            ? <img src={form.scanPreview} alt="Your complaint photo" className="max-h-[70vh] w-full rounded-xl border border-line bg-ink/60 object-contain" />
            : <p className="text-sm text-muted">PDF</p>}
          {reading && (
            <p className={`mt-3 text-xs ${reading.confidence < 70 ? 'text-[#F3C27A]' : 'text-muted'}`} data-ocr-confidence={reading.confidence}>
              {t.scanConfidence.replace('{n}', reading.confidence)}{reading.pages > 1 ? ` · ${t.scanPages.replace('{n}', reading.pages)}` : ''}
              {reading.confidence < 70 ? ` · ${t.scanUnclear}` : ''}
            </p>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            <Button type="button" size="sm" variant="secondary" icon={FileImage} onClick={onChangePhoto} disabled={busy}>{t.scanChange}</Button>
            <Button type="button" size="sm" variant="ghost" icon={RotateCcw} onClick={onReread} disabled={busy}>{t.scanAgain}</Button>
          </div>
        </Card>
      </div>

      <div className="flex flex-col gap-6 xl:col-span-7">
        <Card className="p-6 lg:p-7">
          <h2 className="text-lg font-semibold text-text">{t.reportTitle}</h2>
          <p className="mt-1 text-sm text-muted">{t.reportHint}</p>
          <div className="gold-divider my-5" />
          <h3 className="mb-3 text-sm font-semibold text-gold-soft">{t.yourDetails}</h3>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <Row t={t} label={t.fName} k="name" isChanged={changed('name')} isUnclear={unclear.includes('name')} error={errors.name}>{input('r-name', 'name', id.name, setId('name'))}</Row>
            <Row t={t} label={t.fAge} k="age" isChanged={changed('age')} isUnclear={unclear.includes('age')} error={errors.age}>{input('r-age', 'age', id.age, setId('age'), { inputMode: 'numeric' })}</Row>
            <Row t={t} label={`${t.fPhone} · ${t.fromSignIn}`} k="phone" error={errors.phone}>{input('r-phone', 'phone', id.phone, setId('phone'), { inputMode: 'numeric' })}</Row>
            <Row t={t} label={t.fPincode} k="pincode" isChanged={changed('pincode')} isUnclear={unclear.includes('pincode')} error={errors.pincode}>{input('r-pincode', 'pincode', id.pincode, setId('pincode'), { inputMode: 'numeric', maxLength: 6 })}</Row>
            <Row t={t} label={t.fAddress} k="address" isChanged={changed('address')} isUnclear={unclear.includes('address')} error={errors.address} wide>{input('r-address', 'address', id.address, setId('address'))}</Row>
            <Row t={t} label={t.fFather} k="father_name" isChanged={changed('father_name')} isUnclear={unclear.includes('father_name')}>{input('r-father', 'father_name', id.father_name, setId('father_name'))}</Row>
            <Row t={t} label={t.fMother} k="mother_name" isChanged={changed('mother_name')} isUnclear={unclear.includes('mother_name')}>{input('r-mother', 'mother_name', id.mother_name, setId('mother_name'))}</Row>
            <Row t={t} label={t.fSchool} k="school_or_workplace" isChanged={changed('school_or_workplace')} isUnclear={unclear.includes('school_or_workplace')} wide>{input('r-school', 'school_or_workplace', id.school_or_workplace, setId('school_or_workplace'))}</Row>
            <Row t={t} label={t.fGuardian} k="guardian_name" isChanged={changed('guardian_name')} isUnclear={unclear.includes('guardian_name')}>{input('r-guardian', 'guardian_name', id.guardian_name, setId('guardian_name'))}</Row>
            <Row t={t} label={t.fEmail} k="email" isChanged={changed('email')} isUnclear={unclear.includes('email')}>{input('r-email', 'email', id.email, setId('email'), { type: 'email' })}</Row>
          </div>
          <div className="gold-divider my-5" />
          <h3 className="mb-3 text-sm font-semibold text-gold-soft">{t.incidentDetails}</h3>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <Row t={t} label={t.fDate} k="incident.date" isChanged={changed('incident.date')} isUnclear={unclear.includes('incident.date')}>{input('r-date', 'incident.date', inc.date, setInc('date'), { type: 'date' })}</Row>
            <Row t={t} label={t.fTime} k="incident.time" isChanged={changed('incident.time')} isUnclear={unclear.includes('incident.time')}>{input('r-time', 'incident.time', inc.time, setInc('time'), { type: 'time' })}</Row>
            <Row t={t} label={t.fLocality} k="incident.locality" isChanged={changed('incident.locality')} isUnclear={unclear.includes('incident.locality')} error={errors.locality}>{input('r-locality', 'locality', inc.locality, setInc('locality'))}</Row>
            <Row t={t} label={t.fIncidentPin} k="incident.pincode" isChanged={changed('incident.pincode')} isUnclear={unclear.includes('incident.pincode')} error={errors.incidentPin}>{input('r-incidentPin', 'incidentPin', inc.pincode, setInc('pincode'), { inputMode: 'numeric', maxLength: 6 })}</Row>
            <Row t={t} label={t.fPlace} k="incident.place" isChanged={changed('incident.place')} isUnclear={unclear.includes('incident.place')} wide>{input('r-place', 'incident.place', inc.place, setInc('place'))}</Row>
            <Row t={t} label={t.fAccused} k="accused" isChanged={changed('accused')} isUnclear={unclear.includes('accused')} wide>
              <textarea id="r-accused" className={textareaClass} rows={2} value={form.accused} onChange={set('accused')} />
            </Row>
            <Row t={t} label={t.fNarrative} k="narrative" isChanged={changed('narrative')} isUnclear={unclear.includes('narrative')} error={errors.narrative} wide>
              <textarea id="r-narrative" className={`${textareaClass} min-h-[220px]`} value={form.narrative} lang={form.language ?? undefined} onChange={set('narrative')} />
            </Row>
          </div>
        </Card>

        <Card className="border-gold/30 p-6 lg:p-7">
          <h2 className="flex items-center gap-2.5 text-lg font-semibold text-text"><EyeOff size={20} className="text-gold" aria-hidden />{t.officerSees}</h2>
          <p className="mt-1 text-sm text-muted">{t.officerSeesHint}</p>
          <div className="gold-divider my-5" />
          {!preview ? <p className="text-sm text-faint">…</p> : (
            <div className="flex flex-col gap-4 text-sm leading-relaxed text-text">
              <TokenText text={preview.narrative} />
              {preview.place && <p className="text-muted"><span className="text-faint">{t.fPlace} </span><TokenText text={preview.place} className="inline" /></p>}
            </div>
          )}
        </Card>

        <label className={`flex cursor-pointer items-start gap-4 rounded-2xl border px-6 py-5 ${form.urgent ? 'border-danger/60 bg-danger/[.12]' : 'border-danger/30 bg-danger/[.04] hover:bg-danger/[.08]'}`}>
          <input id="r-urgent" type="checkbox" className="mt-1 h-5 w-5 accent-[#E5484D]" checked={form.urgent} onChange={(e) => setForm((f) => ({ ...f, urgent: e.target.checked }))} />
          <span>
            <span className="flex items-center gap-2 font-semibold text-text"><Siren size={18} className="text-[#FFB4B5]" aria-hidden />{t.urgent}</span>
            <span className="mt-1 block text-sm text-muted">{t.urgentHint}</span>
          </span>
        </label>

        <Card className="p-6 lg:p-7">
          <label className="flex items-start gap-3 text-sm text-text">
            <input id="r-checked" type="checkbox" className="mt-0.5 h-5 w-5 accent-[#D4AF37]" checked={confirmed} onChange={(e) => onConfirm(e.target.checked)} />
            {t.checkedReport}
          </label>
          {Object.keys(errors).length > 0 && <p role="alert" className="mt-3 text-sm text-[#FF9C9E]">{t.fixMarked}</p>}
          {confirmed && changes && (
            <p className="mt-4 rounded-xl border border-gold/30 bg-gold/[.06] px-4 py-3 text-sm text-text" data-changes={changes.length}>
              {changes.length === 0 ? t.changedNone
                : `${(changes.length === 1 ? t.changedOne : t.changedN).replace('{n}', changes.length)}: ${changes.map((c) => c.label).join(', ')}`}
            </p>
          )}
          <Button className="mt-5 w-full" size="lg" icon={Send} disabled={!confirmed || !changes || sending} onClick={onSend}>{sending ? t.sending : t.submit}</Button>
          {sendError && <p role="alert" className="mt-3 text-sm text-[#FFB4B5]">{sendError}</p>}
        </Card>
      </div>
    </div>
  )
}
