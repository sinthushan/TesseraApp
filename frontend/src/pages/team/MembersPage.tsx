import { Badge, Button, Group, Paper, Select, Stack, Table, Text, Title } from '@mantine/core'
import { useRef, useState } from 'react'
import { api } from '../../lib/api'
import { runAction, useApiResource } from '../../lib/useApiAction'
import { useTeam, type Member, type PersonResult } from './types'

export default function MembersPage() {
  const team = useTeam()
  const members = useApiResource<Member[]>(`/api/teams/${team.id}/members`)
  const base = `/api/teams/${team.id}/members`

  const setRole = async (m: Member, role: Member['role']) => {
    const ok = await runAction(() => api(`${base}/${m.user_id}`, { method: 'PATCH', body: { role } }),
      role === 'team_admin' ? `${m.display_name} is now a team admin.` : `${m.display_name} is now a member.`)
    if (ok) void members.reload()
  }
  const remove = async (m: Member) => {
    const ok = await runAction(() => api(`${base}/${m.user_id}`, { method: 'DELETE' }),
      `${m.display_name} was removed from ${team.name}.`)
    if (ok) void members.reload()
  }

  return (
    <Stack maw={820}>
      {team.can_manage && (
        <AddMember teamId={team.id} existing={members.data ?? []} onAdded={() => void members.reload()} />
      )}
      <Paper withBorder p="md">
        <Title order={4} mb="sm">Members</Title>
        <Table>
          <Table.Tbody>
            {(members.data ?? []).map((m) => (
              <Table.Tr key={m.user_id}>
                <Table.Td>
                  <Text fw={500}>{m.display_name}</Text>
                  <Text size="sm" c="dimmed">{m.email}</Text>
                </Table.Td>
                <Table.Td>
                  {m.role === 'team_admin' ? <Badge>Team admin</Badge> : <Badge variant="light" color="gray">Member</Badge>}
                </Table.Td>
                {team.can_manage && (
                  <Table.Td>
                    <Group gap="xs" justify="flex-end">
                      {m.role === 'member' ? (
                        <Button size="xs" variant="light" onClick={() => setRole(m, 'team_admin')}>Make team admin</Button>
                      ) : (
                        <Button size="xs" variant="light" onClick={() => setRole(m, 'member')}>Make member</Button>
                      )}
                      <Button size="xs" variant="subtle" color="red" onClick={() => remove(m)}>Remove</Button>
                    </Group>
                  </Table.Td>
                )}
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Paper>
    </Stack>
  )
}

/** Search the company's active people and add one. Searching happens in the change
 *  handler; responses for queries that are no longer current are ignored. */
function AddMember({ teamId, existing, onAdded }: { teamId: string; existing: Member[]; onAdded: () => void }) {
  const [results, setResults] = useState<PersonResult[]>([])
  const [selected, setSelected] = useState<string | null>(null)
  const latestQuery = useRef('')

  const search = async (query: string) => {
    latestQuery.current = query
    if (!query.trim()) return setResults([])
    try {
      const found = await api<PersonResult[]>(`/api/users/search?q=${encodeURIComponent(query)}`)
      if (latestQuery.current === query) setResults(found)
    } catch {
      setResults([])
    }
  }

  const inTeam = new Set(existing.map((m) => m.user_id))
  const options = results
    .filter((p) => !inTeam.has(p.id))
    .map((p) => ({ value: p.id, label: `${p.display_name} (${p.email})` }))

  const add = async () => {
    if (!selected) return
    const ok = await runAction(
      () => api(`/api/teams/${teamId}/members`, { method: 'POST', body: { user_id: selected } }),
      'Added to the team.',
    )
    if (ok) {
      setSelected(null)
      setResults([])
      onAdded()
    }
  }

  return (
    <Paper withBorder p="md">
      <Title order={4} mb="xs">Add a member</Title>
      <Text size="sm" c="dimmed" mb="sm">
        Anyone already in your company. To add someone new, ask your company admin to invite them.
      </Text>
      <Group align="flex-end">
        <Select
          label="Person"
          placeholder="Search by name or email"
          searchable
          filter={({ options: all }) => all}
          data={options}
          value={selected}
          onChange={(value) => setSelected(value === null ? null : String(value))}
          onSearchChange={(q) => void search(q)}
          nothingFoundMessage="No active people match"
          w={420}
        />
        <Button onClick={add} disabled={!selected}>Add</Button>
      </Group>
    </Paper>
  )
}
