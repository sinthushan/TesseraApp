import { ActionIcon, Alert, Badge, Button, Group, Paper, Stack, Text, TextInput, Title } from '@mantine/core'
import { useState } from 'react'
import { api } from '../../lib/api'
import { runAction, useApiResource } from '../../lib/useApiAction'
import { useTeam, type StatusList } from './types'

const COMPLETED = 'Completed'

export default function StatusesPage() {
  const team = useTeam()
  const { data, setData } = useApiResource<StatusList>(`/api/teams/${team.id}/statuses`)
  if (!data) return null
  if (!data.editable) return <ReadOnlyStatuses list={data} canManage={team.can_manage} />
  // Re-mount after each save, so the editor starts from what the server stored.
  return <StatusEditor key={JSON.stringify(data)} teamId={team.id} initial={data} onSaved={setData} />
}

function ReadOnlyStatuses({ list, canManage }: { list: StatusList; canManage: boolean }) {
  return (
    <Stack maw={640}>
      {list.source === 'company' && (
        <Alert color="blue">
          Your company uses one status list for every team, so this list is set by your company admin.
        </Alert>
      )}
      {list.source === 'team' && !canManage && (
        <Text size="sm" c="dimmed">Your team admins choose this team's statuses.</Text>
      )}
      <Paper withBorder p="md">
        <Stack gap={6}>
          {list.statuses.map((s) => (
            <Group key={s.id} gap="xs">
              <Text>{s.name}</Text>
              {s.is_done && <Badge size="sm" variant="light">Done</Badge>}
            </Group>
          ))}
        </Stack>
      </Paper>
    </Stack>
  )
}

interface Row {
  rowKey: string // stable React key, also for new rows
  id: number | null
  name: string
  isProtected: boolean
}

function StatusEditor({ teamId, initial, onSaved }: { teamId: string; initial: StatusList; onSaved: (s: StatusList) => void }) {
  const [rows, setRows] = useState<Row[]>(
    initial.statuses.map((s) => ({ rowKey: `s${s.id}`, id: s.id, name: s.name, isProtected: s.is_protected })),
  )
  const [newName, setNewName] = useState('')
  const [nextKey, setNextKey] = useState(1)

  const move = (i: number, delta: number) => {
    const next = [...rows]
    const [row] = next.splice(i, 1)
    next.splice(i + delta, 0, row)
    setRows(next)
  }
  const rename = (rowKey: string, name: string) =>
    setRows(rows.map((r) => (r.rowKey === rowKey ? { ...r, name } : r)))

  const add = () => {
    const completedAt = rows.findIndex((r) => r.isProtected)
    const next = [...rows]
    next.splice(completedAt === -1 ? next.length : completedAt, 0,
      { rowKey: `new${nextKey}`, id: null, name: newName.trim(), isProtected: false })
    setRows(next)
    setNextKey(nextKey + 1)
    setNewName('')
  }

  const save = async () => {
    const saved = await runAction(
      () => api<StatusList>(`/api/teams/${teamId}/statuses`, {
        method: 'PUT',
        body: { statuses: rows.map((r) => ({ id: r.id, name: r.name })) },
      }),
      'Statuses saved.',
    )
    if (saved) onSaved(saved)
  }

  const duplicate = rows.some((r) => r.name.trim().toLowerCase() === newName.trim().toLowerCase())
  return (
    <Stack maw={640}>
      <Text size="sm" c="dimmed">
        Tickets in this team move through these statuses. {COMPLETED} is required, can't be renamed,
        and is the only status that counts as done.
      </Text>
      <Paper withBorder p="md">
        <Stack gap={6}>
          {rows.map((r, i) => (
            <Group key={r.rowKey} gap="xs">
              <ActionIcon variant="subtle" disabled={i === 0} onClick={() => move(i, -1)} aria-label={`Move ${r.name} up`}>↑</ActionIcon>
              <ActionIcon variant="subtle" disabled={i === rows.length - 1} onClick={() => move(i, 1)} aria-label={`Move ${r.name} down`}>↓</ActionIcon>
              {r.isProtected ? (
                <>
                  <Text w={260}>{r.name}</Text>
                  <Badge size="sm" variant="light">Required · the only "done" status</Badge>
                </>
              ) : (
                <>
                  <TextInput
                    aria-label={`Status ${i + 1}`}
                    value={r.name}
                    onChange={(e) => rename(r.rowKey, e.currentTarget.value)}
                    w={260}
                  />
                  <ActionIcon variant="subtle" color="red" onClick={() => setRows(rows.filter((x) => x.rowKey !== r.rowKey))} aria-label={`Remove ${r.name}`}>×</ActionIcon>
                </>
              )}
            </Group>
          ))}
        </Stack>
        <Group mt="md" gap="xs">
          <TextInput placeholder="New status" aria-label="New status" value={newName} onChange={(e) => setNewName(e.currentTarget.value)} />
          <Button variant="light" disabled={!newName.trim() || duplicate} onClick={add}>Add status</Button>
        </Group>
      </Paper>
      <Group><Button onClick={save}>Save statuses</Button></Group>
      <Title order={6} c="dimmed" fw={400}>
        If your company turns on one status list for every team, that list is used instead; yours is kept for later.
      </Title>
    </Stack>
  )
}
