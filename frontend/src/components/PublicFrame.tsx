import { Anchor, Box, Button, Container, Group, Text, TextInput } from '@mantine/core'
import { useState, type ReactNode, type SyntheticEvent } from 'react'
import { BASE_DOMAIN, companyUrl } from '../lib/api'
import { BRAND } from '../theme'
import { Wordmark } from './brand'

const SLUG = /^[a-z0-9](?:[a-z0-9-]{1,30}[a-z0-9])$/

/** There's no central sign-in: each company signs in on its own address. This takes people
 *  there (acme -> acme.tesserari.com/login). */
function FindYourCompany() {
  const [slug, setSlug] = useState('')
  const valid = SLUG.test(slug)
  const go = (e: SyntheticEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (valid) window.location.assign(companyUrl(slug, '/login'))
  }
  return (
    <form onSubmit={go} style={{ flex: '1 1 340px', maxWidth: 400 }}>
      <Group gap={6} wrap="nowrap">
        <TextInput
          aria-label="Find your company"
          placeholder="your-company"
          value={slug}
          onChange={(e) => setSlug(e.currentTarget.value.trim().toLowerCase())}
          rightSection={<Text size="sm" c="dimmed" pr={8}>.{BASE_DOMAIN}</Text>}
          rightSectionWidth={BASE_DOMAIN.length * 8 + 18}
          style={{ flex: 1 }}
          size="sm"
        />
        <Button type="submit" size="sm" variant="default" disabled={!valid}>Sign in</Button>
      </Group>
    </form>
  )
}

/** Header and footer shared by tesserari.com's pages. */
export default function PublicFrame({ children, size = 'md' }: { children: ReactNode; size?: string | number }) {
  return (
    <Box mih="100vh" style={{ display: 'flex', flexDirection: 'column' }}>
      <Box component="header" style={{ borderBottom: `1px solid ${BRAND.grout}` }} bg="white">
        <Container size="lg" py={12}>
          <Group justify="space-between" gap="md" wrap="wrap">
            <Anchor href="/" underline="never" aria-label="Tesserari home"><Wordmark /></Anchor>
            <FindYourCompany />
          </Group>
        </Container>
      </Box>
      <Box component="main" style={{ flex: 1 }}>
        <Container size={size} py={{ base: 40, sm: 64 }}>{children}</Container>
      </Box>
      <Box component="footer" className="public-footer" style={{ borderTop: `1px solid ${BRAND.grout}` }}>
        <Container size="lg" py="lg">
          <Group justify="space-between" gap="md">
            <Group gap="lg">
              <a href="/articles">Articles</a>
              <a href="/privacy">Privacy policy</a>
              <a href="/terms">Terms of service</a>
              <a href="/data-locations">Where your data is stored</a>
            </Group>
            <Text size="sm" c="dimmed">Hosted in Canada</Text>
          </Group>
        </Container>
      </Box>
    </Box>
  )
}
