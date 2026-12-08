import { useEffect } from 'react'
import { I18nManager } from 'react-native'
import { Stack, router, useSegments } from 'expo-router'
import { StatusBar } from 'expo-status-bar'
import { AuthProvider, useAuth } from '../lib/auth'
import { C } from '../theme'

// Arabic-first app: lay everything out right-to-left.
I18nManager.allowRTL(true)
I18nManager.forceRTL(true)

function Gate() {
  const { user, ready } = useAuth()
  const segments = useSegments()
  useEffect(() => {
    if (!ready) return
    const onLogin = segments[0] === 'login'
    if (!user && !onLogin) router.replace('/login')
    if (user && onLogin) router.replace('/')
  }, [user, ready, segments])

  return (
    <Stack screenOptions={{
      headerStyle: { backgroundColor: C.palm }, headerTintColor: '#fff', headerTitleStyle: { fontWeight: '700' },
      contentStyle: { backgroundColor: C.sand },
    }}>
      <Stack.Screen name="index" options={{ title: 'سيرة هجر' }} />
      <Stack.Screen name="login" options={{ title: 'سفراء التراث', headerBackVisible: false }} />
      <Stack.Screen name="narrator/new" options={{ title: 'راوٍ جديد' }} />
      <Stack.Screen name="consent/[id]" options={{ title: 'موافقة الراوي' }} />
      <Stack.Screen name="record/[id]" options={{ title: 'تسجيل الحكاية' }} />
    </Stack>
  )
}

export default function RootLayout() {
  return (
    <AuthProvider>
      <StatusBar style="light" />
      <Gate />
    </AuthProvider>
  )
}
