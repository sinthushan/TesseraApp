import { Badge, Group, Text, type BadgeProps } from '@mantine/core'
import { teamColor } from '../lib/teamColor'
import { BRAND } from '../theme'

/** A team's acronym set as a tile. Its text stays the bare acronym (screen readers and tests
 *  read "OPS", not a description). */
export function TeamTile({ acronym, ...props }: { acronym: string } & BadgeProps) {
  return (
    <Badge color={teamColor(acronym)} variant="filled" className="tabular" {...props}>
      {acronym}
    </Badge>
  )
}

/** The mark: three tiles set, and a gilt one arriving into the last place, slightly askew.
 *  On the dark header the Lapis tile becomes Plaster so it stays visible. */
export function TileMark({ size = 24, onDark = false }: { size?: number; onDark?: boolean }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      <rect x="1" y="1" width="10" height="10" fill={BRAND.verdigris} />
      <rect x="13" y="1" width="10" height="10" fill={onDark ? BRAND.plaster : BRAND.lapis} />
      <rect x="1" y="13" width="10" height="10" fill="#7A4E8C" />
      <rect x="13.6" y="13.6" width="9.4" height="9.4" fill={BRAND.gilt} transform="rotate(-8 18.3 18.3)" />
    </svg>
  )
}

/** Mark plus name, as one link target where it's used. */
export function Wordmark({ onDark = false, label = 'Tesserari' }: { onDark?: boolean; label?: string }) {
  return (
    <Group gap={10} wrap="nowrap">
      <TileMark onDark={onDark} />
      <Text component="span" fw={800} fz={19} lh={1} c={onDark ? BRAND.plaster : BRAND.lapis} style={{ letterSpacing: '-0.01em' }}>
        {label}
      </Text>
    </Group>
  )
}
