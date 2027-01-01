import { ActionIcon, Alert, Anchor, Badge, Button, Center, Container, FileInput, Grid, Group, Loader, Paper, Select, Stack, Text, Textarea, Title } from '@mantine/core'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { AnswersView } from '../../components/IntakeForm'
import { StatusBadge } from '../../components/TicketList'
import { api, uploadFiles } from '../../lib/api'
import { useAuth } from '../../lib/authContext'
import { when, type TicketDetail, type TicketPageData, type TimelineComment, type TimelineEvent } from '../../lib/tickets'
import { runAction, useApiResource } from '../../lib/useApiAction'
import { slaText } from '../team/types'
import SlaBadge from '../../components/SlaBadge'
import FileLink from '../../components/FileLink'
import { duration, slaDetail } from '../../lib/sla'
import { LinkPicker } from './NewTicketPage'

/** One ticket. Everyone who can see it reads it; its assignee works it. People who can't
 *  see it (it belongs to other teams) get its code, title and status only. */
export default function TicketPage() {
  const { code = '' } = useParams()
  const { data, error, setData, reload } = useApiResource<TicketPageData>(`/api/tickets/${code}`)
  const scanning = data !== null && 'attachments' in data && [
    ...data.attachments,
    ...data.timeline.flatMap((e) => (e.kind === 'comment' ? e.attachments : [])),
  ].some((a) => a.scan_status === 'pending')

  // Files can't be downloaded until they're scanned for viruses (usually seconds): refresh
  // until they are, so their links appear by themselves.
  useEffect(() => {
    if (!scanning) return
    const timer = window.setInterval(() => void reload(), 5000)
    return () => window.clearInterval(timer)
  }, [scanning, reload])

  if (error) {
    return (
      <Container size="md" py="xl">
        <Text>{error}</Text>
        <Button component={Link} to="/" variant="subtle" mt="md">Back to Tesserari</Button>
      </Container>
    )
  }
  if (!data) return <Center h="50vh"><Loader /></Center>
  return (
    <Container size="xl" py="xl">
      <Group justify="space-between" mb="md" wrap="nowrap">
        <Group gap="sm" wrap="nowrap">
          <Title order={2}>{data.code}</Title>
          <Title order={3} fw={400} lineClamp={1}>{data.title}</Title>
          <StatusBadge status={data.status} completed={data.completed} />
        </Group>
        <Button component={Link} to="/" variant="subtle">Back to Tesserari</Button>
      </Group>
      {data.access === 'summary' ? (
        <Alert color="gray" title="You can't open this ticket">
          It belongs to {data.team.name}. Only its requester, the requester's team and {data.team.name} can see the details.
        </Alert>
      ) : (
        // Not re-mounted on change: each panel clears its own fields after it succeeds, so
        // focus, scroll position and open menus survive the update.
        <TicketWorkspace ticket={data} onChanged={setData} />
      )}
    </Container>
  )
}

function TicketWorkspace({ ticket, onChanged }: { ticket: TicketDetail; onChanged: (t: TicketDetail) => void }) {
  const base = `/api/tickets/${ticket.code}`
  const act = async (path: string, body: unknown, success: string, method = 'POST') => {
    const updated = await runAction(() => api<TicketDetail>(`${base}${path}`, { method, body }), success)
    if (updated) onChanged(updated)
    return updated !== null
  }
  const p = ticket.permissions

  return (
    <Grid gap="lg">
      <Grid.Col span={{ base: 12, md: 8 }}>
        <Stack>
          {ticket.completed_at && (
            <Alert color="green">Completed {when(ticket.completed_at)}. Completed tickets are final: file a new ticket and link this one for follow-up work.</Alert>
          )}
          {p.can_send_back && (
            <Alert color="yellow" title={`${ticket.team.name} needs more information from you`}>
              Add a comment below, then send the ticket back.
            </Alert>
          )}
          <Paper withBorder p="md">
            <Title order={5} mb="sm">{ticket.type.name}</Title>
            <AnswersView fields={ticket.form.fields} answers={ticket.answers} attachments={ticket.attachments} />
          </Paper>
          <Paper withBorder p="md">
            <Title order={5} mb="sm">Activity</Title>
            <Timeline ticket={ticket} />
            {p.can_act && <CommentBox onSend={(body, ids) => act('/comments', { body, attachment_ids: ids }, 'Comment added.')} />}
            {!p.can_act && ticket.completed_at === null && (
              <Text size="sm" c="dimmed" mt="md">Only the assignee can comment or change this ticket.</Text>
            )}
          </Paper>
        </Stack>
      </Grid.Col>
      <Grid.Col span={{ base: 12, md: 4 }}>
        <Stack>
          <Details ticket={ticket} />
          {p.can_assign && <AssignPanel ticket={ticket} onAssign={(id, comment) => act('/assign', { assignee_id: id, comment }, id ? 'Ticket assigned.' : 'Ticket returned to the basket.')} />}
          {p.can_change_status && <StatusPanel ticket={ticket} onChange={(status, comment) => act('/status', { status, comment }, `Status changed to ${status}.`)} />}
          {p.can_send_back && <SendBackPanel team={ticket.team.name} onSend={(comment) => act('/send-back', { comment }, `Sent back to ${ticket.team.name}.`)} />}
          <LinksPanel ticket={ticket}
            onAdd={(code) => act('/links', { code }, `Linked ${code}.`)}
            onRemove={(code) => act(`/links/${code}`, undefined, `Unlinked ${code}.`, 'DELETE')} />
        </Stack>
      </Grid.Col>
    </Grid>
  )
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <Group justify="space-between" align="flex-start" wrap="nowrap">
      <Text size="sm" c="dimmed">{label}</Text>
      <div style={{ textAlign: 'right' }}>{children}</div>
    </Group>
  )
}

