import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type NodeBrief } from '../api'
import { useAuth } from '../auth'

export default function ReviewQueue() {
  const { user } = useAuth()
  const [items, setItems] = useState<NodeBrief[] | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { api<NodeBrief[]>('/review/queue').then(setItems).catch((e) => setErr(e.message)) }, [])

  return (
    <div className="page page-narrow">
      <div className="card">
        <h2>حارس التراث الرقمي</h2>
        <p className="muted">
          راجع حكايات غيرك: صحّح كلمات التفريغ، وأكّد مكان الحكاية على الخريطة، ثم اعتمدها.
          تصبح الحكاية «عقدة ثقافية موثّقة» بعد اعتماد مراجعَين اثنين.
        </p>
        <p className="small">نقاطك: <b>{user?.points ?? 0}</b> — كل مراجعة أو تصحيح تمنحك نقاطاً.</p>
      </div>
      <div className="card">
        {err && <div className="error">{err}</div>}
        {items === null ? <p className="muted">جارٍ التحميل…</p> : items.length === 0 ? (
          <p className="muted">لا توجد حكايات بانتظارك الآن. عُد لاحقاً.</p>
        ) : (
          <ul className="list">
            {items.map((n) => (
              <li key={n.id} className="row">
                <div>
                  <Link to={`/review/${n.id}`}><b>{n.title}</b></Link>
                  <div className="small muted">
                    {n.place?.name_ar ?? 'مكان غير محدد'}{n.period_label ? ` · ${n.period_label}` : ''} · {n.approvals} اعتماد
                    {!n.place_confirmed && ' · الموقع يحتاج تأكيداً'}
                  </div>
                </div>
                <span className="spacer" />
                <Link className="btn btn-sm btn-primary" style={{ textDecoration: 'none' }} to={`/review/${n.id}`}>راجع</Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}
