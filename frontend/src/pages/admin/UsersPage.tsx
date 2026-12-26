import { Badge, Button, Table, Text, Title } from '@mantine/core'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { runAction, useApiResource } from '../../lib/useApiAction'

interface UserRow { id: string; email: string; display_name: string; role: string; status: string }

const STATUS_COLOR: Record<string, string> = { active: 'green', pending: 'yellow', deactivated: 'gray' }

export default function UsersPage() {
  const { me } = useAuth()
  const { data, reload } = useApiResource<UserRow[]>('/api/admin/users')

  const deactivate = async (u: UserRow) => {
    if (!window.confirm(`Remove ${u.display_name} from Tessera? They'll be signed out immediately.`)) return
    const ok = await runAction(() => api(`/api/admin/users/${u.id}/deactivate`, { method: 'POST' }), `${u.display_name} deactivated.`)
    if (ok) void reload()
  }

  return (
    <>
      <Title order={3} mb="md">Users</Title>
      <Table striped>
        <Table.Thead>
          <Table.Tr><Table.Th>Name</Table.Th><Table.Th>Email</Table.Th><Table.Th>Role</Table.Th><Table.Th>Status</Table.Th><Table.Th /></Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {data?.map((u) => (
            <Table.Tr key={u.id}>
              <Table.Td>{u.display_name}</Table.Td>
              <Table.Td>{u.email}</Table.Td>
              <Table.Td><Text size="sm">{u.role === 'company_admin' ? 'Company admin' : 'Member'}</Text></Table.Td>
              <Table.Td><Badge color={STATUS_COLOR[u.status]}>{u.status}</Badge></Table.Td>
              <Table.Td>
                {u.status === 'active' && u.id !== me?.id && (
                  <Button size="xs" color="red" variant="light" onClick={() => deactivate(u)}>Deactivate</Button>
                )}
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </>
  )
}
