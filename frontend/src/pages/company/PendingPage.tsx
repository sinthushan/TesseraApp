import { Button, Center, Paper, Stack, Text, Title } from '@mantine/core'
import { useAuth } from '../../lib/authContext'

export default function PendingPage() {
  const { me, logout } = useAuth()
  return (
    <Center h="100vh">
      <Paper withBorder p="xl" w={440}>
        <Stack>
          <Title order={3}>Waiting for approval</Title>
          <Text>
            Thanks, {me?.display_name}. Your request to join {me?.company.name} on Tessera has been
            sent to your company admin. You'll be able to sign in once they approve it.
          </Text>
          <Button variant="default" onClick={logout}>Sign out</Button>
        </Stack>
      </Paper>
    </Center>
  )
}
