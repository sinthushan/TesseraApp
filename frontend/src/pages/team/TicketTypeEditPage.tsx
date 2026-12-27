import { Alert, Button, Grid, Group, NumberInput, Paper, Radio, Stack, Switch, Text, Textarea, TextInput, Title } from '@mantine/core'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../../lib/api'
import { runAction, useApiResource } from '../../lib/useApiAction'
import FormBuilder from './FormBuilder'
import { cleanField } from './formFields'
import FormPreview from './FormPreview'
import { useTeam, type ClockStart, type FormField, type TicketType } from './types'

const EMPTY: TicketType = {
  id: '', name: '', description: '', sla_business_hours: null, sla_clock_start: 'requested',
  form_version: 0, archived: false, fields: [],
}

/** Create (/new) or view and edit (/:typeId) a ticket type. */
export default function TicketTypeEditPage() {
  const team = useTeam()
  const { typeId } = useParams()
  if (!typeId || typeId === 'new') return <TicketTypeEditor key="new" teamId={team.id} initial={EMPTY} canManage={team.can_manage} />
  return <ExistingType teamId={team.id} typeId={typeId} canManage={team.can_manage} />
}

function ExistingType({ teamId, typeId, canManage }: { teamId: string; typeId: string; canManage: boolean }) {
  const { data, error } = useApiResource<TicketType>(`/api/teams/${teamId}/ticket-types/${typeId}`)
  if (error) return <Text>{error}</Text>
  if (!data) return null
  return <TicketTypeEditor key={`${data.id}:${data.form_version}`} teamId={teamId} initial={data} canManage={canManage} />
}

function TicketTypeEditor({ teamId, initial, canManage }: { teamId: string; initial: TicketType; canManage: boolean }) {
  const navigate = useNavigate()
  const readOnly = !canManage || initial.archived
  const [name, setName] = useState(initial.name)
  const [description, setDescription] = useState(initial.description)
  const [hasSla, setHasSla] = useState(initial.sla_business_hours !== null)
  const [slaHours, setSlaHours] = useState<number>(initial.sla_business_hours ?? 16)
  const [clockStart, setClockStart] = useState<ClockStart>(initial.sla_clock_start)
  const [fields, setFields] = useState<FormField[]>(initial.fields)

  const save = async () => {
    const body = {
      name, description,
      sla_business_hours: hasSla ? slaHours : null,
      sla_clock_start: clockStart,
      fields: fields.map(cleanField),
    }
    const isNew = !initial.id
    const saved = await runAction(
      () => api<TicketType>(
        isNew ? `/api/teams/${teamId}/ticket-types` : `/api/teams/${teamId}/ticket-types/${initial.id}`,
        { method: isNew ? 'POST' : 'PUT', body },
      ),
      isNew ? 'Ticket type created.' : 'Ticket type saved.',
    )
    if (saved) navigate(`/teams/${teamId}/ticket-types`)
  }

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={3}>{initial.id ? initial.name : 'New ticket type'}</Title>
        <Button component={Link} to={`/teams/${teamId}/ticket-types`} variant="subtle">All ticket types</Button>
      </Group>
      {initial.archived && <Alert color="gray">This ticket type is archived. Existing tickets keep it; it can't be changed.</Alert>}
      {initial.id && !initial.archived && (
        <Text size="sm" c="dimmed">Form version {initial.form_version}. Changing the questions saves a new version; tickets already filed keep theirs.</Text>
      )}
      <Grid gap="lg">
        <Grid.Col span={{ base: 12, md: 7 }}>
          <Stack>
            <Paper withBorder p="md">
              <Stack>
                <TextInput label="Name" required value={name} disabled={readOnly} onChange={(e) => setName(e.currentTarget.value)} />
                <Textarea label="Description" description="Shown to people choosing what to file." autosize minRows={2}
                  value={description} disabled={readOnly} onChange={(e) => setDescription(e.currentTarget.value)} />
              </Stack>
            </Paper>
            <Paper withBorder p="md">
              <Stack>
                <Switch label="This ticket type has an SLA" checked={hasSla} disabled={readOnly} onChange={(e) => setHasSla(e.currentTarget.checked)} />
                {hasSla && (
                  <>
                    <NumberInput label="Complete within (business hours)" description="Counted on your company's business hours."
                      min={1} max={2000} allowDecimal={false} value={slaHours} disabled={readOnly}
                      onChange={(v) => setSlaHours(Number(v) || 1)} />
                    <Radio.Group label="The clock starts" value={clockStart} onChange={(v) => setClockStart(v as ClockStart)}>
                      <Stack gap={6} mt={6}>
                        <Radio value="requested" label="When the ticket is requested" disabled={readOnly} />
                        <Radio value="first_assigned" label="When it's first assigned to someone in this team" disabled={readOnly} />
                      </Stack>
                    </Radio.Group>
                    <Text size="xs" c="dimmed">The clock pauses while a ticket is assigned back to its requester, and stops at Completed.</Text>
                  </>
                )}
              </Stack>
            </Paper>
            <Paper withBorder p="md">
              <Title order={5} mb="sm">Intake form</Title>
              <FormBuilder fields={fields} onChange={setFields} readOnly={readOnly} />
            </Paper>
            {!readOnly && <Group><Button onClick={save} disabled={!name.trim()}>{initial.id ? 'Save ticket type' : 'Create ticket type'}</Button></Group>}
          </Stack>
        </Grid.Col>
        <Grid.Col span={{ base: 12, md: 5 }}>
          <Paper withBorder p="md">
            <Title order={5} mb="sm">Preview</Title>
            <FormPreview fields={fields} />
          </Paper>
        </Grid.Col>
      </Grid>
    </Stack>
  )
}
