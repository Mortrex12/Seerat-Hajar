import { useEffect, useRef, useState } from 'react'

/** Draws the waveform; speech regions kept by the VAD are green, removed silence is grey and hatched.
 *  `progress` (0..1) animates the cut so the demo shows the audio being segmented. */
export function Waveform({ src, regions, progress = 1, onSeek }: {
  src: string | null; regions: [number, number][]; progress?: number; onSeek?: (t: number) => void
}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [peaks, setPeaks] = useState<{ min: Float32Array; max: Float32Array; duration: number } | null>(null)

  useEffect(() => {
    if (!src) return
    let alive = true
    ;(async () => {
      const buf = await (await fetch(src)).arrayBuffer()
      const ctx = new AudioContext()
      const audio = await ctx.decodeAudioData(buf)
      ctx.close()
      const data = audio.getChannelData(0)
      const n = 900
      const step = Math.max(1, Math.floor(data.length / n))
      const min = new Float32Array(n), max = new Float32Array(n)
      for (let i = 0; i < n; i++) {
        let lo = 1, hi = -1
        for (let j = i * step; j < Math.min((i + 1) * step, data.length); j++) { const v = data[j]; if (v < lo) lo = v; if (v > hi) hi = v }
        min[i] = lo; max[i] = hi
      }
      if (alive) setPeaks({ min, max, duration: audio.duration })
    })().catch(() => {})
    return () => { alive = false }
  }, [src])

  useEffect(() => {
    const c = canvas.current
    if (!c || !peaks) return
    const dpr = window.devicePixelRatio || 1
    const w = c.clientWidth, h = c.clientHeight
    c.width = w * dpr; c.height = h * dpr
    const g = c.getContext('2d')!
    g.scale(dpr, dpr)
    g.clearRect(0, 0, w, h)
    const n = peaks.min.length
    const mid = h / 2
    const inSpeech = (t: number) => regions.some(([a, b]) => t >= a && t <= b)
    const cut = progress * w
    // the waveform reads left-to-right in time even in an RTL page, like every audio editor
    for (let i = 0; i < n; i++) {
      const x = (i / n) * w
      const t = (i / n) * peaks.duration
      const speech = inSpeech(t)
      g.fillStyle = x > cut ? '#9aa59f' : speech ? '#1f7a52' : '#d4d0c6'
      const top = mid - peaks.max[i] * mid * 0.95
      const bot = mid - peaks.min[i] * mid * 0.95
      g.fillRect(x, top, Math.max(1, w / n - 0.4), Math.max(1, bot - top))
    }
    if (progress >= 1) {
      g.strokeStyle = 'rgb(179 38 30 / 25%)'
      g.lineWidth = 1
      for (let i = 0; i < n; i++) {
        const t = (i / n) * peaks.duration
        if (!inSpeech(t) && i % 6 === 0) { const x = (i / n) * w; g.beginPath(); g.moveTo(x, h - 6); g.lineTo(x + 5, h - 1); g.stroke() }
      }
    }
  }, [peaks, regions, progress])

  return (
    <canvas ref={canvas} className="wave" dir="ltr" aria-label="الموجة الصوتية ومقاطع الكلام"
      onClick={(e) => {
        if (!peaks || !onSeek) return
        const r = (e.target as HTMLCanvasElement).getBoundingClientRect()
        onSeek(((e.clientX - r.left) / r.width) * peaks.duration)
      }} />
  )
}
