import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Navigate, useLocation } from 'react-router-dom'
import { api, setUnauthorizedHandler, token, type LoginOut, type Me } from '@/lib/api'
import { setStoreOwner } from '@/services/mock/store'

interface AuthState {
  me: Me | null
  loading: boolean
  login: (email: string, password: string, tenantId?: string) => Promise<void>
  completeLogin: (out: LoginOut) => void
  logout: () => void
}
const AuthCtx = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const [me, setMe] = useState<Me | null>(null)
  const [loading, setLoading] = useState(() => !!token.get())

  // Dropping the query cache on every identity change means one user's data can never be shown to the next one.
  const logout = useCallback(() => {
    token.clear()
    setMe(null)
    qc.clear()
  }, [qc])

  useEffect(() => setUnauthorizedHandler(logout), [logout])

  useEffect(() => {
    if (!token.get()) return
    api.me().then((who) => { setStoreOwner(who.tenant.id, who.user.id); setMe(who) }).catch(() => token.clear()).finally(() => setLoading(false))
  }, [])

  const completeLogin = useCallback(({ token: t, ...who }: LoginOut) => {
    qc.clear()
    token.set(t)
    setStoreOwner(who.tenant.id, who.user.id)
    setMe(who)
  }, [qc])

  const login = useCallback(async (email: string, password: string, tenantId?: string) => {
    completeLogin(await api.login(email, password, tenantId))
  }, [completeLogin])

  return <AuthCtx.Provider value={{ me, loading, login, completeLogin, logout }}>{children}</AuthCtx.Provider>
}

export function useAuth() {
  const v = useContext(AuthCtx)
  if (!v) throw new Error('useAuth outside AuthProvider')
  return v
}

/** UI gating only; the server enforces every capability itself. */
export function useCan() {
  const { me } = useAuth()
  return (cap: string) => !!me?.capabilities?.includes(cap)
}

export function RequireAuth({ children }: { children: ReactNode }) {
  const { me, loading } = useAuth()
  const loc = useLocation()
  if (loading) return <div className="p-6 text-sm text-muted-foreground">Loading…</div>
  if (!me) return <Navigate to="/login" replace state={{ from: loc.pathname + loc.search }} />
  return <>{children}</>
}
