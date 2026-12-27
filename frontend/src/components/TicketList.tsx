import { Anchor, Badge, Group, Table, Text } from '@mantine/core'
import { Link } from 'react-router-dom'
import { when, type TicketRow } from '../lib/tickets'
import SlaBadge from './SlaBadge'

interface Props {
  tickets: TicketRow[] | null
  empty: string
  /** Which columns matter where the list is shown. */
  show?: { team?: boolean; requester?: boolean; assignee?: boolean; sla?: boolean }
}

export function StatusBadge({ status, completed }: { status: string; completed: boolean }) {
  return <Badge variant={completed ? 'filled' : 'light'} color={completed ? 'green' : 'blue'}>{status}</Badge>
}

/** A list of tickets; each row opens the ticket. */
export default function TicketList({ tickets, empty, show = {} }: Props) {
  if (!tickets) return null
  if (tickets.length === 0) return <Text c="dimmed" size="sm">{empty}</Text>
  return (
    <Table highlightOnHover>
      <Table.Thead>
        <Table.Tr>
          <Table.Th>Ticket</Table.Th>
          {show.team && <Table.Th>Team</Table.Th>}
          {show.requester && <Table.Th>Requested by</Table.Th>}
          {show.assignee && <Table.Th>Assignee</Table.Th>}
          <Table.Th>Status</Table.Th>
          {show.sla && <Table.Th>SLA</Table.Th>}
          <Table.Th>Updated</Table.Th>
        </Table.Tr>
      </Table.Thead>
      <Table.Tbody>
        {tickets.map((t) => (
          <Table.Tr key={t.code}>
            <Table.Td>
              <Group gap="xs" wrap="nowrap">
                <Anchor component={Link} to={`/tickets/${t.code}`} fw={600}>{t.code}</Anchor>
                <Text size="sm" lineClamp={1}>{t.title}</Text>
              </Group>
              <Text size="xs" c="dimmed">{t.type}</Text>
            </Table.Td>
            {show.team && <Table.Td><Text size="sm">{t.team.name}</Text></Table.Td>}
            {show.requester && (
              <Table.Td>
                <Text size="sm">{t.requester.display_name}</Text>
                {t.requester_team && <Text size="xs" c="dimmed">{t.requester_team.name}</Text>}
              </Table.Td>
            )}
            {show.assignee && (
              <Table.Td>
                {t.assignee ? <Text size="sm">{t.assignee.display_name}</Text> : <Badge variant="outline" color="gray">Basket</Badge>}
              </Table.Td>
            )}
            <Table.Td><StatusBadge status={t.status} completed={t.completed} /></Table.Td>
            {show.sla && <Table.Td><SlaBadge sla={t.sla} detail /></Table.Td>}
            <Table.Td><Text size="xs" c="dimmed">{when(t.updated_at)}</Text></Table.Td>
          </Table.Tr>
        ))}
      </Table.Tbody>
    </Table>
  )
}
