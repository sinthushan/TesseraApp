"""Running pilot commands in production from a staff machine (app/pilot/remote.py).

botocore's Stubber checks every call against AWS's real API models, with no network.
"""

import boto3
import pytest
from botocore.stub import ANY, Stubber

from app.pilot import remote

TASK_DEF = "arn:aws:ecs:ca-central-1:111122223333:task-definition/tessera-migrate:7"
TASK = "arn:aws:ecs:ca-central-1:111122223333:task/tessera/0123456789abcdef"
NETWORK = {
    "awsvpcConfiguration": {
        "subnets": ["subnet-a", "subnet-b"],
        "securityGroups": ["sg-tasks"],
        "assignPublicIp": "DISABLED",
    }
}
CREATE = [
    "create", "--name", "Acme; rm -rf /", "--slug", "acme", "--admin-email", "ada@acme.example",
    "--admin-name", "Ada", "--until", "2027-04-30",
]  # fmt: skip


class FakeSession:
    """A boto3 session whose clients are stubbed; records which clients were asked for."""

    def __init__(self, region: str = "ca-central-1"):
        self.region_name = region
        creds = {"aws_access_key_id": "x", "aws_secret_access_key": "x"}
        self.clients = {
            name: boto3.client(name, region_name=region, **creds) for name in ("sts", "ecs", "logs")
        }
        self.stubs = {name: Stubber(client) for name, client in self.clients.items()}
        for stub in self.stubs.values():
            stub.activate()

    def client(self, name, region_name=None):
        return self.clients[name]

    def expect_lookup(self):
        self.stubs["sts"].add_response("get_caller_identity", {"Account": "111122223333"})
        self.stubs["ecs"].add_response(
            "describe_services",
            {"services": [{"status": "ACTIVE", "networkConfiguration": NETWORK}]},
            {"cluster": "tessera", "services": ["tessera-app"]},
        )
        self.stubs["ecs"].add_response(
            "describe_task_definition",
            {"taskDefinition": {"taskDefinitionArn": TASK_DEF}},
            {"taskDefinition": "tessera-migrate"},
        )

    def expect_run(self, command, exit_code=0, output=("done",)):
        ecs = self.stubs["ecs"]
        ecs.add_response(
            "run_task",
            {"tasks": [{"taskArn": TASK}], "failures": []},
            {
                "cluster": "tessera",
                "taskDefinition": TASK_DEF,
                "launchType": "FARGATE",
                "networkConfiguration": NETWORK,
                "overrides": {"containerOverrides": [{"name": "migrate", "command": command}]},
                "startedBy": "pilot-cli",
            },
        )
        stopped = {"tasks": [{"lastStatus": "STOPPED", "containers": [{"exitCode": exit_code}]}]}
        ecs.add_response(
            "describe_tasks", stopped, {"cluster": "tessera", "tasks": [TASK]}
        )  # waiter
        ecs.add_response("describe_tasks", stopped, {"cluster": "tessera", "tasks": [TASK]})
        self.stubs["logs"].add_response(
            "get_log_events",
            {"events": [{"message": line} for line in output]},
            {"logGroupName": "/tessera/migrate", "logStreamName": ANY, "startFromHead": True},
        )

    def assert_done(self):
        for stub in self.stubs.values():
            stub.assert_no_pending_responses()


def test_runs_the_command_as_a_list_in_the_live_migrate_task(capsys):
    session = FakeSession()
    session.expect_lookup()
    session.expect_run(["python", "-m", "app.pilot", *CREATE], output=["Created Acme at …"])

    code = remote.run(CREATE + ["--yes"], session_factory=lambda: session, wait=lambda s: None)

    assert code == 0
    session.assert_done()
    out, err = capsys.readouterr()
    assert out == "Created Acme at …\n"  # only the task's output on stdout
    assert "Account …3333 (ca-central-1), tessera-migrate:7" in err


def test_a_change_asks_first_and_runs_nothing_when_declined(capsys):
    session = FakeSession()
    session.expect_lookup()

    code = remote.run(CREATE, session_factory=lambda: session, confirm=lambda prompt: "n")

    assert code == 1
    session.assert_done()  # no run_task was expected, and none was made
    assert "Not run." in capsys.readouterr().err


def test_delete_asks_first_and_runs_nothing_when_declined(capsys):
    session = FakeSession()
    session.expect_lookup()

    code = remote.run(["delete", "acme", "--confirm", "acme"],
                      session_factory=lambda: session, confirm=lambda prompt: "")

    assert code == 1
    session.assert_done()
    assert "Not run." in capsys.readouterr().err


def test_reading_commands_run_without_asking():
    session = FakeSession()
    session.expect_lookup()
    session.expect_run(["python", "-m", "app.pilot", "report", "acme"], output=["# Report"])

    def never(prompt):
        raise AssertionError("a report must not ask")

    code = remote.run(["report", "acme"], session_factory=lambda: session, confirm=never)

    assert code == 0
    session.assert_done()


def test_the_task_exit_code_is_the_command_exit_code(capsys):
    session = FakeSession()
    session.expect_lookup()
    session.expect_run(["python", "-m", "app.pilot", "end", "nope"], exit_code=1,
                       output=["Error: no pilot company nope"])  # fmt: skip

    code = remote.run(["end", "nope", "--yes"], session_factory=lambda: session)

    assert code == 1
    assert "failed (exit 1)" in capsys.readouterr().err


def test_refuses_a_profile_outside_canada_before_any_call(capsys):
    session = FakeSession(region="us-east-2")  # the us-east-2 project's profile

    code = remote.run(["list"], session_factory=lambda: session)

    assert code == 2
    session.assert_done()
    assert "Tesserari runs only in ca-central-1" in capsys.readouterr().err


def test_a_typo_fails_before_touching_aws():
    def no_aws():
        raise AssertionError("AWS must not be reached")

    with pytest.raises(SystemExit) as exc:
        remote.run(["create", "--slug", "acme", "--until", "30/04/2027"], session_factory=no_aws)
    assert exc.value.code == 2


def test_an_expired_sign_in_says_how_to_sign_in(capsys):
    session = FakeSession()
    session.stubs["sts"].add_client_error(
        "get_caller_identity",
        "ExpiredToken",
        "The security token included in the request is expired",
    )

    code = remote.run(["list"], session_factory=lambda: session)

    assert code == 2
    assert "AWS refused (ExpiredToken)" in capsys.readouterr().err


def test_missing_credentials_say_how_to_sign_in(capsys):
    from botocore.exceptions import NoCredentialsError

    class NoCredentials(FakeSession):
        def client(self, name, region_name=None):
            raise NoCredentialsError()

    code = remote.run(["list"], session_factory=NoCredentials)

    assert code == 2
    assert "aws login --profile tessera-prod" in capsys.readouterr().err
