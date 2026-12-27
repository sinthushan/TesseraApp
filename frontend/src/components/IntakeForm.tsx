import { Anchor, Checkbox, FileInput, Group, Loader, NumberInput, Radio, Select, Stack, Table, Text, Textarea, TextInput } from '@mantine/core'
import { useState } from 'react'
import { uploadFiles } from '../lib/api'
import { fileSize, type AttachmentInfo } from '../lib/tickets'
import { runAction } from '../lib/useApiAction'
import type { FormField } from '../pages/team/types'

export type Answers = Record<string, unknown>

interface Props {
  fields: FormField[]
  answers: Answers
  onChange: (key: string, value: unknown) => void
  errors?: Record<string, string>
  /** "upload": file fields upload for real and answer with file ids (filing a ticket).
   *  "names": file fields only record file names (the form builder's preview). */
  files: 'upload' | 'names'
}

/** A ticket type's intake form, as a requester fills it in. One component for the builder's
 *  preview and for filing, so what a team previews is exactly what requesters get. */
export default function IntakeForm({ fields, answers, onChange, errors = {}, files }: Props) {
  const [uploading, setUploading] = useState<string | null>(null)

  const upload = async (key: string, chosen: File[]) => {
    if (files === 'names') return onChange(key, chosen.map((f) => f.name))
    if (chosen.length === 0) return onChange(key, [])
    setUploading(key)
    const saved = await runAction(() => uploadFiles(chosen))
    setUploading(null)
    onChange(key, saved ? saved.map((f) => f.id) : [])
  }

  return (
    <Stack>
      {fields.map((f) => {
        const common = { label: f.label, description: f.help_text || undefined, required: f.required, error: errors[f.key] }
        const text = (answers[f.key] as string | undefined) ?? ''
        switch (f.type) {
          case 'short_text':
            return <TextInput key={f.key} {...common} maxLength={f.max_length} value={text} onChange={(e) => onChange(f.key, e.currentTarget.value)} />
          case 'long_text':
            return <Textarea key={f.key} {...common} autosize minRows={3} maxLength={f.max_length} value={text} onChange={(e) => onChange(f.key, e.currentTarget.value)} />
          case 'dropdown':
            return <Select key={f.key} {...common} data={f.options ?? []} value={(answers[f.key] as string) ?? null} onChange={(v) => onChange(f.key, v)} clearable />
          case 'checkboxes':
            return (
              <Checkbox.Group key={f.key} {...common} value={(answers[f.key] as string[]) ?? []} onChange={(v) => onChange(f.key, v)}>
                <Stack gap={4} mt={4}>{(f.options ?? []).map((o) => <Checkbox key={o} value={o} label={o} />)}</Stack>
              </Checkbox.Group>
            )
          case 'number':
            return <NumberInput key={f.key} {...common} min={f.min ?? undefined} max={f.max ?? undefined} allowDecimal={!f.integer}
              value={(answers[f.key] as number) ?? ''} onChange={(v) => onChange(f.key, v === '' ? null : Number(v))} />
          case 'date':
            return <TextInput key={f.key} {...common} type="date" value={text} onChange={(e) => onChange(f.key, e.currentTarget.value)} />
          case 'yes_no':
            return (
              <Radio.Group key={f.key} {...common} value={answers[f.key] === undefined || answers[f.key] === null ? '' : String(answers[f.key])}
                onChange={(v) => onChange(f.key, v === 'true')}>
                <Group mt={4}><Radio value="true" label="Yes" /><Radio value="false" label="No" /></Group>
              </Radio.Group>
            )
          case 'file':
            return (
              <FileInput key={f.key} {...common} multiple clearable
                placeholder={`Up to ${f.max_files} files, ${f.max_size_mb} MB each`}
                rightSection={uploading === f.key ? <Loader size="xs" /> : undefined}
                onChange={(chosen) => void upload(f.key, chosen)} />
            )
          default:
            return null
        }
      })}
    </Stack>
  )
}

function answerText(field: FormField, value: unknown): string {
  if (value === undefined || value === null || value === '') return '—'
  if (field.type === 'yes_no') return value ? 'Yes' : 'No'
  if (Array.isArray(value)) return value.join(', ') || '—'
  return String(value)
}

/** A filed ticket's answers, read-only; file answers link to their downloads. */
export function AnswersView({ fields, answers, attachments }: { fields: FormField[]; answers: Answers; attachments: AttachmentInfo[] }) {
  const byId = new Map(attachments.map((a) => [a.id, a]))
  if (fields.length === 0) return <Text size="sm" c="dimmed">This ticket type has no questions.</Text>
  return (
    <Table variant="vertical" layout="fixed" withTableBorder>
      <Table.Tbody>
        {fields.map((f) => {
          const ids = f.type === 'file' ? ((answers[f.key] as string[] | undefined) ?? []) : []
          return (
            <Table.Tr key={f.key}>
              <Table.Th w={200}>{f.label}</Table.Th>
              <Table.Td style={{ whiteSpace: 'pre-wrap' }}>
                {f.type !== 'file' && answerText(f, answers[f.key])}
                {f.type === 'file' && ids.length === 0 && '—'}
                {f.type === 'file' && ids.length > 0 && (
                  <Stack gap={2}>
                    {ids.map((id) => {
                      const file = byId.get(id)
                      return file ? (
                        <Anchor key={id} href={`/api/attachments/${id}`} download={file.filename}>
                          {file.filename} <Text span size="xs" c="dimmed">({fileSize(file.size)})</Text>
                        </Anchor>
                      ) : null
                    })}
                  </Stack>
                )}
              </Table.Td>
            </Table.Tr>
          )
        })}
      </Table.Tbody>
    </Table>
  )
}
