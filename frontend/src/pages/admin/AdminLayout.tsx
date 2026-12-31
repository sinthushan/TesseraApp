import { AppShell, Burger, NavLink } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { NavLink as RouterNavLink, Outlet } from 'react-router-dom'
import AppHeader from '../../components/AppHeader'
import { BRAND } from '../../theme'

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
  const [opened, { toggle, close }] = useDisclosure(false)
  return (
    <AppShell
      header={{ height: 56 }}
      navbar={{ width: 240, breakpoint: 'sm', collapsed: { mobile: !opened } }}
      padding="lg"
    >
      <AppShell.Header withBorder={false} bg={BRAND.lapis}>
        <AppHeader
          start={<Burger opened={opened} onClick={toggle} hiddenFrom="sm" size="sm" color={BRAND.plaster} aria-label="Admin sections" />}
        />
      </AppShell.Header>
      <AppShell.Navbar p="xs" aria-label="Admin sections">
        {LINKS.map((link) => (
          <RouterNavLink key={link.to} to={link.to} style={{ textDecoration: 'none', color: 'inherit' }} onClick={close}>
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
