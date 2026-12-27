import { ActionIcon, Badge, Button, Drawer, Group, Paper, Stack, Text } from '@mantine/core'
import { useState } from 'react'
import FieldEditor from './FieldEditor'
import { newField } from './formFields'
import { FIELD_TYPE_LABELS, type FormField } from './types'

interface Props {
  fields: FormField[]
  onChange: (fields: FormField[]) => void
  readOnly: boolean
}

type Editing = { index: number | null; field: FormField; serial: number } | null

/** The list of fields on a ticket type's intake form: add, edit, reorder, remove. */
export default function FormBuilder({ fields, onChange, readOnly }: Props) {
  const [editing, setEditing] = useState<Editing>(null)
  const [serial, setSerial] = useState(0)

  const open = (index: number | null) => {
    setSerial(serial + 1)
    setEditing({ index, field: index === null ? newField('short_text') : fields[index], serial: serial + 1 })
  }
  const move = (i: number, delta: number) => {
    const next = [...fields]
    const [f] = next.splice(i, 1)
    next.splice(i + delta, 0, f)
    onChange(next)
  }
  const save = (field: FormField) => {
    if (!editing) return
    onChange(editing.index === null ? [...fields, field] : fields.map((f, i) => (i === editing.index ? field : f)))
    setEditing(null)
  }

  const otherKeys = fields.filter((_, i) => i !== editing?.index).map((f) => f.key)
  return (
    <Stack gap="xs">
      {fields.length === 0 && (
        <Text size="sm" c="dimmed">No questions yet. Every ticket already has a title; add what else you need to know.</Text>
      )}
      {fields.map((f, i) => (
        <Paper key={f.key} withBorder p="xs">
          <Group justify="space-between" wrap="nowrap">
            <div>
              <Text fw={500}>{f.label}</Text>
              <Group gap={6}>
                <Badge size="xs" variant="light" color="gray">{FIELD_TYPE_LABELS[f.type]}</Badge>
                {f.required && <Badge size="xs" variant="light">Required</Badge>}
                <Text size="xs" c="dimmed">{f.key}</Text>
              </Group>
            </div>
            {!readOnly && (
              <Group gap={4} wrap="nowrap">
                <ActionIcon variant="subtle" disabled={i === 0} onClick={() => move(i, -1)} aria-label={`Move ${f.label} up`}>↑</ActionIcon>
                <ActionIcon variant="subtle" disabled={i === fields.length - 1} onClick={() => move(i, 1)} aria-label={`Move ${f.label} down`}>↓</ActionIcon>
                <Button size="xs" variant="subtle" onClick={() => open(i)}>Edit</Button>
                <Button size="xs" variant="subtle" color="red" onClick={() => onChange(fields.filter((_, j) => j !== i))}>Remove</Button>
              </Group>
            )}
          </Group>
        </Paper>
      ))}
      {!readOnly && <Group><Button variant="light" onClick={() => open(null)}>Add field</Button></Group>}

      <Drawer opened={editing !== null} onClose={() => setEditing(null)} position="right" size="md"
        title={editing?.index === null ? 'Add a field' : 'Edit field'}>
        {editing && (
          <FieldEditor key={editing.serial} initial={editing.field} isNew={editing.index === null}
            otherKeys={otherKeys} onSave={save} onCancel={() => setEditing(null)} />
        )}
      </Drawer>
    </Stack>
  )
}
