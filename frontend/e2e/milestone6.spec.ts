import { expect, test, type Page } from '@playwright/test'
import { companyApi, opsAndFinance, type Who } from './helpers.ts'

/**
 * Milestone 6, end to end: API automation. Tess (Operations' team admin) asks for a key; the
 * company admin approves it ($50 a month); Tess creates its secret and copies it from the
 * modal. A script acting as Max files 3 tickets in one call (one is missing a required field,
 * so 2 are saved), lists Operations' basket by type and status, assigns both to Max and
 * completes them with a comment. The ticket page shows "Max (via API key Nightly import)".
 * Tess revokes the key and the next call is refused.
 */

interface Result { index: number; ok: boolean; code: string | null; error?: { detail: string; fields?: Record<string, string> } }
interface Batch { saved: number; failed: number; results: Result[] }

test('a team automates its tickets with an API key', async ({ browser, request }) => {
  const seen = new Set<string>()
  let url = ''
  let domain = ''
  let founder = {} as Page
  let page = {} as Record<Who, Page>
  let ops = ''
  let typeId = ''
  let secret = ''

  await test.step('setup: Operations has an Access request type with a required field', async () => {
    const company = await opsAndFinance(browser, request, seen, 'm6')
    ;({ url, domain, founder, page } = company)
    ops = company.spaces.OPS
    typeId = (await companyApi<{ id: string }>(page.tess, url, 'POST', `/api/teams/${ops}/ticket-types`, {
      name: 'Access request', sla_business_hours: null, sla_clock_start: 'requested',
      fields: [{ key: 'system', label: 'System', type: 'dropdown', required: true, options: ['VPN', 'Email'] }],
    })).id
  })
  const tess = page.tess

  await test.step('Tess asks for a key on the API tab', async () => {
    await tess.goto(`${url}/teams/${ops}/api`)
    await expect(tess.getByText('No keys yet.')).toBeVisible()
    await tess.getByLabel('Key name').fill('Nightly import')
    await tess.getByLabel("What it's for (optional)").fill('Imports access requests from HR')
    await tess.getByRole('button', { name: 'Ask for a key' }).click()
    await expect(tess.getByText('Waiting for your company admin')).toBeVisible()
  })

  await test.step('the company admin approves it at $50 a month', async () => {
    await founder.goto(`${url}/admin/api-access`)
    const row = founder.getByRole('row', { name: /Nightly import/ })
    await expect(row).toContainText('Operations')
    await expect(row).toContainText('Imports access requests from HR')
    await row.getByRole('button', { name: 'Approve ($50/month)' }).click()
    await expect(founder.getByText('No requests waiting.')).toBeVisible()
    await expect(founder.getByRole('row', { name: /Nightly import/ })).toContainText('Needs a secret')
    await expect(founder.getByText('1 billed')).toBeVisible()
    await founder.goto(`${url}/admin/billing`)
    await expect(founder.getByText('You have 1 API key.')).toBeVisible()
  })

  await test.step('Tess creates the secret and sees it once', async () => {
    await tess.reload()
    await tess.getByRole('button', { name: 'Create secret' }).click()
    const modal = tess.getByRole('dialog', { name: 'Secret for Nightly import' })
    secret = ((await modal.getByLabel('API secret').textContent()) ?? '').trim()
    expect(secret).toMatch(/^tsk_[\w-]{40,}$/)
    await expect(modal.getByText(/Tessera-Act-As:/)).toBeVisible()
    await modal.getByRole('button', { name: "I've saved it" }).click()
    const row = tess.getByRole('row', { name: /Nightly import/ })
    await expect(row).toContainText('Active')
    await expect(row).toContainText(`${secret.slice(0, 8)}…`)
    await expect(row).toContainText('Never')
  })

  const call = (method: 'GET' | 'POST', path: string, data?: unknown) => request.fetch(`${url}/api/v1${path}`, {
    method, data,
    headers: { authorization: `Bearer ${secret}`, 'tessera-act-as': `max@${domain}` },
  })
  let codes: string[] = []

  await test.step('a script acting as Max files 3 tickets: 2 saved, 1 reported', async () => {
    const res = await call('POST', '/tickets', { tickets: [
      { ticket_type_id: typeId, title: 'VPN for Sam', answers: { system: 'VPN' } },
      { ticket_type_id: typeId, title: 'No system chosen', answers: {} },
      { ticket_type_id: typeId, title: 'Email for Ana', answers: { system: 'Email' } },
    ] })
    expect(res.status()).toBe(200)
    const body = await res.json() as Batch
    expect([body.saved, body.failed]).toEqual([2, 1])
    expect(body.results.map((r) => r.ok)).toEqual([true, false, true])
    expect(Object.keys(body.results[1].error?.fields ?? {})).toEqual(['system'])
    codes = body.results.filter((r) => r.ok).map((r) => r.code!)
    expect(codes).toEqual(['OPS-0001', 'OPS-0002'])
  })

  await test.step('it lists the basket by type and status', async () => {
    const res = await call('GET', `/tickets?team_id=${ops}&type_id=${typeId}&status=open&unassigned=true`)
    expect(res.status()).toBe(200)
    const listed = (await res.json() as { tickets: { code: string }[] }).tickets.map((t) => t.code)
    expect(listed).toEqual(['OPS-0002', 'OPS-0001'])
  })

  await test.step('assigns both to Max and completes them with a comment', async () => {
    const assigned = await call('POST', '/tickets/assign', {
      items: codes.map((code) => ({ code, assignee: `max@${domain}` })),
    })
    expect((await assigned.json() as Batch).saved).toBe(2)
    const done = await call('POST', '/tickets/update', {
      items: codes.map((code) => ({ code, status: 'Completed', comment: 'Granted by the nightly import.' })),
    })
    expect((await done.json() as Batch).saved).toBe(2)
  })

  await test.step('the ticket shows the changes came through the key', async () => {
    await tess.goto(`${url}/tickets/${codes[0]}`)
    await expect(tess.getByText('Granted by the nightly import.')).toBeVisible()
    await expect(tess.getByText(/Max \(via API key Nightly import\)/).first()).toBeVisible()
    await tess.goto(`${url}/teams/${ops}/api`)
    await expect(tess.getByRole('row', { name: /Nightly import/ })).not.toContainText('Never')
  })

  await test.step('Tess revokes the key and the next call is refused', async () => {
    tess.once('dialog', (d) => void d.accept())
    await tess.getByRole('row', { name: /Nightly import/ }).getByRole('button', { name: 'Revoke' }).click()
    await expect(tess.getByRole('row', { name: /Nightly import/ })).toContainText('Revoked')
    expect((await call('GET', '/tickets')).status()).toBe(401)
    await founder.goto(`${url}/admin/billing`)
    await expect(founder.getByText('You have no API keys.')).toBeVisible()
  })
})
