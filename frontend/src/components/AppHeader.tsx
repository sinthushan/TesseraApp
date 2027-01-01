import { Box, Group, Menu, UnstyledButton } from '@mantine/core'
import type { ReactNode } from 'react'
import { Link, NavLink, useNavigate } from 'react-router-dom'
import { useAuth } from '../lib/authContext'
import { BRAND } from '../theme'
import { Wordmark } from './brand'

/** The signed-in bar on every page: the company (home), then the few places people go.
 *  "File a ticket" is the one filled action; the current section is underlined in Gilt.
 *  On phones the links fold into a Menu so the bar stays one row (the admin console's
 *  AppShell reserves exactly 56px for it). */
export default function AppHeader({ start }: { start?: ReactNode }) {
  const { me, logout } = useAuth()
  const navigate = useNavigate()
  const isAdmin = me?.role === 'company_admin'
  return (
    <Box component="header" bg={BRAND.lapis} px={{ base: 'md', sm: 'lg' }} h={56} className="app-header">
      <Group justify="space-between" gap="sm" h="100%" wrap="nowrap">
        <Group gap="sm" wrap="nowrap" miw={0}>
          {start}
          <Link to="/" aria-label={`${me?.company.name ?? 'Tesserari'} home`} className="app-home">
            <Wordmark onDark label={me?.company.name ?? 'Tesserari'} />
          </Link>
        </Group>

        <Group component="nav" aria-label="Main" gap={4} wrap="nowrap" visibleFrom="sm">
          <Link to="/tickets/new" className="app-cta">File a ticket</Link>
          <NavLink to="/settings/notifications" className="app-nav-link">Notifications</NavLink>
          {isAdmin && <NavLink to="/admin" className="app-nav-link">Admin console</NavLink>}
          <UnstyledButton onClick={logout} className="app-nav-link">Sign out</UnstyledButton>
        </Group>

        <Box hiddenFrom="sm">
        <Menu position="bottom-end" width={220}>
          <Menu.Target>
            <UnstyledButton className="app-nav-link">Menu</UnstyledButton>
          </Menu.Target>
          <Menu.Dropdown>
            <Menu.Item onClick={() => navigate('/tickets/new')} fw={600} c="verdigris.7">File a ticket</Menu.Item>
            <Menu.Item onClick={() => navigate('/settings/notifications')}>Notifications</Menu.Item>
            {isAdmin && <Menu.Item onClick={() => navigate('/admin')}>Admin console</Menu.Item>}
            <Menu.Divider />
            <Menu.Item onClick={logout}>Sign out</Menu.Item>
          </Menu.Dropdown>
        </Menu>
        </Box>
      </Group>
    </Box>
  )
}
