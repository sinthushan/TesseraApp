import { AppShell, Button, Group, NavLink, Text, Title } from '@mantine/core'
import { Link, NavLink as RouterNavLink, Outlet } from 'react-router-dom'
import { useAuth } from '../../lib/authContext'

const LINKS = [
  { to: 'access-requests', label: 'Access requests' },
  { to: 'team-space-requests', label: 'Team space requests' },
  { to: 'users', label: 'Users' },
  { to: 'sso', label: 'Single sign-on' },
  { to: 'business-hours', label: 'Business hours' },
  { to: 'policies', label: 'Policies' },
  { to: 'reports', label: 'Reports' },
  { to: 'api-access', label: 'API access' },
  { to: 'billing', label: 'Billing' },
]

export default function AdminLayout() {
  const { me } = useAuth()
  return (
    <AppShell header={{ height: 56 }} navbar={{ width: 240, breakpoint: 'sm' }} padding="lg">
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between">
          <Group gap="xs">
            <Title order={4}>{me?.company.name}</Title>
            <Text c="dimmed" size="sm">Admin console</Text>
          </Group>
          <Button component={Link} to="/" variant="subtle">Back to Tessera</Button>
        </Group>
      </AppShell.Header>
      <AppShell.Navbar p="xs">
        {LINKS.map((link) => (
          <RouterNavLink key={link.to} to={link.to} style={{ textDecoration: 'none' }}>
            {({ isActive }) => <NavLink component="span" label={link.label} active={isActive} />}
          </RouterNavLink>
        ))}
      </AppShell.Navbar>
      <AppShell.Main>
        <Outlet />
      </AppShell.Main>
    </AppShell>
  )
}
