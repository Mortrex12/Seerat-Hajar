import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, fmtDuration, STAGE_AR, STATUS_AR, type Narrator, type Recording } from '../api'

export default function MyStories() {
  const [recs, setRecs] = useState<Recording[] | null>(null)
  const [narrators, setNarrators] = useState<Narrator[]>([])
  const [msg, setMsg] = useState('')
  const load = () => { api<Recording[]>('/recordings?mine=true').then(setRecs); api<Narrator[]>('/narrators').then(setNarrators) }
  useEffect(load, [])

  const withdraw = async (n: Narrator) => {
    if (!window.confirm(`سيُحذف كل ما سُجّل من ${n.display_name} نهائياً: الصوت والنص، ويُزال من الخريطة. لا يمكن التراجع. متابعة؟`)) return
    const r = await api<{ withdrawn_recordings: number }>(`/narrators/${n.id}/withdraw`, { method: 'POST' })
    setMsg(`تم سحب ${r.withdrawn_recordings} تسجيل وحذف ملفاتها.`)
    load()
  }

  return (
    <div className="page">
      <div className="row" style={{ marginBottom: 12 }}>
        <h2 style={{ margin: 0 }}>حكاياتي</h2><span className="spacer" />
        <Link to="/contribute" className="btn btn-primary" style={{ textDecoration: 'none' }}>سجّل حكاية جديدة</Link>
      </div>
      {msg && <div className="note" style={{ marginBottom: 12 }}>{msg}</div>}
      <div className="card">
        {recs === null ? <p className="muted">جارٍ التحميل…</p> : recs.length === 0 ? <p className="muted">لم تسجّل أي حكاية بعد.</p> : (
          <table className="t">
            <thead><tr><th>الحكاية</th><th>الراوي</th><th>المدة</th><th>المعالجة</th><th>التوثيق</th></tr></thead>
            <tbody>
              {recs.map((r) => (
                <tr key={r.id}>
                  <td><Link to={`/pipeline/${r.id}`}>{r.node?.title || r.title || `تسجيل ${r.id}`}</Link></td>
                  <td>{r.narrator.display_name}</td>
                  <td>{fmtDuration(r.duration_s)}</td>
                  <td><span className={`badge ${r.status}`}>{STATUS_AR[r.status]}</span>{r.status === 'processing' && r.stage && <span className="small muted"> {STAGE_AR[r.stage]}</span>}</td>
                  <td>{r.node ? <><span className={`badge ${r.node.status}`}>{STATUS_AR[r.node.status]}</span> <span className="small muted">{r.node.approvals}/2</span></> : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {narrators.length > 0 && (
        <div className="card">
          <b>الرواة وموافقاتهم</b>
          <p className="small muted">لكل راوٍ أو عائلته حق سحب الموافقة في أي وقت، وتُحذف عندها كل تسجيلاته.</p>
          <ul className="list">
            {narrators.map((n) => (
              <li key={n.id} className="row">
                <span><b>{n.display_name}</b> <span className="small muted">{n.relation_to_collector}</span></span>
                {n.active_consent ? <span className="badge verified">موافقة سارية</span> : <span className="badge">لا توجد موافقة سارية</span>}
                <span className="spacer" />
                {n.active_consent && <button className="btn btn-sm btn-danger" onClick={() => withdraw(n)}>سحب الموافقة وحذف التسجيلات</button>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
