export type Role = 'ambassador' | 'reviewer' | 'admin'
export interface User { id: number; name: string; role: Role; points: number; email?: string }
export interface Place {
  id: number; slug: string; name_ar: string; name_en: string; kind: string; lat: number; lng: number
  aliases: string[]; unesco_component: boolean; unesco_id: string | null; coord_precision: string
  description_ar: string | null
}
export interface NodeBrief {
  id: number; recording_id: number; title: string; summary: string | null; status: string; approvals: number
  lat: number | null; lng: number | null; place_confirmed: boolean
  place: { id: number; slug: string; name_ar: string } | null
  period_label: string | null; year_from: number | null; year_to: number | null; themes: string[]
  created_at: string; verified_at: string | null
}
export interface Segment { id: number; idx: number; start_s: number; end_s: number; text_asr: string; text_corrected: string | null; text: string; avg_logprob: number | null }
export interface Entity { id: number; kind: string; text: string; note: string | null; source: string; confidence: number; accepted: boolean | null; place: { slug: string; name_ar: string } | null }
export interface StageEntry { stage: string; seconds: number; info?: Record<string, unknown> }
export interface Consent {
  id: number; allow_public_text: boolean; allow_public_audio: boolean; allow_public_name: boolean
  allow_model_training: boolean; witness_name: string; active: boolean; signed_at: string
}
export interface Recording {
  id: number; title: string | null; status: string; stage: string | null; error: string | null
  duration_s: number | null; speech_s: number | null; asr_model: string | null; recorded_at: string | null
  created_at: string; collector_id: number; narrator: { id: number; display_name: string }; node: NodeBrief | null
  stage_log?: StageEntry[]; segments?: Segment[]; entities?: Entity[]; consent?: Consent
  reviews?: { reviewer_id: number; decision: string; comment: string | null; created_at: string }[]
}
export interface Narrator {
  id: number; display_name: string; birth_year: number | null; relation_to_collector: string | null
  hometown: Place | null; active_consent: Consent | null
}

const TOKEN_KEY = 'sh_token'
export const getToken = () => localStorage.getItem(TOKEN_KEY)
export const setToken = (t: string | null) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY))

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) { super(message); this.status = status }
}

export async function api<T = unknown>(path: string, opts: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers = new Headers(opts.headers)
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  let body = opts.body
  if (opts.json !== undefined) {
    headers.set('Content-Type', 'application/json')
    body = JSON.stringify(opts.json)
  }
  const res = await fetch(`/api${path}`, { ...opts, headers, body })
  if (!res.ok) {
    let msg = res.statusText
    try {
      const j = await res.json()
      msg = typeof j.detail === 'string' ? j.detail : Array.isArray(j.detail) ? j.detail.map((d: { msg: string }) => d.msg).join('، ') : msg
    } catch { /* not json */ }
    throw new ApiError(res.status, msg)
  }
  const ct = res.headers.get('content-type') || ''
  return (ct.includes('json') ? res.json() : res.text()) as Promise<T>
}

/** Fetch audio with the auth header and return an object URL for <audio>. */
export async function audioUrl(recId: number, range?: { start: number; end: number }): Promise<string> {
  const q = range ? `?start=${range.start}&end=${range.end}` : ''
  const token = getToken()
  const res = await fetch(`/api/recordings/${recId}/audio${q}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
  if (!res.ok) throw new ApiError(res.status, 'تعذّر تحميل الصوت')
  return URL.createObjectURL(await res.blob())
}

export const fmtDuration = (s: number | null | undefined) => {
  if (s == null) return '—'
  const m = Math.floor(s / 60), sec = Math.round(s % 60)
  return `${m}:${String(sec).padStart(2, '0')}`
}

export const STATUS_AR: Record<string, string> = {
  uploaded: 'في الانتظار', processing: 'قيد المعالجة', transcribed: 'تم التفريغ', failed: 'تعذّرت المعالجة',
  withdrawn: 'مسحوبة', draft: 'مسودة', in_review: 'قيد المراجعة', verified: 'موثّقة', rejected: 'مرفوضة',
}
export const STAGE_AR: Record<string, string> = {
  queued: 'في الطابور', clean: 'عزل الضوضاء', vad: 'تقطيع الكلام وحذف الصمت', asr: 'التفريغ الصوتي',
  understand: 'استخراج الأماكن والمفردات', done: 'اكتمل',
}