function Details({ ticket }: { ticket: TicketDetail }) {
  return (
    <Paper withBorder p="md">
      <Stack gap="xs">
        <Row label="Assignee">
          {ticket.assignee ? <Text size="sm">{ticket.assignee.display_name}</Text> : <Badge variant="outline" color="gray">{ticket.team.name} basket</Badge>}
        </Row>
        <Row label="Team"><Text size="sm">{ticket.team.name}</Text></Row>
        <Row label="Requested by">
          <Text size="sm">{ticket.requester.display_name}</Text>
          {ticket.requester_team && <Text size="xs" c="dimmed">for {ticket.requester_team.name}</Text>}
        </Row>
        <Row label="SLA">
          <SlaBadge sla={ticket.sla} />
          {slaDetail(ticket.sla) && <Text size="xs" c="dimmed">{slaDetail(ticket.sla)}</Text>}
          <Text size="xs" c="dimmed">{slaText({ sla_business_hours: ticket.sla.business_hours, sla_clock_start: ticket.sla.clock_start })}</Text>
        </Row>
        <Row label="Filed"><Text size="sm">{when(ticket.created_at)}</Text></Row>
      </Stack>
    </Paper>
  )
}

/** "Max (via API key Nightly import)" for a change a script made as Max. */
function via(name: string, key: unknown): string {
  const k = key as { name?: string } | undefined
  return k?.name ? `${name} (via API key ${k.name})` : name
}

function eventText(e: TimelineEvent): string {
  const who = via(e.actor?.display_name ?? 'Tesserari', e.data.via_api_key)
  const d = e.data
  switch (e.kind) {
    case 'created':
      return `${who} filed this ticket`
    case 'status_changed':
      return `${who} changed the status from ${d.previous} to ${d.to}`
    case 'linked':
      return `${who} linked ${d.other}`
    case 'unlinked':
      return `${who} removed the link to ${d.other}`
    case 'assigned':
      if (d.reason === 'left_team') return `Returned to the basket: the assignee left the team`
      if (d.reason === 'left_company') return `Returned to the basket: the assignee left the company`
      if (d.sent_back) return `${who} sent it back${d.to_name ? ` to ${d.to_name}` : ' to the basket'}`
      if (!d.to) return `${who} put it in the basket`
      if (d.to_requester) return `${who} asked ${d.to_name} for more information`
      return d.to === e.actor?.id ? `${who} took it` : `${who} assigned it to ${d.to_name}`
    case 'sla_at_risk':
      return `SLA at risk: ${duration(Number(d.remaining_seconds ?? 0))} of business time left`
    case 'sla_breached':
      return 'SLA breached'
    default:
      return `${who}: ${e.kind}`
  }
}

function Timeline({ ticket }: { ticket: TicketDetail }) {
  return (
    <Stack gap="sm">
      {ticket.timeline.map((item, i) =>
        item.kind === 'comment' ? (
          <CommentView key={`c${(item as TimelineComment).id}`} comment={item as TimelineComment} />
        ) : (
          <Text key={`e${i}`} size="sm" c="dimmed">
            {eventText(item as TimelineEvent)} · {when(item.at)}
          </Text>
        ),
      )}
    </Stack>
  )
}

function CommentView({ comment }: { comment: TimelineComment }) {
  return (
    <Paper withBorder p="sm" bg="gray.0">
      <Group justify="space-between" mb={4}>
        <Text size="sm" fw={600}>{via(comment.actor?.display_name ?? '', comment.via_api_key)}</Text>
        <Text size="xs" c="dimmed">{when(comment.at)}</Text>
      </Group>
      {comment.body && <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>{comment.body}</Text>}
      {comment.attachments.map((a) => <FileLink key={a.id} file={a} icon />)}
    </Paper>
  )
}

function CommentBox({ onSend }: { onSend: (body: string, attachmentIds: string[]) => Promise<boolean> }) {
  const [body, setBody] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [busy, setBusy] = useState(false)
  const send = async () => {
    setBusy(true)
    const uploaded = files.length ? await runAction(() => uploadFiles(files)) : []
    if (uploaded && await onSend(body, uploaded.map((f) => f.id))) {
      setBody('')
      setFiles([])
    }
    setBusy(false)
  }
  return (
    <Stack gap="xs" mt="md">
      <Textarea label="Comment" autosize minRows={2} value={body} onChange={(e) => setBody(e.currentTarget.value)} />
      <Group align="flex-end">
        <FileInput placeholder="Attach files" multiple clearable value={files} onChange={setFiles} style={{ flex: 1 }} aria-label="Attach files" />
        <Button onClick={send} loading={busy} disabled={!body.trim() && files.length === 0}>Comment</Button>
      </Group>
    </Stack>
  )
}

