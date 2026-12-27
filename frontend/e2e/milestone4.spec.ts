import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { choose, companyApi, MAILPIT, nextEmail, opsAndFinance, type Who } from './helpers.ts'

/**
 * Milestone 4, end to end in a real browser with the background worker running: ticket emails.
 * Max comments on Rita's ticket and completes it: Rita gets one email with both. Rita turns
 * off comment emails for herself, and Max's next comment sends her nothing. The company
 * admin locks status emails on, and Rita can no longer turn them off.
 */

interface MailSummary { ID: string; Subject: string }
interface Filed { code: string }

/** Emails to `to` about ticket `code` so far. */
async function mailsAbout(request: APIRequestContext, to: string, code: string) {
  const res = await request.get(`${MAILPIT}/api/v1/search`, { params: { query: `to:"${to}"` } })
  const { messages } = (await res.json()) as { messages: MailSummary[] }
  return messages.filter((m) => m.Subject.startsWith(`[${code}]`))
}

test('ticket changes reach the requester and assignee by email, as they choose', async ({ browser, request }) => {
  const seen = new Set<string>()
  let url = ''
  let domain = ''
  let founder = {} as Page
  let page = {} as Record<Who, Page>
  let typeId = ''
  let maxId = ''
  const email = (who: Who) => `${who}@${domain}`

  await test.step('setup: Operations takes Laptop requests; Rita is in Finance', async () => {
    const company = await opsAndFinance(browser, request, seen, 'm4')
    ;({ url, domain, founder, page } = company)
    typeId = (await companyApi<{ id: string }>(page.tess, url, 'POST', `/api/teams/${company.spaces.OPS}/ticket-types`, {
      name: 'Laptop request', sla_business_hours: 8, sla_clock_start: 'requested', fields: [],
    })).id
    maxId = (await companyApi<{ id: string }[]>(page.tess, url, 'GET', '/api/users/search?q=max'))[0].id
  })

  const rita = page.rita
  const max = page.max
  const file = async (title: string) =>
    (await companyApi<Filed>(page.rita, url, 'POST', '/api/tickets', { ticket_type_id: typeId, title, answers: {} })).code
  const take = (code: string) =>
    companyApi(page.max, url, 'POST', `/api/tickets/${code}/assign`, { assignee_id: maxId })

  await test.step('Max takes OPS-0001: Rita hears who has it', async () => {
    const code = await file('New laptop for Sam')
    expect(code).toBe('OPS-0001')
    expect(await mailsAbout(request, email('rita'), code)).toHaveLength(0) // filing sends nothing
    await take(code)
    const text = await nextEmail(request, email('rita'), '[OPS-0001] New laptop for Sam: Max took it', seen)
    expect(text).toContain('Status: Open · Assignee: Max')
    await nextEmail(request, email('max'), '[OPS-0001] New laptop for Sam: You took it', seen)
  })

  await test.step('Max comments, then completes it: Rita gets one email with both', async () => {
    await page.max.goto(`${url}/tickets/OPS-0001`)
    await max.getByRole('textbox', { name: 'Comment', exact: true }).fill('Which size do you need?')
    await max.getByRole('button', { name: 'Comment', exact: true }).click()
    await expect(max.getByText('Which size do you need?')).toBeVisible()
    await choose(max, 'New status', 'Completed')
    await max.getByRole('textbox', { name: 'Status comment' }).fill('Ordered the 14-inch one.')
    await max.getByRole('button', { name: 'Change status' }).click()
    await expect(max.getByText(/Completed tickets are final/)).toBeVisible()

    const text = await nextEmail(request, email('rita'),
      '[OPS-0001] New laptop for Sam: Max commented and Max changed the status to Completed', seen)
    expect(text).toContain('    > Which size do you need?')
    expect(text).toContain('    > Ordered the 14-inch one.')
    expect(text).toContain('Max changed the status to Completed (was Open).')
    expect(text).toContain(`${url}/tickets/OPS-0001`)
    expect(text).toContain(`${url}/settings/notifications`)
    await nextEmail(request, email('max'), '[OPS-0001] New laptop for Sam: You commented', seen)
    expect(await mailsAbout(request, email('rita'), 'OPS-0001')).toHaveLength(2) // took it; comment + done
  })

  await test.step('Rita turns off comment emails for herself', async () => {
    await rita.goto(url)
    await rita.getByRole('link', { name: 'Notifications' }).click()
    await expect(rita.getByRole('heading', { name: 'Ticket emails' })).toBeVisible()
    await expect(rita.getByText("Following your company's default (on).")).toHaveCount(4) // the three ticket emails and SLA warnings (M5)
    await rita.getByRole('switch', { name: 'New comments' }).click()
    await expect(rita.getByText("Your choice. Your company's default is on.")).toBeVisible()
    await expect(rita.getByRole('switch', { name: 'New comments' })).not.toBeChecked()

    const code = await file('Charger for Sam')
    await take(code)
    await nextEmail(request, email('rita'), `[${code}] Charger for Sam: Max took it`, seen)
    await nextEmail(request, email('max'), `[${code}] Charger for Sam: You took it`, seen)
    await companyApi(page.max, url, 'POST', `/api/tickets/${code}/comments`, { body: 'Shipping Monday.' })
    // Max (the assignee) still hears about the comment; Rita doesn't.
    await nextEmail(request, email('max'), `[${code}] Charger for Sam: You commented`, seen)
    expect(await mailsAbout(request, email('rita'), code)).toHaveLength(1)
  })

  await test.step('The company locks status emails on; Rita can no longer turn them off', async () => {
    await founder.goto(`${url}/admin/policies`)
    await founder.getByRole('checkbox', { name: 'Status changes: lock for everyone' }).check()
    await founder.getByRole('button', { name: 'Save policies' }).click()
    await expect(founder.getByText('Policies saved.')).toBeVisible()

    await rita.reload()
    await expect(rita.getByRole('switch', { name: 'Status changes' })).toBeDisabled()
    await expect(rita.getByRole('switch', { name: 'Status changes' })).toBeChecked()
    await expect(rita.getByText('Set by your company (on).')).toBeVisible()
    await expect(rita.getByRole('switch', { name: 'New comments' })).toBeEnabled()
  })
})
