import { expect, test, type Page } from '@playwright/test'
import { companyApi, companyWithSso, firstSsoSignIn } from './helpers.ts'

/**
 * Milestone 3, end to end in a real browser: requests between teams.
 * Rita (Finance) files an Access request with Operations, attaching a PDF: OPS-0001 lands in
 * the Operations basket. Max (Ops) takes it and asks Rita for more information; she answers
 * and sends it back; Max completes it. Rita files OPS-0002 linked to OPS-0001, and the link
 * shows on both. Fay (Finance) reads both tickets; Nina (no team) sees code and title only.
 */

interface IdRow { id: string }

/** Pick an option in a Mantine Select or MultiSelect (names of required fields end in " *"). */
async function choose(page: Page, label: string, option: string | RegExp) {
  await page.getByRole('combobox', { name: new RegExp(`^${label}`) }).click()
  await page.getByRole('option', { name: option }).click()
}

const PDF = { name: 'manager-approval.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.7 approved by Dana') }

test('a request goes from one team to another and is completed', async ({ browser, request }) => {
  const seen = new Set<string>()
  const founder = await browser.newPage()
  const people = ['tess', 'max', 'rita', 'fay', 'nina'] as const
  type Who = (typeof people)[number]
  const page = {} as Record<Who, Page>
  for (const p of people) page[p] = await (await browser.newContext()).newPage()
  let url = ''

  await test.step('setup: Operations (Tess, Max) takes Access requests; Finance is Rita and Fay', async () => {
    const company = await companyWithSso(founder, request, seen, 'm3')
    url = company.url
    for (const p of people) {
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
    await companyApi(page.tess, url, 'POST', `/api/teams/${spaces.OPS}/ticket-types`, {
      name: 'Access request', description: 'Access to a company system.',
      sla_business_hours: 16, sla_clock_start: 'first_assigned',
      fields: [
        { key: 'system', label: 'System', type: 'dropdown', required: true, options: ['VPN', 'Email', 'Payroll'] },
        { key: 'approval', label: 'Manager approval', type: 'file', required: true, max_files: 2, max_size_mb: 5 },
      ],
    })
  })

  const rita = page.rita
  const max = page.max

  /** Choose the Operations Access request type and fill in the form, with the PDF attached. */
  const fillAccessRequest = async (title: string) => {
    await choose(rita, 'Which team is this for?', 'Operations (OPS)')
    await choose(rita, 'What do you need?', 'Access request')
    await rita.getByRole('textbox', { name: /^Title/ }).fill(title)
    await choose(rita, 'System', 'VPN')
    const uploaded = rita.waitForResponse((r) => r.url().endsWith('/api/attachments') && r.status() === 201)
    await rita.locator('input[type="file"]').setInputFiles(PDF)
    await uploaded
  }

  await test.step('Rita files an Access request with Operations, attaching the approval', async () => {
    await rita.goto(url)
    await rita.getByRole('link', { name: 'File a ticket' }).click()
    await fillAccessRequest('VPN for new starter')
    await expect(rita.getByText('Access to a company system. · 16 business hours, from first assignment')).toBeVisible()
    await expect(rita.getByText(/^Filing for Finance/)).toBeVisible()
    await rita.getByRole('button', { name: 'File ticket' }).click()

    await expect(rita).toHaveURL(/\/tickets\/OPS-0001$/)
    await expect(rita.getByRole('heading', { name: 'OPS-0001' })).toBeVisible()
    await expect(rita.getByText('Operations basket')).toBeVisible()
    await expect(rita.getByRole('link', { name: /manager-approval\.pdf/ })).toBeVisible()
  })

  await test.step('Max takes it from the basket and asks Rita for more information', async () => {
    await max.goto(url)
    await max.getByRole('link', { name: 'Operations' }).click()
    await max.getByRole('link', { name: 'OPS-0001' }).click() // the basket is the first queue
    await max.getByRole('button', { name: 'Take it' }).click()
    await expect(max.getByText(/^Max took it/)).toBeVisible()

    await choose(max, 'Assign to', 'Rita (requester: ask for more information)')
    await max.getByRole('textbox', { name: 'Note (optional)' }).fill('Which VPN group?')
    await max.getByRole('button', { name: 'Assign', exact: true }).click()
    await expect(max.getByText(/^Max asked Rita for more information/)).toBeVisible()
    await expect(max.getByText('Only the assignee can comment or change this ticket.')).toBeVisible()
  })

  await test.step('Rita answers and sends it back', async () => {
    await rita.goto(url)
    await expect(rita.getByRole('heading', { name: 'Waiting on me' })).toBeVisible()
    await rita.getByRole('link', { name: 'OPS-0001' }).first().click()
    await expect(rita.getByText('Operations needs more information from you')).toBeVisible()
    await rita.getByRole('textbox', { name: 'Comment', exact: true }).fill('The Finance VPN group, please.')
    await rita.getByRole('button', { name: 'Comment', exact: true }).click()
    await expect(rita.getByText('The Finance VPN group, please.')).toBeVisible()
    await rita.getByRole('button', { name: 'Send back to Operations' }).click()
    await expect(rita.getByText(/^Rita sent it back to Max/)).toBeVisible()
  })

  await test.step('Max completes it with a comment; the ticket is final', async () => {
    await max.reload()
    await choose(max, 'New status', 'Completed')
    await max.getByRole('textbox', { name: 'Status comment' }).fill('Access granted.')
    await max.getByRole('button', { name: 'Change status' }).click()
    await expect(max.getByText(/Completed tickets are final/)).toBeVisible()
    await expect(max.getByText(/^Max changed the status from Open to Completed/)).toBeVisible()
    await expect(max.getByRole('button', { name: 'Change status' })).toHaveCount(0)
    await expect(max.getByRole('textbox', { name: 'Comment', exact: true })).toHaveCount(0)
  })

  await test.step('Rita files a follow-up linked to OPS-0001; both show the link', async () => {
    await rita.goto(`${url}/tickets/new`)
    await fillAccessRequest('VPN still failing')
    await choose(rita, 'Related tickets', 'OPS-0001 · VPN for new starter')
    await rita.getByRole('button', { name: 'File ticket' }).click()

    await expect(rita).toHaveURL(/\/tickets\/OPS-0002$/)
    await rita.getByRole('link', { name: 'OPS-0001', exact: true }).click()
    await expect(rita).toHaveURL(/\/tickets\/OPS-0001$/)
    await expect(rita.getByRole('link', { name: 'OPS-0002', exact: true })).toBeVisible()
  })

  await test.step("Fay, on Rita's team, reads the ticket and its file", async () => {
    const fay = page.fay
    await fay.goto(`${url}/tickets/OPS-0001`)
    await expect(fay.getByText('Access granted.')).toBeVisible()
    await expect(fay.getByText('The Finance VPN group, please.')).toBeVisible()
    const href = await fay.getByRole('link', { name: /manager-approval\.pdf/ }).getAttribute('href')
    const download = await fay.request.get(`${url}${href}`)
    expect(download.status()).toBe(200)
    expect(await download.text()).toBe('%PDF-1.7 approved by Dana')
    expect(download.headers()['content-disposition']).toContain('attachment')
  })

  await test.step('Nina, in no team, sees only the code, title and status', async () => {
    const nina = page.nina
    await nina.goto(`${url}/tickets/OPS-0001`)
    await expect(nina.getByText("You can't open this ticket")).toBeVisible()
    await expect(nina.getByRole('heading', { name: 'VPN for new starter' })).toBeVisible()
    await expect(nina.getByText('Access granted.')).toHaveCount(0)
    await expect(nina.getByRole('link', { name: /manager-approval\.pdf/ })).toHaveCount(0)
  })
})
