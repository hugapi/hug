"""Bounded form decoders for the ASGI and in-process adapters."""

from urllib.parse import parse_qsl


def form(data):
    pairs = parse_qsl(
        data.decode(),
        keep_blank_values=True,
        strict_parsing=True,
        max_num_fields=64,
        errors="strict",
    )
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate form field.")
    return dict(pairs)


def multipart(data, content_type):
    from email.parser import BytesParser
    from email.policy import default

    if len(data) > 65536 or len(content_type) > 256 or not content_type.isprintable():
        raise ValueError("Invalid multipart size.")
    message = BytesParser(policy=default).parsebytes(
        b"Content-Type: " + content_type.encode("ascii") + b"\r\n\r\n" + data
    )
    if message.defects or not message.is_multipart():
        raise ValueError("Invalid multipart message.")
    result = {}
    for item in message.iter_parts():
        key = item.get_param("name", header="content-disposition")
        if (
            item.defects
            or item.is_multipart()
            or item.get_content_disposition() != "form-data"
            or not key
            or key in result
            or len(result) >= 32
            or item.get("Content-Transfer-Encoding")
        ):
            raise ValueError("Invalid multipart field.")
        value = item.get_payload(decode=True)
        result[key] = value if item.get_filename() is not None else value.decode()
    return result


def upload(value, *, context=None):
    """Declare a multipart field mapping as body: hug.input_format.upload."""
    import base64
    import json

    fields = json.loads(value)
    if not isinstance(fields, dict) or len(fields) > 32:
        raise ValueError("Expected multipart fields.")
    return {
        k: base64.b64decode(v["bytes"], validate=True) if isinstance(v, dict) else v
        for k, v in fields.items()
    }


upload.__hug_codec__ = True


def decode(content, pairs, app, method, path):
    import base64
    import json

    media = [v for k, v in pairs if k.lower() == "content-type"]
    if len(media) > 1:
        raise ValueError("Duplicate content type.")
    decoder = (
        vars(app).get("__hug_inputs__", {}).get(media[0].strip().lower())
        if media
        else None
    )
    if decoder:
        from io import BytesIO

        if len(content) > 65536:
            raise ValueError("Invalid body size.")
        data = decoder(BytesIO(content))
        if (
            type(data) is not dict
            or len(data) > 64
            or any(type(k) is not str for k in data)
        ):
            raise ValueError("Expected a mapping of up to 64 public fields.")
        payload = json.dumps(data, allow_nan=False).encode()
        if len(payload) > 65536:
            raise ValueError("Decoded body too large.")
        return payload, [
            (k, v)
            for k, v in pairs
            if k.lower() not in ("content-type", "content-length")
        ] + [("content-type", "application/json")]
    if not media or media[0].partition(";")[0].strip().lower() not in (
        "application/x-www-form-urlencoded",
        "multipart/form-data",
    ):
        return content, pairs
    if len(media) != 1 or len(content) > 65536:
        raise ValueError("Invalid form envelope.")
    if media[0].lower().startswith("multipart/"):
        fields = multipart(content, media[0])
        data = {
            "body": json.dumps(
                {
                    k: {"bytes": base64.b64encode(v).decode()}
                    if type(v) is bytes
                    else v
                    for k, v in fields.items()
                }
            )
        }
    else:
        data = form(content)
        from ._registry import bindings
        from ._signatures import signature
        from .types import smart_boolean

        for entry in bindings(app):
            if entry.kind != method or entry.name != path:
                continue
            for key, p in signature(entry.function).parameters.items():
                if key in data and p.annotation in (int, float, bool):
                    try:
                        data[key] = (
                            smart_boolean if p.annotation is bool else p.annotation
                        )(data[key])
                    except (KeyError, ValueError):
                        raise ValueError("Invalid form value.") from None
            break
    return json.dumps(data, allow_nan=False).encode(), [
        (k, v) for k, v in pairs if k.lower() not in ("content-type", "content-length")
    ] + [("content-type", "application/json")]
