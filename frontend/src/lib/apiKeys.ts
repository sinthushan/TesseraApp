/** API keys and requests for them (backend: app/api_access/routes.py). */
import type { TeamRef } from './tickets'

export type KeyState = 'needs_secret' | 'active' | 'revoked'

interface PersonRef { id: string; display_name: string; email: string }

export interface ApiKeyInfo {
  id: string
  name: string
  team: TeamRef
  state: KeyState
  prefix: string | null
  created_at: string
  secret_created_at: string | null
  secret_created_by: PersonRef | null
  last_used_at: string | null
  revoked_at: string | null
  revoked_by: PersonRef | null
}

export interface ApiAccessRequestInfo {
  id: string
  name: string
  reason: string
  team: TeamRef
  status: 'pending' | 'approved' | 'rejected'
  requested_at: string
  requested_by: PersonRef | null
  decided_at: string | null
}

export const KEY_STATES: Record<KeyState, { label: string; color: string }> = {
  needs_secret: { label: 'Needs a secret', color: 'orange' },
  active: { label: 'Active', color: 'green' },
  revoked: { label: 'Revoked', color: 'gray' },
}

export const PRICE_PER_KEY = '$50'
