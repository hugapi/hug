# Receive files and raw request bodies

Use a multipart request when a form sends files and text together. The
native listener (`hug serve app.py`), ASGI and `hug.TestClient` use the
same request parser. Save this example as `app.py`.

```python
import hug

app = hug.Group()


@app.post("/receipts", max_body_size=2 * 1024 * 1024)
def receipts(label: str, scans: list[hug.UploadFile]) -> int:
    return sum(scan.size for scan in scans)


@app.post("/payload", max_body_size=8192)
def payload(body: bytes) -> int:
    return len(body)


hug.mount(app)
```

Send each file with the same `scans` name. For example, set `base` to
the printed server URL and run the following command with two local files.

```sh
curl -F label=travel -F scans=@train.pdf -F scans=@taxi.pdf "$base/receipts"
```

Use `scan: hug.UploadFile` for one required file or
`scan: hug.UploadFile | None = None` for an optional file. File names and
declared content types come from the sender. Validate the content before
using it. Choose storage paths in your application.

Each upload exposes `filename`, `content_type` (possibly `None`), `size`
in bytes and a seekable binary `file` positioned at the start. Use
`scan.read(4096)` or `scan.seek(0)` for synchronous access. Files larger
than 32 KiB use temporary disk storage. The framework closes the files on
return or failure, including cancellation once the running callback exits.
Copy any data that needs to survive the request before returning.

## Set a request budget

POST, PUT and PATCH routes default to 65,536 bytes. Set `max_body_size` to
a positive byte count up to 64 MiB. The limit covers the complete body,
including multipart headers and separators. An oversized body returns 413.
The host buffers the bounded request before parsing and spooling, so plan
for concurrent uploads when increasing the limit. The ASGI bridge also
allows ten seconds to receive the whole body by default. For larger uploads
set `Application(..., body_timeout=60)` or choose a deadline appropriate
to the slowest expected transfer. Timeouts return 408.

A multipart request can contain up to 32 parts. Repeated values preserve
arrival order for list parameters. Duplicate scalar fields, invalid UTF-8
text and undeclared fields return 400. A scalar form without files can
send up to 64 URL-encoded fields. Path parameters and explicit query,
header and cookie inputs retain their own locations.

Use `body: bytes` to receive the exact bytes, including when a webhook
declares JSON. Other public inputs must come from the path, query,
headers or cookies. The handler owns payload verification and decoding.
OpenAPI describes the byte body as `application/octet-stream` and typed
file operations as `multipart/form-data`.

For existing handlers, `body: hug.input_format.upload` receives a mapping
of unique field names to bytes or text. This form materializes every file
in memory. See [migration guidance](hug2.md) for the legacy HTTP mode.

## Consume a request incrementally on ASGI

Use a separate exact protocol path for an async byte consumer. For example,
given an application-owned `authorize(scope)` coroutine and staging store,

```python
from hug.asgi import Application, StreamingUpload

async def consume(chunks):
    async with store.stage() as draft:
        async for chunk in chunks:
            await draft.write(chunk)
        await draft.commit()

upload = StreamingUpload(consume, authorize=authorize, max_body_size=8_000_000, timeout=30)
api = Application(app, host="testserver", protocols={"/ingest": upload})
```

Only POST is accepted. Authorization must return exactly `True` before the
first read. The adapter awaits demand for each chunk. Exhaust the iterator
and return `None` for 204. The deadline covers authorization and processing.
Discard staged data on interruption, timeout or an over-limit chunk.
A disconnect may happen after a write. Check the outcome before retrying.
This ASGI protocol has its own authorization and limits. It does not run
route providers, parse multipart data or appear in the generated API.
