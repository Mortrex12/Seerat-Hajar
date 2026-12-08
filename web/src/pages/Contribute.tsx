import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, fmtDuration, type Narrator, type Place, type Recording } from '../api'
import { extFor, useRecorder } from '../lib/recorder'

interface ConsentForm { version: string; text_ar: string; scopes: Record<string, string> }
interface PromptItem { id: number; theme: string; text_ar: string; place: { slug: string; name_ar: string } | null }

export default function Contribute() {
  const [narrators, setNarrators] = useState<Narrator[]>([])
  const [places, setPlaces] = useState<Place[]>([])
  const [sel, setSel] = useState<Narrator | null>(null)
  const [step, setStep] = useState(0)

  const load = async () => {
    const n = await api<Narrator[]>('/narrators')
    setNarrators(n)
    if (sel) setSel(n.find((x) => x.id === sel.id) ?? null)
    return n
  }
  useEffect(() => { load(); api<Place[]>('/places').then(setPlaces) }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const choose = (n: Narrator) => { setSel(n); setStep(n.active_consent ? 2 : 1) }

  return (
    <div className="page page-narrow">
      <div className="steps" aria-hidden>{[0, 1, 2].map((i) => <span key={i} className={i <= step ? 'on' : ''} />)}</div>
      {step === 0 && <PickNarrator narrators={narrators} places={places} onPick={choose} onCreated={async (n) => { await load(); choose(n) }} />}
      {step === 1 && sel && <ConsentStep narrator={sel} onDone={async () => { const n = await load(); const s = n.find((x) => x.id === sel.id)!; setSel(s); setStep(2) }} onBack={() => setStep(0)} />}
      {step === 2 && sel && <RecordStep narrator={sel} onBack={() => setStep(0)} />}
    </div>
  )
}

function PickNarrator({ narrators, places, onPick, onCreated }: {
  narrators: Narrator[]; places: Place[]; onPick: (n: Narrator) => void; onCreated: (n: Narrator) => void
}) {
  const [f, setF] = useState({ display_name: '', birth_year: '', relation_to_collector: 'جد', hometown_slug: '' })
  const [err, setErr] = useState('')
  async function add(e: React.FormEvent) {
    e.preventDefault(); setErr('')
    try {
      const n = await api<Narrator>('/narrators', { method: 'POST', json: {
        display_name: f.display_name, relation_to_collector: f.relation_to_collector,
        birth_year: f.birth_year ? Number(f.birth_year) : null, hometown_slug: f.hometown_slug || null } })
      onCreated(n)
    } catch (e) { setErr((e as Error).message) }
  }
  return (
    <>
      <div className="card">
        <h2>من سيروي الحكاية؟</h2>
        {narrators.length === 0 && <p className="muted">أضف الراوي أولاً: جدك أو جدتك أو أحد كبار العائلة.</p>}
        <ul className="list">
          {narrators.map((n) => (
            <li key={n.id} className="row">
              <div><b>{n.display_name}</b> <span className="small muted">{n.relation_to_collector}{n.birth_year ? ` · ${n.birth_year}` : ''}</span>
                <div className="small">{n.active_consent ? <span className="badge verified">الموافقة سارية</span> : <span className="badge in_review">يحتاج موافقة</span>}</div>
              </div>
              <span className="spacer" />
              <button className="btn btn-primary btn-sm" onClick={() => onPick(n)}>اختيار</button>
            </li>
          ))}
        </ul>
      </div>
      <form className="card stack" onSubmit={add}>
        <h3>راوٍ جديد</h3>
        <div className="grid-2">
          <label className="field"><span>اسم الراوي (كما تحب العائلة أن يُذكر)</span><input type="text" required value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} /></label>
          <label className="field"><span>صلته بك</span>
            <select value={f.relation_to_collector} onChange={(e) => setF({ ...f, relation_to_collector: e.target.value })}>
              {['جد', 'جدة', 'أب', 'أم', 'عم', 'عمة', 'خال', 'خالة', 'جار', 'آخر'].map((r) => <option key={r}>{r}</option>)}
            </select></label>
          <label className="field"><span>سنة الميلاد (تقريباً)</span><input type="number" min={1900} max={2010} value={f.birth_year} onChange={(e) => setF({ ...f, birth_year: e.target.value })} /></label>
          <label className="field"><span>مسقط الرأس</span>
            <select value={f.hometown_slug} onChange={(e) => setF({ ...f, hometown_slug: e.target.value })}>
              <option value="">—</option>
              {places.map((p) => <option key={p.slug} value={p.slug}>{p.name_ar}</option>)}
            </select></label>
        </div>
        {err && <div className="error">{err}</div>}
        <div><button className="btn btn-primary">إضافة الراوي</button></div>
      </form>
    </>
  )
}

