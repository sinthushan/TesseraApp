import { Anchor, Button, Center, Paper, PinInput, Stack, Text, TextInput, Title } from '@mantine/core'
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

/** Enter your email; the server decides whether you use SSO or an emailed code. */
export default function LoginPage() {
  const { me, refresh } = useAuth()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [code, setCode] = useState('')
  const [stage, setStage] = useState<'email' | 'code'>('email')
  const [ssoAvailable, setSsoAvailable] = useState(false)
  const [busy, setBusy] = useState(false)

  if (me) return <Navigate to="/" replace />

  const start = async () => {
    setBusy(true)
    const result = await runAction(() => api<StartResult>('/api/auth/login/start', { method: 'POST', body: { email } }))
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
    <Center h="100vh">
      <Paper withBorder p="xl" w={400}>
        <Stack>
          <Title order={3}>Sign in to Tessera</Title>
          {stage === 'email' ? (
            <>
              <TextInput label="Work email" type="email" value={email} onChange={(e) => setEmail(e.currentTarget.value)} />
              <Button loading={busy} disabled={!email} onClick={start}>Continue</Button>
            </>
          ) : (
            <>
              <Text size="sm">Enter the code we emailed to {email}</Text>
              <PinInput length={6} type="number" value={code} onChange={setCode} oneTimeCode />
              <Button loading={busy} disabled={code.length !== 6} onClick={verify}>Sign in</Button>
              {ssoAvailable && <Anchor size="sm" href="/api/auth/oidc/login">Sign in with SSO instead</Anchor>}
            </>
          )}
        </Stack>
      </Paper>
    </Center>
  )
}
