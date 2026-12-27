import { expect, test, type Page } from '@playwright/test'
import { companyApi, companyWithSso, firstSsoSignIn } from './helpers.ts'

/**
 * Milestone 2, end to end in a real browser: a team admin runs their own team space.
 * Tess (team admin of Operations) adds her colleague Max, creates an "Access request"
 * ticket type with a form and a 16-business-hour SLA, checks the form in the preview,
 * and edits the team's statuses. Max then sees all of it, read-only.
 *
 * The company, its SSO and the approvals were driven through the browser by the
 * Milestone 1 spec; here they're set up quickly so this spec stays about team spaces.
 */

interface AccessRequest { id: string }
interface SpaceRequest { id: string }

/** Pick an option in a Mantine Select. */
async function choose(page: Page, label: string, option: string) {
  // Required fields' names end in " *", so match from the start.
  await page.getByRole('combobox', { name: new RegExp(`^${label}`) }).click()
  await page.getByRole('option', { name: option, exact: true }).click()
}

test('a team admin sets up their team space; a member sees it read-only', async ({ browser, request }) => {
  const seen = new Set<string>()
  const founder = await browser.newPage()
  const tess = await (await browser.newContext()).newPage()
  const max = await (await browser.newContext()).newPage()
  let companyUrl = ''
  let tessEmail = ''
  let maxEmail = ''

  await test.step('setup: a company where Tess is team admin of Operations and Max is approved', async () => {
    const company = await companyWithSso(founder, request, seen, 'ops')
    companyUrl = company.url
    tessEmail = `tess@${company.domain}`
    maxEmail = `max@${company.domain}`
    await firstSsoSignIn(tess, companyUrl, tessEmail, 'Tess')
    await firstSsoSignIn(max, companyUrl, maxEmail, 'Max')

    const pending = await companyApi<AccessRequest[]>(founder, companyUrl, 'GET', '/api/admin/access-requests')
    for (const req of pending) {
      await companyApi(founder, companyUrl, 'POST', `/api/admin/access-requests/${req.id}/approve`)
    }
    await companyApi(tess, companyUrl, 'POST', '/api/team-space-requests',
      { name: 'Operations', acronym: 'OPS', reason: 'Requests arrive by email.' })
    const [space] = await companyApi<SpaceRequest[]>(founder, companyUrl, 'GET', '/api/admin/team-space-requests')
    await companyApi(founder, companyUrl, 'POST', `/api/admin/team-space-requests/${space.id}/approve`)
  })

  await test.step('Tess opens her team space and adds Max', async () => {
    await tess.goto(companyUrl)
    await tess.getByRole('link', { name: 'Operations' }).click()
    await expect(tess.getByRole('heading', { name: 'Operations' })).toBeVisible()
    await expect(tess.getByText('You can manage this team')).toBeVisible()
    await tess.getByRole('tab', { name: 'Members' }).click() // team spaces open on Tickets

    await tess.getByRole('combobox', { name: 'Person' }).fill('Max')
    await tess.getByRole('option', { name: `Max (${maxEmail})` }).click()
    await tess.getByRole('button', { name: 'Add', exact: true }).click()
    const row = tess.getByRole('row').filter({ hasText: maxEmail })
    await expect(row).toContainText('Member')
    await expect(row.getByRole('button', { name: 'Make team admin' })).toBeVisible()
  })

  await test.step('Tess creates the Access request ticket type, form and SLA', async () => {
    await tess.getByRole('tab', { name: 'Ticket types' }).click()
    await tess.getByRole('link', { name: 'New ticket type' }).click()
    await tess.getByRole('textbox', { name: /^Name/ }).fill('Access request')
    await tess.getByLabel('Description').fill('Ask Ops for access to a system.')

    await tess.getByRole('switch', { name: 'This ticket type has an SLA' }).check()
    await tess.getByLabel('Complete within (business hours)').fill('16')
    await tess.getByLabel("When it's first assigned to someone in this team").check()

    const addField = async (type: string, label: string, setUp?: () => Promise<void>) => {
      await tess.getByRole('button', { name: 'Add field' }).click()
      const drawer = tess.getByRole('dialog', { name: 'Add a field' })
      await choose(tess, 'Field type', type)
      await drawer.getByRole('textbox', { name: /^Label/ }).fill(label)
      await setUp?.()
      await drawer.getByRole('button', { name: 'Add field' }).click()
      await expect(drawer).toBeHidden()
    }
    await addField('Short text', 'Account name', () => tess.getByLabel('Required', { exact: true }).check())
    await addField('Dropdown (pick one)', 'System', async () => {
      await tess.getByLabel('Options').fill('VPN\nEmail\nPayroll')
      await tess.getByLabel('Required', { exact: true }).check()
    })
    await addField('Date', 'Start date')
    await addField('File upload', 'Manager approval')

    // The builder lists the four fields, with keys made from their labels.
    for (const key of ['account_name', 'system', 'start_date', 'manager_approval']) {
      await expect(tess.getByText(key, { exact: true })).toBeVisible()
    }
  })

  await test.step('the preview checks answers the way ticket creation will', async () => {
    await tess.getByRole('button', { name: 'Check answers' }).click()
    await expect(tess.getByText('This field is required.')).toHaveCount(2)

    await tess.getByRole('textbox', { name: /^Account name/ }).fill('jdoe')
    await choose(tess, 'System', 'VPN')
    await tess.getByRole('button', { name: 'Check answers' }).click()
    await expect(tess.getByText('These answers would be accepted.')).toBeVisible()
  })

  await test.step('Tess saves the ticket type', async () => {
    await tess.getByRole('button', { name: 'Create ticket type' }).click()
    const row = tess.getByRole('row').filter({ hasText: 'Access request' })
    await expect(row).toContainText('16 business hours, from first assignment')
    await expect(row).toContainText('Version 1')
  })

  await test.step('Tess adds a status to her team', async () => {
    await tess.getByRole('tab', { name: 'Statuses' }).click()
    await tess.getByLabel('New status').fill('Waiting on vendor')
    await tess.getByRole('button', { name: 'Add status' }).click()
    await tess.getByRole('button', { name: 'Save statuses' }).click()
    await expect(tess.getByText('Statuses saved.')).toBeVisible()

    await tess.reload() // what the server stored
    // Status names are input values, which text locators don't see; poll until loaded.
    await expect.poll(() => tess.getByRole('textbox', { name: /^Status \d+$/ }).evaluateAll(
      (inputs) => inputs.map((i) => (i as unknown as { value: string }).value)))
      .toContain('Waiting on vendor')
  })

  await test.step('Max sees the team space, read-only', async () => {
    await max.goto(companyUrl)
    await max.getByRole('link', { name: 'Operations' }).click()
    await expect(max.getByRole('heading', { name: 'Operations' })).toBeVisible()
    await expect(max.getByText('You can manage this team')).toHaveCount(0)
    await max.getByRole('tab', { name: 'Members' }).click()
    await expect(max.getByRole('row').filter({ hasText: tessEmail })).toContainText('Team admin')
    await expect(max.getByText('Add a member')).toHaveCount(0)
    await expect(max.getByRole('button', { name: 'Remove' })).toHaveCount(0)

    await max.getByRole('tab', { name: 'Ticket types' }).click()
    await expect(max.getByRole('link', { name: 'Access request' })).toBeVisible()
    await expect(max.getByRole('link', { name: 'New ticket type' })).toHaveCount(0)
    await expect(max.getByRole('button', { name: 'Archive' })).toHaveCount(0)
    await max.getByRole('link', { name: 'Access request' }).click()
    await expect(max.getByRole('textbox', { name: /^Name/ })).toBeDisabled()
    await expect(max.getByText('account_name', { exact: true })).toBeVisible()
    await expect(max.getByRole('button', { name: 'Add field' })).toHaveCount(0)
    await expect(max.getByRole('button', { name: /Save ticket type|Create ticket type/ })).toHaveCount(0)

    await max.getByRole('tab', { name: 'Statuses' }).click()
    await expect(max.getByText("Your team admins choose this team's statuses.")).toBeVisible()
    await expect(max.getByText('Waiting on vendor')).toBeVisible()
    await expect(max.getByRole('button', { name: 'Save statuses' })).toHaveCount(0)
  })
})
