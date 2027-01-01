import { Badge, Button, Group, Paper, Table, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useState, type SyntheticEvent } from 'react'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { runAction, useApiResource } from '../../lib/useApiAction'

interface UserRow { id: string; email: string; display_name: string; role: string; status: string }

const STATUS_COLOR: Record<string, string> = { active: 'green', pending: 'yellow', deactivated: 'gray' }

function InviteForm({ onInvited }: { onInvited: () => void }) {
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (e: SyntheticEvent<HTMLFormElement>) => {
    e.preventDefault()
    setBusy(true)
    const result = await runAction(() =>
      api<{ emailed: boolean }>('/api/admin/users/invite', {
        method: 'POST',
        body: { email: email.trim(), display_name: name.trim() || null },
      }),
    )
    setBusy(false)
    if (!result) return
    notifications.show(
      result.emailed
        ? { color: 'green', message: `Invited ${email.trim()}. They've been emailed how to sign in.` }
        : { color: 'yellow', message: `Added ${email.trim()}, but the invitation email didn't send. Tell them to sign in at this address.` },
    )
    setEmail('')
    setName('')
    onInvited()
  }

  return (
    <Paper withBorder p="md" mb="lg">
      <form onSubmit={submit}>
        <Text fw={500} mb={4}>Invite someone</Text>
        <Text size="sm" c="dimmed" mb="sm">
          They can sign in straight away. Add them to a team from that team's Members page.
        </Text>
        <Group align="flex-end">
          <TextInput label="Work email" type="email" required value={email}
            onChange={(e) => setEmail(e.currentTarget.value)} w={280} />
          <TextInput label="Name (optional)" value={name} maxLength={200}
            onChange={(e) => setName(e.currentTarget.value)} w={220} />
          <Button type="submit" loading={busy} disabled={!email.trim()}>Invite</Button>
        </Group>
      </form>
    </Paper>
  )
}

export default function UsersPage() {
  const { me } = useAuth()
  const { data, reload } = useApiResource<UserRow[]>('/api/admin/users')

  const deactivate = async (u: UserRow) => {
    if (!window.confirm(`Remove ${u.display_name} from Tesserari? They'll be signed out immediately.`)) return
    const ok = await runAction(() => api(`/api/admin/users/${u.id}/deactivate`, { method: 'POST' }), `${u.display_name} deactivated.`)
    if (ok) void reload()
  }

  return (
    <>
      <Title order={3} mb="md">Users</Title>
      <InviteForm onInvited={() => void reload()} />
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
