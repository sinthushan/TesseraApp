// Articles are the public pages in seoPages.json with a `published` date. Their bodies are
// components in src/pages/public/articles (registry.ts); the build checks the two match.
import { PUBLIC_PAGES } from './seo'

/** Newest first. */
export const ARTICLES = PUBLIC_PAGES.filter((p) => p.published).sort((a, b) => b.published!.localeCompare(a.published!))

/** "January 1, 2027" from "2027-01-01", the same on the server and in every browser. */
export function publishedOn(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString('en-CA', { year: 'numeric', month: 'long', day: 'numeric', timeZone: 'UTC' })
}
