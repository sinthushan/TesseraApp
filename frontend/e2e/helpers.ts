import { createHmac, randomBytes } from 'node:crypto'
import { expect, type APIRequestContext, type Browser, type Page } from '@playwright/test'

// Shared by the browser tests. Servers and ports: see playwright.config.ts.
export const WEB = 'http://tessera.localhost:5174'
export const API = 'http://localhost:8001'
export const MAILPIT = process.env.MAILPIT_URL ?? 'http://localhost:8025'
export const IDP_ISSUER = process.env.E2E_OIDC_ISSUER ?? 'http://localhost:8080/default'
const WEBHOOK_SECRET = 'whsec_e2e'

/** A company slug, address and email domain unique to this test run. */
export function uniqueCompany(prefix: string) {
  const run = randomBytes(3).toString('hex')
  const slug = `${prefix}-${run}`
  const domain = `${slug}.example`
  return { run, slug, domain, url: `http://${slug}.tessera.localhost:5174` }
}

interface MailSummary { ID: string; Subject: string }

/** Waits for a new email to `to` whose subject contains `subject`; returns its text. */
export async function nextEmail(request: APIRequestContext, to: string, subject: string, seen: Set<string>) {
  let found: MailSummary | undefined
  await expect
    .poll(async () => {
      const res = await request.get(`${MAILPIT}/api/v1/search`, { params: { query: `to:"${to}"` } })
      const { messages } = (await res.json()) as { messages: MailSummary[] }
      found = messages.find((m) => m.Subject.includes(subject) && !seen.has(m.ID))
      return Boolean(found)
    }, { message: `email "${subject}" to ${to}`, timeout: 20_000 })
    .toBe(true)
  seen.add(found!.ID)
  const message = await request.get(`${MAILPIT}/api/v1/message/${found!.ID}`)
  return ((await message.json()) as { Text: string }).Text
}

export function codeIn(text: string): string {
  const match = text.match(/\b(\d{6})\b/)
  if (!match) throw new Error(`no 6-digit code in: ${text}`)
  return match[1]
}

export async function enterCode(page: Page, code: string) {
  await page.locator('input[inputmode="numeric"]').first().click()
  await page.keyboard.type(code)
}

/** What Stripe sends when Checkout completes, signed like Stripe signs it. */
export async function deliverCheckoutCompleted(request: APIRequestContext, run: string, metadata: Record<string, string>) {
  const payload = JSON.stringify({
    id: `evt_e2e_${run}`,
    object: 'event',
    type: 'checkout.session.completed',
    data: {
      object: { id: `cs_e2e_${run}`, object: 'checkout.session', customer: null, subscription: null, metadata },
    },
  })
  const timestamp = Math.floor(Date.now() / 1000)
  const signature = createHmac('sha256', WEBHOOK_SECRET).update(`${timestamp}.${payload}`).digest('hex')
  const res = await request.post(`${API}/api/billing/webhook`, {
    data: payload,
    headers: { 'content-type': 'application/json', 'stripe-signature': `t=${timestamp},v1=${signature}` },
  })
  expect(res.status(), await res.text()).toBe(200)
}

/** Fill in the mock identity provider's sign-in form. */
export async function signInAtIdp(page: Page, email: string, name: string) {
  await expect(page.locator('input[name="username"]')).toBeVisible()
  await page.locator('input[name="username"]').fill(email)
  await page.locator('textarea[name="claims"]').fill(JSON.stringify({ email, email_verified: true, name }))
  await page.getByRole('button', { name: 'Sign-in' }).click()
}

/** Call the company API as the page's signed-in user (shares its cookies; adds CSRF). */
export async function companyApi<T = unknown>(page: Page, companyUrl: string, method: string, path: string, body?: unknown): Promise<T> {
  const me = await page.request.get(`${companyUrl}/api/auth/me`)
  const { csrf_token: csrf } = (await me.json()) as { csrf_token: string }
  const res = await page.request.fetch(`${companyUrl}${path}`, {
    method,
    headers: { 'x-csrf-token': csrf, 'content-type': 'application/json' },
    data: body === undefined ? undefined : JSON.stringify(body),
  })
  expect(res.ok(), `${method} ${path}: ${await res.text()}`).toBe(true)
  return (await res.json()) as T
}

/** Sign up a company (payment simulated), sign its founder in and connect SSO. The
 *  Milestone 1 spec drives these screens step by step; later specs start from here. */
