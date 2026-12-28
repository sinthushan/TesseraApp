import { Badge, Button, Code, Group, Paper, Stack, Table, Text, Title } from '@mantine/core'
import { api } from '../../lib/api'
import { KEY_STATES, PRICE_PER_KEY, type ApiAccessRequestInfo, type ApiKeyInfo } from '../../lib/apiKeys'
import { when } from '../../lib/tickets'
import { runAction, useApiResource } from '../../lib/useApiAction'

/** Teams' requests for API keys, and every key in the company. Approving starts billing;
 *  the team's own admin then creates the secret (company admins never see it). */
export default function ApiAccessPage() {
  const requests = useApiResource<ApiAccessRequestInfo[]>('/api/admin/api-access-requests')
  const keys = useApiResource<ApiKeyInfo[]>('/api/admin/api-keys')
  const reloadAll = () => { void requests.reload(); void keys.reload() }

  const decide = async (r: ApiAccessRequestInfo, approve: boolean) => {
    const ok = await runAction(
      () => api(`/api/admin/api-access-requests/${r.id}/${approve ? 'approve' : 'reject'}`, { method: 'POST' }),
      approve ? `${r.name} approved for ${r.team.name}. Its team admin can now create the secret.` : 'Request rejected.',
    )
    if (ok) reloadAll()
  }

  const revoke = async (k: ApiKeyInfo) => {
    if (!window.confirm(`Revoke ${k.name} (${k.team.name})? It stops working at once and is no longer billed.`)) return
    const ok = await runAction(() => api(`/api/admin/api-keys/${k.id}/revoke`, { method: 'POST' }), `${k.name} revoked.`)
    if (ok) reloadAll()
  }

  const live = (keys.data ?? []).filter((k) => k.state !== 'revoked').length
  return (
    <Stack>
      <div>
        <Title order={3}>API access</Title>
        <Text c="dimmed" size="sm">
          Each API key costs {PRICE_PER_KEY} a month, added to your subscription when you approve it and
          removed when it's revoked. A key belongs to one team and can only act as that team's members.
        </Text>
      </div>

      <Paper withBorder p="md">
        <Title order={4} mb="sm">Requests</Title>
        {requests.data?.length ? (
          <Table>
            <Table.Thead>
              <Table.Tr><Table.Th>Team</Table.Th><Table.Th>Key</Table.Th><Table.Th>Asked by</Table.Th><Table.Th /></Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {requests.data.map((r) => (
                <Table.Tr key={r.id}>
                  <Table.Td>{r.team.name}</Table.Td>
                  <Table.Td>
                    <Text size="sm">{r.name}</Text>
                    {r.reason && <Text size="xs" c="dimmed">{r.reason}</Text>}
                  </Table.Td>
                  <Table.Td>
                    <Text size="sm">{r.requested_by?.display_name}</Text>
                    <Text size="xs" c="dimmed">{when(r.requested_at)}</Text>
                  </Table.Td>
                  <Table.Td>
                    <Group gap="xs" justify="flex-end">
                      <Button size="xs" onClick={() => decide(r, true)}>Approve ({PRICE_PER_KEY}/month)</Button>
                      <Button size="xs" variant="subtle" color="red" onClick={() => decide(r, false)}>Reject</Button>
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        ) : <Text size="sm" c="dimmed">No requests waiting.</Text>}
      </Paper>

      <Paper withBorder p="md">
        <Group justify="space-between" mb="sm">
          <Title order={4}>Keys</Title>
          <Text size="sm" c="dimmed">{live} billed</Text>
        </Group>
        {keys.data?.length ? (
          <Table>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Team</Table.Th><Table.Th>Key</Table.Th><Table.Th>State</Table.Th>
                <Table.Th>Last used</Table.Th><Table.Th />
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {keys.data.map((k) => (
                <Table.Tr key={k.id}>
                  <Table.Td>{k.team.name}</Table.Td>
                  <Table.Td>{k.name} {k.prefix && <Code>{k.prefix}…</Code>}</Table.Td>
                  <Table.Td><Badge variant="light" color={KEY_STATES[k.state].color}>{KEY_STATES[k.state].label}</Badge></Table.Td>
                  <Table.Td><Text size="sm">{k.last_used_at ? when(k.last_used_at) : 'Never'}</Text></Table.Td>
                  <Table.Td>
                    {k.state !== 'revoked' && (
                      <Button size="xs" variant="subtle" color="red" onClick={() => revoke(k)}>Revoke</Button>
                    )}
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        ) : <Text size="sm" c="dimmed">No keys yet.</Text>}
      </Paper>
    </Stack>
  )
}
