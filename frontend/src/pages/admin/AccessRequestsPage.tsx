import { Button, Group, Table, Text, Title } from '@mantine/core'
import { api } from '../../lib/api'
import { runAction, useApiResource } from '../../lib/useApiAction'

interface AccessRequest {
  id: string
  requested_at: string
  user: { id: string; email: string; display_name: string }
}

export default function AccessRequestsPage() {
  const { data, reload } = useApiResource<AccessRequest[]>('/api/admin/access-requests')

  const decide = async (id: string, decision: 'approve' | 'reject') => {
    const ok = await runAction(
      () => api(`/api/admin/access-requests/${id}/${decision}`, { method: 'POST' }),
      decision === 'approve' ? 'Access approved. Billing updated.' : 'Request rejected.',
    )
    if (ok) void reload()
  }

  return (
    <>
      <Title order={3} mb="xs">Access requests</Title>
      <Text c="dimmed" mb="md">People who signed in with SSO and are waiting to join. Approving adds a billed seat.</Text>
      {data?.length ? (
        <Table striped>
          <Table.Thead>
            <Table.Tr><Table.Th>Name</Table.Th><Table.Th>Email</Table.Th><Table.Th>Requested</Table.Th><Table.Th /></Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {data.map((r) => (
              <Table.Tr key={r.id}>
                <Table.Td>{r.user.display_name}</Table.Td>
                <Table.Td>{r.user.email}</Table.Td>
                <Table.Td>{new Date(r.requested_at).toLocaleString()}</Table.Td>
                <Table.Td>
                  <Group gap="xs" justify="flex-end">
                    <Button size="xs" onClick={() => decide(r.id, 'approve')}>Approve</Button>
                    <Button size="xs" variant="default" onClick={() => decide(r.id, 'reject')}>Reject</Button>
                  </Group>
                </Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      ) : (
        <Text>No pending requests.</Text>
      )}
    </>
  )
}
