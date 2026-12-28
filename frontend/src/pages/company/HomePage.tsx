import { Alert, Anchor, Badge, Button, Container, Group, Paper, Stack, Table, Text, Textarea, TextInput, Title } from '@mantine/core'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import TicketList from '../../components/TicketList'
import { api } from '../../lib/api'
import type { TicketRow } from '../../lib/tickets'
import { useAuth, longDate } from '../../lib/authContext'
import { runAction, useApiResource } from '../../lib/useApiAction'

interface Space { id: string; name: string; acronym: string; my_role: string }
interface SpaceRequest { id: string; name: string; acronym: string; status: string }

const STATUS_COLOR: Record<string, string> = { pending: 'yellow', approved: 'green', rejected: 'red' }

export default function HomePage() {
  const { me, logout } = useAuth()
  const spaces = useApiResource<Space[]>('/api/team-spaces/mine')
  const requests = useApiResource<SpaceRequest[]>('/api/team-space-requests/mine')
  const waiting = useApiResource<TicketRow[]>('/api/tickets?view=waiting_on_me')
  const assigned = useApiResource<TicketRow[]>('/api/tickets?view=assigned')
  const requested = useApiResource<TicketRow[]>('/api/tickets?view=requested&state=all')
  const [name, setName] = useState('')
  const [acronym, setAcronym] = useState('')
  const [reason, setReason] = useState('')

  const submit = async () => {
    const ok = await runAction(
      () => api('/api/team-space-requests', { method: 'POST', body: { name, acronym, reason } }),
      'Request sent to your company admin.',
    )
    if (ok) {
      setName('')
      setAcronym('')
      setReason('')
      void requests.reload()
    }
  }

  return (
    <Container size="md" py="xl">
      <Group justify="space-between" mb="lg">
        <Title order={2}>{me?.company.name}</Title>
        <Group>
          <Button component={Link} to="/tickets/new">File a ticket</Button>
          <Button component={Link} to="/settings/notifications" variant="subtle">Notifications</Button>
          {me?.role === 'company_admin' && <Button component={Link} to="/admin" variant="light">Admin console</Button>}
          <Button variant="default" onClick={logout}>Sign out</Button>
        </Group>
      </Group>

      {me?.company.pilot && !me.company.pilot.ended && (
        <Alert color="blue" mb="md">
          {me.company.name} is on a free Tessera pilot until {longDate(me.company.pilot.last_day)}.
        </Alert>
      )}
      {me?.company.pilot?.ended && (
        <Alert color="red" mb="md">
          Your company's pilot ended on {longDate(me.company.pilot.last_day)}.{' '}
          {me.role === 'company_admin'
            ? <Anchor component={Link} to="/admin/billing">Subscribe to keep using Tessera</Anchor>
            : 'Ask your company admin to subscribe to keep using Tessera.'}
        </Alert>
      )}
      {me?.company.subscription_status === 'past_due' && (
        <Alert color="orange" mb="md">Your company's payment is past due. Ask your company admin to update billing.</Alert>
      )}

      {waiting.data && waiting.data.length > 0 && (
        <Paper withBorder p="lg" mb="lg" bg="yellow.0">
          <Title order={4} mb={4}>Waiting on me</Title>
          <Text size="sm" c="dimmed" mb="sm">A team needs more information from you. Answer, then send the ticket back.</Text>
          <TicketList tickets={waiting.data} empty="" show={{ team: true }} />
        </Paper>
      )}

      <Paper withBorder p="lg" mb="lg">
        <Title order={4} mb="sm">Assigned to me</Title>
        <TicketList tickets={assigned.data} empty="Nothing assigned to you right now." show={{ team: true, requester: true }} />
      </Paper>

      <Paper withBorder p="lg" mb="lg">
        <Title order={4} mb="sm">Requested by me</Title>
        <TicketList tickets={requested.data} empty="You haven't filed any tickets yet." show={{ team: true, assignee: true }} />
      </Paper>

      <Paper withBorder p="lg" mb="lg">
        <Title order={4} mb="sm">My team spaces</Title>
        {spaces.data?.length ? (
          <Table>
            <Table.Tbody>
              {spaces.data.map((s) => (
                <Table.Tr key={s.id}>
                  <Table.Td><Badge variant="outline">{s.acronym}</Badge></Table.Td>
                  <Table.Td><Anchor component={Link} to={`/teams/${s.id}`}>{s.name}</Anchor></Table.Td>
                  <Table.Td><Text size="sm" c="dimmed">{s.my_role === 'team_admin' ? 'Team admin' : 'Member'}</Text></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        ) : (
          <Text c="dimmed">You're not in any team spaces yet.</Text>
        )}
      </Paper>

      <Paper withBorder p="lg">
        <Title order={4} mb="sm">Request a team space</Title>
        <Stack>
          <Group grow>
            <TextInput label="Team name" placeholder="Operations" value={name} onChange={(e) => setName(e.currentTarget.value)} />
            <TextInput
              label="Acronym"
              description="2–5 letters, used in ticket codes (OPS-0001). Can't change later."
              placeholder="OPS"
              maxLength={5}
              value={acronym}
              onChange={(e) => setAcronym(e.currentTarget.value.toUpperCase())}
            />
          </Group>
          <Textarea label="Why does your team need it?" value={reason} onChange={(e) => setReason(e.currentTarget.value)} />
          <Button onClick={submit} disabled={!name || acronym.length < 2}>Send request</Button>
        </Stack>
        {requests.data && requests.data.length > 0 && (
          <Table mt="md">
            <Table.Tbody>
              {requests.data.map((r) => (
                <Table.Tr key={r.id}>
                  <Table.Td>{r.name} ({r.acronym})</Table.Td>
                  <Table.Td><Badge color={STATUS_COLOR[r.status]}>{r.status}</Badge></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
      </Paper>
    </Container>
  )
}
