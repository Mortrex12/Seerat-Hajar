import { useEffect, useState } from 'react'
import { Pressable, ScrollView, Switch, Text, TextInput, View } from 'react-native'
import { router, useLocalSearchParams } from 'expo-router'
import { RecordingPresets, requestRecordingPermissionsAsync, setAudioModeAsync, useAudioRecorder, useAudioRecorderState } from 'expo-audio'
import { api } from '../../lib/api'
import { C, s } from '../../theme'

interface Form { version: string; text_ar: string; scopes: Record<string, string> }
const SCOPES = ['allow_public_text', 'allow_public_audio', 'allow_public_name', 'allow_model_training'] as const

export default function ConsentScreen() {
  const { id } = useLocalSearchParams<{ id: string }>()
  const [form, setForm] = useState<Form | null>(null)
  const [scopes, setScopes] = useState<Record<string, boolean>>({ allow_public_text: true, allow_public_audio: false, allow_public_name: false, allow_model_training: true })
  const [witness, setWitness] = useState('')
  const [relation, setRelation] = useState('')
  const [readAloud, setReadAloud] = useState(false)
  const [spoken, setSpoken] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const recorder = useAudioRecorder(RecordingPresets.HIGH_QUALITY)
  const state = useAudioRecorderState(recorder)

  useEffect(() => { api<Form>('/narrators/consent-form').then(setForm).catch((e) => setErr(e.message)) }, [])

  const toggleRec = async () => {
    if (state.isRecording) { await recorder.stop(); setSpoken(recorder.uri); return }
    const perm = await requestRecordingPermissionsAsync()
    if (!perm.granted) { setErr('يلزم السماح باستخدام الميكروفون'); return }
    await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true })
    await recorder.prepareToRecordAsync()
    recorder.record()
  }

  const save = async () => {
    setErr('')
    const fd = new FormData()
    fd.append('witness_name', witness)
    fd.append('witness_relation', relation)
    fd.append('confirm_read_aloud', String(readAloud))
    fd.append('allow_archive', 'true')
    SCOPES.forEach((k) => fd.append(k, String(scopes[k])))
    // React Native FormData accepts { uri, name, type } for files
    if (spoken) fd.append('spoken_consent', { uri: spoken, name: 'consent.m4a', type: 'audio/mp4' } as unknown as Blob)
    try {
      await api(`/narrators/${id}/consents`, { form: fd })
      router.replace(`/record/${id}`)
    } catch (e) { setErr((e as Error).message) }
  }

  if (!form) return <View style={s.screen}><Text style={[s.muted, { padding: 18 }]}>{err || 'جارٍ التحميل…'}</Text></View>
  return (
    <ScrollView style={s.screen} contentContainerStyle={s.pad}>
      <Text style={s.note}>اقرأ هذا النص بصوت مسموع على الراوي بحضور أحد أفراد العائلة:</Text>
      <View style={[s.card, { borderRightWidth: 4, borderRightColor: C.gold }]}><Text style={[s.p, { fontSize: 18, lineHeight: 30 }]}>{form.text_ar}</Text></View>
      <View style={s.card}>
        <Text style={s.h2}>ما الذي يوافق عليه الراوي؟</Text>
        <View style={s.row}><Switch value disabled /><Text style={[s.p, { flex: 1 }]}>{form.scopes.allow_archive}</Text></View>
        {SCOPES.map((k) => (
          <View key={k} style={s.row}>
            <Switch value={scopes[k]} onValueChange={(v) => setScopes({ ...scopes, [k]: v })} trackColor={{ true: C.palm2 }} />
            <Text style={[s.p, { flex: 1 }]}>{form.scopes[k]}</Text>
          </View>
        ))}
      </View>
      <View style={s.card}>
        <View><Text style={s.label}>اسم الشاهد من العائلة</Text><TextInput style={s.input} value={witness} onChangeText={setWitness} /></View>
        <View><Text style={s.label}>صلته بالراوي</Text><TextInput style={s.input} value={relation} onChangeText={setRelation} /></View>
        <Pressable style={s.btnGhost} onPress={toggleRec}>
          <Text style={[s.btnGhostText, state.isRecording && { color: C.bad }]}>
            {state.isRecording ? `■ إيقاف (${Math.round(state.durationMillis / 1000)} ث)` : spoken ? '✓ سُجّلت الموافقة الصوتية — إعادة' : '● تسجيل موافقة صوتية: «أنا موافق»'}
          </Text>
        </Pressable>
        <View style={s.row}><Switch value={readAloud} onValueChange={setReadAloud} trackColor={{ true: C.palm2 }} /><Text style={[s.p, { flex: 1 }]}>قرأتُ النص على الراوي بحضور الشاهد، ووافق.</Text></View>
        {!!err && <Text style={s.error}>{err}</Text>}
        <Pressable style={[s.btn, (!readAloud || witness.trim().length < 2) && { opacity: 0.5 }]} disabled={!readAloud || witness.trim().length < 2} onPress={save}>
          <Text style={s.btnText}>حفظ الموافقة والمتابعة</Text>
        </Pressable>
      </View>
    </ScrollView>
  )
}
