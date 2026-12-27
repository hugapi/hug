"""Exercise each authority via the same two disposable SQLite replicas."""

import json
import tempfile
import unittest
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from hug import sync


@dataclass
class Activity:
    title: str
    occurred: datetime


WHEN = datetime(2024, 1, 1, tzinfo=UTC)


class Shared:
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.server = self.provider().collection("activities", Activity)
        self.server.set_members("kiln", ["ari", "sky"])
        self.server.set_members("loom", ["jo"])
        self.android = self.device("ari")
        self.iphone = self.device("sky")

    def device(self, user, team="kiln"):
        return sync.replica(
            self.root / user, "activities", Activity, household=team, subject=user
        )

    def transport(self, subject, trace):
        handler = sync.gateway(
            self.server, issuer="example", client_id="app", scope="journal"
        )

        def send(command):
            trace.append("write" if "operation" in command else "read")
            event = {
                "version": "2.0",
                "requestContext": {
                    "http": {"method": "POST"},
                    "authorizer": {
                        "jwt": {
                            "claims": {
                                "iss": "example",
                                "sub": subject,
                                "client_id": "app",
                                "token_use": "access",
                                "scope": "read journal",
                            }
                        }
                    },
                },
                "body": json.dumps(command),
            }
            reply = handler(event, None)
            if reply["statusCode"] == 403:
                raise PermissionError
            self.assertEqual(reply["statusCode"], 200)
            return json.loads(reply["body"])

        return send

    def test_restart_offline_convergence_and_conflict(self):
        token = self.android.add(Activity("Glazing", WHEN))
        trace = []
        a = self.device("ari")
        self.assertEqual(a.operations()[token]["state"], "pending")
        (first,) = a.sync(self.transport("ari", trace)).items
        self.assertEqual(trace, ["write", "read"])
        self.assertEqual(first.record.occurred, WHEN)
        self.assertGreater(first.recorded, WHEN)
        self.assertGreaterEqual(first.synchronized, first.recorded)
        self.assertEqual(a.operations()[token]["state"], "confirmed")
        self.server = self.provider().collection("activities", Activity)
        b = self.iphone
        (second,) = b.sync(self.transport("sky", [])).items
        self.assertEqual(first.record, second.record)
        a.update(first.id, first.revision, title="Blue glaze")
        stale = b.update(second.id, second.revision, title="Raku")
        a.sync(self.transport("ari", []))
        (current,) = b.sync(self.transport("sky", [])).items
        self.assertEqual(
            (current.id, current.revision, current.record.title), (1, 2, "Blue glaze")
        )
        self.assertEqual(first.recorded, current.recorded)
        self.assertEqual(self.device("sky").operations()[stale]["state"], "conflict")
        self.assertEqual(
            b.operations()[stale]["operation"]["values"], {"title": "Raku"}
        )
        b.update(current.id, current.revision, title="Glaze sample")
        b.sync(self.transport("sky", []))
        a.sync(self.transport("ari", []))
        self.assertEqual(a.snapshots().items[0].record, b.snapshots().items[0].record)
        self.assertEqual(a.snapshots().items[0].revision, 3)

    def test_lost_reply_and_replay_after_revocation(self):
        a = self.android
        send = self.transport("ari", [])
        captured = []

        def drop(command):
            captured.append(command)
            send(command)
            raise TimeoutError

        token = a.add(Activity("Kiln", WHEN))
        with self.assertRaises(TimeoutError):
            a.sync(drop)
        self.assertEqual(a.operations()[token]["state"], "pending")
        self.server.set_members("kiln", ["sky"])
        with self.assertRaises(PermissionError):
            self.device("ari").sync(send)
        self.server.set_members("kiln", ["ari", "sky"])
        (item,) = self.device("ari").sync(send).items
        self.assertEqual(item.id, 1)
        captured[0]["operation"]["values"]["title"] = "Other"
        with self.assertRaises(ValueError):
            self.server.connect("ari")(captured[0])
        token = a.update(1, 1, title="Kiln B")
        with self.assertRaises(TimeoutError):
            a.sync(drop)
        (item,) = self.device("ari").sync(send).items
        self.assertEqual(item.revision, 2)
        self.assertEqual(a.operations()[token]["state"], "confirmed")

    def test_denial_and_spoof(self):
        other = self.device("ari", "loom")
        with self.assertRaises(PermissionError):
            other.sync(self.transport("ari", []))
        other.add(Activity("Denied", WHEN))
        with self.assertRaises(PermissionError):
            other.sync(self.transport("ari", []))
        with self.assertRaises(PermissionError):
            other.sync(self.transport("jo", []))
        self.assertEqual(
            self.device("jo", "loom").sync(self.transport("jo", [])).items, ()
        )
        handler = sync.gateway(
            self.server, issuer="example", client_id="app", scope="journal"
        )
        self.assertEqual(handler({"body": '{"sub":"ari"}'}, None)["statusCode"], 403)

    def test_failure_and_refresh_only_retry(self):
        a = self.android
        a.add(Activity("A", WHEN))
        send = self.transport("ari", [])

        def lose_refresh(command):
            if "operation" not in command:
                raise TimeoutError
            return send(command)

        with self.assertRaises(TimeoutError):
            a.sync(lose_refresh)
        trace = []
        a.sync(self.transport("ari", trace))
        self.assertEqual(trace, ["read"])

        # A malformed value on the wire cannot enter the authoritative record.
        def invalid(command):
            if "operation" in command:
                command["operation"]["values"]["title"] = 42
            return send(command)

        token = a.update(1, 1, title="Correct")
        (row,) = a.sync(invalid).items
        self.assertEqual(a.operations()[token]["state"], "failed")
        self.assertEqual(row.record.title, "A")
        self.assertEqual(row.revision, 1)

    def test_revocation_during_write(self):
        a = self.android
        a.add(Activity("A", WHEN))
        backend = self.server._backend
        original = backend.save

        def revoke(*args):
            backend.save = original
            self.server.set_members("kiln", ["sky"])
            return original(*args)

        backend.save = revoke
        with self.assertRaises(PermissionError):
            a.sync(self.transport("ari", []))
        self.assertFalse(self.iphone.sync(self.transport("sky", [])).items)

    def test_wrong_response_and_incomplete_pull_never_replace_cache(self):
        a = self.android
        key = a.add(Activity("Test", WHEN))
        send = self.transport("ari", [])

        def mismatched(command):
            answer = send(command)
            answer["token"] = "other"
            return answer

        with self.assertRaises(ValueError):
            a.sync(mismatched)
        self.assertEqual(a.operations()[key]["state"], "pending")
        (saved,) = a.sync(send).items
        with self.assertRaises(ValueError):
            a.sync(lambda command: {"scope": command, "rows": []})
        with self.assertRaises(PermissionError):
            a.sync(lambda command: {"scope": {}, "rows": []})
        self.assertEqual(a.snapshots().items, (saved,))

    def test_concurrent_local_capture_survives_pending_ack(self):
        a = self.android
        a.add(Activity("First", WHEN))
        send = self.transport("ari", [])

        def concurrent(command):
            result = send(command)
            self.device("ari").add(Activity("Second", WHEN))
            return result

        with self.assertRaises(sync.store.Conflict):
            a.sync(concurrent)
        self.assertEqual(
            [i["state"] for i in a.operations().values()], ["pending", "pending"]
        )
        self.assertEqual(
            [r.record.title for r in a.sync(send).items], ["Second", "First"]
        )

    def test_scoped_cache_schema_and_request_limits(self):
        a = self.android
        a.add(Activity("Test", WHEN))
        a.sync(self.transport("ari", []))
        self.assertEqual(self.device("ari", "loom").snapshots().items, ())
        with self.assertRaises(ValueError):
            a.add(Activity("x" * 66000, WHEN))

        @dataclass
        class Other:
            name: str

        with self.assertRaises(ValueError):
            sync.replica(
                self.root / "ari", "activities", Other, household="kiln", subject="ari"
            ).snapshots()
        with self.assertRaises(ValueError):
            self.provider().collection("activities", Other).set_members("kiln", ["ari"])

        @dataclass
        class Hidden:
            _name: str

        with self.assertRaises(TypeError):
            self.provider().collection("private", Hidden)

    def test_gateway_denies_missing_claims_and_scope(self):
        handler = sync.gateway(
            self.server, issuer="example", client_id="app", scope="journal"
        )
        for key in ("iss", "token_use", "client_id", "scope", "sub"):
            claims = {
                "iss": "example",
                "token_use": "access",
                "client_id": "app",
                "scope": "journal",
                "sub": "ari",
            }
            del claims[key]
            event = {
                "version": "2.0",
                "requestContext": {
                    "http": {"method": "POST"},
                    "authorizer": {"jwt": {"claims": claims}},
                },
                "body": "{}",
            }
            self.assertEqual(handler(event, None)["statusCode"], 403)


