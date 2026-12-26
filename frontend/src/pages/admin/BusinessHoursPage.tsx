import { ActionIcon, Button, Group, Paper, Select, Stack, Table, Text, TextInput, Title } from '@mantine/core'
import { useState } from 'react'
import { api } from '../../lib/api'
import { runAction, useApiResource } from '../../lib/useApiAction'

type Range = [string, string]
interface BusinessHours {
  timezone: string
  weekly: Record<string, Range[]>
  holidays: { date: string; name: string }[]
}

const DAYS: [string, string][] = [
  ['mon', 'Monday'], ['tue', 'Tuesday'], ['wed', 'Wednesday'], ['thu', 'Thursday'],
  ['fri', 'Friday'], ['sat', 'Saturday'], ['sun', 'Sunday'],
]
const TIMEZONES = Intl.supportedValuesOf('timeZone')

export default function BusinessHoursPage() {
  const { data } = useApiResource<BusinessHours>('/api/admin/business-hours')
  return data ? <BusinessHoursForm initial={data} /> : null
}

function BusinessHoursForm({ initial }: { initial: BusinessHours }) {
  const [hours, setHours] = useState<BusinessHours>(initial)
  const [holidayDate, setHolidayDate] = useState('')
  const [holidayName, setHolidayName] = useState('')

  const setDay = (day: string, ranges: Range[]) => setHours({ ...hours, weekly: { ...hours.weekly, [day]: ranges } })
  const save = () => runAction(() => api('/api/admin/business-hours', { method: 'PUT', body: hours }), 'Business hours saved.')

  return (
    <Stack maw={720}>
      <Title order={3}>Business hours</Title>
      <Text c="dimmed">SLA clocks only count time inside these hours.</Text>
      <Select label="Time zone" searchable data={TIMEZONES} value={hours.timezone} onChange={(tz) => tz && setHours({ ...hours, timezone: tz })} />
      <Paper withBorder p="md">
        <Table>
          <Table.Tbody>
            {DAYS.map(([key, label]) => {
              const ranges = hours.weekly[key] ?? []
              return (
                <Table.Tr key={key}>
                  <Table.Td w={120}>{label}</Table.Td>
                  <Table.Td>
                    {ranges.length === 0 && <Text size="sm" c="dimmed">Closed</Text>}
                    {ranges.map(([start, end], i) => (
                      <Group key={i} gap="xs" mb={4}>
                        <TextInput type="time" size="xs" value={start} onChange={(e) => setDay(key, ranges.map((r, j) => (j === i ? [e.currentTarget.value, r[1]] : r)))} />
                        <Text size="sm">to</Text>
                        <TextInput type="time" size="xs" value={end} onChange={(e) => setDay(key, ranges.map((r, j) => (j === i ? [r[0], e.currentTarget.value] : r)))} />
                        <ActionIcon variant="subtle" color="red" aria-label="Remove" onClick={() => setDay(key, ranges.filter((_, j) => j !== i))}>×</ActionIcon>
                      </Group>
                    ))}
                  </Table.Td>
                  <Table.Td w={100}>
                    <Button size="xs" variant="subtle" onClick={() => setDay(key, [...ranges, ['09:00', '17:00']])}>Add hours</Button>
                  </Table.Td>
                </Table.Tr>
              )
            })}
          </Table.Tbody>
        </Table>
      </Paper>
      <Paper withBorder p="md">
        <Text fw={500} mb="xs">Holidays</Text>
        {hours.holidays.map((h, i) => (
          <Group key={`${h.date}-${i}`} gap="xs">
            <Text size="sm" w={110}>{h.date}</Text>
            <Text size="sm">{h.name}</Text>
            <ActionIcon variant="subtle" color="red" aria-label="Remove holiday" onClick={() => setHours({ ...hours, holidays: hours.holidays.filter((_, j) => j !== i) })}>×</ActionIcon>
          </Group>
        ))}
        <Group mt="sm" gap="xs">
          <TextInput type="date" size="xs" value={holidayDate} onChange={(e) => setHolidayDate(e.currentTarget.value)} />
          <TextInput size="xs" placeholder="Canada Day" value={holidayName} onChange={(e) => setHolidayName(e.currentTarget.value)} />
          <Button
            size="xs"
            variant="light"
            disabled={!holidayDate || !holidayName}
            onClick={() => {
              setHours({ ...hours, holidays: [...hours.holidays, { date: holidayDate, name: holidayName }] })
              setHolidayDate('')
              setHolidayName('')
            }}
          >
            Add holiday
          </Button>
        </Group>
      </Paper>
      <Group><Button onClick={save}>Save business hours</Button></Group>
    </Stack>
  )
}
