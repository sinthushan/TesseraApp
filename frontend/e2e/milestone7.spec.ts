import { execFileSync } from 'node:child_process'
import { expect, test, type Page } from '@playwright/test'
import { codeIn, companyApi, enterCode, nextEmail, opsAndFinance, uniqueCompany, type Who } from './helpers.ts'

/**
 * Milestone 7, end to end: the internal pilot.
 *  1. Tesserari staff create a pilot company from the command line; its admin signs in, sees the
 *     free pilot's end date and a Subscribe button; once the pilot is ended, a prompt to subscribe.
 *  2. A ticket is sent back to its requester once before work starts, then completed: the
 *     team's report shows 0% arrived complete and 1 typical round.
 *  3. Files are checked for viruses before anyone can download them: the EICAR test file is
 *     removed (and its uploader told), a clean file becomes a download.
 */

/** `python -m app.pilot …` against the browser tests' database (playwright.config.ts). */
function pilot(...args: string[]): string {
  return execFileSync(process.env.E2E_PYTHON ?? '.venv/bin/python', ['-m', 'app.pilot', ...args], {
    cwd: '../backend',
    encoding: 'utf8',
    env: {
      ...process.env,
      TESSERA_DATABASE_URL:
        process.env.E2E_DATABASE_URL ?? 'postgresql+psycopg://tessera:tessera@localhost:55432/tessera_e2e',
      TESSERA_PUBLIC_BASE_URL: 'http://tessera.localhost:5174',
      TESSERA_BASE_DOMAIN: 'tessera.localhost',
      TESSERA_EMAIL_BACKEND: 'smtp',
      TESSERA_SMTP_HOST: 'localhost',
      TESSERA_SMTP_PORT: '1025',
      TESSERA_STRIPE_SECRET_KEY: '',
    },
  })
}

function daysFromNow(days: number): string {
  return new Date(Date.now() + days * 86_400_000).toISOString().slice(0, 10)
}

