import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, getToken, STAGE_AR, STATUS_AR, type NodeBrief, type User } from '../api'
import { useAuth } from '../auth'

interface Stats {
  nodes: Record<string, number>; recordings: Record<string, number>; hours_recorded: number; hours_speech: number
  verified_per_month: Record<string, number>; top_places: [string, number][]; top_themes: [string, number][]
  stage_avg_seconds: Record<string, number>; lexicon: { approved: number; proposed: number }
  consents: { active: number; training_allowed: number }; total_recordings: number; top_ambassadors: User[]
}

export default function Dashboard() {
  const { user } = useAuth()
  const [s, setS] = useState<Stats | null>(null)
  const [nodes, setNodes] = useState<NodeBrief[]>([])
  const [err, setErr] = useState('')
  useEffect(() => {
    api<Stats>('/dashboard/stats').then(setS).catch((e) => setErr(e.message))
    api<NodeBrief[]>('/dashboard/nodes').then(setNodes).catch(() => {})
  }, [])

  const download = async (path: string, name: string) => {
    const res = await fetch(`/api${path}`, { headers: { Authorization: `Bearer ${getToken()}` } })
    if (!res.ok) { setErr((await res.json().catch(() => ({ detail: res.statusText }))).detail); return }
    const a = document.createElement('a')
    a.href = URL.createObjectURL(await res.blob()); a.download = name; a.click()
    URL.revokeObjectURL(a.href)
  }

  if (err && !s) return <div className="page"><div className="error">{err}</div></div>
  if (!s) return <div className="page muted">جارٍ التحميل…</div>
  const verified = s.nodes.verified ?? 0

  return (
    <div className="page">
      <div className="row" style={{ marginBottom: 16 }}>
        <h2 style={{ margin: 0 }}>لوحة الجهة</h2><span className="spacer" />
        {user?.role === 'admin' && (
          <>
            <button className="btn" onClick={() => download('/export/cidoc.jsonld', 'seerat-hajar-cidoc.jsonld')}>تصدير <bdi dir="ltr">CIDOC-CRM JSON-LD</bdi></button>
            <button className="btn" onClick={() => download('/export/training-manifest.jsonl', 'training-manifest.jsonl')}>بيان بيانات التدريب</button>
          </>
        )}
      </div>
      {err && <div className="error" style={{ marginBottom: 12 }}>{err}</div>}

      <div className="stat-tiles">
        <div className="stat-tile north"><b>{verified}</b><span>عقدة ثقافية موثّقة (المؤشر الأساسي)</span></div>
        <div className="stat-tile"><b>{s.nodes.in_review ?? 0}</b><span>قيد المراجعة المجتمعية</span></div>
        <div className="stat-tile"><b>{s.hours_recorded}</b><span>ساعة مسجّلة ({s.hours_speech} ساعة كلام صافٍ)</span></div>
        <div className="stat-tile"><b>{s.consents.active}</b><span>موافقة سارية · {s.consents.training_allowed} تسمح بالتدريب</span></div>
        <div className="stat-tile"><b>{s.lexicon.approved}</b><span>مفردة حساوية معتمدة · {s.lexicon.proposed} مقترحة</span></div>
      </div>

      <div className="grid-2">
        <div className="card">
          <p className="chart-title">العقد الموثّقة شهرياً</p>
          <p className="chart-sub">عدد الحكايات التي اكتمل توثيقها في كل شهر</p>
          <ColumnChart data={Object.entries(s.verified_per_month)} />
        </div>
        <div className="card">
          <p className="chart-title">أكثر الأماكن توثيقاً</p>
          <p className="chart-sub">عدد العقد الموثّقة لكل مكان</p>
          <HBars data={s.top_places} unit="عقدة" empty="لا توجد عقد موثّقة بعد" />
        </div>
        <div className="card">
          <p className="chart-title">الموضوعات</p>
          <p className="chart-sub">موضوعات الحكايات الموثّقة</p>
          <HBars data={s.top_themes} unit="حكاية" empty="—" />
        </div>
        <div className="card">
          <p className="chart-title">زمن المعالجة لكل مرحلة</p>
          <p className="chart-sub">متوسط الثواني لكل تسجيل</p>
          <HBars data={Object.entries(s.stage_avg_seconds).map(([k, v]) => [STAGE_AR[k] ?? k, v])} unit="ث" empty="لم يُعالج أي تسجيل بعد" />
        </div>
      </div>

      <div className="grid-2" style={{ marginTop: 16 }}>
        <div className="card">
          <b>آخر العقد</b>
          <table className="t" style={{ marginTop: 8 }}>
            <thead><tr><th>العنوان</th><th>المكان</th><th>الحالة</th></tr></thead>
            <tbody>
              {nodes.slice(0, 12).map((n) => (
                <tr key={n.id}><td><Link to={`/review/${n.id}`}>{n.title}</Link></td><td>{n.place?.name_ar ?? '—'}</td>
                  <td><span className={`badge ${n.status}`}>{STATUS_AR[n.status]}</span></td></tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card">
          <b>أنشط سفراء التراث</b>
          <table className="t" style={{ marginTop: 8 }}>
            <thead><tr><th>السفير</th><th>النقاط</th></tr></thead>
            <tbody>{s.top_ambassadors.map((u) => <tr key={u.id}><td>{u.name}</td><td>{u.points}</td></tr>)}</tbody>
          </table>
          <p className="small muted">التسجيلات: {Object.entries(s.recordings).map(([k, v]) => `${STATUS_AR[k] ?? k} ${v}`).join(' · ') || '—'}</p>
        </div>
      </div>
    </div>
  )
}

/** Single-series column chart: thin columns, 4px rounded tops, hairline grid, hover tooltip, table toggle. */
function ColumnChart({ data }: { data: [string, number][] }) {
  const [tip, setTip] = useState<{ x: number; y: number; text: string } | null>(null)
  const [table, setTable] = useState(false)
  if (!data.length) return <p className="muted small">لا توجد بيانات بعد.</p>
  const max = Math.max(...data.map(([, v]) => v), 1)
  const ticks = niceTicks(max)
  const top = ticks[ticks.length - 1]
  const W = 520, H = 200, pl = 34, pb = 26, pt = 8
  const band = (W - pl) / data.length
  const bw = Math.min(24, band * 0.6)
  if (table) return (
    <>
      <table className="t"><thead><tr><th>الشهر</th><th>العقد</th></tr></thead><tbody>{data.map(([k, v]) => <tr key={k}><td>{k}</td><td>{v}</td></tr>)}</tbody></table>
      <button className="btn btn-sm" style={{ marginTop: 8 }} onClick={() => setTable(false)}>عرض كمخطط</button>
    </>
  )
  return (
    <div style={{ position: 'relative' }}>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="العقد الموثقة شهرياً" style={{ direction: 'ltr' }}>
        {ticks.map((t) => {
          const y = pt + (H - pt - pb) * (1 - t / top)
          return <g key={t}><line x1={pl} x2={W} y1={y} y2={y} stroke="#ece7dd" /><text x={pl - 6} y={y + 4} fontSize="11" textAnchor="end" fill="#7c867f">{t}</text></g>
        })}
        {data.map(([k, v], i) => {
          const h = (H - pt - pb) * (v / top)
          const x = pl + band * i + (band - bw) / 2
          const y = H - pb - h
          const r = Math.min(4, h)
          return (
            <g key={k} onMouseMove={(e) => setTip({ x: e.clientX, y: e.clientY, text: `${k}: ${v} عقدة` })} onMouseLeave={() => setTip(null)}>
              <rect x={pl + band * i} y={pt} width={band} height={H - pt - pb} fill="transparent" />
              <path d={`M${x},${H - pb} V${y + r} Q${x},${y} ${x + r},${y} H${x + bw - r} Q${x + bw},${y} ${x + bw},${y + r} V${H - pb} Z`} fill="#1f7a52" />
              <text x={x + bw / 2} y={H - 8} fontSize="11" textAnchor="middle" fill="#4f5a54">{monthLabel(k)}</text>
            </g>
          )
        })}
        <line x1={pl} x2={W} y1={H - pb} y2={H - pb} stroke="#cfc8b9" />
      </svg>
      {tip && <div className="tip" style={{ left: tip.x + 12, top: tip.y - 30 }}>{tip.text}</div>}
      <button className="btn btn-sm" onClick={() => setTable(true)}>عرض كجدول</button>
    </div>
  )
}

function HBars({ data, unit, empty }: { data: [string, number][]; unit: string; empty: string }) {
  const [tip, setTip] = useState<{ x: number; y: number; text: string } | null>(null)
  if (!data.length) return <p className="muted small">{empty}</p>
  const max = Math.max(...data.map(([, v]) => v), 1)
  return (
    <div>
      {data.map(([k, v]) => (
        <div key={k} className="hbar" onMouseMove={(e) => setTip({ x: e.clientX, y: e.clientY, text: `${k}: ${v} ${unit}` })} onMouseLeave={() => setTip(null)}>
          <span title={k} style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{k}</span>
          <div className="track"><div className="fill" style={{ width: `${(v / max) * 100}%` }} /></div>
          <span className="v">{v}</span>
        </div>
      ))}
      {tip && <div className="tip" style={{ left: tip.x + 12, top: tip.y - 30 }}>{tip.text}</div>}
    </div>
  )
}

const MONTHS = ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر']
function monthLabel(ym: string) {
  const [y, m] = ym.split('-')
  return `${MONTHS[Number(m) - 1]} ${y.slice(2)}`
}

function niceTicks(max: number): number[] {
  const step = max <= 5 ? 1 : Math.pow(10, Math.floor(Math.log10(max))) * (max / Math.pow(10, Math.floor(Math.log10(max))) > 5 ? 2 : 1)
  const out = []
  for (let t = 0; t <= max + step - 1e-9; t += step) out.push(Math.round(t))
  return out
}
