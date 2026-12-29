import hashlib
import json
from typing import get_args, get_origin, is_typeddict
from urllib.parse import urlsplit

import graphql as g
import httpx

from hug.use import Response, bind_contract


class GraphQLError(Exception):
    def __init__(self, result):
        self.data = result.get("data")
        self.errors = result["errors"]
        super().__init__("GraphQL operation failed")


def selection(hint):
    if get_origin(hint) is list:
        hint = get_args(hint)[0]
    if is_typeddict(hint):
        return (
            "{"
            + " ".join(k + selection(v) for k, v in hint.__annotations__.items())
            + "}"
        )
    return ""


def unsupported(t):
    raise TypeError(f"Use a scalar, list or TypedDict input instead of {t!r}")


class GraphQL:
    def __init__(
        self,
        url: str,
        *,
        interface,
        headers=None,
        mutations=(),
        version=None,
        timeout=10,
    ):
        address = urlsplit(url)
        if (
            address.scheme not in ("http", "https")
            or not address.hostname
            or address.username is not None
            or address.query
            or address.fragment
        ):
            raise ValueError(
                "Choose HTTP(S) without embedded credentials, query or fragment"
            )
        if type(timeout) not in (int, float) or not 0 < timeout <= 300:
            raise ValueError("Choose a timeout up to 300 seconds")
        self.url, self.headers, self.timeout = url, headers, timeout
        self.mutations = set(mutations)
        self.version = version
        operations = bind_contract(self, interface, self.send)
        if not self.mutations <= operations:
            raise ValueError("Declare mutations by their bound operation names")

    def request(self, document: str, variables=None):
        with httpx.stream(
            "POST",
            self.url,
            headers=self.headers,
            timeout=self.timeout,
            follow_redirects=False,
            trust_env=False,
            json={
                "query": document,
                "variables": variables or {},
                "extensions": {"schema": self.version},
            },
        ) as response:
            if response.status_code not in (200, 400):
                response.raise_for_status()
            raw = bytearray()
            for chunk in response.iter_bytes(65536):
                if len(raw) + len(chunk) > 16 * 1024 * 1024:
                    raise ValueError("GraphQL response exceeds 16 MiB")
                raw.extend(chunk)
            result = json.loads(raw)
            if isinstance(result, dict) and result.get("errors"):
                raise GraphQLError(result)
            response.raise_for_status()
            if not isinstance(result, dict) or not isinstance(result.get("data"), dict):
                raise TypeError(
                    "Invalid GraphQL response. Check effects before retrying."
                )
            return result["data"]

    def send(self, op, values):
        def scalar(t):
            if get_origin(t) is list:
                return "[" + scalar(get_args(t)[0]) + "]!"
            if is_typeddict(t):
                return t.__name__ + "Input!"
            return {int: "Int!", str: "String!", bool: "Boolean!", float: "Float!"}.get(
                t
            ) or unsupported(t)

        kind = "mutation" if op.name in self.mutations else "query"
        params = ", ".join(
            f"${k}:{scalar(op.sig.parameters[k].annotation)}" for k in values
        )
        args = ", ".join(f"{k}:${k}" for k in values)
        doc = (
            f"{kind}"
            + (f"({params})" if params else "")
            + "{"
            + op.name
            + (f"({args})" if args else "")
            + selection(op.sig.return_annotation)
            + "}"
        )
        data = self.request(doc, values)
        if op.name not in data:
            raise ValueError("Missing operation result. Check effects before retrying.")
        return Response(data[op.name], 200, {})


def revision(schema):
    return hashlib.sha256(
        g.print_schema(g.lexicographic_sort_schema(schema)).encode()
    ).hexdigest()
