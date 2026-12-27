import { Alert, Button, Checkbox, FileInput, Group, NumberInput, Radio, Select, Stack, Textarea, TextInput } from '@mantine/core'
import { useState } from 'react'
import { api } from '../../lib/api'
import { runAction } from '../../lib/useApiAction'
import { cleanField } from './formFields'
import type { FormField } from './types'

type Answers = Record<string, unknown>
interface CheckResult { valid: boolean; errors: Record<string, string> }

/** What a requester will see. "Check answers" sends them to the same validator that ticket
 *  creation uses (POST /api/forms/validate), so the preview can't disagree with it. */
export default function FormPreview({ fields }: { fields: FormField[] }) {
  const [answers, setAnswers] = useState<Answers>({})
  const [result, setResult] = useState<CheckResult | null>(null)
  const set = (key: string, value: unknown) => setAnswers({ ...answers, [key]: value })

  const check = async () => {
    const known = new Set(fields.map((f) => f.key))
    const sent = Object.fromEntries(Object.entries(answers).filter(([k]) => known.has(k)))
    setResult(await runAction(() => api<CheckResult>('/api/forms/validate', {
      method: 'POST', body: { fields: fields.map(cleanField), answers: sent },
    })))
  }

  const errorFor = (key: string) => result?.errors[key]
  return (
    <Stack>
      <TextInput label="Title" description="Every ticket has one." required disabled placeholder="Short summary" />
      {fields.map((f) => {
        const common = { label: f.label, description: f.help_text || undefined, required: f.required, error: errorFor(f.key) }
        switch (f.type) {
          case 'short_text':
            return <TextInput key={f.key} {...common} value={(answers[f.key] as string) ?? ''} onChange={(e) => set(f.key, e.currentTarget.value)} />
          case 'long_text':
            return <Textarea key={f.key} {...common} autosize minRows={2} value={(answers[f.key] as string) ?? ''} onChange={(e) => set(f.key, e.currentTarget.value)} />
          case 'dropdown':
            return <Select key={f.key} {...common} data={f.options ?? []} value={(answers[f.key] as string) ?? null} onChange={(v) => set(f.key, v)} clearable />
          case 'checkboxes':
            return (
              <Checkbox.Group key={f.key} {...common} value={(answers[f.key] as string[]) ?? []} onChange={(v) => set(f.key, v)}>
                <Stack gap={4} mt={4}>{(f.options ?? []).map((o) => <Checkbox key={o} value={o} label={o} />)}</Stack>
              </Checkbox.Group>
            )
          case 'number':
            return <NumberInput key={f.key} {...common} min={f.min ?? undefined} max={f.max ?? undefined} allowDecimal={!f.integer}
              value={(answers[f.key] as number) ?? ''} onChange={(v) => set(f.key, v === '' ? null : Number(v))} />
          case 'date':
            return <TextInput key={f.key} {...common} type="date" value={(answers[f.key] as string) ?? ''} onChange={(e) => set(f.key, e.currentTarget.value)} />
          case 'yes_no':
            return (
              <Radio.Group key={f.key} {...common} value={answers[f.key] === undefined || answers[f.key] === null ? '' : String(answers[f.key])}
                onChange={(v) => set(f.key, v === 'true')}>
                <Group mt={4}><Radio value="true" label="Yes" /><Radio value="false" label="No" /></Group>
              </Radio.Group>
            )
          case 'file':
            return <FileInput key={f.key} {...common} multiple placeholder={`Up to ${f.max_files} files, ${f.max_size_mb} MB each`}
              onChange={(files) => set(f.key, files.map((file) => file.name))} />
          default:
            return null
        }
      })}
      {result?.valid && <Alert color="green">These answers would be accepted.</Alert>}
      <Group><Button variant="light" onClick={check}>Check answers</Button></Group>
    </Stack>
  )
}
