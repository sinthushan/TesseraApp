import { Alert, Badge, Button, Code, Group, Paper, PasswordInput, Stack, Text, TextInput, Title } from '@mantine/core'
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../../lib/api'
import { runAction, useApiResource } from '../../lib/useApiAction'

interface SsoState {
  configured: boolean
  issuer: string | null
  client_id: string | null
  has_client_secret: boolean
  verified_at: string | null
  enforced: boolean
}

export default function SsoPage() {
  const { data, reload } = useApiResource<SsoState>('/api/admin/sso')
  // Re-mount the form whenever saved settings change, so its fields start from them.
  return data ? <SsoForm key={`${data.issuer}|${data.client_id}`} data={data} reload={reload} /> : null
}

function SsoForm({ data, reload }: { data: SsoState; reload: () => Promise<void> }) {
  const [params] = useSearchParams()
  const [issuer, setIssuer] = useState(data.issuer ?? '')
  const [clientId, setClientId] = useState(data.client_id ?? '')
  const [secret, setSecret] = useState('')

  const save = async () => {
    const ok = await runAction(
      () => api('/api/admin/sso', { method: 'PUT', body: { issuer, client_id: clientId, client_secret: secret || null } }),
      'Saved. Now run a test sign-in to turn SSO on.',
    )
    if (ok) {
      setSecret('')
      void reload()
    }
  }

  const callbackUrl = `${window.location.origin}/api/auth/oidc/callback`

  return (
    <Stack maw={640}>
      <Title order={3}>Single sign-on (OIDC)</Title>
      {params.get('tested') && <Alert color="green">Test sign-in worked. SSO is now required for everyone except company admins.</Alert>}
      <Group>
        <Text>Status:</Text>
        {data.enforced ? <Badge color="green">On: required for members</Badge>
          : data.configured ? <Badge color="yellow">Saved, not tested yet</Badge>
          : <Badge color="gray">Not set up</Badge>}
      </Group>
      <Paper withBorder p="md">
        <Text size="sm" mb="xs">In your identity provider (Microsoft Entra ID, Okta, Google Workspace), create an OIDC web app with this redirect URL:</Text>
        <Code block>{callbackUrl}</Code>
      </Paper>
      <TextInput label="Issuer URL" placeholder="https://login.microsoftonline.com/<tenant-id>/v2.0" value={issuer} onChange={(e) => setIssuer(e.currentTarget.value)} />
      <TextInput label="Client ID" value={clientId} onChange={(e) => setClientId(e.currentTarget.value)} />
      <PasswordInput
        label="Client secret"
        description={data.has_client_secret ? 'Leave blank to keep the saved secret.' : undefined}
        value={secret}
        onChange={(e) => setSecret(e.currentTarget.value)}
      />
      <Group>
        <Button onClick={save} disabled={!issuer || !clientId}>Save</Button>
        <Button variant="light" disabled={!data.configured} component="a" href="/api/auth/oidc/login?test=true">
          Test sign-in
        </Button>
      </Group>
      <Text size="xs" c="dimmed">
        Saving changes turns SSO enforcement off until a new test sign-in succeeds, so a typo can't lock your team out.
        Company admins can always sign in with an emailed code.
      </Text>
    </Stack>
  )
}
