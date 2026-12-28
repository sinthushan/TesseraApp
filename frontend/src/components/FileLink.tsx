import { Anchor, Text } from '@mantine/core'
import { fileSize, type AttachmentInfo } from '../lib/tickets'

const NOT_DOWNLOADABLE: Record<string, string> = {
  pending: 'being checked for viruses…',
  infected: 'removed: failed a virus scan',
  unscannable: "removed: couldn't be checked for viruses",
}

/** A ticket file: a download link once it's been scanned clean, otherwise why it isn't one. */
export default function FileLink({ file, icon = false }: { file: AttachmentInfo; icon?: boolean }) {
  const label = `${icon ? '📎 ' : ''}${file.filename}`
  if (file.scan_status !== 'clean') {
    const blocked = file.scan_status !== 'pending'
    return (
      <Text size="sm" display="block" c={blocked ? 'red' : 'dimmed'} td={blocked ? 'line-through' : undefined}>
        {label}{' '}
        <Text span size="xs" c={blocked ? 'red' : 'dimmed'} td="none">({NOT_DOWNLOADABLE[file.scan_status] ?? file.scan_status})</Text>
      </Text>
    )
  }
  return (
    <Anchor href={`/api/attachments/${file.id}`} download={file.filename} size="sm" display="block">
      {label} <Text span size="xs" c="dimmed">({fileSize(file.size)})</Text>
    </Anchor>
  )
}
