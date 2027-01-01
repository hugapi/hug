"""No account access. Check all calls against botocore's Lambda and STS models."""

import hashlib
import io
import json
import os
import tempfile
import unittest
from contextlib import chdir, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from hug import _aws as aws

try:
    import boto3
    from botocore import UNSIGNED
    from botocore.config import Config
    from botocore.exceptions import ReadTimeoutError
    from botocore.response import StreamingBody
    from botocore.stub import Stubber
except ImportError:
    boto3 = None

ACCOUNT = "123456789012"
DEST = aws.Destination(ACCOUNT, "trial", "us-west-2", "hug-greeting")
ARN = DEST.arn
ROLE = f"arn:aws:iam::{ACCOUNT}:role/test"
CALLER = f"arn:aws:iam::{ACCOUNT}:role/deployer"
TARGET = {"FunctionName": ARN}
DESCR = "hug private greeting"
WAIT = {"FunctionName": ARN, "Qualifier": "1"}
FIRST, SECOND = b"zip1", b"zip2"
H1, H2 = aws._hash(FIRST), aws._hash(SECOND)


def package(data):
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "runtime": "python3.12",
        "architecture": "x86_64",
        "handler": "hug_lambda.handler",
        "operation": "greeting",
    }


def config(version="$LATEST", digest=H1, **kw):
    return {
        **aws._SETTINGS,
        "Version": version,
        "Role": ROLE,
        "Description": DESCR,
        "CodeSha256": digest,
        "RevisionId": "revision",
        "State": "Active",
        "LastUpdateStatus": "Successful",
        **kw,
    }


def alias(live="1", previous="none", revision="before"):
    return {
        "Name": "live",
        "Description": f"hug previous {previous}",
        "FunctionVersion": live,
        "RevisionId": revision,
    }


class LocalTests(unittest.TestCase):
    def test_cli_build_static_and_new_file_only(self):
        from hug import _lambda_package as packager

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(chdir(root))
        self.enterContext(
            patch.object(aws, "_client", side_effect=AssertionError("AWS attempted"))
        )
        self.enterContext(
            patch.object(
                packager,
                "_runtime",
                return_value=[
                    (packager._NATIVE, b"test"),
                    ("_hug_dev/_execution.py", b""),
                ],
            )
        )
        (root / "file.py").write_text(
            'from pathlib import Path\nPath("imported").touch()\ndef greeting(name: str): return name\n'
        )
        output = io.StringIO()
        command = ["deploy", "greeting", "--aws"]
        with redirect_stdout(output):
            self.assertEqual(aws.main(command), 0)
        plan = json.loads(output.getvalue())
        self.assertTrue(plan["offline"])
        self.assertNotIn("approval", plan)
        command += ["--build", "trial.zip"]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(aws.main(command), 0)
        archive = root / "trial.zip"
        if os.name == "posix":
            self.assertFalse(archive.stat().st_mode & 0o077)
        self.assertEqual(plan["artifact"], packager.inspect(archive.read_bytes()))
        archive.write_bytes(b"keep")
        with redirect_stderr(io.StringIO()):
            self.assertEqual(aws.main(command), 2)
        self.assertEqual(archive.read_bytes(), b"keep")
        self.assertFalse((root / "imported").exists())

    def test_cli_refuses_ambiguous_or_incomplete_aws_selection(self):
        self.enterContext(
            patch.object(aws, "_client", side_effect=AssertionError("AWS attempted"))
        )
        self.enterContext(redirect_stderr(io.StringIO()))
        command = ["deploy", "greeting", "--aws"]
        for extras in (
            ["--profile", "trial"],
            ["--approve", "hash"],
            ["--build", "offline.zip", "--account", ACCOUNT],
        ):
            self.assertEqual(aws.main(command + extras), 2)
        with self.assertRaises(SystemExit):
            aws.main(command + ["--profile", "one", "--profile", "two"])

    def test_refuse_ambiguous_target_before_sdk(self):
        for args in [
            ("123", "trial", DEST.region, DEST.function),
            (ACCOUNT, None, DEST.region, DEST.function),
            (ACCOUNT, "trial", None, DEST.function),
            (ACCOUNT, "trial", DEST.region, ARN),
            (ACCOUNT, "trial", DEST.region, DEST.function + ":other"),
        ]:
            with self.subTest(args=args), self.assertRaises(aws.AwsError):
                aws.Destination(*args)
        with self.assertRaises(aws.AwsError):
            aws._invoke(DEST, {"value": "x" * 65536})
        with self.assertRaises(aws.AwsError):
            aws._check_role(DEST, ROLE.replace(ACCOUNT, "000000000000"))


