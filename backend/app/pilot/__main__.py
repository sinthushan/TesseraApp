"""Tesserari staff commands for pilot companies (usage: app/pilot/cli.py).

In production, run them from your machine with ``python -m app.pilot.remote`` (docs/pilot.md).
"""

import sys

from app.core.config import get_settings
from app.pilot import service
from app.pilot.cli import build_parser


def _until(tenant) -> str:
    day = service.last_day(tenant)
    return f"{day:%B} {day.day}, {day.year}" if day else "no end date"


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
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
        elif args.command == "delete":
            if args.confirm != args.slug:
                raise service.PilotError("--confirm must repeat the company's address exactly.")
            name = service.delete_company(args.slug)
            print(f"Deleted {name} ({args.slug}) and all its data. "
                  "Its email domain and address can be used again.")
        elif args.command == "report":
            print(service.baseline_report(args.slug, args.start, args.end))
        else:
            pilots = service.pilots()
            if not pilots:
                print("No pilot companies yet.")
            for tenant in pilots:
                state = "ended" if service.pilot_ended(tenant) else "running"
                print(f"{tenant.slug}\t{tenant.name}\tuntil {_until(tenant)}\t{state}")
    except service.PilotError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
