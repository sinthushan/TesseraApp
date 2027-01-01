import { Alert, Badge, Button, Code, CopyButton, Group, Modal, Paper, Stack, Table, Text, TextInput, Textarea, Title } from '@mantine/core'
import { useState } from 'react'
import { api } from '../../lib/api'
import { KEY_STATES, PRICE_PER_KEY, type ApiAccessRequestInfo, type ApiKeyInfo } from '../../lib/apiKeys'
import { when } from '../../lib/tickets'
import { runAction, useApiResource } from '../../lib/useApiAction'
import { useTeam } from './types'

interface TeamKeys { can_request: boolean; keys: ApiKeyInfo[]; requests: ApiAccessRequestInfo[] }

/** The secret, shown once, with a working example of a call. */
function SecretModal({ secret, keyName, onClose }: { secret: string; keyName: string; onClose: () => void }) {
  const example = [
    `curl ${window.location.origin}/api/v1/tickets?state=open \\`,
    `  -H "Authorization: Bearer ${secret}" \\`,
    `  -H "Tessera-Act-As: you@your-company.com"`,
  ].join('\n')
  return (
    <Modal opened onClose={onClose} title={`Secret for ${keyName}`} size="lg">
      <Stack>
        <Alert color="orange">Copy it now. Tesserari keeps only a fingerprint of it, so it can't be shown again.</Alert>
        <Group gap="xs" wrap="nowrap">
          <Code block style={{ flex: 1, wordBreak: 'break-all' }} aria-label="API secret">{secret}</Code>
          <CopyButton value={secret}>
            {({ copied, copy }) => <Button onClick={copy} color={copied ? 'teal' : undefined}>{copied ? 'Copied' : 'Copy'}</Button>}
          </CopyButton>
        </Group>
        <Text size="sm">
          Each call names the member of your team it acts as, and has exactly their permissions.
          For example:
        </Text>
        <Code block>{example}</Code>
        <Text size="xs" c="dimmed">The full reference is at /api/v1/docs.</Text>
        <Button onClick={onClose} w="fit-content">I've saved it</Button>
      </Stack>
    </Modal>
  )
}

/** The team's API keys. Team admins ask for keys, create and rotate secrets, and revoke;
 *  members see which keys exist and when they were last used. */
export default function ApiKeysPage() {
  const team = useTeam()
  const { data, reload } = useApiResource<TeamKeys>(`/api/teams/${team.id}/api-keys`)
  const [name, setName] = useState('')
  const [reason, setReason] = useState('')
  const [shown, setShown] = useState<{ secret: string; name: string } | null>(null)
  const isAdmin = team.my_role === 'team_admin'

  const request = async () => {
    const ok = await runAction(
      () => api(`/api/teams/${team.id}/api-access-requests`, { method: 'POST', body: { name, reason } }),
      'Request sent to your company admin.',
    )
    if (ok) {
      setName('')
      setReason('')
      void reload()
    }
  }

  const createSecret = async (key: ApiKeyInfo) => {
    if (key.state === 'active' && !window.confirm(`Rotate the secret for ${key.name}? Scripts using the current one will stop working at once.`)) return
    const result = await runAction(() => api<{ secret: string }>(`/api/teams/${team.id}/api-keys/${key.id}/secret`, { method: 'POST' }))
    if (result) {
      setShown({ secret: result.secret, name: key.name })
      void reload()
    }
  }

  const revoke = async (key: ApiKeyInfo) => {
    if (!window.confirm(`Revoke ${key.name}? It stops working at once and is no longer billed.`)) return
    const ok = await runAction(() => api(`/api/teams/${team.id}/api-keys/${key.id}/revoke`, { method: 'POST' }), `${key.name} revoked.`)
    if (ok) void reload()
  }

  if (!data) return null
  const pending = data.requests.filter((r) => r.status === 'pending')
  return (
    <Stack>
      <Text c="dimmed" size="sm">
        API keys let scripts file, update and assign your team's tickets. Each key costs {PRICE_PER_KEY} a
        month and acts as whichever member of {team.name} a call names, with that person's permissions.
      </Text>

      <Paper withBorder p="md">
        <Title order={4} mb="sm">Keys</Title>
        {data.keys.length === 0 ? (
          <Text size="sm" c="dimmed">No keys yet.</Text>
        ) : (
          <Table>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>Name</Table.Th><Table.Th>Starts with</Table.Th><Table.Th>State</Table.Th>
                <Table.Th>Last used</Table.Th>{isAdmin && <Table.Th />}
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {data.keys.map((k) => (
                <Table.Tr key={k.id}>
                  <Table.Td>{k.name}</Table.Td>
                  <Table.Td>{k.prefix ? <Code>{k.prefix}…</Code> : '—'}</Table.Td>
                  <Table.Td><Badge variant="light" color={KEY_STATES[k.state].color}>{KEY_STATES[k.state].label}</Badge></Table.Td>
                  <Table.Td><Text size="sm">{k.last_used_at ? when(k.last_used_at) : 'Never'}</Text></Table.Td>
                  {isAdmin && (
                    <Table.Td>
                      {k.state !== 'revoked' && (
                        <Group gap="xs" justify="flex-end">
                          <Button size="xs" variant={k.state === 'needs_secret' ? 'filled' : 'default'} onClick={() => createSecret(k)}>
                            {k.state === 'needs_secret' ? 'Create secret' : 'Rotate secret'}
                          </Button>
                          <Button size="xs" color="red" variant="subtle" onClick={() => revoke(k)}>Revoke</Button>
                        </Group>
                      )}
                    </Table.Td>
                  )}
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
      </Paper>

      {pending.length > 0 && (
        <Paper withBorder p="md">
          <Title order={4} mb="sm">Waiting for your company admin</Title>
          {pending.map((r) => <Text key={r.id} size="sm">{r.name} · asked {when(r.requested_at)}</Text>)}
        </Paper>
      )}

      {data.can_request && (
        <Paper withBorder p="md">
          <Title order={4} mb="sm">Ask for a key</Title>
          <Stack gap="sm" maw={480}>
            <TextInput label="Key name" placeholder="Nightly import" value={name} onChange={(e) => setName(e.currentTarget.value)} />
            <Textarea label="What it's for (optional)" autosize minRows={2} value={reason} onChange={(e) => setReason(e.currentTarget.value)} />
            <Text size="xs" c="dimmed">Your company admin approves it, which adds {PRICE_PER_KEY} a month to your company's subscription.</Text>
            <Button onClick={request} disabled={!name.trim()} w="fit-content">Ask for a key</Button>
          </Stack>
        </Paper>
      )}

      {shown && <SecretModal secret={shown.secret} keyName={shown.name} onClose={() => setShown(null)} />}
    </Stack>
  )
}