function ConsentStep({ narrator, onDone, onBack }: { narrator: Narrator; onDone: () => void; onBack: () => void }) {
  const [form, setForm] = useState<ConsentForm | null>(null)
  const [scopes, setScopes] = useState({ allow_public_text: true, allow_public_audio: false, allow_public_name: false, allow_model_training: true })
  const [witness, setWitness] = useState({ name: '', relation: '' })
  const [readAloud, setReadAloud] = useState(false)
  const [err, setErr] = useState('')
  const r = useRecorder()
  useEffect(() => { api<ConsentForm>('/narrators/consent-form').then(setForm) }, [])

  async function save() {
    setErr('')
    const fd = new FormData()
    fd.set('witness_name', witness.name); fd.set('witness_relation', witness.relation)
    fd.set('confirm_read_aloud', String(readAloud)); fd.set('allow_archive', 'true')
    Object.entries(scopes).forEach(([k, v]) => fd.set(k, String(v)))
    if (r.blob) fd.set('spoken_consent', r.blob, `consent.${extFor(r.blob.type)}`)
    try { await api(`/narrators/${narrator.id}/consents`, { method: 'POST', body: fd }); onDone() } catch (e) { setErr((e as Error).message) }
  }

  if (!form) return <div className="card muted">جارٍ التحميل…</div>
  return (
    <div className="card stack">
      <h2>موافقة {narrator.display_name}</h2>
      <div className="note">اقرأ هذا النص بصوت مسموع على الراوي بحضور أحد أفراد العائلة:</div>
      <blockquote style={{ fontSize: 18, margin: 0, padding: '8px 16px', borderInlineStart: '4px solid var(--gold)' }}>{form.text_ar}</blockquote>
      <div>
        <b>ما الذي يوافق عليه الراوي؟</b>
        <label className="check"><input type="checkbox" checked disabled /><span>{form.scopes.allow_archive}</span></label>
        {(['allow_public_text', 'allow_public_audio', 'allow_public_name', 'allow_model_training'] as const).map((k) => (
          <label key={k} className="check"><input type="checkbox" checked={scopes[k]} onChange={(e) => setScopes({ ...scopes, [k]: e.target.checked })} /><span>{form.scopes[k]}</span></label>
        ))}
      </div>
      <div className="grid-2">
        <label className="field"><span>اسم الشاهد من العائلة</span><input type="text" value={witness.name} onChange={(e) => setWitness({ ...witness, name: e.target.value })} /></label>
        <label className="field"><span>صلته بالراوي</span><input type="text" value={witness.relation} onChange={(e) => setWitness({ ...witness, relation: e.target.value })} /></label>
      </div>
      <div className="row">
        <span>موافقة صوتية (يقول الراوي: «أنا موافق»):</span>
        {r.state !== 'recording'
          ? <button type="button" className="btn btn-sm" onClick={r.start}>{r.blob ? 'إعادة التسجيل' : '● تسجيل الموافقة'}</button>
          : <button type="button" className="btn btn-sm btn-danger" onClick={r.stop}>■ إيقاف ({r.seconds} ث)</button>}
        {r.blob && <span className="badge verified">تم التسجيل</span>}
      </div>
      {r.error && <div className="error">{r.error}</div>}
      <label className="check"><input type="checkbox" checked={readAloud} onChange={(e) => setReadAloud(e.target.checked)} /><span>قرأتُ النص على الراوي بحضور الشاهد، ووافق عليه.</span></label>
      {err && <div className="error">{err}</div>}
      <div className="row">
        <button className="btn btn-primary" disabled={!readAloud || witness.name.length < 2} onClick={save}>حفظ الموافقة</button>
        <button className="btn" onClick={onBack}>رجوع</button>
      </div>
    </div>
  )
}

