// The public pages search engines should find. seoPages.json is the one list: the build
// prerenders each page (scripts/prerender.mjs), CloudFront serves those copies on the public
// site (infra/prod/edge.tf reads the same file), and the app keeps the tab title in step.
import pages from './seoPages.json'

/** `heading` is the page's h1 when it differs from the tab title; `published` (YYYY-MM-DD)
 *  marks an article, which gets a date, article structured data and a place on /articles. */
export type PageMeta = { path: string; title: string; description: string; heading?: string; published?: string }

export const PUBLIC_PAGES: PageMeta[] = pages

export function pageMeta(pathname: string): PageMeta | undefined {
  const path = pathname !== '/' && pathname.endsWith('/') ? pathname.slice(0, -1) : pathname
  return PUBLIC_PAGES.find((p) => p.path === path)
}
