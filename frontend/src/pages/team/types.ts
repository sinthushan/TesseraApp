// Shapes returned by /api/teams/* (backend: app/teams/routes.py).
import { useOutletContext } from 'react-router-dom'

export interface Team {
  id: string
  name: string
  acronym: string
  my_role: 'team_admin' | 'member' | null
  can_manage: boolean
}

export interface Member {
  user_id: string
  display_name: string
  email: string
  role: 'team_admin' | 'member'
}

export interface PersonResult {
  id: string
  display_name: string
  email: string
}

export interface Status {
  id: number
  name: string
  is_done: boolean
  is_protected: boolean
}

export interface StatusList {
  source: 'team' | 'company'
  editable: boolean
  statuses: Status[]
}

export type FieldType =
  | 'short_text' | 'long_text' | 'dropdown' | 'checkboxes' | 'number' | 'date' | 'yes_no' | 'file'

export interface FormField {
  key: string
  label: string
  type: FieldType
  required: boolean
  help_text: string
  options?: string[]
  max_length?: number
  min?: number | null
  max?: number | null
  integer?: boolean
  max_files?: number
  max_size_mb?: number
}

export type ClockStart = 'requested' | 'first_assigned'

export interface TicketTypeSummary {
  id: string
  name: string
  description: string
  sla_business_hours: number | null
  sla_clock_start: ClockStart
  form_version: number
  archived: boolean
}

export interface TicketType extends TicketTypeSummary {
  fields: FormField[]
}

export interface TeamOutlet {
  team: Team
}

/** The team loaded by TeamSpaceLayout, for its child pages. */
export function useTeam(): Team {
  return useOutletContext<TeamOutlet>().team
}

export const FIELD_TYPE_LABELS: Record<FieldType, string> = {
  short_text: 'Short text',
  long_text: 'Long text',
  dropdown: 'Dropdown (pick one)',
  checkboxes: 'Checkboxes (pick any)',
  number: 'Number',
  date: 'Date',
  yes_no: 'Yes / no',
  file: 'File upload',
}

export function slaText(t: Pick<TicketTypeSummary, 'sla_business_hours' | 'sla_clock_start'>): string {
  if (!t.sla_business_hours) return 'No SLA'
  const start = t.sla_clock_start === 'requested' ? 'from request' : 'from first assignment'
  return `${t.sla_business_hours} business hours, ${start}`
}
