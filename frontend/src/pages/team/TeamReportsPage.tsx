import { Alert, Anchor, Group, Paper, Progress, Select, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import { useState, type ReactNode } from 'react'
import PeriodPicker from '../../components/PeriodPicker'
import { hours, percent, periodQuery, type Period, type TeamReport } from '../../lib/reports'
import { SLA_COLORS, SLA_LABELS, type SlaState } from '../../lib/sla'
import { useApiResource } from '../../lib/useApiAction'
import { useTeam, type TicketTypeSummary } from './types'

const OPEN_SLA_ORDER: SlaState[] = ['breached', 'at_risk', 'on_track', 'paused', 'not_started', 'none']

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div>
      <Text size="xs" c="dimmed" tt="uppercase" fw={600}>{label}</Text>
      <Text size="xl" fw={700}>{value}</Text>
      {hint && <Text size="xs" c="dimmed">{hint}</Text>}
    </div>
  )
}

/** Labelled bars, each as long as its share of the largest. */
function Bars({ rows, empty }: { rows: { label: string; count: number; color?: string }[]; empty: string }) {
  const max = Math.max(0, ...rows.map((r) => r.count))
  if (max === 0) return <Text size="sm" c="dimmed">{empty}</Text>
  return (
    <Stack gap={6}>
      {rows.map((r) => (
        <Group key={r.label} gap="sm" wrap="nowrap">
          <Text size="sm" w={130} truncate>{r.label}</Text>
          <Progress value={(100 * r.count) / max} color={r.color ?? 'blue'} style={{ flex: 1 }}
            aria-label={`${r.label}: ${r.count}`} />
          <Text size="sm" w={32} ta="right">{r.count}</Text>
        </Group>
      ))}
    </Stack>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Paper withBorder p="md">
      <Title order={4} mb="sm">{title}</Title>
      {children}
    </Paper>
  )
}

/** The team's numbers: what it completed in the period, what's open now, and how often it
 *  met its SLAs. Members can also download the tickets behind them as CSV. */