function AssignPanel({ ticket, onAssign }: { ticket: TicketDetail; onAssign: (id: string | null, comment: string) => Promise<boolean> }) {
  const { me } = useAuth()
  const [target, setTarget] = useState<string | null>(null)
  const [comment, setComment] = useState('')
  const options = [
    ...ticket.assignees.filter((a) => a.id !== ticket.assignee?.id).map((a) => ({
      value: a.id,
      label: a.is_requester ? `${a.display_name} (requester: ask for more information)` : a.display_name,
    })),
    ...(ticket.assignee ? [{ value: 'basket', label: `${ticket.team.name} basket` }] : []),
  ]
  const canTake = me && ticket.assignee?.id !== me.id && ticket.assignees.some((a) => a.id === me.id && !a.is_requester)
  return (
    <Paper withBorder p="md">
      <Stack gap="xs">
        <Title order={6}>Assign</Title>
        {canTake && !ticket.assignee && <Button variant="light" onClick={() => onAssign(me.id, '')}>Take it</Button>}
        <Select label="Assign to" placeholder="Choose" data={options} value={target} onChange={(v) => setTarget(v === null ? null : String(v))} />
        <Textarea label="Note (optional)" autosize minRows={1} value={comment} onChange={(e) => setComment(e.currentTarget.value)} />
        <Button disabled={!target} onClick={async () => {
          if (target && await onAssign(target === 'basket' ? null : target, comment)) {
            setTarget(null)
            setComment('')
          }
        }}>Assign</Button>
      </Stack>
    </Paper>
  )
}

function StatusPanel({ ticket, onChange }: { ticket: TicketDetail; onChange: (status: string, comment: string) => Promise<boolean> }) {
  const [status, setStatus] = useState<string | null>(null)
  const [comment, setComment] = useState('')
  return (
    <Paper withBorder p="md">
      <Stack gap="xs">
        <Title order={6}>Status</Title>
        <Select label="New status" placeholder="Choose" data={ticket.statuses.filter((s) => s !== ticket.status)}
          value={status} onChange={(v) => setStatus(v === null ? null : String(v))} />
        {status === 'Completed' && <Text size="xs" c="dimmed">Completed is final: the ticket can't change after this.</Text>}
        <Textarea label="Status comment" autosize minRows={1} value={comment} onChange={(e) => setComment(e.currentTarget.value)} />
        <Button disabled={!status} onClick={async () => {
          if (status && await onChange(status, comment)) {
            setStatus(null)
            setComment('')
          }
        }}>Change status</Button>
      </Stack>
    </Paper>
  )
}

function SendBackPanel({ team, onSend }: { team: string; onSend: (comment: string) => Promise<boolean> }) {
  const [comment, setComment] = useState('')
  return (
    <Paper withBorder p="md">
      <Stack gap="xs">
        <Title order={6}>Send back</Title>
        <Textarea label="Note (optional)" autosize minRows={1} value={comment} onChange={(e) => setComment(e.currentTarget.value)} />
        <Button onClick={async () => { if (await onSend(comment)) setComment('') }}>Send back to {team}</Button>
      </Stack>
    </Paper>
  )
}

function LinksPanel({ ticket, onAdd, onRemove }: { ticket: TicketDetail; onAdd: (code: string) => Promise<boolean>; onRemove: (code: string) => Promise<boolean> }) {
  const [adding, setAdding] = useState<string[]>([])
  const canEdit = ticket.permissions.can_act
  return (
    <Paper withBorder p="md">
      <Stack gap="xs">
        <Title order={6}>Related tickets</Title>
        {ticket.links.length === 0 && <Text size="sm" c="dimmed">None.</Text>}
        {ticket.links.map((l) => (
          <Group key={l.code} justify="space-between" wrap="nowrap">
            <Group gap="xs" wrap="nowrap">
              <Anchor component={Link} to={`/tickets/${l.code}`} fw={600} size="sm">{l.code}</Anchor>
              <Text size="sm" lineClamp={1}>{l.title}</Text>
              <StatusBadge status={l.status} completed={l.completed} />
            </Group>
            {canEdit && <ActionIcon variant="subtle" color="red" aria-label={`Remove link to ${l.code}`} onClick={() => onRemove(l.code)}>×</ActionIcon>}
          </Group>
        ))}
        {canEdit && (
          <>
            <LinkPicker teamId={ticket.team.id} value={adding} onChange={setAdding} label="Link a ticket"
              exclude={[ticket.code, ...ticket.links.map((l) => l.code)]} />
            <Button variant="light" disabled={adding.length === 0} onClick={async () => {
              for (const code of adding) await onAdd(code)
              setAdding([])
            }}>Add link</Button>
          </>
        )}
      </Stack>
    </Paper>
  )
}
