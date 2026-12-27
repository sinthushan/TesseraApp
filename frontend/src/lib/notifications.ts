/** Ticket emails: the three kinds, how they're described, and a person's settings for them. */

export type EmailKind = 'status_changed' | 'assignee_changed' | 'comment_added'

export const EMAILS: { kind: EmailKind; label: string; description: string }[] = [
  { kind: 'status_changed', label: 'Status changes', description: "When a ticket's status changes, including when it's completed." },
  { kind: 'assignee_changed', label: 'Assignment changes', description: 'When a ticket is assigned, handed on, sent back, or returned to the basket.' },
  { kind: 'comment_added', label: 'New comments', description: 'When someone comments on a ticket, with the comment included.' },
]

/** One email as it applies to the signed-in person (GET /api/me/notifications). */
export interface MyEmailSetting {
  label: string
  enabled: boolean
  locked: boolean
  company_default: boolean
  source: 'company' | 'you'
}

export type MyEmailSettings = Record<EmailKind, MyEmailSetting>
