import { Alert, Button, Group, Stack, TextInput } from '@mantine/core'
import { useState } from 'react'
import IntakeForm, { type Answers } from '../../components/IntakeForm'
import { api } from '../../lib/api'
import { runAction } from '../../lib/useApiAction'
import { cleanField } from './formFields'
import type { FormField } from './types'

interface CheckResult { valid: boolean; errors: Record<string, string> }

/** What a requester will see (the same IntakeForm they file with). "Check answers" sends
 *  them to the validator that ticket creation uses (POST /api/forms/validate), so the
 *  preview can't disagree with it. */
export default function FormPreview({ fields }: { fields: FormField[] }) {
  const [answers, setAnswers] = useState<Answers>({})
  const [result, setResult] = useState<CheckResult | null>(null)

  const check = async () => {
    const known = new Set(fields.map((f) => f.key))
    const sent = Object.fromEntries(Object.entries(answers).filter(([k]) => known.has(k)))
    setResult(await runAction(() => api<CheckResult>('/api/forms/validate', {
      method: 'POST', body: { fields: fields.map(cleanField), answers: sent },
    })))
  }

  return (
    <Stack>
      <TextInput label="Title" description="Every ticket has one." required disabled placeholder="Short summary" />
      <IntakeForm fields={fields} answers={answers} errors={result?.errors}
        onChange={(key, value) => setAnswers({ ...answers, [key]: value })} files="names" />
      {result?.valid && <Alert color="green">These answers would be accepted.</Alert>}
      <Group><Button variant="light" onClick={check}>Check answers</Button></Group>
    </Stack>
  )
}
