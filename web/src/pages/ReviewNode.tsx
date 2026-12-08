import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import type { Map as MlMap, Marker } from 'maplibre-gl'
import { api, audioUrl, fmtDuration, STATUS_AR, type Entity, type NodeBrief, type Place, type Recording, type Segment } from '../api'
import { useAuth } from '../auth'
import { createMap, maplibregl } from '../lib/map'

interface Detail { node: NodeBrief; recording: Recording; can_vote: boolean; already_voted: boolean; is_own: boolean; trusted: boolean }
const KIND_AR: Record<string, string> = { place: 'مكان', term: 'مفردة', person: 'شخص', period: 'زمن', event: 'حدث' }

export default function ReviewNode() {
  const { nodeId } = useParams()
  const nav = useNavigate()
  const { refresh } = useAuth()
  const [d, setD] = useState<Detail | null>(null)
  const [places, setPlaces] = useState<Place[]>([])
  const [src, setSrc] = useState<string | null>(null)
  const [msg, setMsg] = useState<{ ok?: string; err?: string }>({})
  const [comment, setComment] = useState('')
  const audio = useRef<HTMLAudioElement>(null)

  const load = () => api<Detail>(`/nodes/${nodeId}`).then(setD).catch((e) => setMsg({ err: e.message }))
  useEffect(() => { load(); api<Place[]>('/places').then(setPlaces) }, [nodeId]) // eslint-disable-line react-hooks/exhaustive-deps

  const recId = d?.recording.id
  const canListen = d?.trusted
  useEffect(() => {
    if (!recId || !canListen) return
    let url = ''
    audioUrl(recId).then((u) => { url = u; setSrc(u) }).catch(() => {})
    return () => { if (url) URL.revokeObjectURL(url) }
  }, [recId, canListen])

  if (!d) return <div className="page">{msg.err ? <div className="error">{msg.err}</div> : <span className="muted">جارٍ التحميل…</span>}</div>
  const { node, recording: rec } = d

  const patchNode = async (body: Record<string, unknown>) => {
    try { const n = await api<NodeBrief>(`/nodes/${node.id}`, { method: 'PATCH', json: body }); setD({ ...d, node: n }); setMsg({ ok: 'حُفظ' }) }
    catch (e) { setMsg({ err: (e as Error).message }) }
  }
  const vote = async (decision: 'approve' | 'reject') => {
    try {
      await api(`/nodes/${node.id}/review`, { method: 'POST', json: { decision, comment: comment || null } })
      await refresh()
      nav('/review')
    } catch (e) { setMsg({ err: (e as Error).message }) }
  }
  const play = (s: Segment) => { if (audio.current) { audio.current.currentTime = s.start_s; audio.current.play() } }

  return (
    <div className="page">
      <div className="row" style={{ marginBottom: 12 }}>
        <h2 style={{ margin: 0 }}>{node.title}</h2>
        <span className={`badge ${node.status}`}>{STATUS_AR[node.status]}</span>
        <span className="small muted">{node.approvals} اعتماد · {rec.narrator.display_name}</span>
      </div>
      {msg.err && <div className="error" style={{ marginBottom: 12 }}>{msg.err}</div>}
      {msg.ok && <div className="note" style={{ marginBottom: 12 }}>{msg.ok}</div>}
      {rec.asr_model === 'mock' && <div className="note" style={{ marginBottom: 12 }}>النص تجريبي لأن نموذج التعرف الصوتي غير مفعّل على هذا الخادم.</div>}

      <div className="grid-2" style={{ alignItems: 'start' }}>
        <div className="card">
          <div className="row"><b>التفريغ</b><span className="small muted">صحّح الكلمات كما نطقها الراوي. المقاطع المظللة ثقة النموذج فيها منخفضة.</span></div>
          {src ? <audio ref={audio} src={src} controls style={{ width: '100%', margin: '8px 0' }} />
            : <p className="small muted">الاستماع متاح لصاحب التسجيل ولفريق المراجعة المعتمد.</p>}
          {(rec.segments ?? []).map((s) => <SegmentRow key={s.id} seg={s} onPlay={src ? () => play(s) : undefined} />)}
        </div>

        <div className="stack">
          <div className="card stack">
            <b>بيانات الحكاية</b>
            <label className="field"><span>العنوان</span>
              <input type="text" defaultValue={node.title} onBlur={(e) => e.target.value !== node.title && patchNode({ title: e.target.value })} /></label>
            <label className="field"><span>الملخص</span>
              <textarea defaultValue={node.summary ?? ''} onBlur={(e) => e.target.value !== (node.summary ?? '') && patchNode({ summary: e.target.value })} /></label>
            <div className="grid-2">
              <label className="field"><span>الفترة الزمنية</span>
                <input type="text" defaultValue={node.period_label ?? ''} onBlur={(e) => e.target.value !== (node.period_label ?? '') && patchNode({ period_label: e.target.value })} /></label>
              <label className="field"><span>الموضوعات (بفاصلة)</span>
                <input type="text" defaultValue={node.themes.join('، ')} onBlur={(e) => patchNode({ themes: e.target.value.split(/[،,]/).map((t) => t.trim()).filter(Boolean) })} /></label>
            </div>
          </div>

          <PlaceEditor node={node} places={places} onChange={patchNode} />

          <div className="card">
            <b>ما استخرجه النظام</b>
            <p className="small muted" style={{ margin: '4px 0 8px' }}>اقبل الصحيح وارفض الخاطئ، ليُدرّب النموذج على ذلك لاحقاً.</p>
            {(rec.entities ?? []).map((e) => <EntityRow key={e.id} e={e} />)}
          </div>

          <div className="card stack">
            <b>القرار</b>
            {d.is_own && !d.can_vote && <p className="small muted">هذا تسجيلك: يمكنك تصحيحه وتحديد مكانه، لكن الاعتماد يكون من غيرك.</p>}
            {d.already_voted && <p className="small muted">سبق أن قيّمت هذه الحكاية.</p>}
            {d.can_vote && (
              <>
                <textarea placeholder="ملاحظة للسفير (إلزامية عند الرفض)" value={comment} onChange={(e) => setComment(e.target.value)} />
                <div className="row">
                  <button className="btn btn-primary" onClick={() => vote('approve')} disabled={!node.place_confirmed}>اعتماد الحكاية</button>
                  <button className="btn btn-danger" onClick={() => vote('reject')}>رفض</button>
                </div>
                {!node.place_confirmed && <p className="small muted">أكّد الموقع أولاً ليتفعّل زر الاعتماد.</p>}
              </>
            )}
            {(rec.reviews ?? []).length > 0 && (
              <ul className="list small">
                {rec.reviews!.map((r, i) => <li key={i}>{r.decision === 'approve' ? '✓ اعتماد' : '✗ رفض'}{r.comment ? ` — ${r.comment}` : ''}</li>)}
              </ul>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

function SegmentRow({ seg, onPlay }: { seg: Segment; onPlay?: () => void }) {
  const [text, setText] = useState(seg.text)
  const [saved, setSaved] = useState(seg.text_corrected !== null)
  const low = seg.avg_logprob !== null && seg.avg_logprob < -0.7
  const save = async () => {
    if (text.trim() === seg.text) return
    const s = await api<Segment>(`/segments/${seg.id}`, { method: 'PATCH', json: { text } })
    seg.text = s.text
    setSaved(true)
  }
  return (
    <div className={`seg ${low && !saved ? 'low' : ''}`}>
      <div className="play">
        {onPlay ? <button className="btn btn-sm" onClick={onPlay}>▶ {fmtDuration(seg.start_s)}</button> : fmtDuration(seg.start_s)}
        {saved && <div className="small" style={{ color: 'var(--ok)' }}>✓ مصحح</div>}
      </div>
      <textarea value={text} onChange={(e) => setText(e.target.value)} onBlur={save} aria-label={`المقطع ${seg.idx + 1}`} />
    </div>
  )
}

function EntityRow({ e }: { e: Entity }) {
  const [acc, setAcc] = useState(e.accepted)
  const judge = async (v: boolean) => { await api(`/entities/${e.id}`, { method: 'PATCH', json: { accepted: v } }); setAcc(v) }
  return (
    <div className="entity">
      <span className="k">{KIND_AR[e.kind] ?? e.kind}</span>
      <div style={{ flex: 1 }}>
        <b>{e.text}</b>{e.note && <span className="small muted"> — {e.note}</span>}
        <div className="small muted">{e.source === 'llm' ? 'نموذج لغوي' : e.source === 'gazetteer' ? 'معجم الأماكن' : e.source === 'lexicon' ? 'معجم المفردات' : 'قاعدة'}</div>
      </div>
      <button className={`btn btn-sm ${acc === true ? 'btn-primary' : ''}`} onClick={() => judge(true)} aria-label="صحيح">✓</button>
      <button className={`btn btn-sm ${acc === false ? 'btn-danger' : ''}`} onClick={() => judge(false)} aria-label="خطأ">✗</button>
    </div>
  )
}

function PlaceEditor({ node, places, onChange }: { node: NodeBrief; places: Place[]; onChange: (b: Record<string, unknown>) => void }) {
  const box = useRef<HTMLDivElement>(null)
  const map = useRef<MlMap | null>(null)
  const marker = useRef<Marker | null>(null)

  useEffect(() => {
    if (!box.current) return
    const m = createMap(box.current, { zoom: node.lat ? 14 : 10, pitch: 0, bearing: 0, center: node.lng && node.lat ? [node.lng, node.lat] : undefined })
    map.current = m
    m.on('click', (e: maplibregl.MapMouseEvent) => onChange({ lat: e.lngLat.lat, lng: e.lngLat.lng, confirm_place: false }))
    return () => { m.remove(); map.current = null }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const m = map.current
    if (!m || node.lat == null || node.lng == null) return
    if (!marker.current) {
      const mk = new maplibregl.Marker({ color: '#e9a83c', draggable: true }).setLngLat([node.lng, node.lat]).addTo(m)
      mk.on('dragend', () => { const p = mk.getLngLat(); onChange({ lat: p.lat, lng: p.lng, confirm_place: false }) })
      marker.current = mk
    } else marker.current.setLngLat([node.lng, node.lat])
    m.easeTo({ center: [node.lng, node.lat], zoom: Math.max(m.getZoom(), 13) })
  }, [node.lat, node.lng]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="card stack">
      <div className="row"><b>مكان الحكاية</b>{node.place_confirmed ? <span className="badge verified">مؤكد</span> : <span className="badge in_review">بانتظار التأكيد</span>}</div>
      <select value={node.place?.slug ?? ''} onChange={(e) => e.target.value && onChange({ place_slug: e.target.value, confirm_place: false })}>
        <option value="">— اختر من المعجم أو انقر على الخريطة —</option>
        {places.map((p) => <option key={p.slug} value={p.slug}>{p.name_ar}{p.unesco_id ? ` (تراث عالمي ${p.unesco_id})` : ''}</option>)}
      </select>
      <div ref={box} className="mini-map" />
      <p className="small muted" style={{ margin: 0 }}>اسحب الدبوس أو انقر على الخريطة لتحديد المكان بدقة، ثم أكّد.</p>
      <div><button className="btn btn-sm btn-gold" disabled={node.lat == null || node.place_confirmed} onClick={() => onChange({ confirm_place: true })}>تأكيد الموقع</button></div>
    </div>
  )
}
