import { ActionIcon, Badge, Button, Checkbox, Group, Paper, Stack, Switch, Text, TextInput, Title } from '@mantine/core'
import { useState } from 'react'
import { api } from '../../lib/api'
import { EMAILS, type EmailKind } from '../../lib/notifications'
import { runAction, useApiResource } from '../../lib/useApiAction'

interface Policies {
  status_policy_enforced: boolean
  statuses: { name: string; is_done: boolean; is_protected: boolean }[]
  require_comment_on_status_change: boolean
  notification_defaults: Record<EmailKind, { enabled: boolean; locked: boolean }>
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
  const setRule = (kind: EmailKind, change: Partial<{ enabled: boolean; locked: boolean }>) =>
    setForm({ ...form, notification_defaults: { ...nd, [kind]: { ...nd[kind], ...change } } })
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
        <Text fw={500} mb="xs">Ticket emails</Text>
        <Text size="sm" c="dimmed" mb="sm">
          A ticket's requester and its assignee get these emails. Changes made within a couple of minutes arrive as one email.
          "On by default" applies to everyone who hasn't chosen for themselves. "Lock for everyone" applies your choice to
          everyone and hides their own setting.
        </Text>
        <Stack gap="sm">
          {EMAILS.map(({ kind, label, description }) => (
            <Group key={kind} justify="space-between" wrap="nowrap" align="flex-start">
              <div>
                <Text size="sm" fw={500}>{label}</Text>
                <Text size="xs" c="dimmed">{description}</Text>
              </div>
              <Group gap="lg" wrap="nowrap">
                <Switch label="On by default" aria-label={`${label}: on by default`} checked={nd[kind].enabled}
                  onChange={(e) => setRule(kind, { enabled: e.currentTarget.checked })} />
                <Checkbox label="Lock for everyone" aria-label={`${label}: lock for everyone`} checked={nd[kind].locked}
                  onChange={(e) => setRule(kind, { locked: e.currentTarget.checked })} />
              </Group>
            </Group>
          ))}
        </Stack>
      </Paper>

      <Group><Button onClick={save}>Save policies</Button></Group>
    </Stack>
  )
}
