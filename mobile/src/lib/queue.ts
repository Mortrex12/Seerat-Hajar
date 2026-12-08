/**
 * Offline-first upload queue.
 *
 * Field recordings happen in farms and old houses with weak coverage. A finished recording is
 * moved into the app's document directory and listed in queue.json; uploads are retried until
 * the server accepts them, and only then is the local copy deleted. Nothing is lost if the app
 * is closed or the network drops mid-upload.
 */
import { Directory, File, Paths, UploadType } from 'expo-file-system'
import { API_URL, getToken } from './api'

export interface PendingItem {
  id: string
  narratorId: number
  narratorName: string
  fileUri: string
  title?: string
  promptId?: number
  lat?: number
  lng?: number
  recordedAt: string
  durationS: number
  attempts: number
  lastError?: string
}

const dir = new Directory(Paths.document, 'pending')
const index = new File(Paths.document, 'queue.json')

function ensure() {
  if (!dir.exists) dir.create({ intermediates: true, idempotent: true })
  if (!index.exists) { index.create({ intermediates: true }); index.writeSync('[]') }
}

export function listPending(): PendingItem[] {
  ensure()
  try { return JSON.parse(index.textSync() || '[]') } catch { return [] }
}

function save(items: PendingItem[]) {
  ensure()
  index.writeSync(JSON.stringify(items))
}

/** Move the recorder's temp file into durable storage and enqueue it. */
export function enqueue(tempUri: string, meta: Omit<PendingItem, 'id' | 'fileUri' | 'attempts'>): PendingItem {
  ensure()
  const id = `${Date.now()}`
  const src = new File(tempUri)
  const dest = new File(dir, `${id}.${src.extension.replace('.', '') || 'm4a'}`)
  src.moveSync(dest)
  const item: PendingItem = { ...meta, id, fileUri: dest.uri, attempts: 0 }
  save([...listPending(), item])
  return item
}

export function removePending(id: string) {
  const items = listPending()
  const it = items.find((i) => i.id === id)
  if (it) { const f = new File(it.fileUri); if (f.exists) f.delete() }
  save(items.filter((i) => i.id !== id))
}

/** Try to upload every pending item. Returns how many were accepted by the server. */
export async function flushQueue(onProgress?: (id: string, fraction: number) => void): Promise<number> {
  const token = await getToken()
  if (!token) return 0
  let ok = 0
  for (const item of listPending()) {
    const f = new File(item.fileUri)
    if (!f.exists) { save(listPending().filter((i) => i.id !== item.id)); continue }
    const parameters: Record<string, string> = { narrator_id: String(item.narratorId), recorded_at: item.recordedAt }
    if (item.title) parameters.title = item.title
    if (item.promptId) parameters.prompt_id = String(item.promptId)
    if (item.lat != null && item.lng != null) { parameters.lat = String(item.lat); parameters.lng = String(item.lng) }
    try {
      const res = await f.upload(`${API_URL}/api/recordings`, {
        httpMethod: 'POST', uploadType: UploadType.MULTIPART, fieldName: 'file', mimeType: 'audio/mp4',
        headers: { Authorization: `Bearer ${token}` }, parameters, sessionType: 'background',
        onProgress: ({ bytesSent, totalBytes }) => onProgress?.(item.id, totalBytes ? bytesSent / totalBytes : 0),
      })
      if (res.status >= 200 && res.status < 300) {
        removePending(item.id)
        ok++
      } else {
        let detail = `خطأ ${res.status}`
        try { detail = JSON.parse(res.body).detail ?? detail } catch { /* ignore */ }
        markFailed(item.id, detail)
      }
    } catch (e) {
      markFailed(item.id, (e as Error).message || 'لا يوجد اتصال')
    }
  }
  return ok
}

function markFailed(id: string, err: string) {
  save(listPending().map((i) => (i.id === id ? { ...i, attempts: i.attempts + 1, lastError: err } : i)))
}
