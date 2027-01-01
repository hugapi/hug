"""Private, synchronous Lambda execution. Load the AWS SDK only on explicit use."""

import argparse
import base64
import hashlib
import json
import os
import re
import sys
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

_LIMIT = 65536
_TAG = {"hug:deployment": "private-v1"}
_SETTINGS = {
    "Runtime": "python3.12",
    "Architectures": ["x86_64"],
    "Handler": "hug_lambda.handler",
    "PackageType": "Zip",
    "Timeout": 10,
    "MemorySize": 256,
}
_UNKNOWN = (
    "Lambda outcome unknown. Check state before trying again. No automatic retry."
)
_DRIFT = (
    "Deployment changed or unmanaged. Check the Lambda configuration and ownership."
)


class AwsError(ValueError):
    """A local check or service refusal prevented the requested operation."""


class UnknownOutcome(AwsError):
    """Do not automatically resubmit after a potentially consequential operation."""


@dataclass(frozen=True)
class Destination:
    account: str
    profile: str
    region: str
    function: str

    def __post_init__(self):
        if not re.fullmatch("[0-9]{12}", self.account or ""):
            raise AwsError("Specify --account with its 12 digits.")
        if not re.fullmatch("[a-zA-Z0-9_.@+-]{1,128}", self.profile or ""):
            raise AwsError("Specify --profile with a named AWS profile.")
        if not re.fullmatch("[a-z]{2}-[a-z]+-[0-9]+", self.region or ""):
            raise AwsError("Specify --region with a commercial AWS region.")
        if not re.fullmatch("[a-zA-Z0-9_-]{1,64}", self.function or ""):
            raise AwsError("Choose a Lambda name of up to 64 letters, digits, _ or -.")

    @property
    def arn(self):
        return f"arn:aws:lambda:{self.region}:{self.account}:function:{self.function}"


@contextmanager
def _client(destination):
    try:
        import boto3
        from botocore.config import Config
        from botocore.exceptions import BotoCoreError, ClientError
    except ImportError:
        raise AwsError(
            "Install the optional boto3 SDK in the Hug environment."
        ) from None
    config = Config(
        ignore_configured_endpoint_urls=True,
        retries={"mode": "standard", "total_max_attempts": 1},
        connect_timeout=5,
        read_timeout=30,
    )
    try:
        session = boto3.Session(
            profile_name=destination.profile, region_name=destination.region
        )
        if destination.region not in session.get_available_regions("lambda"):
            raise AwsError("Check this AWS region and your installed SDK version.")
        with closing(session.client("sts", config=config)) as sts:
            identity = sts.get_caller_identity()
        if identity["Account"] != destination.account:
            raise AwsError("AWS account mismatch. Check --profile and --account.")
        with closing(session.client("lambda", config=config)) as client:
            yield client, identity["Arn"]
    except ClientError as exc:
        # Messages can contain user data, credential-process output or request values.
        code = exc.response.get("Error", {}).get("Code", "")
        if not re.fullmatch("[a-zA-Z0-9]{1,60}", code):
            code = "Error"
        raise AwsError(
            f"AWS {code}. Check permissions and deployment status before replanning."
        ) from None
    except (BotoCoreError, OSError):
        raise AwsError(
            "AWS SDK or connection failure. Check profile, session and deployment status before replanning."
        ) from None


def _unique(items):
    result = dict(items)
    if len(items) != len(result):
        raise ValueError
    return result


def pinned(destination):
    """Discover once through live. Every subsequent call addresses that numbered version."""
    version = None

    def send(event):
        nonlocal version
        if version is None and event.get("action") != "describe":
            raise AwsError("Describe the live function before submitting.")
        result, version = _invoke(destination, event, version)
        return result

    return send


