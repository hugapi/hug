"""Experimental bounded, private collections. No network or file access on import.

The authority owns membership. Only a trusted adapter supplies the subject.
A replica holds one person's local cache and pending operations in SQLite.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from . import store

_LIMIT = 256 * 1024


def _now():
    return datetime.now(UTC).isoformat()


def _dump(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _name(value):
    if type(value) is not str or not value.strip() or len(value.encode()) > 128:
        raise ValueError("Use a nonempty identifier of up to 128 bytes.")
    return value


def _positive(value):
    if type(value) is not int or value < 1:
        raise ValueError("Expected a positive integer.")
    return value


@dataclass
class _Document:
    payload: str


class _Local:
    def __init__(self, path):
        self.db = store.sqlite(path)

    def load(self, key):
        docs = self.db.collection("hug.sync.v1:" + key, _Document)
        rows = docs.snapshots(limit=2).items
        if not rows:
            return None, None
        (item,) = rows
        return item.revision, json.loads(item.record.payload)

    def save(self, key, version, data):
        docs = self.db.collection("hug.sync.v1:" + key, _Document)
        with self.db.transaction():
            rows = docs.snapshots(limit=2).items
            if version is None:
                if rows:
                    return False
                docs.add(_Document(_dump(data)))
            else:
                if len(rows) != 1 or rows[0].revision != version:
                    return False
                docs.update(rows[0].id, version, payload=_dump(data))
        return True


class _Dynamo:
    def __init__(self, client, table):
        self.client, self.table = client, table

    def load(self, key):
        item = self.client.get_item(
            TableName=self.table, Key={"scope": {"S": key}}, ConsistentRead=True
        ).get("Item")
        if item is None:
            return None, None
        return item["generation"]["S"], json.loads(item["payload"]["S"])

    def save(self, key, version, data):
        condition = {
            "ConditionExpression": "attribute_not_exists(#key)",
            "ExpressionAttributeNames": {"#key": "scope"},
        }
        if version is not None:
            condition = {
                "ConditionExpression": "#gen = :prior",
                "ExpressionAttributeNames": {"#gen": "generation"},
                "ExpressionAttributeValues": {":prior": {"S": version}},
            }
        try:
            self.client.put_item(
                TableName=self.table,
                Item={
                    "scope": {"S": key},
                    "generation": {"S": uuid4().hex},
                    "payload": {"S": _dump(data)},
                },
                **condition,
            )
        except self.client.exceptions.ConditionalCheckFailedException:
            return False
        return True


class _Provider:
    def __init__(self, backend):
        self.backend = backend

    def collection(self, name, record):
        return Authority(self.backend, name, record)


def sqlite(path):
    """Bind a private authority to a dedicated SQLite file."""
    return _Provider(_Local(path))


def dynamodb(client, table):
    """Bind an existing server-side low-level client and string key 'scope'."""
    return _Provider(_Dynamo(client, table))


def _codec(name, record):
    codec = store.memory().collection(_name(name), record)
    if (
        codec._references
        or codec._embedded
        or any(k.startswith("_") for k in codec._fields)
    ):
        raise TypeError(
            "Choose a flat record containing only fields shared with every member."
        )
    return codec


def _record(codec, record):
    if type(record) is not codec._record:
        raise TypeError("Expected the bound record type.")
    return codec._object(record)


def _validate(codec, data):
    encoded = _dump(data)
    restored = codec._decode(encoded, json.loads)
    codec._check_payload(None, encoded)
    return restored


def _check_scope(request, name, household, subject, codec):
    if (
        request.get("collection"),
        request.get("household"),
        request.get("subject"),
    ) != (name, household, subject):
        raise PermissionError("Check your account and household.")
    if (
        type(request.get("version")) is not int
        or request.get("version") != 1
        or request.get("schema") != codec._schema
    ):
        raise ValueError("Review the collection version and schema before syncing.")


class Authority:
    """One bounded document per household and collection. No implicit membership."""

    def __init__(self, backend, name, record):
        self._backend, self._name = backend, name
        self._codec = _codec(name, record)

    def _change(self, household, change):
        key = _dump(["v1", self._name, _name(household)])
        for _ in range(6):
            version, data = self._backend.load(key)
            if version is None:
                data = {
                    "members": [],
                    "rows": [],
                    "receipts": {},
                    "schema": self._codec._schema,
                }
            if data["schema"] != self._codec._schema:
                raise ValueError("Migrate this collection explicitly.")
            write, result = change(data)
            if not write:
                return result
            if len(_dump(data)) > _LIMIT:
                raise OverflowError(
                    "Journal capacity reached. Retain receipts and migrate before retrying."
                )
            if self._backend.save(key, version, data):
                return result
        raise TimeoutError("Concurrent changes. Retry the same operation.")

    def set_members(self, household, subjects):
        """Trusted administration only. Never expose as a replica operation."""
        if type(subjects) not in (list, tuple):
            raise TypeError("Provide an explicit list of authorized subjects.")
        members = sorted({_name(subject) for subject in subjects})

        def change(data):
            data["members"] = members
            return True, None

        self._change(household, change)

    def connect(self, subject):
        """Server only. Supply the verified stable subject, never a form value."""
        _name(subject)
        return lambda request: self._dispatch(subject, request)

    def _dispatch(self, subject, request):
        household = _name(request["household"])
        _check_scope(request, self._name, household, subject, self._codec)

        def change(data):
            if subject not in data["members"]:
                raise PermissionError("Check your account and household.")
            rows = data["rows"]
            expected = {"version", "collection", "schema", "household", "subject"}
            if set(request) not in (expected, expected | {"operation"}):
                raise ValueError("Unexpected command.")
            if "operation" not in request:
                return False, {"scope": dict(request), "rows": rows}
            op = request["operation"]
            if type(op) is not dict:
                raise ValueError("Invalid operation.")
            key = _dump([subject, _name(op["token"])])
            prior = data["receipts"].get(key)
            if prior:
                if _dump(prior["operation"]) != _dump(op):
                    raise ValueError("A different edit already used this operation.")
                return False, prior["result"]
            incoming = op["values"]
            if type(incoming) is not dict or not incoming:
                raise ValueError("Provide record fields.")
            if set(op) == {"token", "values"}:
                identifier, revision = len(rows) + 1, 1
                values = incoming
                recorded = _now()
            elif set(op) == {"token", "values", "id", "revision"}:
                identifier, revision = _positive(op["id"]), _positive(op["revision"])
                if (
                    identifier > len(rows)
                    or rows[identifier - 1]["revision"] != revision
                ):
                    result = {"token": op["token"], "state": "conflict"}
                    data["receipts"][key] = {"operation": op, "result": result}
                    return True, result
                current = rows[identifier - 1]
                values = {**current["values"], **incoming}
                recorded = current["recorded"]
                revision += 1
            else:
                raise ValueError("Unknown operation.")
            try:
                _validate(self._codec, values)
            except (TypeError, ValueError):
                result = {"token": op["token"], "state": "failed"}
                data["receipts"][key] = {"operation": op, "result": result}
                return True, result
            row = {
                "id": identifier,
                "revision": revision,
                "values": values,
                "recorded": recorded,
            }
            rows[identifier - 1 : identifier] = [row]
            result = {
                "token": op["token"],
                "state": "confirmed",
                "id": identifier,
                "revision": revision,
            }
            data["receipts"][key] = {"operation": op, "result": result}
            return True, result

        return self._change(household, change)


@dataclass(frozen=True)
class Snapshot:
    id: int
    revision: int
    record: object
    recorded: datetime
    synchronized: datetime


class Replica:
    """A private, durable cache. Explicit exchange only, outside SQLite locks."""

    def __init__(self, path, name, record, *, household, subject):
        self._local = _Local(path)
        self._codec = _codec(name, record)
        self._scope = {
            "version": 1,
            "collection": name,
            "schema": self._codec._schema,
            "household": _name(household),
            "subject": _name(subject),
        }
        self._key = _dump(["replica", name, household, subject])

    def _load(self):
        version, data = self._local.load(self._key)
        if version is None:
            data = {"scope": self._scope, "rows": [], "operations": {}}
        if data["scope"] != self._scope:
            raise ValueError("Migrate this replica explicitly.")
        return version, data

    def _save(self, version, data):
        if not self._local.save(self._key, version, data):
            raise store.Conflict("Local queue changed. Reopen and retry sync.")

    def _queue(self, op):
        version, data = self._load()
        token = uuid4().hex
        data["operations"][token] = {
            "state": "pending",
            "order": len(data["operations"]),
            "operation": {"token": token, **op},
        }
        if (
            len(
                _dump(
                    {**self._scope, "operation": data["operations"][token]["operation"]}
                )
            )
            > 65536
        ):
            raise ValueError("Reduce the edit to fit the 64 KiB transport limit.")
        self._save(version, data)
        return token

    def add(self, record):
        values = _record(self._codec, record)
        _validate(self._codec, values)
        return self._queue({"values": values})

    def update(self, identifier, revision, /, **changes):
        if not changes:
            raise ValueError("Choose fields to correct.")
        for key, value in changes.items():
            self._codec._validate_field(key, value)
        return self._queue(
            {
                "id": _positive(identifier),
                "revision": _positive(revision),
                "values": {k: self._codec._wire(k, v) for k, v in changes.items()},
            }
        )

    def operations(self):
        """Return local drafts and receipts in capture order, including after restart."""
        ops = self._load()[1]["operations"]
        return {k: ops[k] for k in sorted(ops, key=lambda k: ops[k]["order"])}

    def snapshots(self, *, limit=20):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Use a limit of 1 to 100.")
        data = self._load()[1]
        return store.Page(
            [
                Snapshot(
                    r["id"],
                    r["revision"],
                    self._codec._decode(_dump(r["values"]), json.loads),
                    datetime.fromisoformat(r["recorded"]),
                    datetime.fromisoformat(data["synced"]),
                )
                for r in reversed(data["rows"][-limit:])
            ]
        )

    def sync(self, send):
        """Push pending commands in order then pull once. Unknown outcomes stay pending."""
        version, data = self._load()
        for item in sorted(data["operations"].values(), key=lambda i: i["order"]):
            if item["state"] != "pending":
                continue
            result = send(
                {**self._scope, "operation": json.loads(_dump(item["operation"]))}
            )
            if result["state"] not in ("confirmed", "conflict", "failed"):
                raise ValueError("Invalid acknowledgement.")
            if result["state"] == "confirmed":
                item.update(
                    id=_positive(result["id"]), revision=_positive(result["revision"])
                )
            if result.get("token") != item["operation"]["token"]:
                raise ValueError(
                    "Unexpected acknowledgement. Keep the pending operation."
                )
            item["state"] = result["state"]
            self._save(version, data)
            version += 1
        snapshot = send(dict(self._scope))
        if snapshot["scope"] != self._scope:
            raise PermissionError("Refusing another scope's records.")
        rows = snapshot["rows"]
        if type(rows) is not list or len(rows) < len(data["rows"]):
            raise ValueError(
                "Incomplete snapshot. Review the authority before recovery."
            )
        for i, row in enumerate(rows):
            revision = _positive(row["revision"])
            if (
                _positive(row["id"]) != i + 1
                or datetime.fromisoformat(row["recorded"]).utcoffset() is None
            ):
                raise ValueError("Invalid record metadata.")
            if i < len(data["rows"]):
                previous = data["rows"][i]
                if (
                    revision < previous["revision"]
                    or previous["recorded"] != row["recorded"]
                    or (revision == previous["revision"] and row != previous)
                ):
                    raise ValueError(
                        "The authority changed history. Review recovery before syncing."
                    )
            _validate(self._codec, row["values"])
        for item in data["operations"].values():
            if item["state"] == "confirmed" and (
                item["id"] > len(rows)
                or rows[item["id"] - 1]["revision"] < item["revision"]
            ):
                raise ValueError(
                    "Confirmed changes missing from refresh. Check the authority."
                )
        data.update(rows=snapshot["rows"], synced=_now())
        self._save(version, data)
        return self.snapshots()


def replica(path, name, record, *, household, subject):
    return Replica(path, name, record, household=household, subject=subject)


def gateway(collection, *, issuer, client_id, scope):
    """Lambda handler for a trusted JWT-authorized HTTP API v2 POST integration.

    Only API Gateway may invoke the function. It must verify the access token
    and scope. Claims in an arbitrary Lambda event are not authentication.
    """
    if not all(type(x) is str and x.strip() for x in (issuer, client_id, scope)):
        raise ValueError("Pin the issuer, client and required scope.")

    def reply(status, body=None):
        return {
            "statusCode": status,
            "headers": {
                "content-type": "application/json",
                "cache-control": "no-store",
            },
            "body": _dump(body),
        }

    def handler(event, context):
        try:
            ctx = event["requestContext"]
            claims = ctx["authorizer"]["jwt"]["claims"]
            if (
                event["version"] != "2.0"
                or ctx["http"]["method"] != "POST"
                or claims["iss"] != issuer
                or claims["client_id"] != client_id
                or claims["token_use"] != "access"
                or scope not in claims["scope"].split()
            ):
                return reply(403)
            send = collection.connect(claims["sub"])
        except (KeyError, AttributeError, TypeError, ValueError):
            return reply(403)
        try:
            body = event["body"]
            if (
                event.get("isBase64Encoded")
                or type(body) is not str
                or len(body.encode()) > 65536
            ):
                return reply(400)
            command = json.loads(body, object_pairs_hook=store._unique_fields)
            if type(command) is not dict:
                return reply(400)
            return reply(200, send(command))
        except PermissionError:
            return reply(403)
        except (KeyError, TypeError, ValueError, RecursionError, AttributeError):
            return reply(400)
        except Exception:  # noqa: BLE001 - never disclose SDK or storage errors to a client
            # A connection failure may follow a committed write.
            return reply(503)

    return handler
