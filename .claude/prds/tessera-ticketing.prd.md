# Tessera — Lightweight Hosted Ticketing & Case Management

**Product name:** Tessera

## Problem
Inside a corporation, requests between teams are made by email. The requesting team and the receiving team both struggle with this. Requests arrive incomplete ("not in good order"), which leads to repeated back-and-forth. Email threads are hard to audit. When a team member leaves the team or the company, the history and ownership of their requests are lost with them. Today's alternatives either don't cover the needed workflow or cost too much and are too heavy for what teams actually use.

## Evidence
- Observed first-hand at the author's current employer: email-based requests between teams make it hard to audit requests and requirements.
- Observed first-hand: existing ticketing options there were judged either incomplete or too expensive.
- Market signal (author's view, not data): companies are starting to question large SaaS contracts as AI makes internal builds cheaper and faster.
- Assumption — needs validation via user research: other corporations share this pain. The evidence so far comes from one organization.
- Assumption — needs validation via competitive analysis: which tools were evaluated, and what each one lacked or cost.

## Users
- **Primary: Requesting teams.** Any team that needs work from another team. They need to know what information to give and to see where their request stands.
- **Primary: Receiving teams.** Teams that do work requested by others, such as engineering, operations or finance. They need complete requests, clear ownership and SLA visibility.
- **Primary: Team admin.** Manages a team's space: members, ticket types, intake forms and SLAs.
- **Buyer / operator: Corporate admin.** Approves team spaces and user access, sets company-wide policies (statuses, comment enforcement, notification defaults, business hours), and owns setup. Cares about cost, simple setup (nothing to host) and keeping the company's data separate from other companies.
- **Integrator: Automation owner.** An engineer or ops person who scripts bulk ticket creation, updates and assignment through the API.
- **Not for:** confidential or sensitive cases such as HR complaints, legal matters or investigations; external customers or the public (no customer-facing portal); teams that want chat-first workflows; companies that require self-hosted or on-premises deployment.

## Hypothesis
We believe that **intake forms customized by each team, instead of a generic template,** will **reduce the back-and-forth between requester and receiver and the number of incomplete requests** for **teams that make and handle requests across a corporation**.
We'll know we're right when **SLA compliance rates are high and improve over time** (target TBD — see Success Metrics).

## Success Metrics
| Metric | Target | How measured |
|---|---|---|
| SLA compliance rate (primary) | TBD — needs validation via pilot baseline. Email has no SLA today, so the first weeks of the pilot set the baseline | Share of tickets resolved within their type's SLA, using company business hours |
| Back-and-forth before work starts | TBD — needs validation via pilot | Number of requester and receiver comment exchanges before a ticket first leaves its initial status |
| Requests moved off email | TBD — needs validation via pilot | Pilot teams report what share of their incoming requests arrive as tickets |
| Continuity when someone leaves | 100% of a removed user's open tickets return to the team basket; 100% of history stays accessible | Check during pilot when a user is removed from a team |
| Corporate setup effort | TBD — needs validation via pilot ("super simple" needs a number) | Time from company sign-up to first team space live |
| Tenant isolation | Zero cases of one company's data being visible to another | Isolation tests before launch; incident log after |

## Scope
**MVP:** a hosted, multi-tenant ticketing system in which:
- Tessera hosts the service, so a company signs up and starts using it with nothing to install or run.
- **Each company's data is fully siloed.** No user, API call or report can ever see another company's data.
- **Data residency:** all customer data is stored in **Canada**. This includes the database, file uploads, backups, logs and any outside service that handles ticket content, such as email delivery.
- Each company's **home region is recorded at sign-up**. In the MVP it is always Canada.
- Tessera **publishes where customer data is stored**, including the outside services it uses, so buyers can answer security review questions.
- The corporate admin approves team space requests and user access requests.
- Users sign in with SSO.
- Team admins add members to their space.
- Teams define **ticket types**, each with a **custom intake form** (including file upload) and an **SLA**.
- When defining a ticket type, the team chooses when its **SLA clock starts**. There are exactly two options: **when the ticket is requested** (created), or **when it is first assigned to a member of the owning team**. Assigning it to the requester does not start the clock.
- SLAs are measured against **business hours defined by the corporation**.
- The SLA clock **pauses only while the ticket is assigned back to the original requester**, and resumes when it's assigned to the owning team again. No status pauses the clock.
- Tickets have **customizable statuses**. The company can enforce **one status policy for all teams**. When it does, teams **cannot add their own statuses** (deferred as too complex for the MVP).
- Every status list **must include a mandatory `Completed` status**, whatever other statuses are chosen. It can't be removed or renamed. **`Completed` is the only status that counts as done**: it stops the SLA clock and counts toward completion reporting.
- **`Completed` is final:** a completed ticket can't be reopened or moved to any other status. Follow-up work is filed as a new ticket.
- **"Relates to" links:** a ticket can reference other tickets, including `Completed` ones, so follow-up work stays connected to its history. For example, a new ticket can link to the completed `OPS-0001` it follows on from. Linking is **in the MVP**.
  - **Who can add a link:** the requester, while creating the ticket, and the current assignee at any time.
  - **What can be linked:** only tickets owned by the **same team** as the ticket being linked from. For example, an `OPS-` ticket can link only to other `OPS-` tickets.
  - **Both ends show the link:** a link appears on both tickets, including `Completed` ones.
  - **Completed tickets:** a link can point to a `Completed` ticket, and it then appears on that ticket too. This is the one change a completed ticket can still receive.
  - **Choosing a ticket to link:** the requester and the assignee pick from a **searchable dropdown** of all tickets owned by the team, showing each ticket's **code and title/summary**. This applies even to tickets the requester otherwise can't open. Experience reference: should closely match Jira's issue-linking.
  - **Removing links:** only the **current assignee** can remove a link. When the assignee of an open ticket removes a link to a `Completed` ticket, the link **also disappears from the completed ticket**.- Every ticket has a **title/summary** (needed to search for and recognize tickets when linking).
- Every ticket gets a **unique code**: the owning team's acronym plus a number that counts up within that team (for example, the Operations team's first ticket is `OPS-0001`).
- Users can **comment** on tickets and attach documents to comments.
- Changing a ticket's status **requires a comment**. The company can turn this rule on or off.
- **Tickets between teams:** a requester files a ticket using one of the receiving team's ticket types. The ticket lands in that team's space. Requesters cannot assign it directly to an individual on the other team.
- **Who can see a ticket:** the requester and every member of the requester's team, plus every member of the team that owns the ticket type. For example, every member of OPS can see every `OPS-` ticket.
- **Who can change a ticket:** only the **current assignee**, and that includes **commenting**. Everyone else who can see the ticket can only read it.
- **Assignment:** a ticket can be assigned to (a) any member of the owning team, or (b) **the original requester**, when the owning team needs more information from them. No other member of the requester's team can be assigned.
- **Email notifications** go to the assignee and the creator when the status or assignee changes and when a comment is added. Users set their own preferences. Company admins can set preferences for everyone.
- **Reporting:** completion, current open tickets and SLA adherence, at a minimum.
- **Offboarding:** when a user is removed from a team, or leaves the company, each of their assigned open tickets becomes unassigned and returns to the **basket of the team that owns that ticket**. History, comments and attachments stay intact.
  - Example: John is in Operations and Technology, with `OPS-0002` and `TECH-0003` assigned to him. When John leaves the company, `OPS-0002` returns to the Operations basket and `TECH-0003` returns to the Technology basket.
