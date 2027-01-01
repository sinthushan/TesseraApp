// Build-time rendering of the public pages, so search engines and link previews get the real
// text without running JavaScript. Bundled by `vite build --ssr` and driven by
// scripts/prerender.mjs; never shipped to browsers.
// It never hot-reloads in a browser, so exporting helpers beside the component is fine here.
/* oxlint-disable react/only-export-components */
import { StrictMode } from 'react'
import { prerender } from 'react-dom/static'
import { StaticRouter } from 'react-router-dom'
import App from './App'
import { PUBLIC_PAGES, type PageMeta } from './lib/seo'
import { ARTICLE_BODIES } from './pages/public/articles/registry'
import Providers from './Providers'

export { PUBLIC_PAGES }

/** Articles listed in seoPages.json without a body, or the other way round. The build fails
 *  on any: one would prerender an empty page, the other would never be found. */
export function articleMismatches(): string[] {
  const listed = PUBLIC_PAGES.filter((p) => p.published).map((p) => p.path)
  const bodies = Object.keys(ARTICLE_BODIES)
  return [
    ...listed.filter((p) => !bodies.includes(p)).map((p) => `${p} is in seoPages.json but has no body`),
    ...bodies.filter((p) => !listed.includes(p)).map((p) => `${p} has a body but no seoPages.json entry with "published"`),
  ]
}

/** The HTML inside <div id="root"> for one public page. prerender waits for the
 *  lazily loaded page, so the output is the finished page, not the loading spinner. */
export async function render(path: string): Promise<string> {
  const { prelude } = await prerender(
    <StrictMode>
      <Providers>
        <StaticRouter location={path}>
          <App publicSite />
        </StaticRouter>
      </Providers>
    </StrictMode>,
  )
  return new Response(prelude).text()
}

const esc = (s: string) =>
  s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')

/** Title, description, canonical address, share preview and (on the home page) structured
 *  data describing the product. */
export function headTags(page: PageMeta, domain: string): string {
  const origin = `https://${domain}`
  const url = origin + page.path
  const tags = [
    `<title>${esc(page.title)}</title>`,
    `<meta name="description" content="${esc(page.description)}" />`,
    `<link rel="canonical" href="${esc(url)}" />`,
    `<meta property="og:type" content="${page.published ? 'article' : 'website'}" />`,
    `<meta property="og:site_name" content="Tesserari" />`,
    `<meta property="og:title" content="${esc(page.title)}" />`,
    `<meta property="og:description" content="${esc(page.description)}" />`,
    `<meta property="og:url" content="${esc(url)}" />`,
    `<meta property="og:image" content="${origin}/og-image.png" />`,
    `<meta property="og:image:width" content="1200" />`,
    `<meta property="og:image:height" content="630" />`,
    `<meta property="og:image:alt" content="Tesserari: ticketing for the teams inside your company" />`,
    `<meta name="twitter:card" content="summary_large_image" />`,
  ]
  const jsonLd = (data: unknown) =>
    // A data block, not a script: the browser never runs it, so the CSP doesn't apply.
    `<script type="application/ld+json">${JSON.stringify(data).replace(/</g, '\\u003c')}</script>`
  if (page.published) {
    const tessera = { '@type': 'Organization', name: 'Tesserari', url: `${origin}/`, logo: `${origin}/logo.png` }
    tags.push(`<meta property="article:published_time" content="${esc(page.published)}" />`)
    tags.push(jsonLd({
      '@context': 'https://schema.org',
      '@type': 'Article',
      headline: page.heading ?? page.title,
      description: page.description,
      datePublished: page.published,
      mainEntityOfPage: url,
      image: `${origin}/og-image.png`,
      author: tessera,
      publisher: tessera,
    }))
  }
  if (page.path === '/') {
    const data = [
      { '@context': 'https://schema.org', '@type': 'Organization', name: 'Tesserari', url: `${origin}/`, logo: `${origin}/logo.png` },
      {
        '@context': 'https://schema.org',
        '@type': 'SoftwareApplication',
        name: 'Tesserari',
        url: `${origin}/`,
        description: page.description,
        applicationCategory: 'BusinessApplication',
        operatingSystem: 'Web browser',
        offers: {
          '@type': 'Offer',
          price: '29',
          priceCurrency: 'CAD',
          priceSpecification: {
            '@type': 'UnitPriceSpecification',
            price: '29',
            priceCurrency: 'CAD',
            unitText: 'per person who works requests, per month; requesters are free',
          },
        },
      },
    ]
    tags.push(jsonLd(data))
  }
  return tags.join('\n    ')
}

export function sitemap(domain: string): string {
  const urls = PUBLIC_PAGES.map((p) =>
    `  <url><loc>https://${domain}${p.path}</loc>${p.published ? `<lastmod>${p.published}</lastmod>` : ''}</url>`,
  ).join('\n')
  return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls}\n</urlset>\n`
}

/** The public site's robots.txt. Company sites get their own from CloudFront (edge.tf). */
export function robots(domain: string): string {
  return `User-agent: *\nDisallow: /api/\n\nSitemap: https://${domain}/sitemap.xml\n`
}
