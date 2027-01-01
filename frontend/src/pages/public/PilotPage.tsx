import { Alert, Box, Button, Paper, Select, SimpleGrid, Stack, Text, Textarea, TextInput, Title } from '@mantine/core'
import { useState, type SyntheticEvent } from 'react'
import PublicFrame from '../../components/PublicFrame'
import { api, ApiError } from '../../lib/api'
import { PILOT_DAYS, PRICE_PER_WORKER } from '../../lib/pricing'
import { BRAND } from '../../theme'

const SIZES = [
  { value: '1-49', label: '1–49 people' },
  { value: '50-199', label: '50–199 people' },
  { value: '200-999', label: '200–999 people' },
  { value: '1000+', label: '1,000 or more' },
]

const WHAT_YOU_GET = [
  `${PILOT_DAYS} days free, with no card and nothing to install.`,
  'Your own address (yourcompany.tesserari.com) and single sign-on if you use it.',
  'Help setting up your first two teams and their request forms.',
  `Afterwards, ${PRICE_PER_WORKER} a month for each person who works requests. Everyone who only makes requests is free.`,
]

type Form = { name: string; email: string; company: string; company_size: string | null; message: string; website: string }

export default function PilotPage() {
  const [form, setForm] = useState<Form>({ name: '', email: '', company: '', company_size: null, message: '', website: '' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [sent, setSent] = useState(false)
  const set = (key: keyof Form) => (value: string | null) => setForm((f) => ({ ...f, [key]: value ?? '' }))

  async function submit(e: SyntheticEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!form.company_size) return setError('Choose your company size.')
    setBusy(true)
    setError(null)
    try {
      await api('/api/pilot-requests', {
        method: 'POST',
        body: { ...form, message: form.message.trim() || null, website: form.website || null },
      })
      setSent(true)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'That didn’t go through. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <PublicFrame size="lg">
      <SimpleGrid cols={{ base: 1, md: 2 }} spacing={{ base: 40, md: 64 }}>
        <Stack gap="md" maw={520}>
          <Title order={1} fz={40} c={BRAND.lapis} style={{ letterSpacing: '-0.02em' }}>
            Try Tesserari free for {PILOT_DAYS} days
          </Title>
          <Text fz={18} c="gray.8" lh={1.55}>
            Tell us a little about your company. We’ll set up your pilot and reply within one business day.
          </Text>
          <Box component="ul" p={0} m={0} style={{ listStyle: 'none' }}>
            {WHAT_YOU_GET.map((line) => (
              <Text component="li" key={line} c="gray.8" lh={1.6} mb={10} pl={22} style={{ position: 'relative' }}>
                <Box component="span" aria-hidden="true" style={{ position: 'absolute', left: 0, top: '0.55em', width: 10, height: 10, background: BRAND.verdigris }} />
                {line}
              </Text>
            ))}
          </Box>
        </Stack>

        <Paper withBorder p={{ base: 'md', sm: 'xl' }} radius="sm">
          {sent ? (
            <Stack gap="sm" role="status">
              <Title order={2} fz={24} c={BRAND.lapis}>Thanks, we have your request</Title>
              <Text c="gray.8">
                We’ll email {form.email} within one business day to set up your pilot. Nothing else to do for now.
              </Text>
            </Stack>
          ) : (
            <form onSubmit={submit}>
              <Stack gap="md">
                <TextInput id="pilot-name" label="Your name" required maxLength={200} autoComplete="name"
                  value={form.name} onChange={(e) => set('name')(e.currentTarget.value)} />
                <TextInput id="pilot-email" label="Work email" type="email" required maxLength={320} autoComplete="email"
                  value={form.email} onChange={(e) => set('email')(e.currentTarget.value)} />
                <TextInput id="pilot-company" label="Company" required minLength={2} maxLength={200} autoComplete="organization"
                  value={form.company} onChange={(e) => set('company')(e.currentTarget.value)} />
                <Select id="pilot-size" label="Company size" required data={SIZES} allowDeselect={false}
                  value={form.company_size} onChange={set('company_size')} />
                <Textarea id="pilot-message" label="Which teams would use it first? (optional)" maxLength={1000} autosize minRows={3}
                  value={form.message} onChange={(e) => set('message')(e.currentTarget.value)} />
                {/* Left empty by people (it's hidden); form-filling bots fill it in. */}
                <Box aria-hidden="true" style={{ position: 'absolute', left: -10000, width: 1, height: 1, overflow: 'hidden' }}>
                  <label htmlFor="pilot-website">Website</label>
                  <input id="pilot-website" tabIndex={-1} autoComplete="off" value={form.website}
                    onChange={(e) => set('website')(e.currentTarget.value)} />
                </Box>
                {error && <Alert color="red" role="alert">{error}</Alert>}
                <Button type="submit" size="md" loading={busy}>Request my free pilot</Button>
                <Text size="xs" c="dimmed">
                  We use these details only to set up your pilot and reply to you.
                </Text>
              </Stack>
            </form>
          )}
        </Paper>
      </SimpleGrid>
    </PublicFrame>
  )
}
