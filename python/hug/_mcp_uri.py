"""Build and match MCP resource URIs without importing an application or SDK."""

import re
from urllib.parse import quote, unquote

_expression = re.compile(r"\{([^{}]+)\}")


def _key(name):
    key = re.sub(r"[^a-zA-Z0-9_]", "_", name)
    return "_" + key if key[:1].isdigit() else key


def _parts(template):
    path = []
    query = []
    names = {}

    def literal_part(text):
        if not query:
            path.append(text)
            return
        if not text.startswith(("&", "#")) or not any(
            isinstance(p, str) and "?" in p for p in path
        ):
            raise ValueError("Place optional query fields last")
        if "#" in text and "{" in template[template.index("#") :]:
            raise ValueError("Place fragments last")
        query.append(text)

    start = 0
    for item in _expression.finditer(template):
        literal = template[start : item.start()]
        spec = item[1]
        if spec[0] in "+#./;":
            raise ValueError(
                f"RFC 6570 level-3 operators {{{spec[0]}...}} are not supported. "
                "Use {param}, {?param} or {&param}."
            )
        if "," in spec and spec[0] not in "?&":
            raise ValueError("Set expansion syntax like {a,b} is not supported")
        optional = spec.startswith(("?", "&"))
        if query and not optional:
            raise ValueError("Place optional query fields last")
        if literal:
            literal_part(literal)
        for field in spec[1:].split(",") if optional else [spec]:
            raw = field.removesuffix("*")
            key = _key(raw)
            if not key or names.setdefault(key, raw) != raw:
                raise ValueError(
                    f"{names.get(key)!r} and {raw!r} both normalize to {key!r}"
                )
            (query if optional else path).append((key, field.endswith("*")))
        start = item.end()
    if start < len(template):
        literal_part(template[start:])
    if template.count("{") != len(_expression.findall(template)) or template.count(
        "}"
    ) != template.count("{"):
        raise ValueError("Unmatched resource template brace")
    if len(path) + len(query) > 128:
        raise ValueError("Resource template too complex")
    return path, query, names


def _literal(text):
    return quote(text, safe=":/?#!$&()*+,;=@%[]-._~")


def _capture(uri, path):
    # Bound the work even for adjacent, repeated and multi-segment fields.
    remaining = 65536

    def walk(i, pos, values):
        nonlocal remaining
        if i == len(path):
            return values if pos == len(uri) else None
        part = path[i]
        if isinstance(part, str):
            if uri.startswith(part, pos):
                return walk(i + 1, pos + len(part), values)
            encoded = _literal(part)
            if (
                encoded != part
                and re.sub(
                    r"%[0-9a-fA-F]{2}",
                    lambda m: m[0].upper(),
                    uri[pos : pos + len(encoded)],
                )
                == encoded
            ):
                return walk(i + 1, pos + len(encoded), values)
            return None
        key, star = part
        end = len(uri)
        in_query = any(isinstance(p, str) and "?" in p for p in path[:i])
        if in_query and (amp := uri.find("&", pos)) >= 0:
            end = amp
        elif not in_query and not star and (slash := uri.find("/", pos)) >= 0:
            end = slash
        after = path[i + 1] if i + 1 < len(path) else None
        for stop in range(end, pos - int(in_query), -1):
            remaining -= 1
            if remaining < 0:
                raise ValueError("Resource URI match too complex")
            if after is None and stop != len(uri):
                break
            if (
                isinstance(after, str)
                and not uri.startswith(after, stop)
                and uri[stop : stop + 1] != "%"
            ):
                continue
            if (
                i >= 2
                and isinstance(path[i - 1], str)
                and not isinstance(path[i - 2], str)
                and uri[pos:stop].endswith(path[i - 1])
            ):
                continue
            text = unquote(uri[pos:stop], errors="strict")
            if values.get(key, text) != text:
                continue
            if (result := walk(i + 1, stop, {**values, key: text})) is not None:
                return result
        return None

    return walk(0, 0, {})


def address(uri):
    """Decode an address once, so equal spellings of a literal compare equal."""
    return unquote(uri, errors="surrogateescape")


def match(uri, uri_template, *, list_params=()):
    """Return decoded bindings or None. Unknown query fields never become arguments."""
    try:
        path, query, names = _parts(uri_template)
    except ValueError:
        return None
    key = str(uri) if "#" in uri_template else str(uri).partition("#")[0]
    if not query:
        return _capture(key, path)
    _, separator, fixed = "".join(p for p in path if isinstance(p, str)).partition("?")
    if separator:
        literal = fixed.count("&")
        # Literal fields are positional. Only the names within each intervening
        # continuation group can vary in order.
        body, mark, fragment = key.partition("#")
        address, mark_query, parameters = body.partition("?")
        prefix = parameters.split("&", literal + 1)
        body = address + mark_query + "&".join(prefix[: literal + 1])
        tail = "&" + prefix[-1] if len(prefix) > literal + 1 else ""
        tail += mark + fragment
        fields = {}
        allowed = set()
        position = 0
        pair = re.compile(r"&([^=&#]+)=([^&#]*)")
        for part in [*query, ""]:
            if not isinstance(part, str):
                allowed.add(names[part[0]])
                continue
            while tail.startswith("&", position):
                end = position + len(part)
                if (
                    part
                    and tail.startswith(part, position)
                    and tail[end : end + 1] in ("", "&", "#")
                ):
                    break
                item = pair.match(tail, position)
                if (
                    not item
                    or (field := unquote(item[1], errors="strict")) not in allowed
                ):
                    return None
                fields.setdefault(field, []).append(item[2])
                position = item.end()
            if not tail.startswith(part, position):
                return None
            position += len(part)
            allowed.clear()
        if position != len(tail):
            return None
    else:
        body, _, tail = key.partition("?")
        fields = {}
        for field in tail.split("&"):
            name, _, raw = field.partition("=")
            fields.setdefault(unquote(name, errors="strict"), []).append(raw)
    values = _capture(body, path)
    if values is None:
        return None
    for part in query:
        if isinstance(part, str):
            continue
        name, star = part
        if names[name] not in fields:
            continue
        raw = fields[names[name]]
        if star or name in list_params:
            value = [
                unquote(x, errors="strict")
                for x in (raw if star else raw[0].split(",") if raw[0] else [])
            ]
        else:
            value = unquote(raw[0], errors="strict")
        values.setdefault(name, value)
    return values


def _check_parameters(
    path, query, names, parameters, required, extra, *, allow_required_query=False
):
    path_keys = {part[0] for part in path if isinstance(part, tuple)}
    if required and not names:
        raise ValueError("URI template must contain at least one parameter")
    for part in query:
        if (
            isinstance(part, tuple)
            and part[0] in required
            and (not allow_required_query or part[0] in path_keys)
        ):
            raise ValueError(
                f"Query parameters such as {part[0]} must be optional function parameters with default values"
            )
    if not required <= (names.keys() if allow_required_query else path_keys):
        fields = "path or query" if allow_required_query and query else "path"
        raise ValueError(
            f"Required function arguments {sorted(required)} must be a subset of the URI {fields} parameters"
        )
    if extra is None and not names.keys() <= parameters.keys():
        raise ValueError(
            f"URI parameters {sorted(names)} must be a subset of the function arguments"
        )
