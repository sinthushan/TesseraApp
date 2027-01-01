import { expect, test } from '@playwright/test'
import { choose, nextEmail, WEB } from './helpers.ts'

/**
 * The public site sells a free pilot: the home page shows the price (people who work requests
 * pay, requesters are free) and its main button leads to /pilot, whose form reaches Tesserari's
 * sales inbox (TESSERA_SALES_EMAIL in playwright.config.ts).
 */
const SALES = 'sales@tessera.localhost'

test('a visitor sees the price and asks for a free pilot', async ({ page, request }) => {
  await page.goto(WEB)
  await expect(page.getByText('CA$29', { exact: true })).toBeVisible()
  await expect(page.getByText('for everyone who only makes requests')).toBeVisible()

  await page.getByRole('link', { name: 'Start a free 30-day pilot' }).first().click()
  await expect(page).toHaveURL(/\/pilot$/)
  await expect(page.getByRole('heading', { name: 'Try Tesserari free for 30 days' })).toBeVisible()

  const company = `Pilot Co ${Date.now()}`
  await page.getByLabel('Your name').fill('Ada Lovelace')
  await page.getByLabel('Work email').fill(`ada@pilot-${Date.now()}.example`)
  await page.getByRole('textbox', { name: 'Company', exact: true }).fill(company)
  await choose(page, 'Company size', '50–199 people')
  await page.getByLabel(/Which teams would use it first/).fill('Operations and Finance')
  await page.getByRole('button', { name: 'Request my free pilot' }).click()

  await expect(page.getByRole('heading', { name: 'Thanks, we have your request' })).toBeVisible()
  const email = await nextEmail(request, SALES, `Pilot request: ${company}`, new Set())
  expect(email).toContain('Operations and Finance')
  expect(email).toContain('python -m app.pilot.remote create')
})

test('a personal email address is refused with a clear reason', async ({ page }) => {
  await page.goto(`${WEB}/pilot`)
  await page.getByLabel('Your name').fill('Sam')
  await page.getByLabel('Work email').fill('sam@gmail.com')
  await page.getByRole('textbox', { name: 'Company', exact: true }).fill('Sam & Co')
  await choose(page, 'Company size', '1–49 people')
  await page.getByRole('button', { name: 'Request my free pilot' }).click()

  await expect(page.getByRole('alert')).toHaveText('Please use your work email address.')
})

test('articles are listed, readable and lead to the pilot', async ({ page }) => {
  await page.goto(WEB)
  await page.getByRole('contentinfo').getByRole('link', { name: 'Articles' }).click()
  await expect(page.getByRole('heading', { name: 'Articles', level: 1 })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Stop handling team requests by email' })).toBeVisible()

  await page.getByRole('link', { name: 'Ticketing with Canadian data residency' }).click()
  await expect(page).toHaveURL(/\/articles\/ticketing-canadian-data-residency$/)
  await expect(page).toHaveTitle('Ticketing with Canadian data residency: what to ask | Tesserari')
  await expect(page.getByRole('heading', { name: 'Questions to ask any vendor' })).toBeVisible()

  await page.getByRole('link', { name: 'Start a free 30-day pilot' }).click()
  await expect(page).toHaveURL(/\/pilot$/)
})

test('an unknown article goes to the list', async ({ page }) => {
  await page.goto(`${WEB}/articles/no-such-article`)
  await expect(page).toHaveURL(/\/articles$/)
})