def _invoke(destination, event, version=None):
    """Check the alias before submitting. A concurrent move cannot retarget this call."""
    payload = json.dumps(event, allow_nan=False, separators=(",", ":")).encode()
    if not isinstance(event, dict) or len(payload) > _LIMIT:
        raise AwsError("Expected a JSON object up to 64 KiB.")
    with _client(destination) as (client, _):
        from botocore.exceptions import BotoCoreError, ClientError

        if version is not None:
            live = client.get_alias(FunctionName=destination.arn, Name="live")
            if live.get("FunctionVersion") != version or live.get(
                "RoutingConfig", {}
            ).get("AdditionalVersionWeights"):
                raise AwsError(
                    "Lambda alias changed or split. Reopen the application before submitting."
                )
        try:
            reply = client.invoke(
                FunctionName=destination.arn,
                Qualifier=version or "live",
                InvocationType="RequestResponse",
                Payload=payload,
            )
            with closing(reply["Payload"]) as stream:
                raw = stream.read(_LIMIT + 1)
                if stream.read(1):
                    raise ValueError
            executed = reply.get("ExecutedVersion", "")
            if (
                not re.fullmatch("[1-9][0-9]*", executed)
                or (version is not None and executed != version)
                or len(raw) > _LIMIT
                or reply.get("StatusCode") != 200
                or "FunctionError" in reply
            ):
                raise ValueError
            decoded = json.loads(raw.decode(), object_pairs_hook=_unique)
            # Reject NaN, infinity and numeric overflow anywhere in the result.
            json.dumps(decoded, allow_nan=False)
            if not isinstance(decoded, dict):
                raise TypeError
            return decoded, executed
        except ClientError as exc:
            if (
                400
                <= exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0)
                < 500
            ):
                raise AwsError(
                    "Lambda refused invocation. Check IAM, quota and live alias."
                ) from None
            raise UnknownOutcome(_UNKNOWN) from None
        except (
            BotoCoreError,
            OSError,
            KeyError,
            TypeError,
            ValueError,
            RecursionError,
        ):
            raise UnknownOutcome(_UNKNOWN) from None


def _owned(config, role, description):
    if (
        any(config.get(key) != value for key, value in _SETTINGS.items())
        or config.get("Role") != role
        or config.get("Description") != description
        or config.get("Layers")
        or config.get("Environment", {}).get("Variables")
        or config.get("Environment", {}).get("Error")
        or config.get("VpcConfig", {}).get("VpcId")
        or config.get("FileSystemConfigs")
        or config.get("DeadLetterConfig", {}).get("TargetArn")
        or config.get("DurableConfig")
        or config.get("CapacityProviderConfig")
    ):
        raise AwsError(_DRIFT)


def _snapshot(client, arn):
    try:
        latest = client.get_function_configuration(FunctionName=arn)
    except client.exceptions.ResourceNotFoundException:
        return None
    if client.list_tags(Resource=arn).get("Tags") != _TAG:
        raise AwsError(_DRIFT)
    description = latest.get("Description", "")
    if not re.fullmatch("hug private [A-Za-z][A-Za-z0-9_]{0,127}", description):
        raise AwsError(_DRIFT)
    role = latest["Role"]
    _owned(latest, role, description)
    if (
        latest.get("State") != "Active"
        or latest.get("LastUpdateStatus") != "Successful"
    ):
        raise AwsError(
            "Function unavailable or update unfinished. Check Lambda state before replanning."
        )

    def resources(operation, key):
        for page in client.get_paginator(operation).paginate(FunctionName=arn):
            yield from page.get(key, ())

    if any(resources("list_function_url_configs", "FunctionUrlConfigs")) or any(
        resources("list_event_source_mappings", "EventSourceMappings")
    ):
        raise AwsError("Unexpected URL or event source. Check AWS before proceeding.")
    aliases = list(resources("list_aliases", "Aliases"))
    live = previous = revision = None
    if aliases:
        alias = aliases[0]
        if (
            len(aliases) != 1
            or alias["Name"] != "live"
            or alias.get("RoutingConfig", {}).get("AdditionalVersionWeights")
        ):
            raise AwsError(_DRIFT)
        match = re.fullmatch(
            "hug previous (none|[1-9][0-9]*)", alias.get("Description", "")
        )
        if not match:
            raise AwsError(_DRIFT)
        previous = None if match[1] == "none" else match[1]
        live, revision = alias["FunctionVersion"], alias["RevisionId"]

    versions = {}
    for version in resources("list_versions_by_function", "Versions"):
        _owned(version, role, description)
        number = version["Version"]
        if number != "$LATEST":
            versions[number] = version["CodeSha256"]
    if any(v and v not in versions for v in (live, previous)):
        raise AwsError(_DRIFT)
    qualifiers = [None, *versions]
    if live:
        qualifiers.append("live")
    for qualifier in qualifiers:
        try:
            client.get_policy(
                FunctionName=arn, **({"Qualifier": qualifier} if qualifier else {})
            )
        except client.exceptions.ResourceNotFoundException:
            continue
        raise AwsError(
            "Unexpected Lambda resource policy. Review access before proceeding."
        )
    return {
        "operation": description.removeprefix("hug private "),
        "role": role,
        "revision": latest["RevisionId"],
        "latest_sha256_base64": latest["CodeSha256"],
        "versions_sha256_base64": versions,
        "live": live,
        "previous": previous,
        "alias_revision": revision,
    }


