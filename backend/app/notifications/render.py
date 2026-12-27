"""One email for one person about one ticket: the changes since their last email about it,
in order, with comment text included."""

from collections.abc import Sequence
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.tenant.models import Attachment, TeamSpace, Ticket, TicketComment, TicketEvent, User
from app.tenant.settings import get_setting

MAX_SUBJECT = 150


def _name(user: User | None) -> str:
    return (user.display_name or user.email) if user else "Tessera"


def _tz(db: Session) -> ZoneInfo:
    name = get_setting(db, "business_hours", {}).get("timezone") or "America/Toronto"
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError):
        return ZoneInfo("America/Toronto")


def _phrase(db: Session, e: TicketEvent, recipient: User) -> str:
    """What happened, short enough for a subject line, from the recipient's point of view."""
    who = "You" if e.actor_id == recipient.id else _name(db.get(User, e.actor_id) if e.actor_id
                                                            else None)
    d = e.data or {}
    if e.kind == "commented":
        return f"{who} commented"
    if e.kind == "status_changed":
        return f"{who} changed the status to {d.get('to')}"
    # assigned
    to_you = d.get("to") == str(recipient.id)
    target = "you" if to_you else d.get("to_name")
    if d.get("reason") == "left_team":
        return "It returned to the basket because the assignee left the team"
    if d.get("reason") == "left_company":
        return "It returned to the basket because the assignee left the company"
    if d.get("sent_back"):
        return f"{who} sent it back to {target}" if target else f"{who} sent it back to the basket"
    if not d.get("to"):
        return f"{who} put it in the basket"
    if d.get("to_requester"):
        return f"{who} asked {target} for more information"
    if d.get("to") == str(e.actor_id):
        return f"{who} took it" if who != "You" else "You took it"
    return f"{who} assigned it to {target}"


def _assignee(db: Session, ticket: Ticket, team: TeamSpace | None, recipient: User) -> str:
    if ticket.assignee_id is None:
        return f"{team.name} basket" if team else "the basket"
    if ticket.assignee_id == recipient.id:
        return "you"
    return _name(db.get(User, ticket.assignee_id))


def _join(phrases: list[str]) -> str:
    # Phrases start with a name, "You" or "It", so they're joined as written.
    unique = list(dict.fromkeys(phrases))
    return unique[0] if len(unique) == 1 else ", ".join(unique[:-1]) + " and " + unique[-1]


def render(db: Session, recipient: User, ticket: Ticket, events: Sequence[TicketEvent],
           company_slug: str) -> tuple[str, str]:
    """(subject, body) of a plain-text email."""
    settings = get_settings()
    tz = _tz(db)
    team = db.get(TeamSpace, ticket.team_space_id)
    phrases = [_phrase(db, e, recipient) for e in events]

    summary = _join(phrases)
    subject = f"[{ticket.code}] {ticket.title}: {summary}"
    if len(subject) > MAX_SUBJECT:
        subject = f"[{ticket.code}] {ticket.title}: {len(events)} updates"
    if len(subject) > MAX_SUBJECT:
        subject = subject[: MAX_SUBJECT - 1] + "…"

    lines = [f"Hi {_name(recipient)},", "",
             f"{ticket.code} · {ticket.title} ({team.name if team else 'Tessera'})", ""]
    for e, phrase in zip(events, phrases, strict=True):
        at = e.created_at.astimezone(tz)
        stamp = f"{at:%b} {at.day}, {at:%H:%M}"
        if e.kind == "status_changed":
            phrase = f"{phrase} (was {e.data.get('previous')})"
        lines.append(f"- {stamp}  {phrase}.")
        if e.kind == "commented":
            comment = db.get(TicketComment, e.data.get("comment_id"))
            if comment is not None and comment.body:
                lines.extend(f"    > {line}" if line else "    >"
                             for line in comment.body.splitlines())
            files = db.scalar(select(func.count()).select_from(Attachment)
                              .where(Attachment.comment_id == e.data.get("comment_id"))) or 0
            if files:
                lines.append(f"    ({files} file{'s' if files != 1 else ''} attached)")
    lines += [
        "",
        f"Status: {ticket.status} · Assignee: {_assignee(db, ticket, team, recipient)}",
        "",
        f"Open the ticket: {settings.company_url(company_slug, f'/tickets/{ticket.code}')}",
        "",
        "--",
        "You get these emails because you requested this ticket or are its assignee.",
        "Choose which emails you get: "
        + settings.company_url(company_slug, "/settings/notifications"),
    ]
    return subject, "\n".join(lines)
