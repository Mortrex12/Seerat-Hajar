import { useState, type FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../auth'

export default function Login() {
  const { login, register } = useAuth()
  const nav = useNavigate()
  const [params] = useSearchParams()
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [f, setF] = useState({ name: '', email: '', password: '', is_minor: false, guardian_name: '' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setF({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })

  async function submit(e: FormEvent) {
    e.preventDefault()
    setErr(''); setBusy(true)
    try {
      if (mode === 'login') await login(f.email, f.password)
      else await register({ name: f.name, email: f.email, password: f.password, is_minor: f.is_minor, guardian_name: f.guardian_name || undefined })
      nav(params.get('next') || '/contribute')
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <div className="page page-narrow">
      <div className="card">
        <h2>{mode === 'login' ? 'دخول سفراء التراث' : 'انضم سفيراً للتراث'}</h2>
        <p className="muted">
          سفير التراث يسجّل حكايات أجداده ويراجع حكايات غيره. الراوي لا يحتاج حساباً ولا تطبيقاً.
        </p>
        <form onSubmit={submit} className="stack">
          {mode === 'register' && (
            <label className="field"><span>الاسم</span><input type="text" required value={f.name} onChange={set('name')} /></label>
          )}
          <label className="field"><span>البريد الإلكتروني</span><input type="email" required value={f.email} onChange={set('email')} autoComplete="email" /></label>
          <label className="field"><span>كلمة المرور{mode === 'register' && ' (8 أحرف على الأقل)'}</span>
            <input type="password" required minLength={mode === 'register' ? 8 : undefined} value={f.password} onChange={set('password')}
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'} /></label>
          {mode === 'register' && (
            <>
              <label className="check"><input type="checkbox" checked={f.is_minor} onChange={set('is_minor')} /><span>عمري أقل من 18 سنة</span></label>
              {f.is_minor && (
                <label className="field"><span>اسم ولي الأمر الموافق على مشاركتي</span><input type="text" required value={f.guardian_name} onChange={set('guardian_name')} /></label>
              )}
            </>
          )}
          {err && <div className="error">{err}</div>}
          <div className="row">
            <button className="btn btn-primary" disabled={busy}>{mode === 'login' ? 'دخول' : 'إنشاء الحساب'}</button>
            <span className="spacer" />
            <button type="button" className="btn" onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setErr('') }}>
              {mode === 'login' ? 'ليس لدي حساب' : 'لدي حساب'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
