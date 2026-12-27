import { ActionIcon, Badge, Button, Checkbox, Group, Paper, Stack, Switch, Text, TextInput, Title } from '@mantine/core'
import { useState } from 'react'
import { api } from '../../lib/api'
import { runAction, useApiResource } from '../../lib/useApiAction'

interface Policies {
  status_policy_enforced: boolean
  statuses: { name: string; is_done: boolean; is_protected: boolean }[]
  require_comment_on_status_change: boolean
  notification_defaults: { status_changed: boolean; assignee_changed: boolean; comment_added: boolean }
}

const COMPLETED = 'Completed'

export default function PoliciesPage() {
  const { data, setData } = useApiResource<Policies>('/api/admin/policies')
  // Re-mount the form after each save, so it starts from what the server stored.
  return data ? <PoliciesForm key={JSON.stringify(data)} initial={data} onSaved={setData} /> : null
}

function PoliciesForm({ initial, onSaved }: { initial: Policies; onSaved: (p: Policies) => void }) {
  const [form, setForm] = useState<Policies>(initial)
  const [statuses, setStatuses] = useState<string[]>(initial.statuses.map((s) => s.name))
  const [newStatus, setNewStatus] = useState('')

  const move = (i: number, delta: number) => {
    const next = [...statuses]
    const [item] = next.splice(i, 1)
    next.splice(i + delta, 0, item)
    setStatuses(next)
  }

  const save = async () => {
    const saved = await runAction(
      () => api<Policies>('/api/admin/policies', {
        method: 'PUT',
        body: {
          status_policy_enforced: form.status_policy_enforced,
          statuses,
          require_comment_on_status_change: form.require_comment_on_status_change,
          notification_defaults: form.notification_defaults,
        },
      }),
      'Policies saved.',
    )
    if (saved) onSaved(saved)
  }

  const nd = form.notification_defaults
  return (
    <Stack maw={640}>
      <Title order={3}>Policies</Title>

      <Paper withBorder p="md">
        <Switch
          label="Use one status list for every team"
          description="When on, every team uses this list. Each team's own list is kept, and comes back if you turn this off."
          checked={form.status_policy_enforced}
          onChange={(e) => setForm({ ...form, status_policy_enforced: e.currentTarget.checked })}
          mb="md"
        />
        <Stack gap={4}>
          {statuses.map((name, i) => (
            <Group key={name} gap="xs">
              <ActionIcon variant="subtle" disabled={i === 0} onClick={() => move(i, -1)} aria-label="Move up">↑</ActionIcon>
              <ActionIcon variant="subtle" disabled={i === statuses.length - 1} onClick={() => move(i, 1)} aria-label="Move down">↓</ActionIcon>
              <Text>{name}</Text>
              {name === COMPLETED ? (
                <Badge size="sm" variant="light">Required · the only "done" status</Badge>
              ) : (
                <ActionIcon variant="subtle" color="red" onClick={() => setStatuses(statuses.filter((s) => s !== name))} aria-label="Remove">×</ActionIcon>
              )}
            </Group>
          ))}
        </Stack>
        <Group mt="sm" gap="xs">
          <TextInput size="xs" placeholder="New status" value={newStatus} onChange={(e) => setNewStatus(e.currentTarget.value)} />
          <Button
            size="xs"
            variant="light"
            disabled={!newStatus.trim() || statuses.some((s) => s.toLowerCase() === newStatus.trim().toLowerCase())}
            onClick={() => {
              const completedAt = statuses.indexOf(COMPLETED)
              const next = [...statuses]
              next.splice(completedAt, 0, newStatus.trim())
              setStatuses(next)
              setNewStatus('')
            }}
          >
            Add status
          </Button>
        </Group>
      </Paper>

      <Paper withBorder p="md">
        <Switch
          label="Require a comment when changing a ticket's status"
          checked={form.require_comment_on_status_change}
          onChange={(e) => setForm({ ...form, require_comment_on_status_change: e.currentTarget.checked })}
        />
      </Paper>

      <Paper withBorder p="md">
        <Text fw={500} mb="xs">Default email notifications</Text>
        <Text size="sm" c="dimmed" mb="sm">People can change these for themselves.</Text>
        <Stack gap="xs">
          <Checkbox label="Status changed" checked={nd.status_changed} onChange={(e) => setForm({ ...form, notification_defaults: { ...nd, status_changed: e.currentTarget.checked } })} />
          <Checkbox label="Assignee changed" checked={nd.assignee_changed} onChange={(e) => setForm({ ...form, notification_defaults: { ...nd, assignee_changed: e.currentTarget.checked } })} />
          <Checkbox label="Comment added" checked={nd.comment_added} onChange={(e) => setForm({ ...form, notification_defaults: { ...nd, comment_added: e.currentTarget.checked } })} />
        </Stack>
      </Paper>

      <Group><Button onClick={save}>Save policies</Button></Group>
    </Stack>
  )
}
