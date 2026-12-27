import { expect, test, type Page } from '@playwright/test'
import { choose, companyApi, opsAndFinance, type Who } from './helpers.ts'

/**
 * Milestone 5, end to end: SLAs and reports. The company works around the clock (so business
 * time is wall-clock time here) and Access requests have a 2-hour SLA from first assignment.
 * Max takes Rita's request: it's on track in the queue and on the ticket. He asks Rita for
 * more information: paused. She answers, he completes it: met. The Operations Reports tab
 * shows 1 completed and 100% met, with the ticket in the CSV; the company admin's Reports
 * page shows Operations' numbers.
 */

const ALL_DAY = Object.fromEntries(
  ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'].map((d) => [d, [['00:00', '23:59']]]),
)

test('a ticket is measured against its SLA, and the team and company see the numbers', async ({ browser, request }) => {
  const seen = new Set<string>()
  let url = ''
  let founder = {} as Page
  let page = {} as Record<Who, Page>
  let ops = ''
  let code = ''

  await test.step('setup: a 24/7 calendar and a 2-hour SLA from first assignment', async () => {
    const company = await opsAndFinance(browser, request, seen, 'm5')
    ;({ url, founder, page } = company)
    ops = company.spaces.OPS
    await companyApi(founder, url, 'PUT', '/api/admin/business-hours', {
      timezone: 'America/Toronto', weekly: ALL_DAY, holidays: [],
    })
    const typeId = (await companyApi<{ id: string }>(page.tess, url, 'POST', `/api/teams/${ops}/ticket-types`, {
      name: 'Access request', sla_business_hours: 2, sla_clock_start: 'first_assigned', fields: [],
    })).id
    code = (await companyApi<{ code: string }>(page.rita, url, 'POST', '/api/tickets', {
      ticket_type_id: typeId, title: 'VPN access for Sam', answers: {},
    })).code
  })

  const max = page.max
  const id = async (q: string) => (await companyApi<{ id: string }[]>(max, url, 'GET', `/api/users/search?q=${q}`))[0].id

  await test.step('in the basket the clock has not started', async () => {
    await max.goto(`${url}/teams/${ops}/tickets`)
    await expect(max.getByRole('row', { name: new RegExp(code) })).toContainText('Not started')
  })

  await test.step('Max takes it: on track, in the queue and on the ticket', async () => {
    await companyApi(max, url, 'POST', `/api/tickets/${code}/assign`, { assignee_id: await id('max') })
    await max.goto(`${url}/teams/${ops}/tickets`)
    await max.getByText('All open').click()
    const row = max.getByRole('row', { name: new RegExp(code) })
    await expect(row).toContainText('On track')
    await expect(row).toContainText(/(2h|1h 5\dm) left · due/)

    await choose(max, 'Filter by SLA', 'Breached')
    await expect(max.getByText('No open tickets.')).toBeVisible()
    await choose(max, 'Filter by SLA', 'On track')
    await expect(max.getByRole('row', { name: new RegExp(code) })).toBeVisible()

    await max.goto(`${url}/tickets/${code}`)
    await expect(max.getByText('On track')).toBeVisible()
    await expect(max.getByText('2 business hours, from first assignment')).toBeVisible()
  })

  await test.step('with Rita for more information, the clock is paused', async () => {
    await companyApi(max, url, 'POST', `/api/tickets/${code}/assign`, {
      assignee_id: await id('rita'), comment: 'Which VPN group?',
    })
    await max.reload()
    await expect(max.getByText('Paused', { exact: true })).toBeVisible()
    await expect(max.getByText(/left · with the requester/)).toBeVisible()
  })

  await test.step('Rita answers and Max completes it: SLA met', async () => {
    await companyApi(page.rita, url, 'POST', `/api/tickets/${code}/send-back`, { comment: 'Finance.' })
    await companyApi(max, url, 'POST', `/api/tickets/${code}/status`, { status: 'Completed' })
    await max.reload()
    await expect(max.getByText('Met', { exact: true })).toBeVisible()
  })

  await test.step("Operations' Reports tab: 1 completed, 100% met, and the CSV", async () => {
    const tess = page.tess
    await tess.goto(`${url}/teams/${ops}/tickets`)
    await tess.getByRole('tab', { name: 'Reports' }).click()
    await expect(tess.getByText('100%')).toBeVisible()
    await expect(tess.getByText('1 of 1 met')).toBeVisible()
    await expect(tess.getByRole('progressbar', { name: 'Access request: 1' })).toBeVisible()

    const href = await tess.getByRole('link', { name: 'Download CSV' }).getAttribute('href')
    const csv = await tess.request.get(`${url}${href}`)
    expect(csv.status()).toBe(200)
    expect(csv.headers()['content-disposition']).toContain('attachment')
    const text = await csv.text()
    expect(text).toContain('Code,Title,Type,Status')
    expect(text).toContain(`${code},VPN access for Sam,Access request,Completed,Rita,Finance,Max`)
  })

  await test.step("the company admin's Reports page lists every team's numbers", async () => {
    await founder.goto(`${url}/admin`)
    await founder.getByRole('link', { name: 'Reports' }).click()
    const row = founder.getByRole('row', { name: /Operations/ })
    await expect(row).toContainText('100%')
    await expect(row).toContainText('1 of 1')
    await expect(founder.getByRole('row', { name: /Finance/ })).toBeVisible()
  })
})
