import { Alert, Button, Stack, Text, Title } from '@mantine/core'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { PRICE_PER_KEY, type ApiKeyInfo } from '../../lib/apiKeys'
import { runAction, useApiResource } from '../../lib/useApiAction'

export default function BillingPage() {
  const { me } = useAuth()
  const status = me?.company.subscription_status
  const keys = useApiResource<ApiKeyInfo[]>('/api/admin/api-keys')
  const liveKeys = (keys.data ?? []).filter((k) => k.state !== 'revoked').length

  const openPortal = async () => {
    const result = await runAction(() => api<{ url: string }>('/api/admin/billing/portal', { method: 'POST' }))
    if (result) window.location.assign(result.url)
  }

  return (
    <Stack maw={560}>
      <Title order={3}>Billing</Title>
      {status === 'past_due' && <Alert color="orange">Your last payment failed. Update your card to avoid losing access.</Alert>}
      {status === 'canceled' && <Alert color="red">Your subscription is canceled. Members can't use Tessera until it's renewed.</Alert>}
      <Text>
        Tessera is billed monthly for each active user. Approving someone adds a seat; deactivating
        someone removes it, and Stripe adjusts the charge for the rest of the month.
      </Text>
      <Text>
        API keys are {PRICE_PER_KEY} a month each, from approval until they're revoked.{' '}
        {keys.data && (liveKeys ? `You have ${liveKeys} API key${liveKeys === 1 ? '' : 's'}.` : 'You have no API keys.')}
      </Text>
      <Button onClick={openPortal} w="fit-content">Manage billing in Stripe</Button>
      <Text size="xs" c="dimmed">Invoices, payment methods and cancellation are managed in Stripe's secure billing portal.</Text>
    </Stack>
  )
}
