import { useEffect, useRef, useState } from 'react'

const MIME_CANDIDATES = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/webm', 'audio/ogg;codecs=opus']

export function extFor(mime: string) {
  if (mime.includes('mp4')) return 'm4a'
  if (mime.includes('ogg')) return 'ogg'
  return 'webm'
}

/** Browser microphone recorder (MediaRecorder). Mono, with the browser's own noise suppression OFF:
 *  we keep the elder's voice untouched and clean it server-side, where we control the filter. */
export function useRecorder() {
  const [state, setState] = useState<'idle' | 'recording' | 'done'>('idle')
  const [seconds, setSeconds] = useState(0)
  const [blob, setBlob] = useState<Blob | null>(null)
  const [error, setError] = useState('')
  const rec = useRef<MediaRecorder | null>(null)
  const chunks = useRef<Blob[]>([])
  const timer = useRef<number | undefined>(undefined)

  useEffect(() => () => { window.clearInterval(timer.current); rec.current?.stream.getTracks().forEach((t) => t.stop()) }, [])

  async function start() {
    setError('')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: true },
      })
      const mimeType = MIME_CANDIDATES.find((m) => MediaRecorder.isTypeSupported(m)) || ''
      const mr = new MediaRecorder(stream, mimeType ? { mimeType, audioBitsPerSecond: 64000 } : undefined)
      chunks.current = []
      mr.ondataavailable = (e) => e.data.size && chunks.current.push(e.data)
      mr.onstop = () => {
        setBlob(new Blob(chunks.current, { type: mr.mimeType }))
        stream.getTracks().forEach((t) => t.stop())
        setState('done')
      }
      mr.start(1000)
      rec.current = mr
      setSeconds(0)
      setBlob(null)
      setState('recording')
      timer.current = window.setInterval(() => setSeconds((s) => s + 1), 1000)
    } catch {
      setError('تعذّر الوصول إلى الميكروفون — اسمح للمتصفح باستخدامه')
    }
  }

  function stop() {
    window.clearInterval(timer.current)
    rec.current?.stop()
  }

  function reset() { setBlob(null); setState('idle'); setSeconds(0) }

  return { state, seconds, blob, error, start, stop, reset, mime: rec.current?.mimeType || '' }
}
