import type { ComponentType } from 'react'
import CanadianDataResidency, { PATH as RESIDENCY } from './CanadianDataResidency'
import StopHandlingRequestsByEmail, { PATH as EMAIL } from './StopHandlingRequestsByEmail'

/** Each article's body by its path. Its title, description and date live in seoPages.json;
 *  the build fails if the two lists differ (articleMismatches in src/prerender.tsx). */
export const ARTICLE_BODIES: Record<string, ComponentType> = {
  [EMAIL]: StopHandlingRequestsByEmail,
  [RESIDENCY]: CanadianDataResidency,
}
