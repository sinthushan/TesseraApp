/** Where a ticket's SLA clock stands (backend: app/sla/clock.py, SlaResult). */

export type SlaState =
  | 'none' | 'not_started' | 'on_track' | 'at_risk' | 'breached' | 'paused' | 'met' | 'missed'

export interface Sla {
  state: SlaState
  target_seconds: number | null
  elapsed_seconds: number
  remaining_seconds: number | null
  due_at: string | null
  paused: boolean
  started_at: string | null
}

export const SLA_LABELS: Record<SlaState, string> = {
  none: 'No SLA',
  not_started: 'Not started',
  on_track: 'On track',
  at_risk: 'At risk',
  breached: 'Breached',
  paused: 'Paused',
  met: 'Met',
  missed: 'Missed',
}

export const SLA_COLORS: Record<SlaState, string> = {
  none: 'gray',
  not_started: 'gray',
  on_track: 'teal',
  at_risk: 'orange',
  breached: 'red',
  paused: 'gray',
  met: 'green',
  missed: 'red',
}

/** States a team queue can be filtered by (GET /api/tickets?sla=). */
export const SLA_FILTERS: SlaState[] = ['on_track', 'at_risk', 'breached', 'paused', 'not_started']

/** Business time as "9h 30m", "45m" or "2h". */
export function duration(seconds: number): string {
  const minutes = Math.floor(Math.max(seconds, 0) / 60)
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  return [h ? `${h}h` : '', m ? `${m}m` : ''].filter(Boolean).join(' ') || '0m'
}

/** "Wed 11:30", or "Jan 6, 11:30" when it's more than a week away. */
export function dueText(iso: string): string {
  const due = new Date(iso)
  const soon = due.getTime() - Date.now() < 6 * 24 * 3600 * 1000
  return due.toLocaleString(undefined, soon
    ? { weekday: 'short', hour: '2-digit', minute: '2-digit' }
    : { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

/** The short line beside the badge: time left, overdue, or used. */
export function slaDetail(sla: Sla): string {
  const remaining = sla.remaining_seconds ?? 0
  switch (sla.state) {
    case 'on_track':
    case 'at_risk':
      return `${duration(remaining)} left${sla.due_at ? ` · due ${dueText(sla.due_at)}` : ''}`
    case 'breached':
      return `${duration(-remaining)} over${sla.paused ? ' · paused' : ''}`
    case 'paused':
      return `${duration(remaining)} left · with the requester`
    case 'met':
    case 'missed':
      return duration(sla.elapsed_seconds)
    default:
      return ''
  }
}
