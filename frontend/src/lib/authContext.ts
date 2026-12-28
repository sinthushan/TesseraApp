import { createContext, useContext } from 'react'

export interface Me {
  id: string
  email: string
  display_name: string
  role: 'member' | 'company_admin'
  status: 'pending' | 'active' | 'deactivated'
  csrf_token: string
  company: {
    name: string
    slug: string
    subscription_status: string
    /** A free pilot: its last day (YYYY-MM-DD), and whether it has ended. */
    pilot: { last_day: string; ended: boolean } | null
  }
}

/** "April 30, 2027" from a YYYY-MM-DD date. */
export function longDate(day: string): string {
  return new Date(`${day}T12:00`).toLocaleDateString(undefined, { month: 'long', day: 'numeric', year: 'numeric' })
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