export default function TeamReportsPage() {
  const team = useTeam()
  const [period, setPeriod] = useState<Period>({ days: 30 })
  const [typeId, setTypeId] = useState<string | null>(null)
  const types = useApiResource<TicketTypeSummary[]>(`/api/teams/${team.id}/ticket-types?include_archived=true`)
  const query = periodQuery(period, typeId ? { type_id: typeId } : {})
  const { data: report, error } = useApiResource<TeamReport>(`/api/teams/${team.id}/report?${query}`)

  return (
    <Stack>
      <Group justify="space-between" align="flex-end">
        <PeriodPicker onChange={setPeriod} />
        <Group gap="sm" align="flex-end">
          <Select placeholder="All ticket types" aria-label="Ticket type" clearable w={200}
            value={typeId} onChange={(v) => setTypeId(v === null ? null : String(v))}
            data={(types.data ?? []).map((t) => ({ value: t.id, label: t.archived ? `${t.name} (archived)` : t.name }))} />
          {team.my_role !== null && (  /* the CSV lists tickets: members only */
            <Anchor href={`/api/teams/${team.id}/report.csv?${query}`} download size="sm">Download CSV</Anchor>
          )}
        </Group>
      </Group>
      {error && <Alert color="red">{error}</Alert>}
      {report && (
        <>
          <Section title="Completion">
            <SimpleGrid cols={{ base: 1, sm: 3 }} mb="md">
              <Stat label="Completed" value={String(report.completion.count)} hint="in this period" />
              <Stat label="Typical time" value={hours(report.completion.median_hours)} hint="median business hours from filing" />
              <Stat label="Slowest 10%" value={hours(report.completion.p90_hours)} hint="take longer than this" />
            </SimpleGrid>
            <Bars empty="Nothing completed in this period."
              rows={report.completion.by_type.map((t) => ({ label: t.type, count: t.count }))} />
          </Section>

          <Section title="Open now">
            <SimpleGrid cols={{ base: 1, sm: 3 }} mb="md">
              <Stat label="Open" value={String(report.open.count)} />
              <Stat label="In the basket" value={String(report.open.basket)} hint="no one on them yet" />
              <Stat label="Breached" value={String(report.open.by_sla.breached)} hint={`${report.open.by_sla.at_risk} more at risk`} />
            </SimpleGrid>
            <SimpleGrid cols={{ base: 1, md: 3 }} spacing="xl">
              <div>
                <Text size="sm" fw={600} mb={6}>By status</Text>
                <Bars empty="No open tickets." rows={report.open.by_status.map((s) => ({ label: s.status, count: s.count }))} />
              </div>
              <div>
                <Text size="sm" fw={600} mb={6}>By SLA</Text>
                <Bars empty="No open tickets." rows={OPEN_SLA_ORDER.map((s) => ({
                  label: SLA_LABELS[s], count: report.open.by_sla[s as keyof TeamReport['open']['by_sla']], color: SLA_COLORS[s],
                }))} />
              </div>
              <div>
                <Text size="sm" fw={600} mb={6}>By age (working days)</Text>
                <Bars empty="No open tickets." rows={report.open.by_age.map((a) => ({ label: a.band, count: a.count }))} />
              </div>
            </SimpleGrid>
          </Section>

          <Section title="SLA adherence">
            <SimpleGrid cols={{ base: 1, sm: 3 }} mb="md">
              <Stat label="Met" value={report.sla.percent_met === null ? '—' : `${report.sla.percent_met}%`}
                hint="of completed tickets with an SLA" />
              <Stat label="Met on time" value={String(report.sla.met)} />
              <Stat label="Missed" value={String(report.sla.missed)} />
            </SimpleGrid>
            <Text size="sm" fw={600} mb={6}>By week</Text>
            <Stack gap={6}>
              {report.sla.weeks.map((w) => {
                const total = w.met + w.missed
                return (
                  <Group key={w.week} gap="sm" wrap="nowrap">
                    <Text size="sm" w={130}>Week of {new Date(`${w.week}T12:00`).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}</Text>
                    <Progress.Root style={{ flex: 1 }} aria-label={`Week of ${w.week}: ${w.met} met, ${w.missed} missed`}>
                      {total > 0 && <Progress.Section value={(100 * w.met) / total} color="green" />}
                      {total > 0 && <Progress.Section value={(100 * w.missed) / total} color="red" />}
                    </Progress.Root>
                    <Text size="sm" w={90} ta="right" c={total ? undefined : 'dimmed'}>
                      {total ? `${w.met} of ${total} met` : 'none'}
                    </Text>
                  </Group>
                )
              })}
            </Stack>
          </Section>

          <Section title="Back-and-forth before work starts">
            <SimpleGrid cols={{ base: 1, sm: 3 }} mb="md">
              <Stat label="Arrived complete" value={percent(report.back_and_forth.percent_arrived_complete)}
                hint={`${report.back_and_forth.arrived_complete} of ${report.back_and_forth.started} started without asking the requester for more`} />
              <Stat label="Typical rounds" value={report.back_and_forth.median_rounds === null ? '—' : String(report.back_and_forth.median_rounds)}
                hint="times sent back to the requester before work started (median)" />
              <Stat label="Not started yet" value={String(report.back_and_forth.filed - report.back_and_forth.started)}
                hint={`of ${report.back_and_forth.filed} filed in this period`} />
            </SimpleGrid>
            {report.back_and_forth.by_type.length > 1 && (
              <Bars empty="" rows={report.back_and_forth.by_type.map((t) => ({
                label: `${t.type}: ${percent(t.percent_arrived_complete)} arrived complete`, count: t.started,
              }))} />
            )}
            <Text size="xs" c="dimmed" mt="sm">
              Counted for tickets filed in this period, up to their first status change. A clear intake form should
              push "arrived complete" up.
            </Text>
          </Section>
        </>
      )}
    </Stack>
  )
}
