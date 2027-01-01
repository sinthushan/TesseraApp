import { Alert, Button, Stack, Text, Title } from '@mantine/core'
import { api } from '../../lib/api'
import { longDate, useAuth } from '../../lib/authContext'
import { PRICE_PER_KEY, type ApiKeyInfo } from '../../lib/apiKeys'
import { PRICE_PER_WORKER } from '../../lib/pricing'
import { runAction, useApiResource } from '../../lib/useApiAction'

export default function BillingPage() {
  const { me } = useAuth()
  const status = me?.company.subscription_status
  const keys = useApiResource<ApiKeyInfo[]>('/api/admin/api-keys')
  const liveKeys = (keys.data ?? []).filter((k) => k.state !== 'revoked').length

  const pilot = me?.company.pilot ?? null
  const justSubscribed = new URLSearchParams(window.location.search).has('subscribed')

  const subscribe = async () => {
    const result = await runAction(() => api<{ url: string }>('/api/admin/billing/subscribe', { method: 'POST' }))
    if (result) window.location.assign(result.url)
  }

  const openPortal = async () => {
    const result = await runAction(() => api<{ url: string }>('/api/admin/billing/portal', { method: 'POST' }))
    if (result) window.location.assign(result.url)
  }

  return (
    <Stack maw={560}>
      <Title order={3}>Billing</Title>
      {status === 'past_due' && <Alert color="orange">Your last payment failed. Update your card to avoid losing access.</Alert>}
      {status === 'canceled' && <Alert color="red">Your subscription is canceled. Members can't use Tesserari until it's renewed.</Alert>}
      <Text>
        Tesserari is billed monthly, {PRICE_PER_WORKER} for each person in at least one team (the people who
        work requests). Everyone who only makes requests is free. Adding someone to their first team adds
        a seat; taking them out of their last team, or deactivating them, removes it, and Stripe adjusts
        the charge for the rest of the month.
      </Text>
      <Text>
        API keys are {PRICE_PER_KEY} a month each, from approval until they're revoked.{' '}
        {keys.data && (liveKeys ? `You have ${liveKeys} API key${liveKeys === 1 ? '' : 's'}.` : 'You have no API keys.')}
      </Text>
      {justSubscribed && pilot && (
        <Alert color="green">Thanks! Your subscription is being set up; this page updates in a moment.</Alert>
      )}
      {pilot ? (
        <>
          <Alert color={pilot.ended ? 'red' : 'blue'}>
            {pilot.ended
              ? `Your pilot ended on ${longDate(pilot.last_day)}. Nobody can use Tesserari until you subscribe. Your tickets and history are kept.`
              : `You're on a free pilot until ${longDate(pilot.last_day)}. Subscribe any time to keep using Tesserari after it; billing starts when you do.`}
          </Alert>
          <Button onClick={subscribe} w="fit-content">Subscribe</Button>
          <Text size="xs" c="dimmed">Payment is taken by Stripe, for your active users and API keys as they are when you subscribe.</Text>
        </>
      ) : (
        <>
          <Button onClick={openPortal} w="fit-content">Manage billing in Stripe</Button>
          <Text size="xs" c="dimmed">Invoices, payment methods and cancellation are managed in Stripe's secure billing portal.</Text>
        </>
      )}
    </Stack>
  )
}
