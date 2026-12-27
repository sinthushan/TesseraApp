import { Group, SegmentedControl, TextInput } from '@mantine/core'
import { useState } from 'react'
import type { Period } from '../lib/reports'

const PRESETS = ['7', '30', '90']

function isoDay(date: Date): string {
  return date.toLocaleDateString('en-CA')  // YYYY-MM-DD in local time
}

/** The last 7, 30 or 90 days, or a custom range of dates. Only a complete, ordered range is
 *  passed on. */
export default function PeriodPicker({ onChange }: { onChange: (period: Period) => void }) {
  const [choice, setChoice] = useState('30')
  const [start, setStart] = useState(() => isoDay(new Date(Date.now() - 30 * 24 * 3600 * 1000)))
  const [end, setEnd] = useState(() => isoDay(new Date()))

  function pick(value: string) {
    setChoice(value)
    if (PRESETS.includes(value)) onChange({ days: Number(value) })
    else if (start && end && start <= end) onChange({ start, end })
  }

  function range(nextStart: string, nextEnd: string) {
    setStart(nextStart)
    setEnd(nextEnd)
    if (nextStart && nextEnd && nextStart <= nextEnd) onChange({ start: nextStart, end: nextEnd })
  }

  return (
    <Group gap="sm" align="flex-end">
      <SegmentedControl value={choice} onChange={pick} aria-label="Report period" data={[
        { value: '7', label: 'Last 7 days' },
        { value: '30', label: 'Last 30 days' },
        { value: '90', label: 'Last 90 days' },
        { value: 'custom', label: 'Custom' },
      ]} />
      {choice === 'custom' && (
        <>
          <TextInput type="date" label="From" value={start} max={end}
            onChange={(e) => range(e.currentTarget.value, end)} />
          <TextInput type="date" label="To" value={end} min={start}
            onChange={(e) => range(start, e.currentTarget.value)} />
        </>
      )}
    </Group>
  )
}
