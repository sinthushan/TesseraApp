import { Anchor, Button, Paper, PinInput, Stack, Stepper, Text, TextInput, Title } from '@mantine/core'
import PublicFrame from '../../components/PublicFrame'
import { useDebouncedValue } from '@mantine/hooks'
import { useEffect, useState } from 'react'
import { api, BASE_DOMAIN } from '../../lib/api'
import { PRICE_PER_WORKER } from '../../lib/pricing'
import { runAction } from '../../lib/useApiAction'

/** Self-serve sign-up: work email -> emailed code -> company details -> Stripe Checkout. */
export default function SignupPage() {
  const [step, setStep] = useState(0)
  const [email, setEmail] = useState('')
  const [code, setCode] = useState('')
  const [token, setToken] = useState('')
  const [companyName, setCompanyName] = useState('')
  const [slug, setSlug] = useState('')
  const [adminName, setAdminName] = useState('')
  const [busy, setBusy] = useState(false)
  const [slugMessage, setSlugMessage] = useState<string | null>(null)
  const [debouncedSlug] = useDebouncedValue(slug, 400)

  useEffect(() => {
    if (debouncedSlug.length < 3) return
    api<{ available: boolean; message: string }>(
      `/api/signup/slug-available?slug=${encodeURIComponent(debouncedSlug)}`,
    ).then((r) => setSlugMessage(r.available ? null : r.message))
  }, [debouncedSlug])

  const sendCode = async () => {
    setBusy(true)
    const ok = await runAction(() => api('/api/signup/start', { method: 'POST', body: { email } }), 'Code sent. Check your email.')
    setBusy(false)
    if (ok) setStep(1)
  }

  const verify = async () => {
    setBusy(true)
    const result = await runAction(() =>
      api<{ signup_token: string }>('/api/signup/verify', { method: 'POST', body: { email, code } }),
    )
    setBusy(false)
    if (result) {
      setToken(result.signup_token)
      setStep(2)
    }
  }

  const checkout = async () => {
    setBusy(true)
    const result = await runAction(() =>
      api<{ checkout_url: string }>('/api/signup/checkout', {
        method: 'POST',
        body: { signup_token: token, company_name: companyName, slug, admin_name: adminName },
      }),
    )
    setBusy(false)
    if (result) window.location.assign(result.checkout_url)
  }

  return (
    <PublicFrame size={560}>
      <Title order={1} fz={36} mb="xs" style={{ letterSpacing: '-0.02em' }}>Start using Tesserari</Title>
      <Text c="gray.7" mb="lg" maw={520}>
        Set up your company in a few minutes. Your data is stored in Canada (
        <Anchor href="/data-locations">see where</Anchor>). By signing up you agree to the{' '}
        <Anchor href="/terms">terms of service</Anchor> and <Anchor href="/privacy">privacy policy</Anchor>.
      </Text>
      <Paper withBorder p="lg">
        <Stepper active={step} size="sm">
          <Stepper.Step label="Work email">
            <Stack mt="md">
              <TextInput label="Work email" type="email" value={email} onChange={(e) => setEmail(e.currentTarget.value)} />
              <Button loading={busy} disabled={!email} onClick={sendCode}>Email me a code</Button>
            </Stack>
          </Stepper.Step>
          <Stepper.Step label="Verify">
            <Stack mt="md" align="center">
              <Text size="sm">Enter the 6-digit code we sent to {email}</Text>
              <PinInput length={6} type="number" value={code} onChange={setCode} oneTimeCode />
              <Button loading={busy} disabled={code.length !== 6} onClick={verify}>Verify</Button>
            </Stack>
          </Stepper.Step>
          <Stepper.Step label="Company">
            <Stack mt="md">
              <TextInput label="Company name" value={companyName} onChange={(e) => setCompanyName(e.currentTarget.value)} />
              <TextInput
                label="Tesserari address"
                description={`Your team will sign in at ${slug || 'your-company'}.${BASE_DOMAIN}`}
                value={slug}
                onChange={(e) => setSlug(e.currentTarget.value.toLowerCase())}
                error={slugMessage}
              />
              <TextInput label="Your name" value={adminName} onChange={(e) => setAdminName(e.currentTarget.value)} />
              <Button loading={busy} disabled={!companyName || !slug || !adminName || !!slugMessage} onClick={checkout}>
                Continue to payment
              </Button>
              <Text size="xs" c="dimmed">{PRICE_PER_WORKER} a month for each person who works requests; people who only make requests are free. Payment is handled by Stripe.</Text>
            </Stack>
          </Stepper.Step>
        </Stepper>
      </Paper>
    </PublicFrame>
  )
}
