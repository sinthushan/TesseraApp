"""Runs a pilot command in production, from your machine.

    AWS_PROFILE=tessera-prod python -m app.pilot.remote create --name "Acme" --slug acme \\
        --admin-email ada@acme.com --admin-name "Ada Lovelace" --until 2027-04-30
    AWS_PROFILE=tessera-prod python -m app.pilot.remote report acme > baseline.md

The arguments are the same as ``python -m app.pilot`` and are checked here first. Then it
starts a one-off task from the live ``tessera-migrate`` task definition (the app's image,
settings and secrets, in production's private subnets) with the pilot command in place of
migrations, waits for it, and prints what it printed. Company names and emails go only from
this machine to AWS in Canada, and the command is passed as a list, never through a shell.

Commands that change a company ask before running unless given --yes. Status lines go to
stderr, so ``report ... > baseline.md`` captures only the report.
"""

import sys
from collections.abc import Callable
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from app.pilot.cli import CHANGES, build_parser

REGION = "ca-central-1"  # Tesserari's only Region (CLAUDE.md); refuses to run anywhere else
CLUSTER = "tessera"
SERVICE = "tessera-app"  # its network settings are copied
FAMILY = "tessera-migrate"
CONTAINER = "migrate"
LOG_GROUP = "/tessera/migrate"


class Refused(Exception):
    """Not safe to run here; the message says why."""


def task_command(argv: list[str]) -> list[str]:
    return ["python", "-m", "app.pilot", *argv]


def _say(text: str) -> None:
    print(text, file=sys.stderr)


def _network(ecs: Any) -> dict[str, Any]:
    services = ecs.describe_services(cluster=CLUSTER, services=[SERVICE])["services"]
    if not services or services[0].get("status") != "ACTIVE":
        raise Refused(f"No running {SERVICE} service in cluster {CLUSTER}")
    return services[0]["networkConfiguration"]


def _logs(
    logs: Any, task_id: str, attempts: int = 5, wait: Callable[[float], None] | None = None
) -> list[str]:
    """The task's output. CloudWatch can lag a few seconds behind a stopped task."""
    import time

    wait = wait or time.sleep
    stream = f"{CONTAINER}/{CONTAINER}/{task_id}"
    for attempt in range(attempts):
        try:
            events = logs.get_log_events(
                logGroupName=LOG_GROUP, logStreamName=stream, startFromHead=True
            )["events"]
        except logs.exceptions.ResourceNotFoundException:
            events = []
        if events:
            return [e["message"] for e in events]
        if attempt < attempts - 1:
            wait(2)
    return []


def run(
    argv: list[str],
    *,
    session_factory: Callable[[], Any] | None = None,
    confirm: Callable[[str], str] = input,
    wait: Callable[[float], None] | None = None,
) -> int:
    yes = "--yes" in argv
    argv = [a for a in argv if a != "--yes"]
    args = build_parser("python -m app.pilot.remote").parse_args(argv)  # exits 2 on a typo

    if session_factory is None:
        import boto3

        session_factory = boto3.Session
    session = session_factory()
    try:
        if session.region_name != REGION:
            raise Refused(
                f"The signed-in profile's Region is {session.region_name!r}; Tesserari runs only "
                f"in {REGION}. Use AWS_PROFILE=tessera-prod."
            )
        account = session.client("sts").get_caller_identity()["Account"]
        ecs = session.client("ecs", region_name=REGION)
        network = _network(ecs)
        definition = ecs.describe_task_definition(taskDefinition=FAMILY)["taskDefinition"]
    except Refused as exc:
        _say(f"Refused: {exc}")
        return 2
    except BotoCoreError as exc:  # no credentials, expired sign-in, missing botocore[crt], …
        _say(f"Not signed in to AWS ({type(exc).__name__}): aws login --profile tessera-prod")
        return 2
    except ClientError as exc:
        _say(f"AWS refused ({exc.response['Error']['Code']}): {exc.response['Error']['Message']}")
        return 2

    revision = definition["taskDefinitionArn"].rsplit("/", 1)[-1]
    _say(f"Account …{account[-4:]} ({REGION}), {revision}: {' '.join(task_command(argv))}")
    if args.command in CHANGES and not yes:
        if confirm("Run this in production? [y/N] ").strip().lower() not in {"y", "yes"}:
            _say("Not run.")
            return 1

    started = ecs.run_task(
        cluster=CLUSTER,
        taskDefinition=definition["taskDefinitionArn"],
        launchType="FARGATE",
        networkConfiguration=network,
        overrides={"containerOverrides": [{"name": CONTAINER, "command": task_command(argv)}]},
        startedBy="pilot-cli",
    )
    if started.get("failures") or not started.get("tasks"):
        _say(f"ECS didn't start the task: {started.get('failures')}")
        return 1
    task_arn = started["tasks"][0]["taskArn"]
    _say(f"Started {task_arn.rsplit('/', 1)[-1]}; waiting for it to finish…")
    ecs.get_waiter("tasks_stopped").wait(
        cluster=CLUSTER, tasks=[task_arn], WaiterConfig={"Delay": 6, "MaxAttempts": 100}
    )
    task = ecs.describe_tasks(cluster=CLUSTER, tasks=[task_arn])["tasks"][0]
    code = task["containers"][0].get("exitCode")

    for line in _logs(
        session.client("logs", region_name=REGION), task_arn.rsplit("/", 1)[-1], wait=wait
    ):
        print(line)
    if code is None:
        _say(f"The task stopped without running: {task.get('stoppedReason')}")
        return 1
    if code != 0:
        _say(f"The command failed (exit {code}). Logs: CloudWatch {LOG_GROUP}")
    return code


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
