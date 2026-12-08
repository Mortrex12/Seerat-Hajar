import { StyleSheet } from 'react-native'

export const C = {
  palm: '#1f4d3a', palm2: '#2a6a50', gold: '#e9a83c', goldSoft: '#f6e3bd', sand: '#f7f2e8',
  ink: '#1d2320', ink2: '#4f5a54', ink3: '#7c867f', line: '#e4ddd0', bad: '#b3261e', ok: '#1e7d4f', warn: '#b36b00',
}

export const s = StyleSheet.create({
  screen: { flex: 1, backgroundColor: C.sand },
  pad: { padding: 18, gap: 14 },
  card: { backgroundColor: '#fff', borderRadius: 14, padding: 16, borderWidth: 1, borderColor: C.line, gap: 10 },
  h1: { fontSize: 24, fontWeight: '700', color: C.palm, textAlign: 'left' },
  h2: { fontSize: 18, fontWeight: '700', color: C.ink, textAlign: 'left' },
  p: { fontSize: 15, color: C.ink, lineHeight: 24, textAlign: 'left' },
  muted: { fontSize: 13, color: C.ink3, textAlign: 'left' },
  label: { fontSize: 14, color: C.ink2, marginBottom: 4, textAlign: 'left' },
  input: { borderWidth: 1, borderColor: C.line, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 10, fontSize: 16, backgroundColor: '#fff', textAlign: 'right' },
  btn: { backgroundColor: C.palm, borderRadius: 12, paddingVertical: 13, alignItems: 'center' },
  btnText: { color: '#fff', fontSize: 16, fontWeight: '700' },
  btnGhost: { borderWidth: 1, borderColor: C.line, borderRadius: 12, paddingVertical: 11, alignItems: 'center', backgroundColor: '#fff' },
  btnGhostText: { color: C.ink, fontSize: 15 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  error: { backgroundColor: '#fbeceb', color: C.bad, padding: 10, borderRadius: 10, textAlign: 'left' },
  note: { backgroundColor: C.goldSoft, color: '#5c3b0b', padding: 10, borderRadius: 10, textAlign: 'left' },
  badge: { paddingHorizontal: 10, paddingVertical: 2, borderRadius: 999, overflow: 'hidden', fontSize: 12, fontWeight: '600' },
})

/** In a forced-RTL layout React Native flips 'left' to the start edge, so textAlign 'left' reads right-aligned. */
