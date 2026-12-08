import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import type { GeoJSONSource, Map as MlMap } from 'maplibre-gl'
import { api, fmtDuration, type Place } from '../api'
import { addDiamondImage, createMap, esc, maplibregl, AHSA_CENTER } from '../lib/map'

interface Stats { verified_nodes: number; places_covered: number; narrators: number; hours_recorded: number; ambassadors: number; unesco_components: number }
interface PublicNode {
  id: number; title: string; summary: string | null; themes: string[]; period: string | null
  place: { slug: string; name_ar: string; unesco_component: boolean; unesco_id: string | null } | null
  lat: number; lng: number; narrator: { name: string; birth_decade: number | null }
  segments: { start_s: number; end_s: number; text: string }[]; terms: { term: string; meaning: string | null }[]
  audio_url: string | null; verified_at: string | null
}
type FC = GeoJSON.FeatureCollection<GeoJSON.Point, { id: number; title: string; place: string | null; themes: string[]; period: string | null }>

export default function MapPage() {
  const { nodeId } = useParams()
  const nav = useNavigate()
  const box = useRef<HTMLDivElement>(null)
  const mapRef = useRef<MlMap | null>(null)
  const [stats, setStats] = useState<Stats | null>(null)
  const [nodes, setNodes] = useState<FC | null>(null)
  const [places, setPlaces] = useState<Place[]>([])
  const [board, setBoard] = useState<{ name: string; points: number }[]>([])
  const [story, setStory] = useState<PublicNode | null>(null)
  const [err, setErr] = useState('')

  useEffect(() => {
    Promise.all([api<Stats>('/public/stats'), api<FC>('/public/nodes.geojson'), api<Place[]>('/places'),
      api<{ name: string; points: number }[]>('/public/leaderboard')])
      .then(([s, n, p, b]) => { setStats(s); setNodes(n); setPlaces(p); setBoard(b) })
      .catch((e) => setErr(String(e.message || e)))
  }, [])

  // map init
  useEffect(() => {
    if (!box.current) return
    const map = createMap(box.current)
    // keep the camera's focus clear of the side panel on wide screens
    if (window.innerWidth > 700) map.setPadding({ top: 0, bottom: 0, left: 0, right: 400 })
    mapRef.current = map
    return () => { map.remove(); mapRef.current = null }
  }, [])

  // UNESCO components (symbol layer, below the story nodes) + cultural nodes (clustered, glowing)
  useEffect(() => {
    const map = mapRef.current
    if (!map || !nodes || !places.length) return
    const add = () => {
      const src = map.getSource('nodes') as GeoJSONSource | undefined
      if (src) { src.setData(nodes); return }
      addDiamondImage(map)
      map.addSource('unesco', { type: 'geojson', data: {
        type: 'FeatureCollection',
        features: places.filter((p) => p.unesco_component).map((p) => ({
          type: 'Feature', geometry: { type: 'Point', coordinates: [p.lng, p.lat] },
          properties: { name: p.name_ar, uid: p.unesco_id } })),
      } })
      map.addLayer({ id: 'unesco', type: 'symbol', source: 'unesco',
        layout: { 'icon-image': 'unesco-diamond', 'icon-allow-overlap': true, 'icon-ignore-placement': true } })
      const unescoTip = new maplibregl.Popup({ closeButton: false, offset: 10 })
      map.on('click', 'unesco', (e) => {
        const f = e.features?.[0]
        if (f) unescoTip.setLngLat((f.geometry as GeoJSON.Point).coordinates as [number, number])
          .setHTML(`<b>${esc(f.properties.name)}</b><br><span style="color:#4f5a54;font-size:12px">مكوّن تراث عالمي · <bdi dir="ltr">${esc(f.properties.uid)}</bdi></span>`).addTo(map)
      })
      map.on('mouseenter', 'unesco', () => { map.getCanvas().style.cursor = 'pointer' })
      map.on('mouseleave', 'unesco', () => { map.getCanvas().style.cursor = '' })
      map.addSource('nodes', { type: 'geojson', data: nodes, cluster: true, clusterRadius: 40, clusterMaxZoom: 15 })
      map.addLayer({ id: 'node-glow', type: 'circle', source: 'nodes', filter: ['!', ['has', 'point_count']],
        paint: { 'circle-radius': 18, 'circle-color': '#f4a63a', 'circle-opacity': 0.35, 'circle-blur': 0.9 } })
      map.addLayer({ id: 'node', type: 'circle', source: 'nodes', filter: ['!', ['has', 'point_count']],
        paint: { 'circle-radius': 7, 'circle-color': '#e9a83c', 'circle-stroke-color': '#ffffff', 'circle-stroke-width': 2 } })
      map.addLayer({ id: 'cluster', type: 'circle', source: 'nodes', filter: ['has', 'point_count'],
        paint: { 'circle-color': '#e9a83c', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2,
          'circle-radius': ['step', ['get', 'point_count'], 15, 10, 20, 50, 26] } })
      map.addLayer({ id: 'cluster-count', type: 'symbol', source: 'nodes', filter: ['has', 'point_count'],
        layout: { 'text-field': ['get', 'point_count_abbreviated'], 'text-size': 13, 'text-font': ['Noto Sans Bold'] },
        paint: { 'text-color': '#3b2405' } })
      map.on('click', 'node', (e) => {
        const id = e.features?.[0]?.properties?.id
        if (id) nav(`/story/${id}`)
      })
      map.on('click', 'cluster', async (e) => {
        const f = e.features?.[0]
        if (!f) return
        const zoom = await (map.getSource('nodes') as GeoJSONSource).getClusterExpansionZoom(f.properties.cluster_id)
        map.easeTo({ center: (f.geometry as GeoJSON.Point).coordinates as [number, number], zoom })
      })
      const tip = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 10 })
      map.on('mouseenter', 'node', (e) => {
        map.getCanvas().style.cursor = 'pointer'
        const f = e.features?.[0]
        if (f) tip.setLngLat((f.geometry as GeoJSON.Point).coordinates as [number, number])
          .setHTML(`<b>${esc(f.properties.title)}</b>${f.properties.place ? `<br><span style="font-size:12px">${esc(f.properties.place)}</span>` : ''}`).addTo(map)
      })
      map.on('mouseleave', 'node', () => { map.getCanvas().style.cursor = ''; tip.remove() })
      map.on('mouseenter', 'cluster', () => { map.getCanvas().style.cursor = 'pointer' })
      map.on('mouseleave', 'cluster', () => { map.getCanvas().style.cursor = '' })
    }
    if (map.isStyleLoaded()) add(); else map.once('load', add)
  }, [nodes, places, nav])

  // selected story
  useEffect(() => {
    if (!nodeId) { setStory(null); mapRef.current?.flyTo({ center: AHSA_CENTER, zoom: 10.3, pitch: 35, duration: 1200 }); return }
    api<PublicNode>(`/public/nodes/${nodeId}`).then((s) => {
      setStory(s)
      mapRef.current?.flyTo({ center: [s.lng, s.lat], zoom: 15.5, pitch: 60, bearing: 20, duration: 2600, essential: true })
    }).catch(() => setErr('الحكاية غير متاحة'))
  }, [nodeId])

  const recent = nodes?.features.slice(-6).reverse() ?? []

  return (
    <div className="map-shell">
      <div ref={box} className="map" role="region" aria-label="خريطة حكايات الأحساء" />
      <aside className="map-panel">
        {err && <div className="error">{err}</div>}
        {story ? <StoryView story={story} /> : (
          <>
            <h1 className="hero-title">سيرة هجر</h1>
            <p className="muted" style={{ marginTop: 4 }}>حكايات الأحساء كما يرويها كبار السن، مثبّتة على أماكنها ومراجَعة من المجتمع.</p>
            {stats && (
              <div className="kpis">
                <div className="kpi"><b>{stats.verified_nodes}</b><span>عقدة ثقافية موثّقة</span></div>
                <div className="kpi"><b>{stats.narrators}</b><span>راوٍ وراوية</span></div>
                <div className="kpi"><b>{stats.hours_recorded}</b><span>ساعة مسجّلة</span></div>
              </div>
            )}
            <div className="legend">
              <span><i className="dot" />حكاية موثّقة</span>
              <span><i className="diamond" />أحد مكوّنات موقع التراث العالمي (12)</span>
            </div>
            <h3 style={{ marginTop: 18 }}>أحدث الحكايات</h3>
            {recent.length === 0 && <p className="muted small">لا توجد حكايات منشورة بعد. كن أول سفير يوثّق حكاية جدّه.</p>}
            <ul className="list">
              {recent.map((f) => (
                <li key={f.properties.id}>
                  <Link to={`/story/${f.properties.id}`}><b>{f.properties.title}</b></Link>
                  <div className="small muted">{f.properties.place ?? ''}{f.properties.period ? ` · ${f.properties.period}` : ''}</div>
                </li>
              ))}
            </ul>
            {board.length > 0 && (
              <>
                <h3 style={{ marginTop: 18 }}>حرّاس التراث</h3>
                <ol className="small" style={{ paddingInlineStart: 20, margin: 0 }}>
                  {board.slice(0, 5).map((b: { name: string; points: number }, i: number) => <li key={i}>{b.name} — {b.points} نقطة</li>)}
                </ol>
              </>
            )}
            <p className="small" style={{ marginTop: 18 }}><Link to="/contribute">سجّل حكاية من أحد كبار عائلتك ←</Link></p>
          </>
        )}
      </aside>
    </div>
  )
}

