import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { api, ApiError, setCsrfToken } from './api'
import { AuthContext, type Me } from './authContext'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null)
  const [loading, setLoading] = useState(true)

  const refresh = useCallback(async () => {
    try {
      const current = await api<Me>('/api/auth/me')
      setCsrfToken(current.csrf_token)
      setMe(current)
    } catch (err) {
      if (!(err instanceof ApiError) || err.status !== 401) console.error(err)
      setMe(null)
    } finally {
      setLoading(false)
    }
  }, [])

  const logout = useCallback(async () => {
    await api('/api/auth/logout', { method: 'POST' })
    setCsrfToken('')
    setMe(null)
  }, [])

  useEffect(() => {
    // Syncing with an external system (the server session): state is set after the fetch.
    // oxlint-disable-next-line react/set-state-in-effect
    void refresh()
  }, [refresh])

  return <AuthContext.Provider value={{ me, loading, refresh, logout }}>{children}</AuthContext.Provider>
}