def status(destination):
    with _client(destination) as (client, caller):
        return {
            "destination": asdict(destination),
            "caller": caller,
            "state": _snapshot(client, destination.arn),
        }


def _package(artifact):
    from . import _lambda_package

    result = _lambda_package.inspect(artifact)
    if (
        result["runtime"] != _SETTINGS["Runtime"]
        or [result["architecture"]] != _SETTINGS["Architectures"]
        or result["handler"] != _SETTINGS["Handler"]
        or not re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,127}", result["operation"])
    ):
        raise AwsError("Expected a supported Hug operation and Lambda package.")
    return result


def _hash(artifact):
    return base64.b64encode(hashlib.sha256(artifact).digest()).decode()


def _scope():
    return {
        "settings": _SETTINGS,
        "tags": _TAG,
        "access": "IAM GetAlias on live, InvokeFunction on live and selected numbered versions. No new grants, trigger or public URL. Existing IAM rights apply.",
        "state": "No database, secrets or environment variables provisioned. Review existing role permissions separately.",
        "cost": "Requests and duration. Logs, transfer and app costs depend on account, role and code.",
        "logging": "Lambda defaults. Hug sets no retention. Remove sensitive output before deployment.",
        "retained": "Execution role, logs and app data survive function removal.",
        "limits": "Direct upload 50 MiB, expanded ZIP under 250 MiB. Hug requests and responses up to 64 KiB.",
    }


def _review(client, caller, destination, action, artifact, role, operation):
    if action not in ("deploy", "rollback", "undeploy"):
        raise AwsError("Choose deploy, rollback or undeploy.")
    package = None
    if action == "deploy":
        _check_role(destination, role)
        package = _package(artifact)
        if operation and package["operation"] != operation:
            raise AwsError("Package operation mismatch.")
        operation = package["operation"]
    current = _snapshot(client, destination.arn)
    if current and operation and current["operation"] != operation:
        raise AwsError("This function belongs to a different operation.")
    target = None
    if action == "deploy":
        target = "new"
        change = "create function, publish version and create live alias"
        if current:
            if current["role"] != role:
                raise AwsError("Execution role changed. Review role separately.")
            versions = current["versions_sha256_base64"]
            digest = _hash(artifact)
            if versions.get(current["live"]) == digest:
                target = current["live"]
                change = "unchanged"
            elif digest in versions.values():
                target = next(k for k, value in versions.items() if value == digest)
                change = "select existing version for live"
            else:
                change = "publish version and point live at it"
                if current["latest_sha256_base64"] != digest:
                    change = "update $LATEST, " + change
    elif action == "rollback":
        if not current or not current["previous"]:
            raise AwsError("No previous live version to restore.")
        target = current["previous"]
        change = "move live alias back, retain versions and data"
    else:
        change = (
            "delete function, all versions and live alias permanently"
            if current
            else "unchanged"
        )
    report = {
        "action": action,
        "change": change,
        "destination": asdict(destination),
        "caller": caller,
        "current": current,
        "target_version": target,
        "role": role or (current or {}).get("role"),
        "rollback": "Move live to its previous version. No data restore. Deletion cannot be undone.",
        **_scope(),
        "artifact": package,
    }
    digest = hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()
    return {**report, "approval": digest}


def _check_role(destination, role):
    if not re.fullmatch(
        f"arn:aws:iam::{destination.account}:role/[a-zA-Z0-9_+=,.@/-]+", role or ""
    ):
        raise AwsError(
            "Provide --role with a reviewed same-account Lambda execution role ARN."
        )


def plan(destination, action, artifact=None, role=None, *, operation=None):
    with _client(destination) as (client, caller):
        return _review(client, caller, destination, action, artifact, role, operation)


def _publish(client, destination, report, artifact):
    current = report["current"]
    arn = destination.arn
    digest = _hash(artifact)
    description = "hug private " + report["artifact"]["operation"]
    wait = {"Delay": 1, "MaxAttempts": 45}
    if current is None:
        client.create_function(
            FunctionName=destination.function,
            Code={"ZipFile": artifact},
            Role=report["role"],
            Tags=_TAG,
            Description=description,
            **_SETTINGS,
        )
        client.get_waiter("function_active").wait(FunctionName=arn, WaiterConfig=wait)
    elif current["latest_sha256_base64"] != digest:
        client.update_function_code(
            FunctionName=arn, ZipFile=artifact, RevisionId=current["revision"]
        )
        client.get_waiter("function_updated").wait(FunctionName=arn, WaiterConfig=wait)
    config = client.get_function_configuration(FunctionName=arn)
    _owned(config, report["role"], description)
    if config["CodeSha256"] != digest:
        raise AwsError("Code changed before publication. Recheck status.")
    result = client.publish_version(
        FunctionName=arn, RevisionId=config["RevisionId"], CodeSha256=digest
    )
    return result["Version"]