class SQLite(Shared, unittest.TestCase):
    def provider(self):
        return sync.sqlite(self.root / "server.sqlite3")


class DynamoDB(Shared, unittest.TestCase):
    def provider(self):
        if not hasattr(self, "client"):
            try:
                import boto3
                from moto import mock_aws
            except ImportError:
                self.skipTest("Install moto[dynamodb] to test the emulated provider")
            self.enterContext(mock_aws())
            self.client = boto3.client(
                "dynamodb",
                region_name="us-east-1",
                aws_access_key_id="testing",
                aws_secret_access_key="testing",
            )
            self.client.create_table(
                TableName="journal",
                BillingMode="PAY_PER_REQUEST",
                KeySchema=[{"AttributeName": "scope", "KeyType": "HASH"}],
                AttributeDefinitions=[{"AttributeName": "scope", "AttributeType": "S"}],
            )
        return sync.dynamodb(self.client, "journal")


class Processes(unittest.TestCase):
    def test_same_journal_functions_in_separate_processes(self):
        import subprocess
        import sys

        fixture = (
            Path(__file__).resolve().parents[1] / "examples/shared_journal/file.py"
        )
        with tempfile.TemporaryDirectory() as directory:

            def run(source):
                result = subprocess.run(
                    [
                        sys.executable,
                        "-IB",
                        "-c",
                        "import runpy,sys; app=runpy.run_path(sys.argv[1]); globals().update(app); "
                        + source,
                        str(fixture),
                    ],
                    cwd=directory,
                    check=True,
                    capture_output=True,
                    text=True,
                )
                return result.stdout.strip()

            self.assertEqual(run("print(record('Local'))"), "1")
            self.assertEqual(
                run("correct(1,1,'Reopened');print(recent()[0].title)"), "Reopened"
            )
            setup = (
                "from hug import sync; activities=sync.replica('local.db','activities',Activity,subject='ari',household='kiln'); "
                "record.__globals__['activities']=activities; "
            )
            self.assertEqual(
                run(setup + "record('Offline');print(len(activities.operations()))"),
                "1",
            )
            self.assertFalse((Path(directory) / "server.db").exists())
            self.assertEqual(
                run(
                    setup
                    + "server=sync.sqlite('server.db').collection('activities',Activity); server.set_members('kiln',['ari']); activities.sync(server.connect('ari'));print(recent()[0].title)"
                ),
                "Offline",
            )
            self.assertEqual(
                run(
                    setup
                    + "correct(1,1,'Shared');server=sync.sqlite('server.db').collection('activities',Activity); activities.sync(server.connect('ari')); print(recent()[0].title)"
                ),
                "Shared",
            )