@unittest.skipUnless(boto3, "Install optional boto3 for AWS SDK model tests.")
class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "AWS_EC2_METADATA_DISABLED": "true",
                    "AWS_CONFIG_FILE": os.devnull,
                    "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
                },
                clear=True,
            )
        )
        self.enterContext(
            patch(
                "botocore.httpsession.URLLib3Session.send",
                side_effect=AssertionError("unexpected network"),
            )
        )
        session = boto3.Session(region_name=DEST.region)
        cfg = Config(signature_version=UNSIGNED)
        self.clients = {
            name: session.client(name, config=cfg) for name in ("sts", "lambda")
        }
        self.session = self.enterContext(patch("boto3.Session")).return_value
        self.session.get_available_regions.return_value = [DEST.region]
        self.session.client.side_effect = self.client
        self.sts = self.enterContext(Stubber(self.clients["sts"]))
        self.sdk = self.enterContext(Stubber(self.clients["lambda"]))
        self.enterContext(patch("hug._lambda_package.inspect", side_effect=package))

    def client(self, name, config):
        self.assertEqual(config.retries["total_max_attempts"], 1)
        self.assertTrue(config.ignore_configured_endpoint_urls)
        return self.clients[name]

    def tearDown(self):
        self.sdk.assert_no_pending_responses()
        self.sts.assert_no_pending_responses()

    def identity(self, account=ACCOUNT):
        self.sts.add_response(
            "get_caller_identity", {"Account": account, "Arn": CALLER}, {}
        )

    def missing(self, op, args):
        self.sdk.add_client_error(
            op, "ResourceNotFoundException", http_status_code=404, expected_params=args
        )

    def absent(self):
        self.identity()
        self.missing("get_function_configuration", TARGET)

    def snapshot(
        self, digest=H1, live="1", previous="none", revision="before", policy=False
    ):
        self.identity()
        self.sdk.add_response(
            "get_function_configuration", config(digest=digest), TARGET
        )
        self.sdk.add_response("list_tags", {"Tags": aws._TAG}, {"Resource": ARN})
        self.sdk.add_response(
            "list_function_url_configs", {"FunctionUrlConfigs": []}, TARGET
        )
        self.sdk.add_response(
            "list_event_source_mappings", {"EventSourceMappings": []}, TARGET
        )
        self.sdk.add_response(
            "list_aliases",
            {"Aliases": [alias(live, previous, revision)] if live else []},
            TARGET,
        )
        versions = [config("1")]
        if digest == H2:
            versions.append(config("2", H2))
        self.sdk.add_response(
            "list_versions_by_function",
            {"Versions": [config(digest=digest)], "NextMarker": "next"},
            TARGET,
        )
        self.sdk.add_response(
            "list_versions_by_function",
            {"Versions": versions},
            {**TARGET, "Marker": "next"},
        )
        if policy:
            self.sdk.add_response("get_policy", {"Policy": "do not echo"}, TARGET)
            return
        self.missing("get_policy", TARGET)
        for version in versions:
            self.missing("get_policy", {**TARGET, "Qualifier": version["Version"]})
        if live:
            self.missing("get_policy", {**TARGET, "Qualifier": "live"})

    def publish(self, version, digest):
        self.sdk.add_response(
            "get_function_configuration", config(digest=digest), TARGET
        )
        self.sdk.add_response(
            "get_function_configuration", config(digest=digest), TARGET
        )
        self.sdk.add_response(
            "publish_version",
            config(version, digest),
            {**TARGET, "RevisionId": "revision", "CodeSha256": digest},
        )
        self.sdk.add_response(
            "get_function_configuration",
            config(version, digest),
            {**TARGET, "Qualifier": version},
        )

    def test_create_then_recognize_noop(self):
        self.absent()
        plan = aws.plan(DEST, "deploy", FIRST, ROLE)
        self.assertIn("create", plan["change"])
        self.absent()
        self.sdk.add_response(
            "create_function",
            config(),
            {
                **aws._SETTINGS,
                "FunctionName": DEST.function,
                "Role": ROLE,
                "Code": {"ZipFile": FIRST},
                "Tags": aws._TAG,
                "Description": DESCR,
            },
        )
        self.publish("1", H1)
        self.sdk.add_response(
            "create_alias",
            alias(),
            {
                **TARGET,
                "Name": "live",
                "Description": "hug previous none",
                "FunctionVersion": "1",
            },
        )
        self.assertEqual(
            aws.apply(DEST, plan["approval"], "deploy", FIRST, ROLE)["live"], "1"
        )
        self.snapshot()
        plan = aws.plan(DEST, "deploy", FIRST, ROLE)
        self.snapshot()
        result = aws.apply(DEST, plan["approval"], "deploy", FIRST, ROLE)
        self.assertEqual(result["change"], "unchanged")

    def test_update_rollback_delete(self):
        self.snapshot()
        plan = aws.plan(DEST, "deploy", SECOND, ROLE)
        self.snapshot()
        self.sdk.add_response(
            "update_function_code",
            config(digest=H2),
            {**TARGET, "ZipFile": SECOND, "RevisionId": "revision"},
        )
        self.publish("2", H2)
        self.sdk.add_response(
            "update_alias", alias("2", "1"), {**TARGET, **alias("2", "1")}
        )
        self.assertEqual(
            aws.apply(DEST, plan["approval"], "deploy", SECOND, ROLE)["live"], "2"
        )
        self.snapshot(H2, "2", "1")
        plan = aws.plan(DEST, "rollback")
        self.snapshot(H2, "2", "1")
        self.sdk.add_response("get_function_configuration", config("1"), WAIT)
        self.sdk.add_response(
            "update_alias", alias("1", "2"), {**TARGET, **alias("1", "2")}
        )
        self.assertEqual(aws.apply(DEST, plan["approval"], "rollback")["live"], "1")
        self.snapshot(H2, "1", "2")
        plan = aws.plan(DEST, "undeploy")
        self.snapshot(H2, "1", "2")
        self.sdk.add_response("delete_function", {}, TARGET)
        self.assertEqual(aws.apply(DEST, plan["approval"], "undeploy")["deleted"], ARN)
        self.absent()
        self.assertIsNone(aws.status(DEST)["state"])

    def test_refuse_role_code_or_revision_drift(self):
        self.snapshot()
        planned = aws.plan(DEST, "deploy", SECOND, ROLE)
        self.snapshot()
        with self.assertRaisesRegex(aws.AwsError, "role"):
            aws.apply(DEST, planned["approval"], "deploy", SECOND, ROLE + "other")
        self.snapshot()
        with self.assertRaisesRegex(aws.AwsError, "Plan changed"):
            aws.apply(DEST, planned["approval"], "deploy", FIRST, ROLE)
        self.snapshot(revision="new")
        with self.assertRaisesRegex(aws.AwsError, "Plan changed"):
            aws.apply(DEST, planned["approval"], "deploy", SECOND, ROLE)

    def test_refuse_different_account_unmanaged_function_or_policy(self):
        self.identity("000000000000")
        with self.assertRaisesRegex(aws.AwsError, "account mismatch"):
            aws.status(DEST)
        self.identity()
        self.sdk.add_response("get_function_configuration", config(), TARGET)
        self.sdk.add_response("list_tags", {"Tags": {}}, {"Resource": ARN})
        with self.assertRaisesRegex(aws.AwsError, "unmanaged"):
            aws.plan(DEST, "undeploy")
        self.snapshot(policy=True)
        with self.assertRaisesRegex(aws.AwsError, "policy"):
            aws.plan(DEST, "undeploy")

    def test_interrupted_publication_resumes_with_alias_only(self):
        self.snapshot(live=None)
        plan = aws.plan(DEST, "deploy", FIRST, ROLE)
        self.snapshot(live=None)
        self.sdk.add_response("get_function_configuration", config("1"), WAIT)
        self.sdk.add_response(
            "create_alias",
            alias(),
            {
                **TARGET,
                "Name": "live",
                "Description": "hug previous none",
                "FunctionVersion": "1",
            },
        )
        self.assertEqual(
            aws.apply(DEST, plan["approval"], "deploy", FIRST, ROLE)["live"], "1"
        )

    def test_failed_switch_leaves_previous_version(self):
        self.snapshot(H2, "1")
        planned = aws.plan(DEST, "deploy", SECOND, ROLE)
        self.snapshot(H2, "1")
        self.sdk.add_response(
            "get_function_configuration", config("2", H2), {**TARGET, "Qualifier": "2"}
        )
        self.sdk.add_client_error(
            "update_alias",
            "PreconditionFailedException",
            "PRIVATE",
            http_status_code=412,
            expected_params={**TARGET, **alias("2", "1")},
        )
        with self.assertRaisesRegex(aws.AwsError, "PreconditionFailed") as exception:
            aws.apply(DEST, planned["approval"], "deploy", SECOND, ROLE)
        self.assertNotIn("PRIVATE", str(exception.exception))
        self.snapshot(H2, "1")
        self.assertEqual(aws.status(DEST)["state"]["live"], "1")

    def reply(self, event, version, executed):
        self.identity()
        if version:
            self.sdk.add_response(
                "get_alias", alias(version), {**TARGET, "Name": "live"}
            )
        raw = b'{"id":"one"}'
        self.sdk.add_response(
            "invoke",
            {
                "StatusCode": 200,
                "ExecutedVersion": executed,
                "Payload": StreamingBody(io.BytesIO(raw), len(raw)),
            },
            {
                **TARGET,
                "Qualifier": version or "live",
                "InvocationType": "RequestResponse",
                "Payload": json.dumps(event, separators=(",", ":")).encode(),
            },
        )

    def test_destination_pins_version_and_rechecks_before_submit(self):
        send = aws.pinned(DEST)
        discover = {"action": "describe", "name": "greeting"}
        submit = {"action": "invoke", "name": "greeting"}
        with self.assertRaisesRegex(aws.AwsError, "Describe"):
            send(submit)
        self.reply(discover, None, "5")
        self.assertEqual(send(discover), {"id": "one"})
        self.reply(submit, "5", "5")
        self.assertEqual(send(submit), {"id": "one"})
        for changed in [
            alias("7"),
            {**alias("5"), "RoutingConfig": {"AdditionalVersionWeights": {"6": 0.1}}},
        ]:
            self.identity()
            self.sdk.add_response("get_alias", changed, {**TARGET, "Name": "live"})
            with self.assertRaisesRegex(aws.AwsError, "changed or split"):
                send(submit)
        self.reply(submit, "5", "7")
        with self.assertRaises(aws.UnknownOutcome):
            send(submit)

    def test_invalid_discovery_version_fails_closed(self):
        discover = {"action": "describe", "name": "greeting"}
        for version in ("$LATEST", "0", "live"):
            self.reply(discover, None, version)
            with self.assertRaises(aws.UnknownOutcome):
                aws.pinned(DEST)(discover)

    def test_source_free_client_discovers_on_live_then_invokes_exact_version(self):
        from argparse import Namespace

        from hug import _destination, _execution, _native

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(chdir(root))
        with tempfile.TemporaryDirectory() as package_dir:
            script = Path(package_dir) / "file.py"
            script.write_text(
                'raise AssertionError("never import here")\ndef greeting(name: str): return f"Hello {name}"\n'
            )
            contract = _execution.describe(script, "greeting")
        identity = "e" * 64

        def queue(event, qualifier, result):
            self.identity()
            if qualifier != "live":
                self.sdk.add_response(
                    "get_alias", alias(qualifier), {**TARGET, "Name": "live"}
                )
            data = json.dumps(result).encode()
            self.sdk.add_response(
                "invoke",
                {
                    "StatusCode": 200,
                    "ExecutedVersion": "3",
                    "Payload": StreamingBody(io.BytesIO(data), len(data)),
                },
                {
                    **TARGET,
                    "Qualifier": qualifier,
                    "InvocationType": "RequestResponse",
                    "Payload": json.dumps(event, separators=(",", ":")).encode(),
                },
            )

        args = Namespace(
            aws=True,
            account=ACCOUNT,
            region=DEST.region,
            profile=DEST.profile,
            function=DEST.function,
            remote_only=True,
        )
        queue(
            {"action": "describe", "name": "greeting"},
            "live",
            {"id": identity, "contract": contract},
        )
        plan, _, _ = _destination.connect(args, "greeting")
        queue(
            {
                "action": "invoke",
                "name": "greeting",
                "id": identity,
                "values": {"name": "Timothy"},
            },
            "3",
            {"status": "ok", "value": "Hello Timothy"},
        )
        reply = json.loads(_native.invoke_json(plan, '{"name":"Timothy"}'))
        self.assertEqual(reply["value"], "Hello Timothy")
        self.assertFalse(list(root.iterdir()))

    def invocation(self):
        self.identity()
        return {
            **TARGET,
            "Qualifier": "live",
            "InvocationType": "RequestResponse",
            "Payload": b'{"action":"invoke"}',
        }

    def test_single_synchronous_request_and_denial(self):
        raw = b'{"status":"ok","value":"Hello"}'
        self.sdk.add_response(
            "invoke",
            {
                "StatusCode": 200,
                "ExecutedVersion": "1",
                "Payload": StreamingBody(io.BytesIO(raw), len(raw)),
            },
            self.invocation(),
        )
        self.assertEqual(
            aws._invoke(DEST, {"action": "invoke"}), (json.loads(raw), "1")
        )
        self.sdk.add_client_error(
            "invoke",
            "AccessDeniedException",
            "PRIVATE",
            http_status_code=403,
            expected_params=self.invocation(),
        )
        with self.assertRaisesRegex(aws.AwsError, "refused"):
            aws._invoke(DEST, {"action": "invoke"})

    def test_uncertain_outcomes_never_repeat(self):
        for raw, extra in [
            (b"{}", {"FunctionError": "Unhandled"}),
            (b'{"key":1,"key":2}', {}),
            (b'{"a":1e333}', {}),
            (b"[]", {}),
            (b"{" + b" " * 65536 + b"}", {}),
        ]:
            self.sdk.add_response(
                "invoke",
                {
                    "StatusCode": 200,
                    "ExecutedVersion": "1",
                    "Payload": StreamingBody(io.BytesIO(raw), len(raw)),
                    **extra,
                },
                self.invocation(),
            )
            with self.assertRaises(aws.UnknownOutcome):
                aws._invoke(DEST, {"action": "invoke"})
        self.sdk.add_client_error(
            "invoke",
            "ServiceException",
            "PRIVATE",
            http_status_code=500,
            expected_params=self.invocation(),
        )
        with self.assertRaises(aws.UnknownOutcome):
            aws._invoke(DEST, {"action": "invoke"})
        self.identity()
        with patch.object(
            self.clients["lambda"],
            "invoke",
            side_effect=ReadTimeoutError(endpoint_url="PRIVATE"),
        ) as mock:
            with self.assertRaises(aws.UnknownOutcome):
                aws._invoke(DEST, {"action": "invoke"})
            mock.assert_called_once()


