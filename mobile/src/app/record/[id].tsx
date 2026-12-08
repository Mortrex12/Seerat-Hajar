import { useEffect, useState } from 'react'
import { Pressable, ScrollView, Text, TextInput, View } from 'react-native'
import { router, useLocalSearchParams } from 'expo-router'
import * as Location from 'expo-location'
import {
  RecordingPresets, requestRecordingPermissionsAsync, setAudioModeAsync, useAudioRecorder, useAudioRecorderState,
  type RecordingOptions,
} from 'expo-audio'
import { api, type Narrator, type Prompt } from '../../lib/api'
import { enqueue, flushQueue } from '../../lib/queue'
import { C, s } from '../../theme'

// Speech, not music: mono AAC at 96 kbps keeps an hour around 43 MB while preserving the elder's voice.
const SPEECH: RecordingOptions = { ...RecordingPresets.HIGH_QUALITY, numberOfChannels: 1, bitRate: 96000, sampleRate: 44100 }

const fmt = (ms: number) => { const t = Math.floor(ms / 1000); return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, '0')}` }

export default function RecordScreen() {
  const { id } = useLocalSearchParams<{ id: string }>()
  const recorder = useAudioRecorder(SPEECH)
  const state = useAudioRecorderState(recorder, 250)
  const [narrator, setNarrator] = useState<Narrator | null>(null)
  const [prompts, setPrompts] = useState<Prompt[]>([])
  const [prompt, setPrompt] = useState<Prompt | null>(null)
  const [coords, setCoords] = useState<{ lat: number; lng: number } | null>(null)
  const [paused, setPaused] = useState(false)
  const [doneUri, setDoneUri] = useState<string | null>(null)
  const [duration, setDuration] = useState(0)
  const [title, setTitle] = useState('')
  const [err, setErr] = useState('')
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    api<Narrator[]>('/narrators').then((ns) => setNarrator(ns.find((n) => String(n.id) === id) ?? null)).catch(() => {})
    ;(async () => {
      let q = ''
      try {
        const perm = await Location.requestForegroundPermissionsAsync()
        if (perm.granted) {
          const pos = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced })
          setCoords({ lat: pos.coords.latitude, lng: pos.coords.longitude })
          q = `?lat=${pos.coords.latitude}&lng=${pos.coords.longitude}`
        }
      } catch { /* location is optional */ }
      api<Prompt[]>(`/prompts${q}`).then(setPrompts).catch(() => {})
    })()
  }, [id])

  const start = async () => {
    setErr('')
    const perm = await requestRecordingPermissionsAsync()
    if (!perm.granted) { setErr('يلزم السماح باستخدام الميكروفون'); return }
    await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true, shouldPlayInBackground: true })
    await recorder.prepareToRecordAsync()
    recorder.record()
    setPaused(false); setDoneUri(null)
  }
  const pauseResume = () => { if (paused) { recorder.record(); setPaused(false) } else { recorder.pause(); setPaused(true) } }
  const stop = async () => {
    setDuration(state.durationMillis)
    await recorder.stop()
    await setAudioModeAsync({ allowsRecording: false })
    setDoneUri(recorder.uri)
    setPaused(false)
  }

  const save = async () => {
    if (!doneUri || !narrator) return
    setSaving(true)
    try {
      enqueue(doneUri, {
        narratorId: narrator.id, narratorName: narrator.display_name, title: title || undefined, promptId: prompt?.id,
        lat: coords?.lat, lng: coords?.lng, recordedAt: new Date().toISOString(), durationS: duration / 1000,
      })
      flushQueue().catch(() => {}) // upload in the background; it stays queued if offline
      router.back()
    } catch (e) { setErr((e as Error).message); setSaving(false) }
  }

  const recording = state.isRecording || paused
  return (
    <ScrollView style={s.screen} contentContainerStyle={s.pad}>
      <Text style={s.h2}>حكاية {narrator?.display_name ?? ''}</Text>
      {!recording && !doneUri && (
        <View style={s.card}>
          <Text style={s.muted}>اختر سؤالاً تبدأ به. الأسئلة عن الأماكن القريبة منك تظهر أولاً.</Text>
          {prompts.map((p) => (
            <Pressable key={p.id} onPress={() => setPrompt(p)}
              style={{ backgroundColor: C.goldSoft, borderRadius: 10, padding: 12, borderWidth: 2, borderColor: prompt?.id === p.id ? '#8a4b1d' : 'transparent' }}>
              <Text style={s.p}>{p.text_ar}</Text>
              {p.place && <Text style={s.muted}>📍 {p.place.name_ar}</Text>}
            </Pressable>
          ))}
        </View>
      )}
      {recording && prompt && <View style={s.card}><Text style={[s.p, { fontSize: 18 }]}>{prompt.text_ar}</Text></View>}

      <View style={[s.card, { alignItems: 'center', paddingVertical: 28 }]}>
        <Text style={{ fontSize: 44, fontVariant: ['tabular-nums'], color: C.ink }}>{fmt(doneUri ? duration : state.durationMillis)}</Text>
        {!recording && !doneUri && (
          <Pressable onPress={start} accessibilityLabel="ابدأ التسجيل"
            style={{ width: 120, height: 120, borderRadius: 60, backgroundColor: C.bad, alignItems: 'center', justifyContent: 'center', marginTop: 12 }}>
            <Text style={{ color: '#fff', fontSize: 17, fontWeight: '700' }}>ابدأ</Text>
          </Pressable>
        )}
        {recording && (
          <View style={[s.row, { marginTop: 16 }]}>
            <Pressable style={[s.btnGhost, { paddingHorizontal: 22 }]} onPress={pauseResume}><Text style={s.btnGhostText}>{paused ? 'متابعة' : 'إيقاف مؤقت'}</Text></Pressable>
            <Pressable style={[s.btn, { paddingHorizontal: 28, backgroundColor: C.bad }]} onPress={stop}><Text style={s.btnText}>إنهاء</Text></Pressable>
          </View>
        )}
        <Text style={[s.muted, { marginTop: 14, textAlign: 'center' }]}>
          {recording ? 'لا تقاطع الراوي، واترك له وقتاً للتذكر. الصمت لا يضر، نحذفه لاحقاً.' : 'ضع الجوال قريباً من الراوي في مكان هادئ.'}
        </Text>
      </View>

      {doneUri && (
        <View style={s.card}>
          <View><Text style={s.label}>عنوان مقترح (اختياري)</Text><TextInput style={s.input} value={title} onChangeText={setTitle} placeholder="مثال: صرام النخل في الشعبة" /></View>
          <Pressable style={[s.btn, saving && { opacity: 0.6 }]} disabled={saving} onPress={save}><Text style={s.btnText}>حفظ ورفع الحكاية</Text></Pressable>
          <Pressable style={s.btnGhost} onPress={() => { setDoneUri(null); setDuration(0) }}><Text style={s.btnGhostText}>تجاهل وإعادة التسجيل</Text></Pressable>
          <Text style={s.muted}>تُحفظ على جوالك أولاً، وتُرفع مشفّرة فور توفر الإنترنت.</Text>
        </View>
      )}
      {!!err && <Text style={s.error}>{err}</Text>}
    </ScrollView>
  )
}
