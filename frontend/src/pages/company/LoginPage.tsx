import { Anchor, Button, Center, Paper, PinInput, Stack, Text, TextInput, Title } from '@mantine/core'
import { Wordmark } from '../../components/brand'
import { useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { runAction } from '../../lib/useApiAction'

interface StartResult {
  method: 'code' | 'sso'
  redirect?: string
  sso_available?: boolean
}

/** Enter your email; the company's setup decides SSO or an emailed code. Company admins can
 * ask for a code when SSO is broken (the server sends it only to active admins). */
export default function LoginPage() {
  const { me, refresh } = useAuth()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [code, setCode] = useState('')
  const [stage, setStage] = useState<'email' | 'code'>('email')
  const [ssoAvailable, setSsoAvailable] = useState(false)
  const [busy, setBusy] = useState(false)

  if (me) return <Navigate to="/" replace />

  const start = async (emergency = false) => {
    setBusy(true)
    const result = await runAction(() =>
      api<StartResult>('/api/auth/login/start', { method: 'POST', body: { email, emergency } }),
    )
    setBusy(false)
    if (!result) return
    if (result.method === 'sso') {
      window.location.assign(result.redirect ?? '/api/auth/oidc/login')
      return
    }
    setSsoAvailable(Boolean(result.sso_available))
    setStage('code')
  }

  const verify = async () => {
    setBusy(true)
    const ok = await runAction(() => api('/api/auth/login/verify', { method: 'POST', body: { email, code } }))
    setBusy(false)
    if (ok) {
      await refresh()
      navigate('/')
    }
  }

  return (
    <Center mih="100vh" px="md">
      <Stack gap="lg" w="100%" maw={420}>
        <Wordmark />
      <Paper withBorder p="xl">
        <Stack>
          <div>
            <Title order={1} fz={28}>Sign in</Title>
            <Text size="sm" c="dimmed" mt={4}>{window.location.host}</Text>
          </div>
          {stage === 'email' ? (
            <>
              <TextInput label="Work email" type="email" value={email} onChange={(e) => setEmail(e.currentTarget.value)} />
              <Button loading={busy} disabled={!email} onClick={() => start()}>Continue</Button>
              <Anchor size="sm" component="button" disabled={!email || busy} onClick={() => start(true)}>
                Company admin and SSO isn&apos;t working? Email me a code
              </Anchor>
            </>
          ) : (
            <>
              <Text size="sm">
                If {email} can sign in with a code, we&apos;ve emailed one. It expires in 10 minutes.
              </Text>
              <PinInput length={6} type="number" value={code} onChange={setCode} oneTimeCode />
              <Button loading={busy} disabled={code.length !== 6} onClick={verify}>Sign in</Button>
              {ssoAvailable && <Anchor size="sm" href="/api/auth/oidc/login">Sign in with SSO instead</Anchor>}
            </>
          )}
        </Stack>
      </Paper>
      </Stack>
    </Center>
  )
}
