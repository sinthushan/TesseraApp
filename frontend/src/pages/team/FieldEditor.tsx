import { Alert, Button, Checkbox, Group, NumberInput, Select, Stack, Text, Textarea, TextInput } from '@mantine/core'
import { useState } from 'react'
import { fieldProblems, keyFromLabel, withTypeDefaults } from './formFields'
import { FIELD_TYPE_LABELS, type FieldType, type FormField } from './types'

interface Props {
  initial: FormField
  isNew: boolean
  otherKeys: string[]
  onSave: (field: FormField) => void
  onCancel: () => void
}

const TYPE_OPTIONS = (Object.keys(FIELD_TYPE_LABELS) as FieldType[]).map((t) => ({ value: t, label: FIELD_TYPE_LABELS[t] }))

function toNumberOrNull(value: string | number): number | null {
  return value === '' ? null : Number(value)
}

/** Edit one field. Mounted fresh (keyed) each time a field is opened. For a new field the
 *  key follows the label until edited by hand; an existing field's key and type are fixed,
 *  because answers already given are stored under that key. */
export default function FieldEditor({ initial, isNew, otherKeys, onSave, onCancel }: Props) {
  const [field, setField] = useState<FormField>(initial)
  const [keyEdited, setKeyEdited] = useState(!isNew)
  const [problems, setProblems] = useState<string[]>([])
  const set = (patch: Partial<FormField>) => setField({ ...field, ...patch })

  const setLabel = (label: string) =>
    set(keyEdited ? { label } : { label, key: keyFromLabel(label, otherKeys) })

  const save = () => {
    const found = fieldProblems(field, otherKeys)
    setProblems(found)
    if (found.length === 0) onSave(field)
  }

  return (
    <Stack>
      {isNew ? (
        <Select
          label="Field type"
          data={TYPE_OPTIONS}
          value={field.type}
          allowDeselect={false}
          onChange={(value) => value && setField(withTypeDefaults({ ...field, type: value as FieldType }))}
        />
      ) : (
        <Text size="sm">Type: <b>{FIELD_TYPE_LABELS[field.type]}</b></Text>
      )}
      <TextInput label="Label" required value={field.label} onChange={(e) => setLabel(e.currentTarget.value)} />
      <TextInput
        label="Key"
        description={isNew ? 'Answers are stored under this key. It can’t change after the first save.' : 'Fixed: answers are stored under it.'}
        value={field.key}
        disabled={!isNew}
        onChange={(e) => {
          setKeyEdited(true)
          set({ key: e.currentTarget.value })
        }}
      />
      <TextInput label="Help text" value={field.help_text} onChange={(e) => set({ help_text: e.currentTarget.value })} />
      <Checkbox label="Required" checked={field.required} onChange={(e) => set({ required: e.currentTarget.checked })} />

      {(field.type === 'short_text' || field.type === 'long_text') && (
        <NumberInput label="Maximum length (characters)" min={1} max={field.type === 'short_text' ? 1000 : 20000}
          value={field.max_length} onChange={(v) => set({ max_length: Number(v) || 1 })} />
      )}
      {(field.type === 'dropdown' || field.type === 'checkboxes') && (
        <Textarea
          label="Options"
          description="One per line."
          autosize
          minRows={3}
          value={(field.options ?? []).join('\n')}
          onChange={(e) => set({ options: e.currentTarget.value.split('\n') })}
        />
      )}
      {field.type === 'number' && (
        <>
          <Group grow>
            <NumberInput label="Minimum" value={field.min ?? ''} onChange={(v) => set({ min: toNumberOrNull(v) })} />
            <NumberInput label="Maximum" value={field.max ?? ''} onChange={(v) => set({ max: toNumberOrNull(v) })} />
          </Group>
          <Checkbox label="Whole numbers only" checked={field.integer ?? false} onChange={(e) => set({ integer: e.currentTarget.checked })} />
        </>
      )}
      {field.type === 'file' && (
        <Group grow>
          <NumberInput label="Most files" min={1} max={10} value={field.max_files} onChange={(v) => set({ max_files: Number(v) || 1 })} />
          <NumberInput label="Largest file (MB)" min={1} max={25} value={field.max_size_mb} onChange={(v) => set({ max_size_mb: Number(v) || 1 })} />
        </Group>
      )}

      {problems.length > 0 && (
        <Alert color="red">{problems.map((p) => <div key={p}>{p}</div>)}</Alert>
      )}
      <Group justify="flex-end">
        <Button variant="default" onClick={onCancel}>Cancel</Button>
        <Button onClick={save}>{isNew ? 'Add field' : 'Save field'}</Button>
      </Group>
    </Stack>
  )
}
