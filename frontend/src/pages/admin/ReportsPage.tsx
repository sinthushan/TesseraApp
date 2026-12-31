import { Alert, Anchor, Group, Paper, SimpleGrid, Stack, Table, Text, Title } from '@mantine/core'
import { useState } from 'react'
import PeriodPicker from '../../components/PeriodPicker'
import { TeamTile } from '../../components/brand'
import { hours, percent, periodQuery, type CompanyReport, type Period } from '../../lib/reports'
import { useApiResource } from '../../lib/useApiAction'

/** Every team's numbers, side by side. Numbers only: opening a team's tickets still needs
 *  membership of that team. */
export default function ReportsPage() {
  const [period, setPeriod] = useState<Period>({ days: 30 })
  const query = periodQuery(period)
  const { data: report, error } = useApiResource<CompanyReport>(`/api/admin/reports?${query}`)

  return (
    <Stack>
      <div>
        <Title order={3}>Reports</Title>
        <Text c="dimmed" size="sm">
          Each team's open tickets now, and what it completed in the period against its SLAs.
          Business hours follow your company's calendar.
        </Text>
      </div>
      <Group justify="space-between" align="flex-end">
        <PeriodPicker onChange={setPeriod} />
        <Anchor href={`/api/admin/reports.csv?${query}`} download size="sm">Download CSV</Anchor>
      </Group>
      {error && <Alert color="red">{error}</Alert>}
      {report && (
        <Paper withBorder p="md">
          {report.teams.length === 0 ? (
            <Text c="dimmed" size="sm">No team spaces yet.</Text>
          ) : (
            <Table highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Team</Table.Th>
                  <Table.Th ta="right">Open</Table.Th>
                  <Table.Th ta="right">In basket</Table.Th>
                  <Table.Th ta="right">Breached open</Table.Th>
                  <Table.Th ta="right">Completed</Table.Th>
                  <Table.Th ta="right">Typical time</Table.Th>
                  <Table.Th ta="right">SLA met</Table.Th>
                  <Table.Th ta="right">Arrived complete</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {report.teams.map((r) => (
                  <Table.Tr key={r.team.id}>
                    <Table.Td>
                      <Group gap="xs">
                        <TeamTile acronym={r.team.acronym} size="sm" />
                        <Text size="sm">{r.team.name}</Text>
                      </Group>
                    </Table.Td>
                    <Table.Td ta="right">{r.open}</Table.Td>
                    <Table.Td ta="right">{r.basket}</Table.Td>
                    <Table.Td ta="right">
                      <Text size="sm" c={r.open_breached ? 'red' : undefined}>{r.open_breached}</Text>
                      {r.open_at_risk > 0 && <Text size="xs" c="orange">{r.open_at_risk} at risk</Text>}
                    </Table.Td>
                    <Table.Td ta="right">{r.completed}</Table.Td>
                    <Table.Td ta="right">{hours(r.median_hours)}</Table.Td>
                    <Table.Td ta="right">
                      {r.percent_met === null ? '—' : `${r.percent_met}%`}
                      {r.sla_met + r.sla_missed > 0 && (
                        <Text size="xs" c="dimmed">{r.sla_met} of {r.sla_met + r.sla_missed}</Text>
                      )}
                    </Table.Td>
                    <Table.Td ta="right">
                      {percent(r.percent_arrived_complete)}
                      {r.started > 0 && <Text size="xs" c="dimmed">of {r.started} started</Text>}
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          )}
        </Paper>
      )}
      {report && (
        <SimpleGrid cols={{ base: 1, md: 2 }}>
          <Paper withBorder p="md">
            <Title order={4} mb="sm">Getting set up</Title>
            <Stack gap={6}>
              {report.setup.map((s) => (
                <Group key={s.step} justify="space-between" wrap="nowrap">
                  <Text size="sm">{s.label}</Text>
                  <Text size="sm" c={s.at ? undefined : 'dimmed'}>
                    {s.at ? `${new Date(s.at).toLocaleDateString()}${s.step === 'signed_up' ? '' : ` · day ${s.days_after_sign_up}`}` : 'not yet'}
                  </Text>
                </Group>
              ))}
            </Stack>
          </Paper>
          <Paper withBorder p="md">
            <Title order={4} mb="sm">When people leave</Title>
            <Stack gap={6}>
              <Text size="sm">{report.continuity.removed_from_team} removed from a team, {report.continuity.left_company} left the company in this period</Text>
              <Text size="sm">{report.continuity.returned_to_basket} open tickets went back to their team's basket</Text>
              {report.continuity.stranded_now === 0
                ? <Text size="sm" c="green">No open ticket is stuck with someone who can't work it.</Text>
                : <Alert color="red" p="xs">{report.continuity.stranded_now} open tickets are stuck with someone who can't work them: {report.continuity.stranded_codes.join(', ')}</Alert>}
            </Stack>
          </Paper>
        </SimpleGrid>
      )}
    </Stack>
  )
}
