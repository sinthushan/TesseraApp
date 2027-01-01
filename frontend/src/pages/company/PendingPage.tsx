import { Button, Center, Paper, Stack, Text, Title } from '@mantine/core'
import { Wordmark } from '../../components/brand'
import { useAuth } from '../../lib/authContext'

export default function PendingPage() {
  const { me, logout } = useAuth()
  return (
    <Center mih="100vh" px="md">
      <Stack gap="lg" w="100%" maw={460}>
        <Wordmark />
      <Paper withBorder p="xl">
        <Stack>
          <Title order={1} fz={28}>Waiting for approval</Title>
          <Text>
            Thanks, {me?.display_name}. Your request to join {me?.company.name} on Tesserari has been
            sent to your company admin. You'll be able to sign in once they approve it.
          </Text>
          <Button variant="default" onClick={logout}>Sign out</Button>
        </Stack>
      </Paper>
      </Stack>
    </Center>
  )
}
