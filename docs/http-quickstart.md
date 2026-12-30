# Start an HTTP API

Save this as `demo.py` and run `hug serve demo.py --port 8000`.
Hug listens on loopback. Omit the port for an
available port. Open the printed URL for the interactive documentation.
If a file has no HTTP registrations, Hug can infer POST routes from its
public functions. Review them with `--preview` or require registrations
with `--explicit`.

```python
import hug

@hug.get("/hello/{team}")
def hello(team, name):
    return f"Hello {name} from {team}"

@hug.post(examples="name=Ada&count=2")
def echo(name, count: int = 1):
    return name * count
```

Try `/hello/hug?name=Ada` or POST `{"name":"Ada"}` to `/echo`.
Required public HTTP arguments without annotations default to text.
Use annotations for numbers and structured inputs. On POST, PUT and PATCH, a bare
`body` receives the whole JSON value, form fields or multipart mapping.
`request` supplies request metadata. Return `hug.Response(data, status=201)` to set a status dynamically. Hug reserves untyped `hug_*` and
`api_version` arguments for directives. Use a provider for identity.
Ordinary names such as `user` and `session` are public inputs. Documentation examples
do not alter binding. Use `request_examples=` for nested JSON documents.
Supply each argument once. Conflicting path, query and body values,
repeated scalars and undeclared fields are rejected.

Return bytes directly for a binary response. Annotate the return as
`bytes` to document it. Decode text explicitly if it belongs in JSON.
To reuse a calculation, call a shared function and return its result.
Returning a function object never dispatches a second request.

A command with one positional list accepts both `add 1 2 3` and
`add --numbers 1 --numbers 2 --numbers 3`. Keyword-only lists and
commands with multiple inputs use named options.

For direct calls, `hug.use.HTTP(url, timeout=5).get("items", timeout=(1, 3))`
sets connect and read timeouts for one request. Each limit is in seconds,
above zero and at most 300. For POST, PUT and PATCH requests, use
`query_params={"page": 2}` to put specific parameters in the URL. Other fields
stay in the JSON body. Avoid sending secrets in URLs. Local calls accept
the timeout options for interchangeability and run synchronously without a
network deadline. Pass `fields={"timeout": 1}` to send an application field
named `timeout`.

## Test requests without a server

```python
import demo
import hug

with hug.TestClient(demo) as client:
    assert client.get("/hello/team", params={"name": "Ada"}).data == "Hello Ada from team"
    assert client.post("/echo", json={"name": "Ada", "count": 2}).data == "AdaAda"
```

For a modular API, register functions on a group and call `hug.mount(app)`.
A decorator such as `@app.get()` derives the path from the function name.
With `hug.Group(docs=False)` the mounted group publishes no documentation.
With `hug.Group(root="swagger", not_found=None)` only the home page
provides automatic Swagger navigation. An explicit GET route takes precedence.

Continue with [HTTP inputs](http-inputs.md), [responses](http-responses.md),
[documentation settings](application-openapi.md) or [managed calls](managed.md).
