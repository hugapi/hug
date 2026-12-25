# Typed path parameters in JSON applications

A registered handler can take a required input from a URL segment.
Save this as `app.py` and run `hug dev app.py` in a trusted folder.

```python
import hug


@hug.get("/books/{book_id}")
@hug.post("/books/{book_id}")
def quote(book_id: int, copies: int = 1) -> int:
    return book_id * copies
```

Try these requests at the printed loopback origin. Send JSON with
`Content-Type: application/json`.

| Method | Target | Body | Expected result |
| --- | --- | --- | --- |
| GET | `/books/7?copies=3` | | `21` |
| POST | `/books/7` | `{"copies":3}` | `21` |
| POST | `/books/7` | `{}` | `7` |
| POST | `/books/7` | `{"copies":"3"}` | 400, `invalid_integer` |
| POST | `/books/7` | `{"book_id":7}` | 400, `duplicate_source` |
| GET | `/books/7?book_id=7` | | 400, `duplicate_source` |

A placeholder occupies one whole segment. Supply its value only there,
even if another copy would be identical. Use distinct public names and
required scalar arguments without defaults or nulls. Other GET inputs
come from the query. Other POST inputs come from one JSON object. Even
an operation taking just a path parameter needs `{}` for POST.

## Review the published shape

Run `hug inspect --runtime app.py --openapi`. This command imports the
application. It exports local JSON without invoking handlers, acquiring
request providers or mounting a new route. In the example, each operation
lists `book_id` once as a required integer in `path`. GET lists `copies`
in `query`. POST lists only `copies` in the object schema. Both default
to one copy.

The [installed checks](../tests/test_path_api.py) exercise a member-only
shelf with two captures, typed choices, a nested order and a defaulted
flag. The request must pass the application's permission check even
when the URL and body match the schema. Invalid arguments and duplicate
sources stop before the provider or the handler runs.

Path text is decoded once. A literal `+` stays a plus. Use `%20` for a
space. A decoded slash, backslash, percent sign, control character,
`.` or `..` as a whole segment, malformed encoding or invalid UTF-8
fails validation. A client or proxy may normalize URLs before forwarding.
The checks use a direct HTTP client on loopback.

On Linux x86-64 with CPython 3.12, all six requests above, six path tests
and three existing [OpenAPI checks](../tests/test_openapi.py) passed on
the same installed wheel. SHA-256
`c8e125c8b4b92fe53b58050b786c8c651ab628b5b8be25955a5d4a1a18946194`.
The text tests compare the exported restriction with actual decoded
segments, including C0 and C1 control characters. Invalid literal choices
must prevent export instead of advertising an unreachable value.
