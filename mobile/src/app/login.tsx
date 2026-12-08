import { useState } from 'react'
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, Switch, Text, TextInput, View } from 'react-native'
import { useAuth } from '../lib/auth'
import { C, s } from '../theme'

export default function Login() {
  const { login, register } = useAuth()
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [f, setF] = useState({ name: '', email: '', password: '', is_minor: false, guardian_name: '' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async () => {
    setErr(''); setBusy(true)
    try {
      if (mode === 'login') await login(f.email.trim(), f.password)
      else await register({ name: f.name, email: f.email.trim(), password: f.password, is_minor: f.is_minor, guardian_name: f.guardian_name || undefined })
    } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }

  return (
    <KeyboardAvoidingView style={s.screen} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      <ScrollView contentContainerStyle={s.pad}>
        <Text style={s.h1}>{mode === 'login' ? 'أهلاً بسفير التراث' : 'انضم سفيراً للتراث'}</Text>
        <Text style={s.muted}>سجّل حكايات أجدادك عن الأحساء. الراوي لا يحتاج حساباً ولا تطبيقاً، يكفي أن يتحدث.</Text>
        <View style={s.card}>
          {mode === 'register' && (
            <View><Text style={s.label}>الاسم</Text><TextInput style={s.input} value={f.name} onChangeText={(name) => setF({ ...f, name })} /></View>
          )}
          <View><Text style={s.label}>البريد الإلكتروني</Text>
            <TextInput style={s.input} value={f.email} onChangeText={(email) => setF({ ...f, email })} autoCapitalize="none" keyboardType="email-address" autoComplete="email" /></View>
          <View><Text style={s.label}>كلمة المرور</Text>
            <TextInput style={s.input} value={f.password} onChangeText={(password) => setF({ ...f, password })} secureTextEntry autoComplete={mode === 'login' ? 'current-password' : 'new-password'} /></View>
          {mode === 'register' && (
            <>
              <View style={s.row}><Switch value={f.is_minor} onValueChange={(is_minor) => setF({ ...f, is_minor })} trackColor={{ true: C.palm2 }} /><Text style={s.p}>عمري أقل من 18 سنة</Text></View>
              {f.is_minor && <View><Text style={s.label}>اسم ولي الأمر الموافق</Text><TextInput style={s.input} value={f.guardian_name} onChangeText={(guardian_name) => setF({ ...f, guardian_name })} /></View>}
            </>
          )}
          {!!err && <Text style={s.error}>{err}</Text>}
          <Pressable style={[s.btn, busy && { opacity: 0.6 }]} onPress={submit} disabled={busy} accessibilityRole="button">
            <Text style={s.btnText}>{mode === 'login' ? 'دخول' : 'إنشاء الحساب'}</Text>
          </Pressable>
          <Pressable style={s.btnGhost} onPress={() => { setMode(mode === 'login' ? 'register' : 'login'); setErr('') }}>
            <Text style={s.btnGhostText}>{mode === 'login' ? 'ليس لدي حساب' : 'لدي حساب'}</Text>
          </Pressable>
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  )
}
