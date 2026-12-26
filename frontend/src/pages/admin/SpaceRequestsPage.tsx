import { Button, Group, Table, Text, TextInput, Title } from '@mantine/core'
import { useState } from 'react'
import { api } from '../../lib/api'
import { runAction, useApiResource } from '../../lib/useApiAction'

interface SpaceRequest {
  id: string
  name: string
  acronym: string
  reason: string
  requested_at: string
  requested_by: { email: string; display_name: string }
}

export default function SpaceRequestsPage() {
  const { data, reload } = useApiResource<SpaceRequest[]>('/api/admin/team-space-requests')
  const [acronyms, setAcronyms] = useState<Record<string, string>>({})

  const approve = async (r: SpaceRequest) => {
    const acronym = acronyms[r.id] ?? r.acronym
    const ok = await runAction(
      () => api(`/api/admin/team-space-requests/${r.id}/approve`, { method: 'POST', body: { acronym } }),
      `${r.name} (${acronym}) created. ${r.requested_by.display_name} is its team admin.`,
    )
    if (ok) void reload()
  }

  const reject = async (r: SpaceRequest) => {
    const ok = await runAction(() => api(`/api/admin/team-space-requests/${r.id}/reject`, { method: 'POST' }), 'Request rejected.')
    if (ok) void reload()
  }

  return (
    <>
      <Title order={3} mb="xs">Team space requests</Title>
      <Text c="dimmed" mb="md">
        You can change the acronym before approving. It can't be changed afterwards, because ticket codes (OPS-0001) use it.
      </Text>
      {data?.length ? (
        <Table striped>
          <Table.Thead>
            <Table.Tr><Table.Th>Team</Table.Th><Table.Th>Acronym</Table.Th><Table.Th>Requested by</Table.Th><Table.Th>Reason</Table.Th><Table.Th /></Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {data.map((r) => (
              <Table.Tr key={r.id}>
                <Table.Td>{r.name}</Table.Td>
                <Table.Td>
                  <TextInput
                    size="xs"
                    w={90}
                    maxLength={5}
                    value={acronyms[r.id] ?? r.acronym}
                    onChange={(e) => setAcronyms({ ...acronyms, [r.id]: e.currentTarget.value.toUpperCase() })}
                  />
                </Table.Td>
                <Table.Td>{r.requested_by.display_name}</Table.Td>
                <Table.Td><Text size="sm" lineClamp={2}>{r.reason}</Text></Table.Td>
                <Table.Td>
                  <Group gap="xs" justify="flex-end">
                    <Button size="xs" onClick={() => approve(r)}>Approve</Button>
                    <Button size="xs" variant="default" onClick={() => reject(r)}>Reject</Button>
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
