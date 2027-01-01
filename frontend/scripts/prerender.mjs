// Last step of `npm run build`: writes each public page (src/lib/seoPages.json) as finished HTML
// to dist/prerendered/<path>/index.html, plus dist/robots.txt and dist/sitemap.xml.
// dist/index.html stays the empty app shell: company sites and every other path still get it.
// CloudFront picks the prerendered copy on the public site only (infra/prod/edge.tf).
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const root = join(fileURLToPath(new URL('.', import.meta.url)), '..')
const dist = join(root, 'dist')
const { PUBLIC_PAGES, render, headTags, sitemap, robots, articleMismatches } = await import(
  pathToFileURL(join(root, 'dist-ssr', 'prerender.js')).href
)
const domain = process.env.VITE_BASE_DOMAIN ?? 'tessera.localhost'
const mismatches = articleMismatches()
if (mismatches.length) throw new Error(`Articles out of step:\n  ${mismatches.join('\n  ')}`)

const shell = readFileSync(join(dist, 'index.html'), 'utf8')
const HEAD = /<title>[\s\S]*?<\/title>\s*<meta name="description"[^>]*>/
const ROOT = '<div id="root"></div>'
if (!HEAD.test(shell) || !shell.includes(ROOT)) {
  throw new Error('dist/index.html no longer has the <title>, description and empty root this script replaces')
}

for (const page of PUBLIC_PAGES) {
  const body = await render(page.path)
  // Replacer functions, so a "$" in the text (CA$100) is never read as a replacement pattern.
  const html = shell.replace(HEAD, () => headTags(page, domain)).replace(ROOT, () => `<div id="root">${body}</div>`)
  const file = join(dist, 'prerendered', page.path, 'index.html')
  mkdirSync(dirname(file), { recursive: true })
  writeFileSync(file, html)
  console.log(`prerendered ${page.path} (${Math.round(html.length / 1024)} KB)`)
}
writeFileSync(join(dist, 'robots.txt'), robots(domain))
writeFileSync(join(dist, 'sitemap.xml'), sitemap(domain))
console.log(`robots.txt and sitemap.xml for ${domain}`)
