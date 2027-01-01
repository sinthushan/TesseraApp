import { Alert, Button, Container, Group, MultiSelect, Paper, Select, Stack, Text, TextInput, Title } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import IntakeForm, { type Answers } from '../../components/IntakeForm'
import { api, ApiError } from '../../lib/api'
import type { DirectoryTeam, TicketDetail, TicketSummary } from '../../lib/tickets'
import { useApiResource } from '../../lib/useApiAction'
import { slaText, type TicketType, type TicketTypeSummary } from '../team/types'

interface MySpace { id: string; name: string; acronym: string }

/** File a ticket: pick a team, then one of its ticket types, then fill in the form. */
export default function NewTicketPage() {
  const [params, setParams] = useSearchParams()
  const teamId = params.get('team')
  const typeId = params.get('type')
  const directory = useApiResource<DirectoryTeam[]>('/api/team-directory')
  const teams = (directory.data ?? []).filter((t) => t.ticket_types > 0)

  return (
    <Container size="md" py="xl">
      <Group justify="space-between" mb="lg">
        <Title order={2}>File a ticket</Title>
        <Button component={Link} to="/" variant="subtle">Back to Tesserari</Button>
      </Group>
      <Stack>
        <Paper withBorder p="md">
          <Select
            label="Which team is this for?"
            placeholder={directory.data && teams.length === 0 ? 'No team takes requests yet' : 'Choose a team'}
            data={teams.map((t) => ({ value: t.id, label: `${t.name} (${t.acronym})` }))}
            value={teamId}
            searchable
            onChange={(value) => setParams(value ? { team: value } : {})}
          />
          {teamId && <TypePicker key={teamId} teamId={teamId} typeId={typeId}
            onPick={(value) => setParams(value ? { team: teamId, type: value } : { team: teamId })} />}
        </Paper>
        {teamId && typeId && <TicketForm key={typeId} teamId={teamId} typeId={typeId} />}
      </Stack>
    </Container>
  )
}

function TypePicker({ teamId, typeId, onPick }: { teamId: string; typeId: string | null; onPick: (id: string | null) => void }) {
  const types = useApiResource<TicketTypeSummary[]>(`/api/teams/${teamId}/ticket-types`)
  const chosen = types.data?.find((t) => t.id === typeId)
  return (
    <Stack gap={4} mt="md">
      <Select
        label="What do you need?"
        placeholder="Choose a ticket type"
        data={(types.data ?? []).map((t) => ({ value: t.id, label: t.name }))}
        value={typeId}
        onChange={onPick}
      />
      {chosen && (
        <Text size="sm" c="dimmed">
          {chosen.description && <>{chosen.description} · </>}{slaText(chosen)}
        </Text>
      )}
    </Stack>
  )
}

function TicketForm({ teamId, typeId }: { teamId: string; typeId: string }) {
  const navigate = useNavigate()
  const ticketType = useApiResource<TicketType>(`/api/teams/${teamId}/ticket-types/${typeId}`)
  const mySpaces = useApiResource<MySpace[]>('/api/team-spaces/mine')
  const [title, setTitle] = useState('')
  const [answers, setAnswers] = useState<Answers>({})
  const [filingFor, setFilingFor] = useState<string | null>(null)
  const [links, setLinks] = useState<string[]>([])
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [saving, setSaving] = useState(false)

  if (!ticketType.data || !mySpaces.data) return null
  const spaces = mySpaces.data
  // With one team there's nothing to choose; the server picks it too.
  const requesterTeam = spaces.length === 1 ? spaces[0].id : filingFor

  const submit = async () => {
    setSaving(true)
    try {
      const ticket = await api<TicketDetail>('/api/tickets', {
        method: 'POST',
        body: { ticket_type_id: typeId, title, answers, requester_team_id: requesterTeam, links },
      })
      notifications.show({ color: 'green', message: `${ticket.code} was filed with ${ticket.team.name}.` })
      navigate(`/tickets/${ticket.code}`)
    } catch (err) {
      const fields = err instanceof ApiError ? err.fields : {}
      setErrors(fields)
      notifications.show({ color: 'red', message: err instanceof Error ? err.message : String(err) })
    } finally {
      setSaving(false)
    }
  }

  return (
    <Paper withBorder p="md">
      <Stack>
        <Title order={4}>{ticketType.data.name}</Title>
        <TextInput label="Title" description="A short summary, so everyone can find this ticket." required maxLength={200}
          value={title} error={errors.title} onChange={(e) => setTitle(e.currentTarget.value)} />
        <IntakeForm fields={ticketType.data.fields} answers={answers} errors={errors} files="upload"
          onChange={(key, value) => setAnswers({ ...answers, [key]: value })} />
        {spaces.length > 1 && (
          <Select label="Filing for" description="This team will see the ticket too." required
            data={spaces.map((s) => ({ value: s.id, label: s.name }))} value={filingFor} onChange={(v) => setFilingFor(v === null ? null : String(v))} />
        )}
        {spaces.length === 1 && <Text size="sm" c="dimmed">Filing for {spaces[0].name}: your team will see this ticket too.</Text>}
        <LinkPicker teamId={teamId} value={links} onChange={setLinks} />
        {Object.keys(errors).length > 0 && <Alert color="red">Some answers need attention.</Alert>}
        <Group>
          <Button onClick={submit} loading={saving} disabled={!title.trim() || (spaces.length > 1 && !filingFor)}>File ticket</Button>
        </Group>
      </Stack>
    </Paper>
  )
}

/** Pick related tickets of the same team by code or title (searches as you type). */
export function LinkPicker({ teamId, value, onChange, exclude = [], label = 'Related tickets' }: {
  teamId: string; value: string[]; onChange: (codes: string[]) => void; exclude?: string[]; label?: string
}) {
  const [known, setKnown] = useState<Record<string, TicketSummary>>({})
  const [results, setResults] = useState<string[]>([])
  const latest = useRef('')

  const search = async (q: string) => {
    latest.current = q
    try {
      const found = await api<TicketSummary[]>(`/api/teams/${teamId}/tickets/search?q=${encodeURIComponent(q)}`)
      if (latest.current !== q) return
      setKnown((prev) => ({ ...prev, ...Object.fromEntries(found.map((t) => [t.code, t])) }))
      setResults(found.map((t) => t.code))
    } catch {
      setResults([])
    }
  }

  const codes = [...new Set([...value, ...results])].filter((c) => !exclude.includes(c))
  return (
    <MultiSelect
      label={label}
      description="Optional: earlier tickets of this team that this one follows on from."
      placeholder="Search by code or title"
      searchable
      filter={({ options }) => options}
      data={codes.map((c) => ({ value: c, label: known[c] ? `${c} · ${known[c].title}` : c }))}
      value={value}
      onChange={onChange}
      onSearchChange={(q) => void search(q)}
      onDropdownOpen={() => void search('')}
      nothingFoundMessage="No tickets match"
    />
  )
}