export async function companyWithSso(founder: Page, request: APIRequestContext, seen: Set<string>, prefix: string) {
  const company = uniqueCompany(prefix)
  const { run, slug, domain, url } = company
  const adminEmail = `ada@${domain}`

  await founder.goto(`${WEB}/signup`)
  await founder.getByLabel('Work email').fill(adminEmail)
  await founder.getByRole('button', { name: 'Email me a code' }).click()
  await enterCode(founder, codeIn(await nextEmail(request, adminEmail, 'code', seen)))
  await founder.getByRole('button', { name: 'Verify', exact: true }).last().click()
  await founder.getByLabel('Company name').fill('Acme')
  await founder.getByLabel('Tesserari address').fill(slug)
  await founder.getByLabel('Your name').fill('Ada')
  await founder.route('**/api/signup/checkout', (route) =>
    route.fulfill({ json: { checkout_url: `/signup/success?session_id=cs_e2e_${run}` } }),
  )
  await founder.getByRole('button', { name: 'Continue to payment' }).click()
  await expect(founder.getByRole('heading', { name: 'Payment received' })).toBeVisible()
  await deliverCheckoutCompleted(request, run, {
    email: adminEmail, email_domain: domain, company_name: 'Acme', slug, admin_name: 'Ada',
  })
  await nextEmail(request, adminEmail, 'is ready on Tesserari', seen)

  await founder.goto(`${url}/login`)
  await founder.getByLabel('Work email').fill(adminEmail)
  await founder.getByRole('button', { name: 'Continue' }).click()
  await enterCode(founder, codeIn(await nextEmail(request, adminEmail, 'sign-in code', seen)))
  await founder.getByRole('button', { name: 'Sign in' }).click()
  await expect(founder.getByRole('heading', { name: 'My team spaces' })).toBeVisible()

  await founder.goto(`${url}/admin/sso`)
  await founder.getByLabel('Issuer URL').fill(IDP_ISSUER)
  await founder.getByLabel('Client ID').fill('tessera-e2e')
  await founder.getByLabel('Client secret').fill('e2e-client-secret')
  await founder.getByRole('button', { name: 'Save' }).click()
  await founder.getByRole('link', { name: 'Test sign-in' }).click()
  await signInAtIdp(founder, adminEmail, 'Ada')
  await expect(founder.getByText('On: required for members')).toBeVisible()
  return company
}

/** A colleague signs in through SSO for the first time; they then wait for approval. */
export async function firstSsoSignIn(page: Page, companyUrl: string, email: string, name: string) {
  await page.goto(`${companyUrl}/login`)
  await page.getByLabel('Work email').fill(email)
  await page.getByRole('button', { name: 'Continue' }).click()
  await signInAtIdp(page, email, name)
  await expect(page.getByRole('heading', { name: 'Waiting for approval' })).toBeVisible()
}

/** Pick an option in a Mantine Select or MultiSelect (names of required fields end in " *"). */
export async function choose(page: Page, label: string, option: string | RegExp) {
  await page.getByRole('combobox', { name: new RegExp(`^${label}`) }).click()
  await page.getByRole('option', { name: option }).click()
}

export const PEOPLE = ['tess', 'max', 'rita', 'fay', 'nina'] as const
export type Who = (typeof PEOPLE)[number]
interface IdRow { id: string }

/**
 * The ticket specs' company: Operations (OPS) with Tess (team admin) and Max; Finance (FIN)
 * with Rita (team admin) and Fay; Nina in no team. Everyone is approved and signed in, each
 * in their own browser. `founder` is the company admin (Ada).
 */
export async function opsAndFinance(browser: Browser, request: APIRequestContext, seen: Set<string>, prefix: string) {
  const founder = await browser.newPage()
  const page = {} as Record<Who, Page>
  for (const p of PEOPLE) page[p] = await (await browser.newContext()).newPage()
  const company = await companyWithSso(founder, request, seen, prefix)
  const { url } = company
  for (const p of PEOPLE) {
    await firstSsoSignIn(page[p], url, `${p}@${company.domain}`, p[0].toUpperCase() + p.slice(1))
  }
  for (const req of await companyApi<IdRow[]>(founder, url, 'GET', '/api/admin/access-requests')) {
    await companyApi(founder, url, 'POST', `/api/admin/access-requests/${req.id}/approve`)
  }
  await companyApi(page.tess, url, 'POST', '/api/team-space-requests', { name: 'Operations', acronym: 'OPS' })
  await companyApi(page.rita, url, 'POST', '/api/team-space-requests', { name: 'Finance', acronym: 'FIN' })
  const spaces: Record<string, string> = {}
  for (const req of await companyApi<IdRow[]>(founder, url, 'GET', '/api/admin/team-space-requests')) {
    const approved = await companyApi<{ team_space_id: string; acronym: string }>(
      founder, url, 'POST', `/api/admin/team-space-requests/${req.id}/approve`)
    spaces[approved.acronym] = approved.team_space_id
  }
  const userId = async (who: Page, q: string) =>
    (await companyApi<IdRow[]>(who, url, 'GET', `/api/users/search?q=${q}`))[0].id
  await companyApi(page.tess, url, 'POST', `/api/teams/${spaces.OPS}/members`, { user_id: await userId(page.tess, 'max') })
  await companyApi(page.rita, url, 'POST', `/api/teams/${spaces.FIN}/members`, { user_id: await userId(page.rita, 'fay') })
  return { ...company, founder, page, spaces }
}
