import { Anchor, Box, Button, Group, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import type { CSSProperties } from 'react'
import { teamColor } from '../../lib/teamColor'
import PublicFrame from '../../components/PublicFrame'
import { BRAND } from '../../theme'

const PILOT_MAIL = 'mailto:admin@tesserari.com?subject=A%20Tessera%20pilot%20for%20our%20teams'

/** Example tickets for the hero: five teams' requests, set like tiles. The gilt one is the
 *  point of the product, a request that arrived with everything the team needed. */
const TILES = [
  { code: 'FAC-0019', title: 'Move two desks to floor 3', state: 'New' },
  { code: 'FIN-0031', title: 'Reimburse conference travel', state: 'Waiting on requester' },
  { code: 'PEO-0012', title: 'Reference letter for Sam', state: 'Assigned' },
  { code: 'OPS-0142', title: 'Laptop for new hire', state: 'Arrived complete. Work started the same morning.', complete: true },
  { code: 'MKT-0008', title: 'Print run for the spring fair', state: 'In review' },
  { code: 'PAY-0054', title: 'Correct overtime for March', state: 'Due tomorrow' },
  { code: 'FIN-0032', title: 'Add supplier Lumen Print', state: 'Done' },
  { code: 'MKT-0009', title: 'Banner sizes for the website', state: 'New' },
  { code: 'FAC-0020', title: 'Badge access for contractors', state: 'In progress' },
]

function Mosaic() {
  return (
    <Box
      role="img"
      aria-label="Example tickets from five teams, one marked as arrived complete"
      p={6}
      bg={BRAND.grout}
      style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gridAutoFlow: 'dense', gap: 6 }}
    >
      {TILES.map((t, i) => {
        const team = t.code.split('-')[0]
        const style: CSSProperties & Record<'--i', number> = {
          '--i': i,
          gridColumn: t.complete ? 'span 2' : undefined,
          gridRow: t.complete ? 'span 2' : undefined,
          background: t.complete ? BRAND.gilt : teamColor(team),
          color: t.complete ? BRAND.lapis : '#fff',
          minHeight: 112,
          padding: t.complete ? 20 : 12,
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
        }
        return (
          <div key={t.code} className="mosaic-tile" style={style} aria-hidden="true">
            <Text className="tabular" fw={700} fz={t.complete ? 15 : 12} style={{ letterSpacing: '0.02em', opacity: 0.92 }}>
              {t.code}
            </Text>
            <div>
              <Text fw={t.complete ? 800 : 650} fz={t.complete ? 26 : 15} lh={1.15}>{t.title}</Text>
              <Text fz={t.complete ? 15 : 12} mt={6} style={{ opacity: t.complete ? 1 : 0.85 }}>{t.state}</Text>
            </div>
          </div>
        )
      })}
    </Box>
  )
}

const STEPS = [
  {
    title: 'A team publishes what it takes',
    body: 'Operations adds “Laptop for new hire” with the fields it always ends up chasing: start date, role and delivery address.',
  },
  {
    title: 'Someone files it through the form',
    body: 'Required answers come first, so the request reaches the team ready to work on instead of opening an email thread.',
  },
  {
    title: 'The team works it in the open',
    body: 'Every ticket has an owner, a status and a due time. If something is still missing, it goes back to the requester, with the question attached.',
  },
]

export default function LandingPage() {
  return (
    <PublicFrame size="lg">
      <SimpleGrid cols={{ base: 1, md: 2 }} spacing={{ base: 40, md: 64 }} verticalSpacing={40}>
        <Stack gap="lg" justify="center" maw={540}>
          <Title order={1} c={BRAND.lapis} style={{ letterSpacing: '-0.025em' }} fz={{ base: 40, sm: 52 }}>
            Requests between teams, arriving complete.
          </Title>
          <Text fz={19} lh={1.55} c="gray.8">
            Tessera is ticketing for the teams inside a company. Each team sets out the requests it
            handles and what it needs to know, so work starts on the first message, not the fifth.
          </Text>
          <Group gap="lg" mt={4}>
            <Button component="a" href={PILOT_MAIL} size="md">Ask about a pilot</Button>
            <Anchor href="/data-locations" fw={500}>Your data stays in Canada</Anchor>
          </Group>
        </Stack>
        <Mosaic />
      </SimpleGrid>

      <Box mt={{ base: 72, sm: 104 }} pt={40} style={{ borderTop: `1px solid ${BRAND.grout}` }}>
        <Title order={2} c={BRAND.lapis} mb={32}>How a request moves</Title>
        <SimpleGrid component="ol" cols={{ base: 1, sm: 3 }} spacing={{ base: 28, sm: 40 }} style={{ listStyle: 'none', padding: 0, margin: 0 }}>
          {STEPS.map((s, i) => (
            <Box component="li" key={s.title} maw={340}>
              <Text fw={800} fz={30} lh={1} c="verdigris.7" className="tabular" aria-hidden="true">{i + 1}</Text>
              <Title order={3} fz={20} mt={12} mb={8} c={BRAND.lapis}>{s.title}</Title>
              <Text c="gray.8" lh={1.6}>{s.body}</Text>
            </Box>
          ))}
        </SimpleGrid>
      </Box>
    </PublicFrame>
  )
}