def apply(destination, approval, action, artifact=None, role=None, *, operation=None):
    """Re-read the deployment and require the exact current plan before any write."""
    with _client(destination) as (client, caller):
        report = _review(client, caller, destination, action, artifact, role, operation)
        if approval != report["approval"]:
            raise AwsError("Plan changed or approval incorrect. Review a fresh plan.")
        if report["change"] == "unchanged":
            return report
        arn = destination.arn
        if action == "undeploy":
            client.delete_function(FunctionName=arn)
            return {"deleted": arn}
        current = report["current"] or {}
        target = report["target_version"]
        if target == "new":
            target = _publish(client, destination, report, artifact)
        client.get_waiter("published_version_active").wait(
            FunctionName=arn,
            Qualifier=target,
            WaiterConfig={"Delay": 1, "MaxAttempts": 45},
        )
        kwargs = {
            "FunctionName": arn,
            "Name": "live",
            "FunctionVersion": target,
            "Description": "hug previous " + (current.get("live") or "none"),
        }
        if current.get("alias_revision"):
            client.update_alias(RevisionId=current["alias_revision"], **kwargs)
        else:
            client.create_alias(**kwargs)
        return {"function": arn, "live": target, "previous": current.get("live")}


def _run(args):
    name = args.function if args.function is not None else "hug-" + args.operation
    artifact = role = None
    if args.command == "deploy":
        from . import _execution, _lambda_package

        no_account = not any(
            x is not None for x in (args.profile, args.account, args.region, args.role)
        )
        if args.build and (not no_account or args.approve is not None):
            raise AwsError(
                "--build is offline. Omit account, role and approval arguments."
            )
        offline = no_account and args.approve is None
        if not offline:
            destination = Destination(args.account, args.profile, args.region, name)
            role = args.role
            _check_role(destination, role)
        artifact = _lambda_package.build(
            _execution.source(args.operation),
            args.operation,
            modules=args.module,
            wheels=args.wheel,
        )
        if offline:
            report = {
                "offline": True,
                "function": name,
                "next": "Review the package. For an AWS plan supply --account --profile --region --role. Account reads require permission.",
                **_scope(),
                "artifact": _package(artifact),
            }
            if args.build:
                fd = os.open(args.build, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as output:
                    output.write(artifact)
                report["zip"] = str(args.build)
            return report
    else:
        destination = Destination(args.account, args.profile, args.region, name)
    if args.command == "status":
        return status(destination)
    if args.approve is not None:
        return apply(
            destination,
            args.approve,
            args.command,
            artifact,
            role,
            operation=args.operation,
        )
    return plan(destination, args.command, artifact, role, operation=args.operation)


class _Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"Pass {option_string} only once.")
        setattr(namespace, self.dest, values)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="hug " + argv[0],
        allow_abbrev=False,
        description="Private AWS Lambda. Review a plan, then repeat with --approve DIGEST for changes.",
    )
    parser.set_defaults(command=argv[0])
    parser.add_argument("operation")
    parser.add_argument("--aws", action="store_true", required=True)
    parser.add_argument(
        "--function", action=_Once, help="Lambda function name (default hug-OPERATION)"
    )
    parser.add_argument("--account", action=_Once)
    parser.add_argument("--profile", action=_Once)
    parser.add_argument("--region", action=_Once)
    if argv[0] != "status":
        approval = parser.add_mutually_exclusive_group()
        approval.add_argument(
            "--plan",
            action="store_true",
            help="Without account options, deploy shows an offline package plan.",
        )
        approval.add_argument(
            "--approve", action=_Once, help="Apply exactly the reviewed plan SHA-256."
        )
    if argv[0] == "deploy":
        parser.add_argument(
            "--role", action=_Once, help="Reviewed existing Lambda execution role ARN"
        )
        parser.add_argument(
            "--module",
            action="append",
            default=[],
            help="Include a trusted local Python file",
        )
        parser.add_argument(
            "--wheel",
            action="append",
            default=[],
            type=Path,
            help="Include a trusted dependency wheel",
        )
        parser.add_argument(
            "--build",
            action=_Once,
            type=Path,
            metavar="ZIP",
            help="Create a new ZIP offline and list its contents",
        )
    try:
        report = _run(parser.parse_args(argv[1:]))
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"hug {argv[0]}: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0
