import { Loader, Stack, Text, Title } from '@mantine/core'
import PublicFrame from '../../components/PublicFrame'

/** Stripe redirects here after payment. The company is created by the Stripe webhook
 *  (usually within seconds); the founding admin then signs in on their own subdomain. */
export default function SignupSuccessPage() {
  return (
    <PublicFrame size={560}>
      <Stack align="flex-start" maw={520}>
        <Title order={1} fz={36} style={{ letterSpacing: '-0.02em' }}>Payment received</Title>
        <Loader type="dots" />
        <Text>
          We're setting up your company now. You'll get an email shortly with the link to your
          Tesserari address. Sign in there with the same work email.
        </Text>
      </Stack>
    </PublicFrame>
  )
}