- **API access is requested and paid for:**
  1. A team requests API access from its company admin.
  2. The company admin approves and requests an API key from Tessera.
  3. Tessera issues the key. API access is a **paid monthly add-on with unlimited use**.
  - Each key belongs to **one team**, and that team's members can share it.
  - A company can request **more than one key per team**. Each key is a separate monthly charge.
- **API** for automation, which lets callers:
  - Get one or many tickets
  - Create one or many tickets
  - Update one or many tickets
  - Assign a user to one or many tickets
  - Filter tickets by ticket type, opened date, opened by and status. Proposed extra filters (to be confirmed): team space, assignee, unassigned (team basket), last-updated date, SLA state (on track, at risk, breached).
  - The API follows the same rules as the user interface: assignment only within the owning team, required fields on intake forms, status policy and the comment-on-status-change rule.

**Constraints carried to /plan** (product owner decisions about how, recorded here so they aren't lost)
- Tenant isolation is done with a **separate database schema for each company**.

**Out of scope**
- Chat and Slack integration: explicitly excluded by the product owner.
- Self-hosted or on-premises deployment: the product is hosted by Tessera, so companies don't have to run it.
- More than one hosting region: deferred. Add regions (for example EU or US) when real demand appears, possibly as a premium tier.
- Compliance certifications (for example SOC 2): deferred until buyers ask for them.
- Sensitive or confidential case handling (for example HR complaints, legal matters, investigations), including any "sensitive" marker or restricted visibility: Tessera's visibility rules are built for open collaboration between teams, and every team's ticket titles can be searched by requesters.

## Delivery Milestones
<!-- Business outcomes, not engineering tasks. /plan turns each into a plan. -->
<!-- Status: pending | in-progress | complete -->

| # | Milestone | Outcome | Status | Plan |
|---|---|---|---|---|
| 1 | Company onboarding | A company can sign up and get its own isolated tenant; the corporate admin connects SSO, sets business hours and company policies, and approves team spaces and users | complete | `~/.claude/plans/soft-greeting-sparrow-….md` (outside repo) · [infra](../../docs/infrastructure.md) |
| 2 | Team self-service | A team admin can add and remove members (removed members' open tickets return to the team basket) and define ticket types with custom intake forms, SLAs and statuses, within company policy | complete | `~/.claude/plans/soft-greeting-sparrow-….md` (outside repo) |
| 3 | Requests between teams | A requester can file a ticket against another team's type (with attachments) and get a team-coded ticket (for example `OPS-0001`); both teams can see it; the owning team can assign it to a member or back to the requester; only the assignee can comment or change status (with the comment rule applied); `Completed` tickets are final; related tickets from the same team can be linked | complete | `~/.claude/plans/soft-greeting-sparrow-….md` (outside repo) |
| 4 | Notifications | Creators and assignees get emails on status, assignee and comment changes, with user and company-wide preference controls | complete | `~/.claude/plans/soft-greeting-sparrow-….md` (outside repo) |
| 5 | SLA & reporting | Teams and admins can see completion, open tickets and SLA adherence calculated on business hours | complete | `~/.claude/plans/soft-greeting-sparrow-….md` (outside repo) |
| 6 | API automation | A team can request API access, the company admin can request a key from Tessera, and once issued, an automation owner can get, create, update and assign tickets in bulk, with filters, under the same rules as the user interface | complete | `~/.claude/plans/soft-greeting-sparrow-….md` (outside repo) · [API docs](../../docs/api.md) |
| 7 | Internal pilot | At least two teams at the author's company route requests between them through Tessera, and baseline metrics are captured | in-progress (built; complete once two teams are live and the baseline is recorded) | `~/.claude/plans/soft-greeting-sparrow-….md` (outside repo) · [Pilot runbook](../../docs/pilot.md) |

## Decisions (Milestone 1 planning, 2026-12)
- **Merchant of record:** Tessera, not Stripe. Stripe Managed Payments is explicitly turned off at Checkout, so Tessera handles GST/HST itself (Stripe Tax threshold monitoring until registration is required).
- **Pricing (decided 2027-01-01):** CA$29 a month for each person who works requests (an active user in at least one team space), billed through Stripe; people who only make requests are free, and API keys are CA$50 a month each. Joining a first team adds a seat; leaving the last team or being deactivated removes it, with prorated charges. New companies start with a free 30-day pilot requested on `/pilot`.
- **Sign-up:** self-serve with a work email only. Free-email domains are blocked, and each email domain can have only one company.
- **Company address:** each company gets its own subdomain (`acme.tessera.app`), 3–32 lowercase letters, digits or hyphens, with some names reserved.
- **Team spaces:** the person who requests a team space becomes its team admin when it's approved.
- **Sign-in:** an emailed one-time code until the company sets up SSO (OIDC first, SAML later). After that, members must use SSO, while company admins keep the emailed code as an emergency way in.
- **Data location:** everything is stored in Canada (`ca-central-1`) with one disclosed exception. Stripe holds billing details only (company name, admin email, card) outside Canada, and never ticket content.
- **Business hours:** one calendar for the whole company (time zone, weekly hours, holidays) in the MVP. Per-team calendars are deferred.

## Decisions (Milestone 2 planning, 2026-12)
- **Team statuses:** when the company doesn't enforce a status policy, each team owns its list. It starts as a copy of the company list; team admins add, rename, reorder and remove statuses. `Completed` is always there, can't be renamed, and is the only "done" status. When the company turns the policy on, its list applies to every team; team lists are kept and come back if the policy is turned off.
- **Intake form fields:** short text, long text, dropdown (pick one), checkboxes (pick any), number, date, yes/no and file upload. Every ticket also has a built-in title. Files are defined in the form now and stored from Milestone 3.
- **Forms are versioned:** changing a type's questions saves a new version, and tickets keep the version they were filed with.
- **SLA:** at most one target per ticket type: "complete within N business hours", with the clock starting either when the ticket is requested or when it's first assigned to someone in the owning team. A type can have no SLA.
- **Ticket types are archived, never deleted.** Archived types can't be filed against or edited; names must be unique among a team's active types.
- **Team membership:** team admins add people from the company's active users (seats stay with the company admin). A team can have several team admins and always keeps at least one; company admins can manage any team. Deactivating a user removes them from every team.
- **Visibility:** everyone in the company can see a team's active ticket types (to file against them); only the team sees its members, statuses and archived types.
- **For Milestone 3:** removing someone from a team (or deactivating them) goes through one function, which is where their open tickets will return to the team basket.

## Decisions (Milestone 3 planning, 2026-12)
- **Requester's team:** chosen when filing. Someone in several teams picks which team they're filing for (pre-selected when there's only one); that team sees the ticket, and the choice doesn't change later. Someone in no team: only they and the owning team see it.
- **Assigning:** anyone in the owning team can take a ticket from the basket or give it to a teammate; after that only the current assignee passes it on (to a teammate, back to the requester, or to the basket). The owning team's admins can always reassign.
- **Asking the requester:** a requester holding their ticket can comment, add links and **send it back** (to whoever asked them, or the basket if that person has left the team). They can't change its status.
- **Codes:** the owning team's acronym and a per-team number, `OPS-0001`; after 9999 the number keeps growing (`OPS-10000`).
- **Snapshot at filing:** a ticket keeps the form version and the SLA settings it was filed with, whatever happens to the type later.
- **Statuses on tickets:** renaming a team status renames it on that team's tickets; a status open tickets are in can't be removed.
- **Company admins** see tickets by the same rules as everyone else (no blanket access to content).
- **Attachments:** uploaded first and private to the uploader until a ticket or comment uses them; downloaded only by people who can see the ticket. Stored in S3 in Canada.
- **History:** every change is an event on the ticket (including assignments to the requester, which pause the SLA). Milestone 5 calculates SLA from these events.

## Decisions (Milestone 4 planning, 2026-12)
- **Preferences:** each ticket email (status changes, assignment changes, new comments) has a company default that people can override for themselves. A company admin can lock an email on or off for everyone, which overrides personal choices. Changing an unlocked default affects everyone who hasn't chosen.
- **Recipients:** exactly the ticket's requester and its current assignee (as they are once the change is saved), including when they made the change themselves. Deactivated people get nothing.
- **Batching:** a person's changes to one ticket within about two minutes arrive as one email.
- **Content:** emails include what changed, by whom, comment text and the new status, with a link to the ticket and to the person's email settings. Sent through SES in Canada.
- **Not emailed:** filing a ticket and adding or removing links.
- **Delivery:** emails are queued in the same transaction as the change and sent by a background worker, so a mail outage never blocks a ticket change; failed sends are retried for about five hours, then given up.

## Decisions (Milestone 5 planning, 2026-12)
- **Who sees reports:** team members see their own team's report and can download its tickets as CSV. Company admins see every team's numbers (counts, percentages, times) but still can't open tickets they otherwise couldn't see, and don't get a team's ticket CSV.
- **SLA states:** a ticket's SLA is not started (waiting for first assignment, when the clock starts then), on track, at risk (in the last 25% of its time), breached, or paused (while it's with its requester); a completed ticket's SLA was met or missed. A breached ticket stays breached while paused.
- **Measuring:** business time from the clock start to completion (or now) on the company calendar, minus the time the ticket was with its requester.
- **History:** a ticket's result (met or missed, business time used) is frozen when it's completed, so later calendar edits never change past numbers. Open tickets use the current calendar.
- **Reports:** completion (count, median and slowest-10% business hours from filing to completion, by type), open tickets now (by status, SLA state and age in working days, plus the basket) and SLA adherence (% met with a weekly trend), for the last 7, 30 or 90 days or chosen dates, optionally for one ticket type. "Time to complete" includes time with the requester, so it compares across types with and without an SLA.
- **SLA warnings:** a new email, sent once when a ticket becomes at risk and once when it's breached, to its assignee if they're in the owning team, otherwise to the team's admins; never to the requester and never while paused. It follows the same company defaults, locks and personal choices as the other ticket emails. The warnings also appear in the ticket's history.
- **CSV:** cells a spreadsheet would run as formulas are made inert.

## Decisions (Milestone 6 planning, 2026-12)
- **A key acts as a named member of its team.** Each call names the member in a `Tessera-Act-As` header and gets exactly that person's permissions, so every UI rule applies unchanged. If the member leaves the team, calls acting as them stop; other members still work.
- **Issuing is automatic and billed.** The company admin's approval issues the key, with no Tessera staff step, and adds it to the company's subscription at **CA$50 per key per month**, prorated like seats. Revoking a key cancels it and its billing.
- **Secrets:** a team admin of the key's team creates the secret after approval, and sees it once (only a hash is stored). Rotating replaces it at once and doesn't change billing. Company admins can approve and revoke but never see or create a secret.
- **Batches:** up to 100 items per call, each item succeeding or failing on its own, with a result per item.
- **Fair use:** no monthly cap; 600 calls a minute per company across all its keys (`TESSERA_API_CALLS_PER_MINUTE`), then 429 with `Retry-After`.
- **Scope of update:** the same changes as the UI (status, comment, send back). Attachments stay in the UI for now.

## Decisions (Milestone 7 planning, 2026-12)
- **Hosting:** AWS `ca-central-1`, all in Terraform (`infra/`), deployed by a manual GitHub Actions workflow. Nothing is applied without the author's go-ahead. CloudFront's certificate and web ACL must live in `us-east-1`; they hold no customer data, and this is disclosed on Data locations.
- **Pilot billing:** a free pilot flag. Tessera staff create a pilot company from the command line, free until a date, with no card. After that date the app answers 402 until a company admin subscribes through Stripe Checkout. API keys are free during a pilot.
- **Baseline metrics in the app:** SLA compliance (already there), **back-and-forth before work starts** (the share of tickets that arrived complete and the median rounds back to the requester), **setup time** (sign-up to SSO, first team space, first ticket, first ticket between teams) and **continuity** (tickets returned to the basket when people leave, plus a live check for stranded tickets). "Moved off email" is asked of the pilot teams, not measured.
- **Launch gaps closed:** uploads are virus-scanned (GuardDuty, in Canada) before anyone can download them; oversized requests are refused before they're read, and at the edge; worker failures and silence raise alarms; privacy and terms pages are published (final since December 31, 2026). The terms say confidential cases (HR, legal, investigations) aren't supported.

## Open Questions
- [x] ~~Hosting model~~: resolved. Tessera hosts a multi-tenant service, with each company's data siloed.
- [x] ~~API in MVP?~~: resolved. Yes: get, create, update and assign, with filters.
- [x] ~~Offboarding behavior~~: resolved. Open tickets return to the team basket.
- [x] ~~API access~~: resolved. The team requests access from the company admin, the company admin requests a key from Tessera, and access is a paid monthly add-on.
- [x] ~~API key scope~~: resolved. Each key belongs to one team; a team can have several keys; each key is charged monthly.
- [x] ~~What a team key can reach~~: resolved (Milestone 6). Whatever the member it acts as can reach: it files tickets with other teams as a requester and reads what its team filed elsewhere, as in the UI.
- [x] ~~API key lifecycle~~: resolved (Milestone 6). Team admins create, rotate and revoke their team's keys; the company admin approves and can revoke any key. Revoking is cancelling: the key stops at once and leaves the bill. If the subscription itself lapses, every API call gets 402.
- [x] ~~"Unlimited" vs. fair use~~: resolved (Milestone 6). No monthly cap; 600 calls a minute per company; batches of up to 100 items that partly succeed, item by item.
- [x] ~~API assignment semantics~~: resolved (Milestone 6). As in the UI: only within the team that owns the ticket (or back to its requester), and only as a member allowed to assign it.
- [x] ~~Leaving the company vs. leaving a team~~: resolved. Either way, each assigned ticket returns to the basket of the team that owns it.
- [x] **Departed requesters:** when a requester leaves, what happens to tickets they *created*? *Resolved (Milestone 3): their tickets stay open and visible to both teams; any assigned back to them return to the owning team's basket; they can't be assigned again. Who gets requester notifications instead is decided in Milestone 4.* *Milestone 4: nobody. A departed requester's emails simply stop; the owning team keeps working the ticket.*
- [x] ~~Data residency (MVP)~~: resolved. All data is in Canada, each company's home region is recorded at sign-up, and data locations are published.
- [ ] **Outside services in Canada:** can every outside service that handles ticket content (email delivery, file storage, SSO, error logging) keep that data in Canada? If one can't, choose a different provider or disclose the exception.
- [ ] **Compliance demand:** at what point do buyers require certifications (for example SOC 2) or a review by a privacy advisor? Validate with your first buyers outside the pilot.
- [ ] **Leaving Tessera:** when a company cancels, can it export all of its data, and how long is the data kept before deletion?
- [x] ~~Status policy and team flexibility~~: resolved. Under a company policy, the status list is fixed.
- [x] **Statuses with no company policy:** if the company doesn't enforce a policy, does each team define its own full status list? *Yes: see Decisions (Milestone 2).*
- [x] ~~When the SLA clock starts~~: resolved. Each ticket type chooses: when the ticket is requested, or when it is first assigned to a member of the owning team.
- [x] ~~When the SLA clock stops~~: resolved. It stops when the ticket moves to the mandatory `Completed` status, the only status that counts as done.
- [x] ~~Reopening~~: resolved. `Completed` is final. Follow-up work goes in a new ticket, linked with "relates to".
- [x] ~~"Relates to" in the MVP?~~: resolved. Yes.
- [x] ~~"Relates to" rules~~: resolved. The requester (while creating) and the assignee can add links, only to tickets owned by the same team; links show on both tickets, including `Completed` ones.
- [x] ~~Linking to tickets the requester can't see~~: resolved. The requester can link to any ticket owned by the team, choosing from a searchable list that shows code and title.
- [x] ~~Removing links~~: resolved. Only the current assignee can remove a link.
- [x] **Opening a linked ticket you can't see:** when someone clicks a linked ticket they otherwise can't see, do they see only its code and title, or can they open the whole ticket? *Code, title and status only (Milestone 3).*
- [x] ~~Removing a link from a `Completed` ticket~~: resolved. The open ticket's assignee removes it, and it disappears from both tickets.
- [x] ~~Titles visible across teams for sensitive topics~~: resolved. Sensitive topics are out of scope (see Users and Out of scope). All of a team's ticket codes and titles can be found in the link dropdown.
- [x] ~~SLA while assigned to the requester~~: resolved. The clock pauses only while the ticket is assigned back to the requester.
- [x] ~~Commenting while not assigned~~: resolved. Only the assignee can comment.
- [x] ~~SLA start "when first assigned" and the requester~~: resolved. The clock starts only when the ticket is first assigned to a member of the owning team.
- [x] ~~Team acronyms~~: mostly resolved in Milestone 1 planning. The requester proposes 2–5 uppercase letters, the corporate admin can edit them when approving, and the acronym can't change afterwards. It's unique within the company. After ticket number 9999 the number keeps counting (`OPS-10000`), decided in Milestone 3.
- [x] ~~Business hours scope~~: resolved for the MVP. There is one company-wide calendar (time zone, weekly hours, holidays). Per-team or per-region calendars can come after the pilot if needed.
- [x] ~~Visibility~~: resolved. The requester, the requester's team and the owning team can see the ticket. Only the assignee can change it.
- [x] **Reporting depth:** which reports are required for the MVP, and who can see them (team admin, corporate admin, members)? *Resolved in Milestone 5: completion, open tickets and SLA adherence per team; members see their team's, company admins see every team's numbers.*
- [ ] **Pricing model:** is the base price per seat, per company, or a flat license? (API access is already decided as a monthly add-on.) This affects the "cheaper than the giants" claim.
- [ ] **Hypothesis metric fit:** SLA compliance can improve for reasons other than better intake forms. Should "back-and-forth before work starts" be the primary metric instead? *Milestone 7 measures both ("arrived complete" and median rounds); decide with the pilot's numbers.*

## Risks
| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Evidence comes from one company, so the pain may not generalize | Medium | High | Treat the internal pilot as a design partner; interview admins at 3–5 other companies before scaling |
| "Lightweight" grows into "heavy": flexible forms, statuses, policies and reporting add up | High | High | Hold to the out-of-scope list; judge each addition against the hypothesis |
| A tenant isolation failure exposes one company's data to another | Low | Critical | Treat isolation as a launch-blocking requirement; test it automatically on every release |
| Buyers who wanted the data under their own control reject a hosted service | Medium | High | Store all data in Canada and publish where it lives; answer the data export question |
| An outside service sends ticket content outside Canada and breaks the residency promise | Medium | High | Check where each outside provider stores data before choosing it (see the outside services question) |
| Teams use Tessera for sensitive matters anyway, and other teams can see the titles through the link dropdown | Medium | High | Say plainly during onboarding and in the terms of use that sensitive cases are not supported (in the terms since Milestone 7) |
| Bulk API calls from one tenant slow the service for others ("unlimited" makes heavy use more likely) | Medium | Medium | Short-term throttling per tenant, with "unlimited" meaning no monthly cap rather than no limits at all (see fair-use question) |
| No SLA baseline exists while requests go by email, so improvement is hard to prove | High | Medium | Capture baseline metrics in the first weeks of the pilot (`python -m app.pilot report`, Milestone 7) |
| SSO and identity integration differs between corporations | Medium | Medium | Validate which identity providers target buyers use |
| Large vendors cut prices or ship "lite" editions | Medium | Medium | Compete on data control, flexibility and setup simplicity, not only price |

---
*Status: Milestones 1–4 complete. Milestones 5–7 pending planning via /plan.*
