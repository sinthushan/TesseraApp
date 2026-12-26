import { createContext, useContext } from 'react'

export interface Me {
  id: string
  email: string
  display_name: string
  role: 'member' | 'company_admin'
  status: 'pending' | 'active' | 'deactivated'
  csrf_token: string
  company: { name: string; slug: string; subscription_status: string }
}

export interface AuthState {
  me: Me | null
  loading: boolean
  refresh: () => Promise<void>
  logout: () => Promise<void>
}

export const AuthContext = createContext<AuthState | null>(null)

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>')
  return ctx
}
