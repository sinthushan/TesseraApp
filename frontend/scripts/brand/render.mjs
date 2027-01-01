// Renders the brand images in public/ from og.html: og-image.png (the 1200x630 share preview
// named in every public page's og:image) and logo.png (512x512, structured data). Run from
// frontend/ after changing og.html: node scripts/brand/render.mjs
import { chromium } from '@playwright/test'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = fileURLToPath(new URL('.', import.meta.url))
const out = join(here, '..', '..', 'public')
const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width: 1200, height: 1200 } })
await page.goto('file://' + join(here, 'og.html'))
await page.evaluate(() => document.fonts.ready)
await page.locator('#og').screenshot({ path: join(out, 'og-image.png') })
await page.locator('#logo').screenshot({ path: join(out, 'logo.png') })
await browser.close()
console.log(`wrote ${out}/og-image.png and logo.png`)
