import { Anchor, Box, Button, List, Stack, Text, Title } from '@mantine/core'
import type { ReactNode } from 'react'
import PublicFrame from '../../../components/PublicFrame'
import { publishedOn } from '../../../lib/articles'
import { PILOT_DAYS } from '../../../lib/pricing'
import { pageMeta, type PageMeta } from '../../../lib/seo'
import { BRAND } from '../../../theme'

/** One article's page: its title and date come from seoPages.json, so the heading, the tab
 *  title, search results and the sitemap always agree. */
export function Article({ path, children }: { path: string; children: ReactNode }) {
  const meta = pageMeta(path) as PageMeta
  return (
    <PublicFrame size={720}>
      <Box component="article" maw={680}>
        <Anchor href="/articles" size="sm" c="verdigris.7">All articles</Anchor>
        <Title order={1} fz={{ base: 32, sm: 40 }} mt={12} mb={8} c={BRAND.lapis} style={{ letterSpacing: '-0.02em' }}>
          {meta.heading ?? meta.title}
        </Title>
        {meta.published && (
          <Text c="dimmed" size="sm" mb={32}>
            <time dateTime={meta.published}>{publishedOn(meta.published)}</time>
          </Text>
        )}
        <Stack gap={20} fz={17} lh={1.7} c="gray.9">{children}</Stack>
        <PilotInvite />
      </Box>
    </PublicFrame>
  )
}

export function H2({ children }: { children: ReactNode }) {
  return <Title order={2} fz={24} mt={16} c={BRAND.lapis}>{children}</Title>
}

export function P({ children }: { children: ReactNode }) {
  return <Text fz="inherit" lh="inherit">{children}</Text>
}

export function Points({ children, ordered = false }: { children: ReactNode; ordered?: boolean }) {
  return <List type={ordered ? 'ordered' : 'unordered'} spacing={8} fz="inherit" lh="inherit">{children}</List>
}

function PilotInvite() {
  return (
    <Box mt={48} pt={28} style={{ borderTop: `1px solid ${BRAND.grout}` }}>
      <Title order={2} fz={22} c={BRAND.lapis} mb={6}>Try it with two of your teams</Title>
      <Text c="gray.8" lh={1.6} mb={16}>
        Tesserari gives each team a request form and a shared queue, with your data kept in Canada. The
        pilot is free for {PILOT_DAYS} days, and we help set up your first two teams.
      </Text>
      <Button component="a" href="/pilot">Start a free {PILOT_DAYS}-day pilot</Button>
    </Box>
  )
}
