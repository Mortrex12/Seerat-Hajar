import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import type { Map as MlMap } from 'maplibre-gl'
import { api, audioUrl, fmtDuration, STAGE_AR, STATUS_AR, type Recording } from '../api'
import { createMap, maplibregl } from '../lib/map'
import { Waveform } from '../lib/Waveform'

const STAGES = ['clean', 'vad', 'asr', 'understand'] as const
const KIND_AR: Record<string, string> = { place: 'مكان', term: 'مفردة', person: 'شخص', period: 'زمن', event: 'حدث' }

/** Live view of one recording going through the pipeline — also the demo's "wow" screen. */
export default function Pipeline() {
  const { recId } = useParams()
  const [rec, setRec] = useState<Recording | null>(null)
  const [src, setSrc] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const [cut, setCut] = useState(0)
  const mapBox = useRef<HTMLDivElement>(null)
  const map = useRef<MlMap | null>(null)
  const audio = useRef<HTMLAudioElement>(null)

  // poll until processed
  useEffect(() => {
    let timer: number | undefined
    const tick = async () => {
      try {
        const r = await api<Recording>(`/recordings/${recId}`)
        setRec(r)
        if (r.status === 'uploaded' || r.status === 'processing') timer = window.setTimeout(tick, 1500)
      } catch (e) { setErr((e as Error).message) }
    }
    tick()
    return () => window.clearTimeout(timer)
  }, [recId])

  const done = rec?.status === 'transcribed'
  useEffect(() => {
    if (!done || !rec) return
    let url = ''
    audioUrl(rec.id).then((u) => { url = u; setSrc(u) }).catch(() => {})
    return () => { if (url) URL.revokeObjectURL(url) }
  }, [done, rec?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  // animate the VAD cut across the waveform once audio is ready
  useEffect(() => {
    if (!src) return
    let raf = 0
    const t0 = performance.now()
    const step = (t: number) => { const p = Math.min(1, (t - t0) / 2200); setCut(p); if (p < 1) raf = requestAnimationFrame(step) }
    raf = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf)
  }, [src])

  // fly to the proposed place and drop the glowing node
  const node = rec?.node
  useEffect(() => {
    if (!done || !node || node.lat == null || node.lng == null || !mapBox.current || map.current) return
    const m = createMap(mapBox.current, { zoom: 9.5, pitch: 0 })
    map.current = m
    m.once('load', () => {
      window.setTimeout(() => {
        m.flyTo({ center: [node.lng!, node.lat!], zoom: 15.5, pitch: 60, bearing: 25, duration: 3500, essential: true })
        m.once('moveend', () => {
          const el = document.createElement('div')
          el.style.cssText = 'width:20px;height:20px;border-radius:50%;background:#e9a83c;border:3px solid #fff;box-shadow:0 0 0 0 rgb(244 166 58 / 70%);animation:glow 1.6s infinite'
          new maplibregl.Marker({ element: el }).setLngLat([node.lng!, node.lat!]).addTo(m)
        })
      }, 2400)
    })
    return () => { m.remove(); map.current = null }
  }, [done, node?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  if (err) return <div className="page"><div className="error">{err}</div></div>
  if (!rec) return <div className="page muted">جارٍ التحميل…</div>

  const log = Object.fromEntries((rec.stage_log ?? []).map((s) => [s.stage, s]))
  const vad = log.vad?.info as { regions?: [number, number][]; method?: string; chunks?: number; silence_removed_s?: number } | undefined
  const currentIdx = STAGES.indexOf((rec.stage ?? '') as typeof STAGES[number])
  const entities = rec.entities ?? []

  return (
    <div className="page">
      <style>{'@keyframes glow{0%{box-shadow:0 0 0 0 rgb(244 166 58/70%)}70%{box-shadow:0 0 0 26px rgb(244 166 58/0%)}100%{box-shadow:0 0 0 0 rgb(244 166 58/0%)}}'}</style>
      <div className="row" style={{ marginBottom: 12 }}>
        <h2 style={{ margin: 0 }}>{rec.node?.title || rec.title || `تسجيل رقم ${rec.id}`}</h2>
        <span className={`badge ${rec.status}`}>{STATUS_AR[rec.status]}</span>
        <span className="spacer" />
        {rec.node && <Link className="btn btn-primary" to={`/review/${rec.node.id}`} style={{ textDecoration: 'none' }}>مراجعة الحكاية</Link>}
      </div>
      <p className="muted" style={{ marginTop: 0 }}>الراوي: {rec.narrator.display_name} · المدة {fmtDuration(rec.duration_s)}</p>

      <div className="stages">
        {STAGES.map((s, i) => {
          const entry = log[s]
          const on = Boolean(entry) || (rec.status === 'processing' && i === currentIdx)
          return (
            <div key={s} className={`stage ${on ? 'on' : ''}`}>
              <h4>{i + 1}. {STAGE_AR[s]}</h4>
              <div className="s">
                {entry ? `${entry.seconds} ث` : rec.status === 'processing' && i === currentIdx ? 'يعمل الآن…' : 'بانتظار'}
                {s === 'vad' && vad && <> · {vad.chunks} مقطع · حُذف {vad.silence_removed_s} ث صمت</>}
                {s === 'asr' && entry?.info && <> · {String((entry.info as { model?: string }).model ?? '')}</>}
                {s === 'understand' && entry?.info && <> · {String((entry.info as { entities?: number }).entities ?? 0)} كيان</>}
              </div>
            </div>
          )
        })}
      </div>

      {rec.status === 'failed' && <div className="error" style={{ marginTop: 16 }}>تعذّرت المعالجة: {rec.error}</div>}
      {rec.asr_model === 'mock' && <div className="note" style={{ marginTop: 16 }}>نموذج التعرف الصوتي غير مفعّل على هذا الخادم، لذا النص المعروض تجريبي.</div>}

      {done && (
        <>
          <div className="card" style={{ marginTop: 16 }}>
            <div className="row"><b>الموجة الصوتية</b><span className="small muted">الأخضر كلام محفوظ، والرمادي صمت وأنفاس حُذفت قبل التفريغ ({vad?.method === 'silero' ? 'Silero VAD' : 'كاشف الطاقة'})</span></div>
            <div style={{ marginTop: 8 }}><Waveform src={src} regions={vad?.regions ?? []} progress={cut} onSeek={(t) => { if (audio.current) { audio.current.currentTime = t; audio.current.play() } }} /></div>
            {src && <audio ref={audio} src={src} controls style={{ width: '100%', marginTop: 8 }} />}
          </div>
          <div className="grid-2" style={{ marginTop: 16 }}>
            <div className="card">
              <b>ما فهمه النظام</b>
              <div style={{ marginTop: 8 }}>
                {entities.length === 0 && <p className="muted small">لم يُستخرج شيء بعد.</p>}
                {entities.map((e) => (
                  <span key={e.id} className="chip" title={e.note ?? ''}>{KIND_AR[e.kind] ?? e.kind}: <b>{e.text}</b></span>
                ))}
              </div>
              {rec.node?.summary && <p className="small" style={{ marginBottom: 0 }}>{rec.node.summary}</p>}
            </div>
            <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
              {node?.lat != null ? <div ref={mapBox} style={{ height: 300 }} /> : <p className="muted" style={{ padding: 18 }}>لم يُحدد مكان تلقائياً، وسيختاره المراجع يدوياً.</p>}
            </div>
          </div>
          <div className="card transcript" style={{ marginTop: 16 }}>
            <b>التفريغ الأولي</b>
            {(rec.segments ?? []).map((s) => <p key={s.id} style={{ marginTop: 8 }}><span className="t">{fmtDuration(s.start_s)}</span>{s.text}</p>)}
          </div>
        </>
      )}
    </div>
  )
}
