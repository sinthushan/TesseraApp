import { Container, Loader, Stack, Text, Title } from '@mantine/core'

/** Stripe redirects here after payment. The company is created by the Stripe webhook
 *  (usually within seconds); the founding admin then signs in on their own subdomain. */
export default function SignupSuccessPage() {
  return (
    <Container size={520} py={80}>
      <Stack align="center">
        <Title order={2}>Payment received</Title>
        <Loader type="dots" />
        <Text ta="center">
          We're setting up your company now. You'll get an email shortly with the link to your
          Tessera address. Sign in there with the same work email.
        </Text>
      </Stack>
    </Container>
  )
}
