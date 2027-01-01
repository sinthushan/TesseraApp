import { Button, Center, Container, Group, Loader, Paper, Stack, Switch, Text, Title } from '@mantine/core'
import { Link } from 'react-router-dom'
import { api } from '../../lib/api'
import { EMAILS, type EmailKind, type MyEmailSetting, type MyEmailSettings } from '../../lib/notifications'
import { runAction, useApiResource } from '../../lib/useApiAction'

/** Which ticket emails I get. Each email follows the company default until I choose; an
 *  email the company has locked can't be changed here. */
export default function NotificationSettingsPage() {
  const { data, error, setData } = useApiResource<MyEmailSettings>('/api/me/notifications')

  const change = async (kind: EmailKind, enabled: boolean | null) => {
    const saved = await runAction(
      () => api<MyEmailSettings>('/api/me/notifications', { method: 'PUT', body: { [kind]: enabled } }),
      'Email settings saved.',
    )
    if (saved) setData(saved)
  }

  return (
    <Container size="sm" py="xl">
      <Group justify="space-between" mb="md">
        <Title order={2}>Ticket emails</Title>
        <Button component={Link} to="/" variant="subtle">Back to Tesserari</Button>
      </Group>
      <Text c="dimmed" mb="lg">
        You get these emails about tickets you requested and tickets assigned to you. Changes made within a couple of
        minutes arrive as one email.
      </Text>
      {error && <Text>{error}</Text>}
      {!data && !error && <Center h={200}><Loader /></Center>}
      {data && (
        <Paper withBorder p="md">
          <Stack gap="lg">
            {EMAILS.map(({ kind, label, description }) => (
              <EmailRow key={kind} label={label} description={description} setting={data[kind]}
                onChange={(enabled) => change(kind, enabled)} />
            ))}
          </Stack>
        </Paper>
      )}
    </Container>
  )
}

function EmailRow({ label, description, setting, onChange }: {
  label: string
  description: string
  setting: MyEmailSetting
  onChange: (enabled: boolean | null) => void
}) {
  const companyState = setting.company_default ? 'on' : 'off'
  return (
    <div>
      <Switch label={label} description={description} checked={setting.enabled} disabled={setting.locked}
        onChange={(e) => onChange(e.currentTarget.checked)} />
      <Group gap="xs" mt={4} ml={54}>
        {setting.locked ? (
          <Text size="xs" c="dimmed">Set by your company ({companyState}).</Text>
        ) : setting.source === 'you' ? (
          <>
            <Text size="xs" c="dimmed">Your choice. Your company's default is {companyState}.</Text>
            <Button size="compact-xs" variant="subtle" onClick={() => onChange(null)}>Use company default</Button>
          </>
        ) : (
          <Text size="xs" c="dimmed">Following your company's default ({companyState}).</Text>
        )}
      </Group>
    </div>
  )
}
