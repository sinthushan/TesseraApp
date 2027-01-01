import { Center, Loader } from '@mantine/core'
import { lazy, Suspense, useEffect, type ReactNode } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { isPublicSite } from './lib/api'
import { pageMeta } from './lib/seo'
import { AuthProvider } from './lib/auth'
import { useAuth } from './lib/authContext'
import HomePage from './pages/company/HomePage'
import LoginPage from './pages/company/LoginPage'
import PendingPage from './pages/company/PendingPage'

// Loaded on demand: members never download the admin console, and company subdomains
// never download the public sign-up flow.
const AccessRequestsPage = lazy(() => import('./pages/admin/AccessRequestsPage'))
const AdminLayout = lazy(() => import('./pages/admin/AdminLayout'))
const BillingPage = lazy(() => import('./pages/admin/BillingPage'))
const BusinessHoursPage = lazy(() => import('./pages/admin/BusinessHoursPage'))
const PoliciesPage = lazy(() => import('./pages/admin/PoliciesPage'))
const ReportsPage = lazy(() => import('./pages/admin/ReportsPage'))
const ApiAccessPage = lazy(() => import('./pages/admin/ApiAccessPage'))
const SpaceRequestsPage = lazy(() => import('./pages/admin/SpaceRequestsPage'))
const SsoPage = lazy(() => import('./pages/admin/SsoPage'))
const UsersPage = lazy(() => import('./pages/admin/UsersPage'))
const LandingPage = lazy(() => import('./pages/public/LandingPage'))
const DataLocationsPage = lazy(() => import('./pages/public/DataLocationsPage'))
const PrivacyPage = lazy(() => import('./pages/public/LegalPages').then((m) => ({ default: m.PrivacyPage })))
const TermsPage = lazy(() => import('./pages/public/LegalPages').then((m) => ({ default: m.TermsPage })))
const SignupPage = lazy(() => import('./pages/public/SignupPage'))
const PilotPage = lazy(() => import('./pages/public/PilotPage'))
const ArticlesPage = lazy(() => import('./pages/public/articles'))
const ArticlePage = lazy(() => import('./pages/public/articles').then((m) => ({ default: m.ArticlePage })))
const SignupSuccessPage = lazy(() => import('./pages/public/SignupSuccessPage'))
const TeamSpaceLayout = lazy(() => import('./pages/team/TeamSpaceLayout'))
const NewTicketPage = lazy(() => import('./pages/tickets/NewTicketPage'))
const TicketPage = lazy(() => import('./pages/tickets/TicketPage'))
const NotificationSettingsPage = lazy(() => import('./pages/company/NotificationSettingsPage'))
const TeamTicketsPage = lazy(() => import('./pages/team/TeamTicketsPage'))
const MembersPage = lazy(() => import('./pages/team/MembersPage'))
const StatusesPage = lazy(() => import('./pages/team/StatusesPage'))
const TicketTypesPage = lazy(() => import('./pages/team/TicketTypesPage'))
const TicketTypeEditPage = lazy(() => import('./pages/team/TicketTypeEditPage'))
const TeamReportsPage = lazy(() => import('./pages/team/TeamReportsPage'))
const ApiKeysPage = lazy(() => import('./pages/team/ApiKeysPage'))

const fullPageLoader = <Center h="100vh"><Loader /></Center>

/** The public site (tesserari.com) and company subdomains (acme.tesserari.com) are one app;
 *  which routes exist depends on the hostname. The build's prerender step passes `publicSite`
 *  because it runs without a browser window. */
export default function App({ publicSite = isPublicSite() }: { publicSite?: boolean }) {
  return <Suspense fallback={fullPageLoader}>{publicSite ? <PublicSite /> : <CompanySite />}</Suspense>
}

function PublicSite() {
  const { pathname } = useLocation()
  useEffect(() => {
    // Prerendered pages arrive with the right title; this keeps it right as people click around.
    document.title = pageMeta(pathname)?.title ?? 'Tesserari'
  }, [pathname])
  return (
    <Routes>
      <Route path="/pilot" element={<PilotPage />} />
      <Route path="/articles" element={<ArticlesPage />} />
      <Route path="/articles/:slug" element={<ArticlePage />} />
      <Route path="/signup" element={<SignupPage />} />
      <Route path="/signup/success" element={<SignupSuccessPage />} />
      <Route path="/data-locations" element={<DataLocationsPage />} />
      <Route path="/privacy" element={<PrivacyPage />} />
      <Route path="/terms" element={<TermsPage />} />
      <Route path="/" element={<LandingPage />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

function CompanySite() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/" element={<RequireActive><HomePage /></RequireActive>} />
        <Route path="/admin" element={<RequireAdmin><AdminLayout /></RequireAdmin>}>
          <Route index element={<Navigate to="access-requests" replace />} />
          <Route path="access-requests" element={<AccessRequestsPage />} />
          <Route path="team-space-requests" element={<SpaceRequestsPage />} />
          <Route path="users" element={<UsersPage />} />
          <Route path="sso" element={<SsoPage />} />
          <Route path="business-hours" element={<BusinessHoursPage />} />
          <Route path="policies" element={<PoliciesPage />} />
          <Route path="reports" element={<ReportsPage />} />
          <Route path="api-access" element={<ApiAccessPage />} />
          <Route path="billing" element={<BillingPage />} />
        </Route>
        <Route path="/settings/notifications" element={<RequireActive><NotificationSettingsPage /></RequireActive>} />
        <Route path="/tickets/new" element={<RequireActive><NewTicketPage /></RequireActive>} />
        <Route path="/tickets/:code" element={<RequireActive><TicketPage /></RequireActive>} />
        <Route path="/teams/:spaceId" element={<RequireActive><TeamSpaceLayout /></RequireActive>}>
          <Route index element={<Navigate to="tickets" replace />} />
          <Route path="tickets" element={<TeamTicketsPage />} />
          <Route path="members" element={<MembersPage />} />
          <Route path="statuses" element={<StatusesPage />} />
          <Route path="ticket-types" element={<TicketTypesPage />} />
          <Route path="ticket-types/:typeId" element={<TicketTypeEditPage />} />
          <Route path="reports" element={<TeamReportsPage />} />
          <Route path="api" element={<ApiKeysPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AuthProvider>
  )
}

function RequireActive({ children }: { children: ReactNode }) {
  const { me, loading } = useAuth()
  if (loading) return fullPageLoader
  if (!me) return <Navigate to="/login" replace />
  if (me.status === 'pending') return <PendingPage />
  return children
}

function RequireAdmin({ children }: { children: ReactNode }) {
  const { me } = useAuth()
  return (
    <RequireActive>
      {me?.role === 'company_admin' ? children : <Navigate to="/" replace />}
    </RequireActive>
  )
}