test('a pilot company uses Tesserari free until its end date, then is asked to subscribe', async ({ page, request }) => {
  const seen = new Set<string>()
  const { slug, domain, url } = uniqueCompany('m7p')
  const admin = `ada@${domain}`

  await test.step('Tesserari staff create the pilot; its admin is emailed', async () => {
    const out = pilot('create', '--name', 'Pilotco', '--slug', slug, '--admin-email', admin,
      '--admin-name', 'Ada', '--until', daysFromNow(30))
    expect(out).toContain(`Created Pilotco at http://${slug}.tessera.localhost:5174`)
    await nextEmail(request, admin, 'is ready on Tesserari', seen)
  })

  await test.step('the admin signs in and sees the pilot', async () => {
    await page.goto(`${url}/login`)
    await page.getByLabel('Work email').fill(admin)
    await page.getByRole('button', { name: 'Continue' }).click()
    await enterCode(page, codeIn(await nextEmail(request, admin, 'sign-in code', seen)))
    await page.getByRole('button', { name: 'Sign in' }).click()
    await expect(page.getByText(/Pilotco is on a free Tesserari pilot until \w+ \d+, \d{4}\./)).toBeVisible()
  })

  await test.step('Billing offers Subscribe, which goes to Stripe Checkout', async () => {
    await page.goto(`${url}/admin/billing`)
    await expect(page.getByText(/You're on a free pilot until/)).toBeVisible()
    await expect(page.getByRole('button', { name: 'Manage billing in Stripe' })).toHaveCount(0)
    // The browser tests make no Stripe calls: stand in for the Checkout URL the API returns.
    await page.route('**/api/admin/billing/subscribe', (route) =>
      route.fulfill({ json: { url: `${url}/admin/billing?subscribed=1` } }))
    await page.getByRole('button', { name: 'Subscribe' }).click()
    await expect(page).toHaveURL(/subscribed=1/)
    await expect(page.getByText(/Thanks! Your subscription is being set up/)).toBeVisible()
  })

  await test.step('once the pilot has ended, the app stops and asks to subscribe', async () => {
    expect(pilot('end', slug)).toContain("Pilotco's pilot has ended.")
    await page.goto(url)
    await expect(page.getByText(/Your company's pilot ended on/)).toBeVisible()
    await expect(page.getByRole('link', { name: 'Subscribe to keep using Tesserari' })).toBeVisible()
    const blocked = await page.request.get(`${url}/api/tickets?scope=mine`)
    expect(blocked.status()).toBe(402)
    expect((await blocked.json()).detail).toMatch(/pilot ended on .*subscribe under Admin → Billing/)
  })
})

const EICAR = String.raw`X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*`

test('the baseline metrics count back-and-forth, and files are virus-checked', async ({ browser, request }) => {
  const seen = new Set<string>()
  let url = ''
  let domain = ''
  let ops = ''
  let page = {} as Record<Who, Page>
  let typeId = ''

  await test.step('setup: Operations takes access requests with an approval file', async () => {
    const company = await opsAndFinance(browser, request, seen, 'm7')
    ;({ url, domain, page } = company)
    ops = company.spaces.OPS
    typeId = (await companyApi<{ id: string }>(page.tess, url, 'POST', `/api/teams/${ops}/ticket-types`, {
      name: 'Access request', sla_business_hours: null, sla_clock_start: 'requested',
      fields: [
        { key: 'system', label: 'System', type: 'dropdown', required: true, options: ['VPN', 'Email'] },
        { key: 'approval', label: 'Approval', type: 'file', required: false },
      ],
    })).id
  })

  await test.step('a ticket goes back to its requester once, then is worked and completed', async () => {
    const { code } = await companyApi<{ code: string }>(page.rita, url, 'POST', '/api/tickets', {
      ticket_type_id: typeId, title: 'VPN for the auditors', answers: { system: 'VPN' },
    })
    const idOf = async (q: string) => (await companyApi<{ id: string }[]>(page.max, url, 'GET', `/api/users/search?q=${q}`))[0].id
    await companyApi(page.max, url, 'POST', `/api/tickets/${code}/assign`,
      { assignee_id: await idOf('rita'), comment: 'Which auditors, and until when?' })
    await companyApi(page.rita, url, 'POST', `/api/tickets/${code}/send-back`,
      { comment: 'The two from the audit firm, until March 31.' })
    // Sending it back returns it to Max, who asked.
    await companyApi(page.max, url, 'POST', `/api/tickets/${code}/status`, { status: 'In Progress' })
    await companyApi(page.max, url, 'POST', `/api/tickets/${code}/status`, { status: 'Completed' })
  })

  await test.step("Operations' report: 0% arrived complete, 1 typical round", async () => {
    const tess = page.tess
    await tess.goto(`${url}/teams/${ops}/tickets`)
    await tess.getByRole('tab', { name: 'Reports' }).click()
    await expect(tess.getByText('Back-and-forth before work starts')).toBeVisible()
    await expect(tess.getByText('0 of 1 started without asking the requester for more')).toBeVisible()
    const typical = tess.getByText('Typical rounds').locator('..')
    await expect(typical).toContainText('1times sent back to the requester')
  })

  await test.step('an infected upload is removed and its uploader told; a clean one downloads', async () => {
    const rita = page.rita
    const me = await rita.request.get(`${url}/api/auth/me`)
    const csrf = ((await me.json()) as { csrf_token: string }).csrf_token
    const upload = async (name: string, body: string) => {
      const res = await rita.request.post(`${url}/api/attachments`, {
        headers: { 'x-csrf-token': csrf },
        multipart: { files: { name, mimeType: 'application/pdf', buffer: Buffer.from(body) } },
      })
      expect(res.status(), await res.text()).toBe(201)
      return ((await res.json()) as { id: string }[])[0].id
    }
    const fileTicket = async (title: string, id: string) => (await companyApi<{ code: string }>(rita, url, 'POST',
      '/api/tickets', { ticket_type_id: typeId, title, answers: { system: 'Email', approval: [id] } })).code

    const infected = await upload('invoice.pdf', EICAR)
    await rita.goto(`${url}/tickets/${await fileTicket('Mailbox for the auditors', infected)}`)
    // The worker (polling every second here) reads the scan; the page refreshes itself.
    await expect(rita.getByText('removed: failed a virus scan')).toBeVisible({ timeout: 20_000 })
    await expect(rita.getByRole('link', { name: /invoice\.pdf/ })).toHaveCount(0)
    expect((await rita.request.get(`${url}/api/attachments/${infected}`)).status()).toBe(410)
    expect(await nextEmail(request, `rita@${domain}`, 'Your file invoice.pdf was removed', seen))
      .toContain('failed a virus scan')

    const clean = await upload('approval.pdf', '%PDF-1.7 approved by Dana')
    await rita.goto(`${url}/tickets/${await fileTicket('Mailbox for the auditors, take two', clean)}`)
    const link = rita.getByRole('link', { name: /approval\.pdf/ })
    await expect(link).toBeVisible({ timeout: 20_000 })
    const download = await page.max.request.get(`${url}${await link.getAttribute('href')}`)
    expect(download.status()).toBe(200)
    expect(await download.text()).toBe('%PDF-1.7 approved by Dana')
  })
})
