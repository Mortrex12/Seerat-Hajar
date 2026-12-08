import { useState } from 'react'
import { Pressable, ScrollView, Text, TextInput, View } from 'react-native'
import { router } from 'expo-router'
import { api, type Narrator } from '../../lib/api'
import { C, s } from '../../theme'

const RELATIONS = ['جد', 'جدة', 'أب', 'أم', 'عم', 'عمة', 'خال', 'خالة', 'جار', 'آخر']

export default function NewNarrator() {
  const [name, setName] = useState('')
  const [birth, setBirth] = useState('')
  const [rel, setRel] = useState('جد')
  const [err, setErr] = useState('')

  const save = async () => {
    setErr('')
    try {
      const n = await api<Narrator>('/narrators', { json: { display_name: name, birth_year: birth ? Number(birth) : null, relation_to_collector: rel } })
      router.replace(`/consent/${n.id}`)
    } catch (e) { setErr((e as Error).message) }
  }

  return (
    <ScrollView style={s.screen} contentContainerStyle={s.pad}>
      <View style={s.card}>
        <View><Text style={s.label}>اسم الراوي (كما تحب العائلة أن يُذكر)</Text><TextInput style={s.input} value={name} onChangeText={setName} /></View>
        <View><Text style={s.label}>سنة الميلاد (تقريباً)</Text><TextInput style={s.input} value={birth} onChangeText={setBirth} keyboardType="number-pad" maxLength={4} /></View>
        <Text style={s.label}>صلته بك</Text>
        <View style={[s.row, { flexWrap: 'wrap' }]}>
          {RELATIONS.map((r) => (
            <Pressable key={r} onPress={() => setRel(r)} style={{ paddingHorizontal: 14, paddingVertical: 7, borderRadius: 999, borderWidth: 1, borderColor: rel === r ? C.palm : C.line, backgroundColor: rel === r ? C.palm : '#fff' }}>
              <Text style={{ color: rel === r ? '#fff' : C.ink }}>{r}</Text>
            </Pressable>
          ))}
        </View>
        {!!err && <Text style={s.error}>{err}</Text>}
        <Pressable style={[s.btn, name.trim().length < 2 && { opacity: 0.5 }]} disabled={name.trim().length < 2} onPress={save}><Text style={s.btnText}>متابعة إلى الموافقة</Text></Pressable>
      </View>
    </ScrollView>
  )
}
