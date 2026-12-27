import { Group, Paper, SegmentedControl, Stack, TextInput } from '@mantine/core'
import { useState } from 'react'
import TicketList from '../../components/TicketList'
import type { TicketRow } from '../../lib/tickets'
import { useApiResource } from '../../lib/useApiAction'
import { useTeam } from './types'

type Queue = 'basket' | 'open' | 'completed' | 'filed'

const EMPTY: Record<Queue, string> = {
  basket: 'The basket is empty: every open ticket has someone on it.',
  open: 'No open tickets.',
  completed: 'No completed tickets yet.',
  filed: "Your team hasn't filed tickets with other teams yet.",
}

/** The team's work: tickets it owns (basket, open, completed) and what it has filed with
 *  other teams. */
export default function TeamTicketsPage() {
  const team = useTeam()
  const [queue, setQueue] = useState<Queue>('basket')
  const [q, setQ] = useState('')
  const params = new URLSearchParams({
    view: queue === 'filed' ? 'filed_by_team' : 'team',
    team_id: team.id,
    state: queue === 'completed' ? 'completed' : queue === 'filed' ? 'all' : 'open',
    basket: String(queue === 'basket'),
    q,
  })
  const tickets = useApiResource<TicketRow[]>(`/api/tickets?${params}`)

  return (
    <Stack>
      <Group justify="space-between">
        <SegmentedControl value={queue} onChange={(v) => setQueue(v as Queue)} data={[
          { value: 'basket', label: 'Basket' },
          { value: 'open', label: 'All open' },
          { value: 'completed', label: 'Completed' },
          { value: 'filed', label: 'Filed by us' },
        ]} />
        <TextInput placeholder="Search by code or title" aria-label="Search tickets" value={q}
          onChange={(e) => setQ(e.currentTarget.value)} w={280} />
      </Group>
      <Paper withBorder p="md">
        <TicketList tickets={tickets.data} empty={EMPTY[queue]}
          show={queue === 'filed' ? { team: true, assignee: true } : { requester: true, assignee: queue !== 'basket' }} />
      </Paper>
    </Stack>
  )
}
