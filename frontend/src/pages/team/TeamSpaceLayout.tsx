import { Button, Center, Container, Group, Loader, Tabs, Text, Title } from '@mantine/core'
import { Link, Outlet, useLocation, useNavigate, useParams } from 'react-router-dom'
import AppHeader from '../../components/AppHeader'
import { TeamTile } from '../../components/brand'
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
      <>
        <AppHeader />
        <Container size="md" py="xl">
          <Text>This team space doesn't exist, or you're not in it.</Text>
          <Button component={Link} to="/" variant="subtle" mt="md">Go to your home page</Button>
        </Container>
      </>
    )
  }
  if (!team) return <><AppHeader /><Center h="50vh"><Loader /></Center></>

  const context: TeamOutlet = { team }
  return (
    <>
      <AppHeader />
      <Container size="lg" py="xl">
        <Group gap="sm" mb="md">
          <TeamTile acronym={team.acronym} size="lg" />
          <Title order={1} fz={30}>{team.name}</Title>
          {team.can_manage && <Text size="sm" c="dimmed">You can manage this team</Text>}
        </Group>
        <Tabs value={current} onChange={(value) => value && navigate(value)} mb="lg">
          <Tabs.List>
            {TABS.map((t) => <Tabs.Tab key={t.value} value={t.value}>{t.label}</Tabs.Tab>)}
          </Tabs.List>
        </Tabs>
        <Outlet context={context} />
      </Container>
    </>
  )
}
