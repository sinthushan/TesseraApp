import { Badge, Button, Center, Container, Group, Loader, Tabs, Text, Title } from '@mantine/core'
import { Link, Outlet, useLocation, useNavigate, useParams } from 'react-router-dom'
import { useApiResource } from '../../lib/useApiAction'
import type { Team, TeamOutlet } from './types'

const TABS = [
  { value: 'tickets', label: 'Tickets' },
  { value: 'members', label: 'Members' },
  { value: 'ticket-types', label: 'Ticket types' },
  { value: 'statuses', label: 'Statuses' },
  { value: 'reports', label: 'Reports' },
  { value: 'api', label: 'API' },
]

/** A team space: members, ticket types and statuses. Members see everything read-only;
 *  the team's admins (and company admins) can change it. */
export default function TeamSpaceLayout() {
  const { spaceId } = useParams()
  const { data: team, error } = useApiResource<Team>(`/api/teams/${spaceId}`)
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const current = TABS.find((t) => pathname.includes(`/${t.value}`))?.value ?? 'tickets'

  if (error) {
    return (
      <Container size="md" py="xl">
        <Text>This team space doesn't exist, or you're not in it.</Text>
        <Button component={Link} to="/" variant="subtle" mt="md">Back to Tessera</Button>
      </Container>
    )
  }
  if (!team) return <Center h="50vh"><Loader /></Center>

  const context: TeamOutlet = { team }
  return (
    <Container size="lg" py="xl">
      <Group justify="space-between" mb="md">
        <Group gap="sm">
          <Badge size="lg" variant="outline">{team.acronym}</Badge>
          <Title order={2}>{team.name}</Title>
          {team.can_manage && <Badge variant="light">You can manage this team</Badge>}
        </Group>
        <Button component={Link} to="/" variant="subtle">Back to Tessera</Button>
      </Group>
      <Tabs value={current} onChange={(value) => value && navigate(value)} mb="lg">
        <Tabs.List>
          {TABS.map((t) => <Tabs.Tab key={t.value} value={t.value}>{t.label}</Tabs.Tab>)}
        </Tabs.List>
      </Tabs>
      <Outlet context={context} />
    </Container>
  )
}
