# Tesserari automation API

Scripts can file, read, assign and update a team's tickets. The full reference, generated
from the code, is at `https://<your-company>.tesserari.com/api/v1/docs`.

## Getting a key

1. A **team admin** asks for a key on their team space's **API** tab, giving it a name
   ("Nightly import") and, optionally, what it's for.
2. The **company admin** approves it under **Admin → API access**. Each key is **$50 a
   month**, added to the company's subscription when it's approved (prorated, like seats) and
   removed when it's revoked.
3. A **team admin** of that team clicks **Create secret**. The secret (`tsk_…`) is shown
   **once**: Tesserari keeps only a fingerprint of it. Company admins can't create secrets.

**Rotate secret** replaces the secret at once (the old one stops working; billing doesn't
change). **Revoke** stops the key for good and stops its billing; team admins revoke their
team's keys, and the company admin can revoke any key. Members of the team can see the
team's keys (name, first characters, last used), never the secret.

## Calling the API

Every call names the member of the key's team it acts as:

```bash
curl https://acme.tesserari.com/api/v1/tickets?state=open \
  -H "Authorization: Bearer $TESSERA_KEY" \
  -H "Tessera-Act-As: max@acme.example"
```

The call can do exactly what Max can do in Tesserari: file tickets with any team, see the
tickets his team owns or filed, assign tickets only in the team that owns them, change
status only on tickets assigned to him, and so on. If Max leaves the team, calls acting as
him stop working; calls acting as other members don't.

Changes made through the API show in the ticket's history as "Max (via API key Nightly
import)", in the audit log, and in the usual emails.

| Reply | Means |
|---|---|
| 401 | No key, a wrong one, or a rotated or revoked one; or another company's key |
| 402 | The company's subscription isn't active |
| 403 | `Tessera-Act-As` is missing, or isn't an active member of the key's team |
| 429 | Over the company's limit of **600 calls a minute** (all its keys together). Wait `Retry-After` seconds. There is no monthly cap. |

## Reading tickets

`GET /api/v1/tickets` lists the tickets the member can see in full, newest first, 100 at a
time (`limit` up to 100). Pass the reply's `next_cursor` as `cursor` for the next page; it's
`null` on the last one.

| Filter | |
|---|---|
| `state` | `open`, `completed` or `all` (default) |
| `team_id` | The owning team space |
| `type_id` | The ticket type |
| `status` | A status name (any case) |
| `opened_by`, `assignee` | Email addresses |
| `unassigned=true` | In the team's basket |
| `opened_from`, `opened_to`, `updated_from`, `updated_to` | Dates (`2027-01-31`, whole UTC days) or times |
| `sla` | `none`, `not_started`, `on_track`, `at_risk`, `paused`, `breached`, `met` or `missed` |

`GET /api/v1/tickets?codes=OPS-0001,OPS-0002` gets particular tickets (up to 100); codes the
member can't see are listed in `missing`. `GET /api/v1/tickets/OPS-0001` returns one ticket
as its page shows it, with its timeline and what the member may do.

Each ticket in a list has its `code`, `title`, `status`, `team`, `type`, `ticket_type_id`,
`answers`, `requester`, `requester_team`, `assignee`, `sla`, and `created_at`,
`updated_at`, `first_assigned_at` and `completed_at`.

## Changing tickets

All three take up to 100 items. **Each item succeeds or fails on its own**: a failed item
changes nothing and sends no email, and the others are saved. The reply is 200 if any item
was saved, 422 if none was:

```json
{"saved": 2, "failed": 1, "results": [
  {"index": 0, "ok": true, "code": "OPS-0001", "ticket": {"code": "OPS-0001", "...": "..."}},
  {"index": 1, "ok": false, "code": null,
   "error": {"detail": "Some answers need attention.", "fields": {"system": "This field is required."}}},
  {"index": 2, "ok": true, "code": "OPS-0002", "ticket": {"...": "..."}}
]}
```

**File tickets**: `POST /api/v1/tickets` with `{"tickets": [{"ticket_type_id", "title",
"answers", "requester_team_id"?, "links"?}]}`. The member is the requester. Sending one
ticket without the `tickets` wrapper files just that one and answers 201 with it (or the
error, as in the UI).

**Assign**: `POST /api/v1/tickets/assign` with `{"items": [{"code", "assignee", "comment"?}]}`.
`assignee` is the email of someone in the owning team, of the ticket's requester (to ask for
more information), or `null` for the team's basket.

**Update**: `POST /api/v1/tickets/update` with `{"items": [{"code", ...}]}`, where each item
does one of:

- `"status": "Completed"` (with `"comment"` if your company asks for one on status changes)
- `"comment": "…"` alone, to comment
- `"send_back": true` (with an optional `"comment"`), when the ticket was assigned to the
  member as its requester

Titles and answers can't be edited after filing, in the UI or the API. Attachments are
uploaded in Tesserari itself.
