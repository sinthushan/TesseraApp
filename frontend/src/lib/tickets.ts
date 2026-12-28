// Shapes returned by /api/tickets* (backend: app/tickets/routes.py).
import type { FormField } from '../pages/team/types'
import type { Sla } from './sla'

export interface Person { id: string; display_name: string; email: string; active?: boolean }
export interface TeamRef { id: string; name: string; acronym: string }

export interface TicketSummary {
  code: string
  title: string
  status: string
  completed: boolean
  team: TeamRef
}

export interface TicketRow extends TicketSummary {
  type: string
  requester: Person
  requester_team: TeamRef | null
  assignee: Person | null
  created_at: string
  updated_at: string
  sla: Sla
}

export interface AttachmentInfo {
  id: string
  filename: string
  size: number
  content_type: string
  field_key: string | null
  comment_id: number | null
  /** Only clean files can be downloaded (see components/FileLink). */
  scan_status: 'pending' | 'clean' | 'infected' | 'unscannable'
}

export interface TimelineComment {
  kind: 'comment'
  id: number
  actor: Person | null
  body: string
  attachments: AttachmentInfo[]
  at: string
  via_api_key: { id: string; name: string } | null
}

export interface TimelineEvent {
  kind: 'created' | 'assigned' | 'status_changed' | 'linked' | 'unlinked' | 'sla_at_risk' | 'sla_breached'
  actor: Person | null
  data: Record<string, unknown>
  at: string
}

export interface Assignee extends Person { is_requester: boolean }

export interface TicketDetail extends Omit<TicketRow, 'type' | 'sla'> {
  access: 'full'
  type: { id: string; name: string }
  form: { version: number; fields: FormField[] }
  answers: Record<string, unknown>
  sla: Sla & { business_hours: number | null; clock_start: 'requested' | 'first_assigned' }
  first_assigned_at: string | null
  completed_at: string | null
  attachments: AttachmentInfo[]
  links: TicketSummary[]
  timeline: (TimelineComment | TimelineEvent)[]
  permissions: {
    can_act: boolean
    can_change_status: boolean
    can_send_back: boolean
    can_assign: boolean
    is_assignee: boolean
  }
  statuses: string[]
  assignees: Assignee[]
}

export interface TicketRestricted extends TicketSummary { access: 'summary' }

export type TicketPageData = TicketDetail | TicketRestricted

export interface DirectoryTeam extends TeamRef { ticket_types: number }

export function fileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function when(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}
