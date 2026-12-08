import { useEffect, useRef, useState } from 'react'
import type { Map as MlMap } from 'maplibre-gl'
import { api, fmtDuration } from '../api'
import { createMap, esc, maplibregl } from '../lib/map'

interface Story {
  id: number; title: string; summary: string | null; themes: string[]; period: string | null
  place: { slug: string; name_ar: string; unesco_component: boolean; unesco_id: string | null; description_ar: string | null } | null
  lat: number; lng: number; narrator: { name: string; birth_decade: number | null }
  segments: { start_s: number; end_s: number; text: string }[]; terms: { term: string; meaning: string | null }[]
  audio_url: string | null; duration_s: number | null
}
interface Engagement { visitors: number; likes: number; liked: boolean }

const VISITOR_KEY = 'sh_visitor'
function visitorId(): string {
  let id = localStorage.getItem(VISITOR_KEY)
  if (!id) {
    id = typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('')
    localStorage.setItem(VISITOR_KEY, id)
  }
  return id
}

const nf = new Intl.NumberFormat('ar-SA')

export default function StoryPage() {
  const box = useRef<HTMLDivElement>(null)
  const mapRef = useRef<MlMap | null>(null)
  const audio = useRef<HTMLAudioElement>(null)
  const feedback = useRef<HTMLDivElement>(null)
  const [story, setStory] = useState<Story | null>(null)
  const [eng, setEng] = useState<Engagement | null>(null)
  const [listened, setListened] = useState(false)
  const [now, setNow] = useState(0)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  useEffect(() => {
    api<Story>('/public/featured').then(setStory).catch((e) => setErr(String(e.message || e)))
    api<Engagement>('/public/visit', { method: 'POST', json: { visitor_id: visitorId() } }).then(setEng).catch(() => {})
  }, [])

  useEffect(() => {
    if (!box.current) return
    const map = createMap(box.current, { zoom: 9.5, pitch: 20 })
    // keep the pin clear of the story panel: beside it on wide screens, above it on phones
    if (window.innerWidth > 700) map.setPadding({ top: 0, bottom: 0, left: 0, right: 420 })
    else map.setPadding({ top: 0, bottom: Math.round(window.innerHeight * 0.6), left: 0, right: 0 })
    mapRef.current = map
    return () => { map.remove(); mapRef.current = null }
  }, [])

  // pin the story's place and fly to it
  useEffect(() => {
    const map = mapRef.current
    if (!map || !story) return
    const pin = () => {
      if (map.getSource('story')) return
      map.addSource('story', { type: 'geojson', data: { type: 'Feature', properties: {},
        geometry: { type: 'Point', coordinates: [story.lng, story.lat] } } })
      map.addLayer({ id: 'story-glow', type: 'circle', source: 'story',
        paint: { 'circle-radius': 26, 'circle-color': '#f4a63a', 'circle-opacity': 0.35, 'circle-blur': 0.9 } })
      map.addLayer({ id: 'story-dot', type: 'circle', source: 'story',
        paint: { 'circle-radius': 9, 'circle-color': '#e9a83c', 'circle-stroke-color': '#ffffff', 'circle-stroke-width': 3 } })
      if (story.place) {
        new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 16, className: 'place-pop' })
          .setLngLat([story.lng, story.lat]).setHTML(`📍 <b>${esc(story.place.name_ar)}</b>`).addTo(map)
      }
      map.flyTo({ center: [story.lng, story.lat], zoom: 15.5, pitch: 60, bearing: 20, duration: 3200, essential: true })
    }
    if (map.isStyleLoaded()) pin(); else map.once('load', pin)
  }, [story])

  const onEnded = () => {
    setListened(true)
    feedback.current?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }
  const seek = (t: number) => { if (audio.current) { audio.current.currentTime = t; audio.current.play() } }

  const toggleLike = async () => {
    if (!eng || busy) return
    setBusy(true)
    try {
      setEng(await api<Engagement>('/public/like', { method: 'POST', json: { visitor_id: visitorId(), liked: !eng.liked } }))
    } catch { /* keep the old state */ } finally { setBusy(false) }
  }

  return (
    <div className="map-shell">
      <div ref={box} className="map" role="region" aria-label="موقع الحكاية على خريطة الأحساء" />
      <aside className="map-panel story-panel">
        {err && <div className="error">{err}</div>}
        {!story && !err && <p className="muted">جارٍ تحميل الحكاية…</p>}
        {story && (
          <div className="stack">
            <div className="small muted">حكاية من ذاكرة الأحساء</div>
            <h1 className="story-title">{story.title}</h1>
            <div className="row">
              {story.place && <span className="chip">📍 {story.place.name_ar}</span>}
              {story.place?.unesco_component && <span className="badge unesco">تراث عالمي <bdi dir="ltr">{story.place.unesco_id}</bdi></span>}
              {story.period && <span className="chip">🕰 {story.period}</span>}
            </div>
            {story.summary && <p style={{ margin: 0 }}>{story.summary}</p>}

            {story.audio_url && (
              <div className="listen">
                <div className="listen-head">
                  <b>استمع للحكاية</b>
                  <span className="small muted">{story.duration_s ? fmtDuration(story.duration_s) : ''}</span>
                </div>
                <audio ref={audio} controls src={story.audio_url} preload="metadata" style={{ width: '100%' }}
                  onEnded={onEnded} onTimeUpdate={(e) => setNow(e.currentTarget.currentTime)} />
                <div className="small muted">يرويها: {story.narrator.name}</div>
              </div>
            )}

            <div ref={feedback} className={`feedback${listened ? ' pop' : ''}`}>
              {listened && <div className="small" style={{ fontWeight: 600 }}>شكراً لاستماعك 🌴 هل أعجبتك المنصة؟</div>}
              <div className="feedback-row">
                <div className="counter" aria-live="polite">
                  <b>{eng ? nf.format(eng.visitors) : '—'}</b>
                  <span>شخص جرّب المنصة</span>
                </div>
                <div className="counter">
                  <b>{eng ? nf.format(eng.likes) : '—'}</b>
                  <span>أعجبتهم وسيستخدمونها</span>
                </div>
              </div>
              <button className={`like-btn${eng?.liked ? ' on' : ''}`} onClick={toggleLike} disabled={!eng || busy}
                aria-pressed={eng?.liked ?? false}>
                {eng?.liked ? '♥ أعجبتني وسأستخدمها' : '♡ أعجبتني المنصة وسأستخدمها'}
              </button>
              {eng?.liked && <div className="small muted" style={{ textAlign: 'center' }}>شكراً لك! اضغط مرة أخرى للتراجع.</div>}
            </div>

            <div className="transcript">
              <h3>نص الحكاية</h3>
              {story.segments.map((s, i) => (
                <p key={i} className={now >= s.start_s && now < s.end_s ? 'on' : undefined}>
                  {story.audio_url
                    ? <button className="btn btn-sm seg-play" onClick={() => seek(s.start_s)} aria-label="استمع من هنا">▶ {fmtDuration(s.start_s)}</button>
                    : <span className="t">{fmtDuration(s.start_s)}</span>}
                  {s.text}
                </p>
              ))}
            </div>
            {story.terms.length > 0 && (
              <div>
                <h3>مفردات حساوية في الحكاية</h3>
                <table className="t"><tbody>
                  {story.terms.map((t) => <tr key={t.term}><td><b>{t.term}</b></td><td className="muted">{t.meaning}</td></tr>)}
                </tbody></table>
              </div>
            )}
            {story.place?.description_ar && (
              <div>
                <h3>عن المكان</h3>
                <p className="small" style={{ margin: 0 }}>{story.place.description_ar}</p>
              </div>
            )}
          </div>
        )}
      </aside>
    </div>
  )
}