@unittest.skipUnless(boto3, "Install optional boto3 for AWS SDK model tests.")
class Transport(unittest.TestCase):
    def test_sdk_sends_once_to_expected_endpoint_after_timeout(self):
        from botocore.awsrequest import AWSResponse

        # Exercise retry and endpoint logic below Stubber. No credentials or network.
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "AWS_CONFIG_FILE": os.devnull,
                    "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
                    "AWS_EC2_METADATA_DISABLED": "true",
                    "AWS_ENDPOINT_URL": "https://unused.invalid",
                    "AWS_MAX_ATTEMPTS": "6",
                },
                clear=True,
            )
        )
        session = boto3.Session(region_name=DEST.region)
        unsigned = Config(signature_version=UNSIGNED)
        sdk = self.enterContext(patch("boto3.Session")).return_value
        sdk.get_available_regions.return_value = [DEST.region]
        sdk.client.side_effect = lambda service, config: session.client(
            service, config=config.merge(unsigned)
        )
        sent = []

        class Identity:
            def stream(self):
                yield (
                    f"<GetCallerIdentityResponse><GetCallerIdentityResult><Account>{ACCOUNT}</Account><Arn>{CALLER}</Arn>"
                    "</GetCallerIdentityResult></GetCallerIdentityResponse>"
                ).encode()

        def intercept(request):
            sent.append(request.url)
            if len(sent) == 1:
                return AWSResponse(request.url, 200, {}, Identity())
            raise ReadTimeoutError(endpoint_url=request.url)

        with (
            patch("botocore.httpsession.URLLib3Session.send", side_effect=intercept),
            self.assertRaises(aws.UnknownOutcome),
        ):
            aws._invoke(DEST, {"action": "invoke"})
        self.assertEqual(len(sent), 2)
        self.assertTrue(sent[0].startswith("https://sts."))
        self.assertTrue(sent[1].startswith("https://lambda.us-west-2.amazonaws.com/"))
        self.assertTrue(sent[1].endswith("/invocations?Qualifier=live"))
        sdk_parent = sdk.client.call_args_list
        self.assertEqual([call.args[0] for call in sdk_parent], ["sts", "lambda"])
