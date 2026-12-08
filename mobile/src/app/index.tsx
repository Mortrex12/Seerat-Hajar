import { useCallback, useState } from 'react'
import { Pressable, RefreshControl, ScrollView, Text, View } from 'react-native'
import { Link, router, useFocusEffect } from 'expo-router'
import { api, STATUS_AR, type Narrator, type Recording } from '../lib/api'
import { useAuth } from '../lib/auth'
import { flushQueue, listPending, removePending, type PendingItem } from '../lib/queue'
import { C, s } from '../theme'

export default function Home() {
  const { user, logout, refresh } = useAuth()
  const [narrators, setNarrators] = useState<Narrator[]>([])
  const [recs, setRecs] = useState<Recording[]>([])
  const [pending, setPending] = useState<PendingItem[]>([])
  const [progress, setProgress] = useState<Record<string, number>>({})
  const [loading, setLoading] = useState(false)
  const [offline, setOffline] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setPending(listPending())
    try {
      if (listPending().length) {
        await flushQueue((id, f) => setProgress((p) => ({ ...p, [id]: f })))
        setPending(listPending())
      }
      const [n, r] = await Promise.all([api<Narrator[]>('/narrators'), api<Recording[]>('/recordings?mine=true')])
      setNarrators(n); setRecs(r); setOffline(false)
      refresh()
    } catch { setOffline(true) } finally { setLoading(false) }
  }, [refresh])

  useFocusEffect(useCallback(() => { load() }, [load]))

  const start = (n: Narrator) => router.push(n.active_consent ? `/record/${n.id}` : `/consent/${n.id}`)

  return (
    <ScrollView style={s.screen} contentContainerStyle={s.pad} refreshControl={<RefreshControl refreshing={loading} onRefresh={load} />}>
      <View style={[s.card, { backgroundColor: C.palm, borderColor: C.palm }]}>
        <Text style={[s.h2, { color: '#fff' }]}>أهلاً {user?.name}</Text>
        <Text style={{ color: C.goldSoft, fontSize: 15, textAlign: 'left' }}>★ {user?.points ?? 0} نقطة حارس التراث</Text>
      </View>
      {offline && <Text style={s.note}>لا يوجد اتصال الآن. يمكنك التسجيل، وسيُرفع تلقائياً عند عودة الإنترنت.</Text>}

      {pending.length > 0 && (
        <View style={s.card}>
          <Text style={s.h2}>بانتظار الرفع ({pending.length})</Text>
          {pending.map((p) => (
            <View key={p.id} style={[s.row, { justifyContent: 'space-between' }]}>
              <View style={{ flex: 1 }}>
                <Text style={s.p}>{p.title || `حكاية ${p.narratorName}`}</Text>
                <Text style={s.muted}>
                  {Math.round(p.durationS / 60)} د · {progress[p.id] != null ? `${Math.round(progress[p.id] * 100)}%` : p.lastError ? `فشل: ${p.lastError}` : 'محفوظة على الجوال'}
                </Text>
              </View>
              <Pressable onPress={() => { removePending(p.id); setPending(listPending()) }}><Text style={{ color: C.bad }}>حذف</Text></Pressable>
            </View>
          ))}
          <Pressable style={s.btnGhost} onPress={load}><Text style={s.btnGhostText}>إعادة المحاولة الآن</Text></Pressable>
        </View>
      )}

      <View style={s.card}>
        <Text style={s.h2}>سجّل حكاية</Text>
        <Text style={s.muted}>اختر الراوي. إن كانت أول مرة، نأخذ موافقته أولاً.</Text>
        {narrators.map((n) => (
          <Pressable key={n.id} onPress={() => start(n)} style={[s.row, { paddingVertical: 8, borderBottomWidth: 1, borderColor: C.line }]}>
            <View style={{ flex: 1 }}>
              <Text style={s.p}>{n.display_name}</Text>
              <Text style={s.muted}>{n.relation_to_collector}{n.birth_year ? ` · ${n.birth_year}` : ''} · {n.active_consent ? 'الموافقة سارية' : 'يحتاج موافقة'}</Text>
            </View>
            <Text style={{ color: C.palm2, fontWeight: '700' }}>تسجيل ←</Text>
          </Pressable>
        ))}
        <Link href="/narrator/new" asChild>
          <Pressable style={s.btn}><Text style={s.btnText}>+ إضافة راوٍ</Text></Pressable>
        </Link>
      </View>

      <View style={s.card}>
        <Text style={s.h2}>حكاياتي</Text>
        {recs.length === 0 && <Text style={s.muted}>لا توجد حكايات مرفوعة بعد.</Text>}
        {recs.map((r) => (
          <View key={r.id} style={{ paddingVertical: 8, borderBottomWidth: 1, borderColor: C.line }}>
            <Text style={s.p}>{r.node?.title || r.title || `تسجيل ${r.id}`}</Text>
            <Text style={s.muted}>
              {r.narrator.display_name} · {STATUS_AR[r.status] ?? r.status}
              {r.node ? ` · ${STATUS_AR[r.node.status] ?? r.node.status} (${r.node.approvals}/2)` : ''}
            </Text>
          </View>
        ))}
      </View>

      <Text style={[s.muted, { textAlign: 'center' }]}>المراجعة وتصحيح النصوص متاحة من موقع «سيرة هجر» على الويب.</Text>
      <Pressable style={s.btnGhost} onPress={logout}><Text style={s.btnGhostText}>تسجيل الخروج</Text></Pressable>
    </ScrollView>
  )
}