function StoryView({ story }: { story: PublicNode }) {
  const audio = useRef<HTMLAudioElement>(null)
  const seek = (t: number) => { if (audio.current) { audio.current.currentTime = t; audio.current.play() } }
  return (
    <div className="stack">
      <Link to="/" className="small">→ كل الحكايات</Link>
      <h2 style={{ margin: 0 }}>{story.title}</h2>
      <div className="row">
        {story.place && <span className="chip">📍 {story.place.name_ar}</span>}
        {story.place?.unesco_component && <span className="badge unesco">تراث عالمي <bdi dir="ltr">{story.place.unesco_id}</bdi></span>}
        {story.period && <span className="chip">🕰 {story.period}</span>}
      </div>
      <div className="small muted">
        يرويها: {story.narrator.name}{story.narrator.birth_decade ? ` (من مواليد ${story.narrator.birth_decade}–${story.narrator.birth_decade + 9})` : ''}
      </div>
      {story.summary && <p style={{ margin: 0 }}>{story.summary}</p>}
      {story.audio_url && <audio ref={audio} controls src={story.audio_url} style={{ width: '100%' }} preload="none" />}
      {story.themes.length > 0 && <div>{story.themes.map((t) => <span key={t} className="chip">{t}</span>)}</div>}
      <div className="transcript">
        <h3>نص الحكاية</h3>
        {story.segments.map((s, i) => (
          <p key={i}>
            {story.audio_url
              ? <button className="btn btn-sm" style={{ padding: '0 6px', marginInlineEnd: 6 }} onClick={() => seek(s.start_s)} aria-label="استمع من هنا">▶ {fmtDuration(s.start_s)}</button>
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
    </div>
  )
}