function RecordStep({ narrator, onBack }: { narrator: Narrator; onBack: () => void }) {
  const nav = useNavigate()
  const r = useRecorder()
  const [prompts, setPrompts] = useState<PromptItem[]>([])
  const [prompt, setPrompt] = useState<PromptItem | null>(null)
  const [pos, setPos] = useState<GeolocationCoordinates | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [title, setTitle] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  useEffect(() => {
    const load = (c?: GeolocationCoordinates) => api<PromptItem[]>(`/prompts${c ? `?lat=${c.latitude}&lng=${c.longitude}` : ''}`).then(setPrompts)
    if (navigator.geolocation) {
      navigator.geolocation.getCurrentPosition((p) => { setPos(p.coords); load(p.coords) }, () => load(), { timeout: 5000 })
    } else load()
  }, [])

  const audio = useMemo(() => (file ? { blob: file as Blob, name: file.name } : r.blob ? { blob: r.blob, name: `story.${extFor(r.blob.type)}` } : null), [file, r.blob])
  const preview = useMemo(() => (r.blob ? URL.createObjectURL(r.blob) : ''), [r.blob])
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview) }, [preview])

  async function upload() {
    if (!audio) return
    setBusy(true); setErr('')
    const fd = new FormData()
    fd.set('file', audio.blob, audio.name)
    fd.set('narrator_id', String(narrator.id))
    if (title) fd.set('title', title)
    if (prompt) fd.set('prompt_id', String(prompt.id))
    if (pos) { fd.set('lat', String(pos.latitude)); fd.set('lng', String(pos.longitude)) }
    fd.set('recorded_at', new Date().toISOString())
    try {
      const rec = await api<Recording>('/recordings', { method: 'POST', body: fd })
      nav(`/pipeline/${rec.id}`)
    } catch (e) { setErr((e as Error).message); setBusy(false) }
  }

  return (
    <div className="stack">
      <div className="card">
        <div className="row"><h2 style={{ margin: 0 }}>حكاية {narrator.display_name}</h2><span className="spacer" /><button className="btn btn-sm" onClick={onBack}>تغيير الراوي</button></div>
        <p className="muted">اختر سؤالاً تبدأ به الحديث. الأسئلة المرتبطة بالأماكن القريبة منك تظهر أولاً.</p>
        {prompts.map((p) => (
          <div key={p.id} className={`prompt-card ${prompt?.id === p.id ? 'sel' : ''}`} onClick={() => setPrompt(p)} role="button" tabIndex={0}
            onKeyDown={(e) => e.key === 'Enter' && setPrompt(p)}>
            {p.text_ar}{p.place && <div className="small muted">📍 {p.place.name_ar}</div>}
          </div>
        ))}
      </div>
      <div className="card" style={{ textAlign: 'center' }}>
        <p className="small muted">ضع الجوال قريباً من الراوي، في مكان هادئ قدر الإمكان. لا تقاطعه، واترك له وقتاً للتذكر.</p>
        {r.state === 'recording'
          ? <button className="rec-btn on" onClick={r.stop}>إيقاف<br />{fmtDuration(r.seconds)}</button>
          : <button className="rec-btn" onClick={() => { setFile(null); r.start() }}>{r.blob ? 'تسجيل جديد' : 'ابدأ التسجيل'}</button>}
        {r.error && <div className="error" style={{ marginTop: 12 }}>{r.error}</div>}
        {r.blob && !file && <div style={{ marginTop: 12 }}><audio controls src={preview} style={{ width: '100%' }} /></div>}
        <p className="small muted" style={{ marginTop: 16 }}>أو ارفع تسجيلاً موجوداً (من الجوال أو واتساب):</p>
        <input type="file" accept="audio/*,.m4a,.opus,.amr" onChange={(e) => { setFile(e.target.files?.[0] ?? null); r.reset() }} />
      </div>
      <div className="card stack">
        <label className="field"><span>عنوان مقترح (اختياري)</span><input type="text" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="مثال: صرام النخل في الشعبة" /></label>
        {err && <div className="error">{err}</div>}
        <button className="btn btn-primary" disabled={!audio || busy} onClick={upload}>{busy ? 'جارٍ الرفع…' : 'رفع ومعالجة الحكاية'}</button>
        <p className="small muted">يُشفَّر التسجيل فور وصوله، ثم يُنظَّف من الضوضاء ويُفرَّغ ويُقترح موقعه على الخريطة.</p>
      </div>
    </div>
  )
}
