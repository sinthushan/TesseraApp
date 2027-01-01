"""The pilot commands' arguments, shared by ``python -m app.pilot`` (runs them) and
``python -m app.pilot.remote`` (checks them on your machine, then runs them in production).

Kept free of app imports, so checking arguments needs no database or settings.
"""

import argparse
from datetime import date

USAGE = """Tesserari staff commands for pilot companies.

    python -m app.pilot create --name "Acme" --slug acme --admin-email ada@acme.com \\
        --admin-name "Ada Lovelace" --until 2027-04-30
    python -m app.pilot extend acme --until 2027-06-30
    python -m app.pilot end acme
    python -m app.pilot list
    python -m app.pilot report acme [--from 2027-01-04] [--to 2027-02-28] > baseline.md
    python -m app.pilot delete acme --confirm acme
"""

# Commands that change a company; the others only read.
CHANGES = frozenset({"create", "extend", "end", "delete"})


def _date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError("use a date like 2027-04-30") from None


def build_parser(prog: str = "python -m app.pilot") -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=prog, description=USAGE, formatter_class=argparse.RawDescriptionHelpFormatter
    )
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
    delete = commands.add_parser(
        "delete", help="delete a company and all its data (its domain can sign up again)")
    delete.add_argument("slug")
    delete.add_argument("--confirm", required=True, metavar="SLUG",
                        help="the same address again, so a typo can't delete the wrong company")
    return parser
