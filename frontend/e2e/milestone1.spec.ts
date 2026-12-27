import { createHmac, randomBytes } from 'node:crypto'
import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

/**
 * Milestone 1, end to end in a real browser:
 * sign up -> payment -> founding admin signs in with an emailed code -> connects SSO ->
 * a colleague signs in through SSO and waits for approval -> admin approves ->
 * colleague requests the "Operations / OPS" team space -> admin approves ->
 * colleague sees the space as its team admin.
 *
 * Stripe's hosted Checkout page isn't driven here (it's Stripe's UI, and test-mode pages
 * change without notice). The test stops at "Continue to payment" and delivers the
 * checkout.session.completed webhook Stripe would send, signed with the test secret.
 * The Checkout integration itself is covered by the backend tests.
 */

const WEB = 'http://tessera.localhost:5174'
const API = 'http://localhost:8001'
const MAILPIT = process.env.MAILPIT_URL ?? 'http://localhost:8025'
const IDP_ISSUER = process.env.E2E_OIDC_ISSUER ?? 'http://localhost:8080/default'
const WEBHOOK_SECRET = 'whsec_e2e'

const run = randomBytes(3).toString('hex')
const slug = `acme-${run}`
const domain = `acme-${run}.example`
const adminEmail = `ada@${domain}`
const memberEmail = `grace@${domain}`
const companyUrl = `http://${slug}.tessera.localhost:5174`

// ---------- helpers ----------

interface MailSummary { ID: string; Subject: string }

/** Waits for a new email to `to` whose subject contains `subject`; returns its text. */
async function nextEmail(request: APIRequestContext, to: string, subject: string, seen: Set<string>) {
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

function codeIn(text: string): string {
  const match = text.match(/\b(\d{6})\b/)
  if (!match) throw new Error(`no 6-digit code in: ${text}`)
  return match[1]
}

async function enterCode(page: Page, code: string) {
  await page.locator('input[inputmode="numeric"]').first().click()
  await page.keyboard.type(code)
}

/** What Stripe sends when Checkout completes, signed like Stripe signs it. */
async function deliverCheckoutCompleted(request: APIRequestContext, metadata: Record<string, string>) {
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

async function signInAtIdp(page: Page, email: string, name: string) {
  await expect(page.locator('input[name="username"]')).toBeVisible()
  await page.locator('input[name="username"]').fill(email)
  await page.locator('textarea[name="claims"]').fill(JSON.stringify({ email, email_verified: true, name }))
  await page.getByRole('button', { name: 'Sign-in' }).click()
}

// ---------- the journey ----------

test('a company goes from sign-up to an approved team space', async ({ browser, request }) => {
  const seen = new Set<string>()
  const founder = await browser.newPage()

  await test.step('founder signs up on the public site', async () => {
    await founder.goto(`${WEB}/signup`)
    await founder.getByLabel('Work email').fill(adminEmail)
    await founder.getByRole('button', { name: 'Email me a code' }).click()
    await enterCode(founder, codeIn(await nextEmail(request, adminEmail, 'code', seen)))
    await founder.getByRole('button', { name: 'Verify', exact: true }).last().click()

    await founder.getByLabel('Company name').fill('Acme')
    await founder.getByLabel('Tessera address').fill(slug)
    await founder.getByLabel('Your name').fill('Ada')

    // Stand in for Stripe Checkout: keep the founder on our site, then send the webhook.
    await founder.route('**/api/signup/checkout', (route) =>
      route.fulfill({ json: { checkout_url: `/signup/success?session_id=cs_e2e_${run}` } }),
    )
    await founder.getByRole('button', { name: 'Continue to payment' }).click()
    await expect(founder.getByRole('heading', { name: 'Payment received' })).toBeVisible()
    await deliverCheckoutCompleted(request, {
      email: adminEmail, email_domain: domain, company_name: 'Acme', slug, admin_name: 'Ada',
    })

    const welcome = await nextEmail(request, adminEmail, 'is ready on Tessera', seen)
    expect(welcome).toContain(companyUrl)
  })

  await test.step('founding admin signs in with an emailed code', async () => {
    await founder.goto(`${companyUrl}/login`)
    await founder.getByLabel('Work email').fill(adminEmail)
    await founder.getByRole('button', { name: 'Continue' }).click()
    await enterCode(founder, codeIn(await nextEmail(request, adminEmail, 'sign-in code', seen)))
    await founder.getByRole('button', { name: 'Sign in' }).click()
    await expect(founder.getByRole('heading', { name: 'My team spaces' })).toBeVisible()
  })

  await test.step('admin connects and tests SSO', async () => {
    await founder.getByRole('link', { name: 'Admin console' }).click()
    await founder.getByRole('link', { name: 'Single sign-on' }).click()
    await founder.getByLabel('Issuer URL').fill(IDP_ISSUER)
    await founder.getByLabel('Client ID').fill('tessera-e2e')
    await founder.getByLabel('Client secret').fill('e2e-client-secret')
    await founder.getByRole('button', { name: 'Save' }).click()
    await expect(founder.getByText('Saved, not tested yet')).toBeVisible()

    await founder.getByRole('link', { name: 'Test sign-in' }).click()
    await signInAtIdp(founder, adminEmail, 'Ada')
    await expect(founder.getByText('On: required for members')).toBeVisible()
  })

  const colleagueContext = await browser.newContext()
  const colleague = await colleagueContext.newPage()

  await test.step('a colleague signs in through SSO and waits for approval', async () => {
    await colleague.goto(`${companyUrl}/login`)
    await colleague.getByLabel('Work email').fill(memberEmail)
    await colleague.getByRole('button', { name: 'Continue' }).click()
    await signInAtIdp(colleague, memberEmail, 'Grace')
    await expect(colleague.getByRole('heading', { name: 'Waiting for approval' })).toBeVisible()
  })

  await test.step('admin approves the colleague', async () => {
    await founder.goto(`${companyUrl}/admin/access-requests`)
    const row = founder.getByRole('row').filter({ hasText: memberEmail })
    await row.getByRole('button', { name: 'Approve' }).click()
    await expect(row).toHaveCount(0)
  })

  await test.step('colleague requests the Operations team space', async () => {
    await colleague.reload()
    await expect(colleague.getByRole('heading', { name: 'My team spaces' })).toBeVisible()
    await colleague.getByLabel('Team name').fill('Operations')
    await colleague.getByLabel('Acronym').fill('OPS')
    await colleague.getByLabel('Why does your team need it?').fill('Requests to Ops arrive by email today.')
    await colleague.getByRole('button', { name: 'Send request' }).click()
    await expect(colleague.getByRole('row').filter({ hasText: 'Operations' })).toBeVisible()
  })

  await test.step('admin approves the team space', async () => {
    await founder.goto(`${companyUrl}/admin/team-space-requests`)
    const row = founder.getByRole('row').filter({ hasText: 'Operations' })
    await row.getByRole('button', { name: 'Approve' }).click()
    await expect(row).toHaveCount(0)
  })

  await test.step('colleague sees the space, as its team admin', async () => {
    await colleague.reload()
    // The space itself (acronym, name, role), not the "Operations (OPS) approved" request row.
    await expect(colleague.getByRole('row', { name: 'OPS Operations Team admin' })).toBeVisible()
    await expect(colleague.getByRole('row', { name: 'Operations (OPS) approved' })).toBeVisible()
  })
})
