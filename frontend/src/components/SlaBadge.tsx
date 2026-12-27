import { Badge, Group, Text, Tooltip } from '@mantine/core'
import { SLA_COLORS, SLA_LABELS, duration, slaDetail, type Sla } from '../lib/sla'

/** A ticket's SLA state as a coloured badge, with time left (or over) beside it when
 *  `detail` is set, and the full picture in a tooltip. */
export default function SlaBadge({ sla, detail = false }: { sla: Sla; detail?: boolean }) {
  if (sla.state === 'none') return <Text size="xs" c="dimmed">No SLA</Text>
  const text = slaDetail(sla)
  const tip = sla.target_seconds
    ? `${duration(sla.elapsed_seconds)} of ${duration(sla.target_seconds)} business time used`
    : ''
  return (
    <Group gap={6} wrap="nowrap">
      <Tooltip label={tip} disabled={!tip}>
        <Badge size="sm" variant={sla.state === 'met' ? 'filled' : 'light'} color={SLA_COLORS[sla.state]}>
          {SLA_LABELS[sla.state]}
        </Badge>
      </Tooltip>
      {detail && text && <Text size="xs" c="dimmed">{text}</Text>}
    </Group>
  )
}
