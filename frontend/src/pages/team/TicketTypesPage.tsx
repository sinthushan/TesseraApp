import { Anchor, Badge, Button, Group, Paper, Stack, Switch, Table, Text } from '@mantine/core'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../lib/api'
import { runAction, useApiResource } from '../../lib/useApiAction'
import { slaText, useTeam, type TicketTypeSummary } from './types'

export default function TicketTypesPage() {
  const team = useTeam()
  const [showArchived, setShowArchived] = useState(false)
  const types = useApiResource<TicketTypeSummary[]>(
    `/api/teams/${team.id}/ticket-types?include_archived=${showArchived}`,
  )

  const archive = async (t: TicketTypeSummary) => {
    const ok = await runAction(
      () => api(`/api/teams/${team.id}/ticket-types/${t.id}/archive`, { method: 'POST' }),
      `${t.name} was archived. Existing tickets keep it; nobody can file new ones.`,
    )
    if (ok) void types.reload()
  }

  return (
    <Stack maw={900}>
      <Group justify="space-between">
        <Text size="sm" c="dimmed">What other teams can ask {team.name} for. Each type has its own form and SLA.</Text>
        <Group>
          <Switch label="Show archived" checked={showArchived} onChange={(e) => setShowArchived(e.currentTarget.checked)} />
          {team.can_manage && <Button component={Link} to="new">New ticket type</Button>}
        </Group>
      </Group>
      <Paper withBorder p="md">
        {types.data?.length ? (
          <Table>
            <Table.Thead>
              <Table.Tr><Table.Th>Type</Table.Th><Table.Th>SLA</Table.Th><Table.Th>Form</Table.Th><Table.Th /></Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {types.data.map((t) => (
                <Table.Tr key={t.id}>
                  <Table.Td>
                    <Anchor component={Link} to={t.id}>{t.name}</Anchor>
                    {t.archived && <Badge ml="xs" size="sm" color="gray">Archived</Badge>}
                    {t.description && <Text size="sm" c="dimmed">{t.description}</Text>}
                  </Table.Td>
                  <Table.Td><Text size="sm">{slaText(t)}</Text></Table.Td>
                  <Table.Td><Text size="sm" c="dimmed">Version {t.form_version}</Text></Table.Td>
                  <Table.Td>
                    {team.can_manage && !t.archived && (
                      <Button size="xs" variant="subtle" color="red" onClick={() => archive(t)}>Archive</Button>
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        ) : (
          <Text c="dimmed">No ticket types yet.{team.can_manage ? ' Create one so other teams can send you requests.' : ''}</Text>
        )}
      </Paper>
    </Stack>
  )
}
