import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, getToken, setToken, type User } from './api'

interface AuthState {
  user: User | null
  ready: boolean
  login: (email: string, password: string) => Promise<void>
  register: (d: { name: string; email: string; password: string; is_minor: boolean; guardian_name?: string }) => Promise<void>
  logout: () => Promise<void>
  refresh: () => Promise<void>
}

const Ctx = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [ready, setReady] = useState(false)

  const refresh = useCallback(async () => {
    if (!(await getToken())) { setUser(null); setReady(true); return }
    try { setUser(await api<User>('/auth/me')) } catch (e) {
      // keep the session when offline; drop it only if the server rejected the token
      if ((e as { status?: number }).status === 401) { await setToken(null); setUser(null) }
    }
    setReady(true)
  }, [])
  useEffect(() => { refresh() }, [refresh])

  const login = async (email: string, password: string) => {
    const r = await api<{ token: string; user: User }>('/auth/login', { json: { email, password } })
    await setToken(r.token); setUser(r.user)
  }
  const register: AuthState['register'] = async (d) => {
    const r = await api<{ token: string; user: User }>('/auth/register', { json: d })
    await setToken(r.token); setUser(r.user)
  }
  const logout = async () => { await setToken(null); setUser(null) }
  return <Ctx.Provider value={{ user, ready, login, register, logout, refresh }}>{children}</Ctx.Provider>
}

export function useAuth() {
  const v = useContext(Ctx)
  if (!v) throw new Error('useAuth outside provider')
  return v
}
