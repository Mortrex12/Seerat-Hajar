import * as SecureStore from 'expo-secure-store'

/** API origin. Set EXPO_PUBLIC_API_URL (e.g. https://api.seerat-hajar.sa) — on a phone in development use your PC's LAN IP. */
export const API_URL = (process.env.EXPO_PUBLIC_API_URL || 'http://10.0.2.2:8000').replace(/\/$/, '')

const TOKEN = 'sh_token'
let tokenCache: string | null = null

export async function getToken() {
  if (tokenCache === null) tokenCache = await SecureStore.getItemAsync(TOKEN)
  return tokenCache
}
export async function setToken(t: string | null) {
  tokenCache = t
  if (t) await SecureStore.setItemAsync(TOKEN, t)
  else await SecureStore.deleteItemAsync(TOKEN)
}

export class ApiError extends Error {
  status: number
  constructor(status: number, msg: string) { super(msg); this.status = status }
}

export async function api<T = unknown>(path: string, opts: { method?: string; json?: unknown; form?: FormData } = {}): Promise<T> {
  const headers: Record<string, string> = {}
  const token = await getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let body: BodyInit | undefined
  if (opts.json !== undefined) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(opts.json) }
  if (opts.form) body = opts.form
  let res: Response
  try {
    res = await fetch(`${API_URL}/api${path}`, { method: opts.method ?? (body ? 'POST' : 'GET'), headers, body })
  } catch {
    throw new ApiError(0, 'لا يوجد اتصال بالخادم')
  }
  if (!res.ok) {
    let msg = `خطأ ${res.status}`
    try { const j = await res.json(); if (typeof j.detail === 'string') msg = j.detail } catch { /* ignore */ }
    throw new ApiError(res.status, msg)
  }
  return res.json() as Promise<T>
}

export interface User { id: number; name: string; role: string; points: number }
export interface Consent { id: number; active: boolean; allow_public_text: boolean; allow_public_audio: boolean }
export interface Narrator { id: number; display_name: string; birth_year: number | null; relation_to_collector: string | null; active_consent: Consent | null }
export interface Prompt { id: number; theme: string; text_ar: string; place: { slug: string; name_ar: string } | null }
export interface Recording {
  id: number; title: string | null; status: string; stage: string | null; duration_s: number | null
  narrator: { id: number; display_name: string }; node: { id: number; title: string; status: string; approvals: number } | null
}

export const STATUS_AR: Record<string, string> = {
  uploaded: 'في الانتظار', processing: 'قيد المعالجة', transcribed: 'تم التفريغ', failed: 'تعذّرت المعالجة', withdrawn: 'مسحوبة',
  in_review: 'قيد المراجعة', verified: 'موثّقة', rejected: 'مرفوضة', pending: 'بانتظار الإنترنت',
}
