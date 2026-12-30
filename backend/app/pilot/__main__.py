"""Tessera staff commands for pilot companies.

    python -m app.pilot create --name "Acme" --slug acme --admin-email ada@acme.com \\
        --admin-name "Ada Lovelace" --until 2027-04-30
    python -m app.pilot extend acme --until 2027-06-30
    python -m app.pilot end acme
    python -m app.pilot list
    python -m app.pilot report acme [--from 2027-01-04] [--to 2027-02-28] > baseline.md
"""

import argparse
import sys
from datetime import date

from app.core.config import get_settings
from app.pilot import service


def _date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError("use a date like 2027-04-30") from None


def _until(tenant) -> str:
    day = service.last_day(tenant)
    return f"{day:%B} {day.day}, {day.year}" if day else "no end date"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.pilot", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="create a company on a free pilot")
    create.add_argument("--name", required=True)
    create.add_argument("--slug", required=True, help="its address: <slug>.<TESSERA_BASE_DOMAIN>")
    create.add_argument("--admin-email", required=True, help="its founding company admin")
    create.add_argument("--admin-name", required=True)
    create.add_argument("--until", required=True, type=_date, help="last day of the pilot")
    extend = commands.add_parser("extend", help="change a pilot's last day")
    extend.add_argument("slug")
    extend.add_argument("--until", required=True, type=_date)
    end = commands.add_parser("end", help="end a pilot now")
    end.add_argument("slug")
    commands.add_parser("list", help="list pilot companies")
    report = commands.add_parser("report", help="the pilot's baseline metrics, as Markdown")
    report.add_argument("slug")
    report.add_argument("--from", dest="start", type=_date, help="default: sign-up day")
    report.add_argument("--to", dest="end", type=_date, help="default: today (inclusive)")
    args = parser.parse_args(argv)

    try:
        if args.command == "create":
            tenant = service.create_pilot(name=args.name, slug=args.slug,
                                          admin_email=args.admin_email,
                                          admin_name=args.admin_name, until=args.until)
            print(f"Created {tenant.name} at {get_settings().company_url(tenant.slug)}, "
                  f"on a pilot until {_until(tenant)}. {args.admin_email} has been emailed.")
        elif args.command == "extend":
            tenant = service.extend_pilot(args.slug, args.until)
            print(f"{tenant.name}'s pilot now runs until {_until(tenant)}.")
        elif args.command == "end":
            tenant = service.end_pilot(args.slug)
            print(f"{tenant.name}'s pilot has ended. Its admins will be emailed shortly.")
        elif args.command == "report":
            print(service.baseline_report(args.slug, args.start, args.end))
        else:
            for tenant in service.pilots():
                state = "ended" if service.pilot_ended(tenant) else "running"
                print(f"{tenant.slug}\t{tenant.name}\tuntil {_until(tenant)}\t{state}")
    except service.PilotError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
