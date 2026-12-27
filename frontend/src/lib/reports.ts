/** Report shapes (backend: app/reports/service.py) and the period they cover. */
import type { TeamRef } from './tickets'

export interface TeamReport {
  team: TeamRef
  period: { start: string; end: string }
  completion: {
    count: number
    median_hours: number | null
    p90_hours: number | null
    by_type: { type: string; count: number }[]
  }
  open: {
    count: number
    basket: number
    by_status: { status: string; count: number }[]
    by_sla: Record<'on_track' | 'at_risk' | 'breached' | 'paused' | 'not_started' | 'none', number>
    by_age: { band: string; count: number }[]
  }
  sla: {
    met: number
    missed: number
    percent_met: number | null
    weeks: { week: string; met: number; missed: number }[]
  }
}

export interface CompanyReportRow {
  team: TeamRef
  open: number
  basket: number
  open_at_risk: number
  open_breached: number
  completed: number
  median_hours: number | null
  sla_met: number
  sla_missed: number
  percent_met: number | null
}

export interface CompanyReport {
  period: { start: string; end: string }
  teams: CompanyReportRow[]
}

/** The last N days, or whole dates (YYYY-MM-DD, end included) in the company's time zone. */
export type Period = { days: number } | { start: string; end: string }

export function periodQuery(period: Period, extra: Record<string, string> = {}): string {
  const params: Record<string, string> = 'days' in period
    ? { days: String(period.days) }
    : { start: period.start, end: period.end }
  return new URLSearchParams({ ...params, ...extra }).toString()
}

/** "12.5 h", or "—" when there's nothing to measure. */
export function hours(value: number | null): string {
  return value === null ? '—' : `${value} h`
}
