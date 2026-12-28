# Add a greeting style without changing existing calls

Use an activated [Hug 3 environment](installation.md) and an empty directory.
Save this as `file.py`.

```python
def greet(name: str, excited: bool = False) -> str:
    return f"Hello, {name}" + ("!" if excited else ".")
```

Record the original signature and try both greetings.

```sh
hug inspect greet --json > before.json
hug run greet --help
hug run greet Ada
hug run greet Ada --excited
hug web --html greet
```

Expect `Hello, Ada.` and `Hello, Ada!`. In the browser, enter **Ada**, check
**Excited** and choose **Greet**. You should see the second greeting.
Stop the server with Ctrl+C.

## Change just the function

Replace the contents of the same `file.py`. The new argument is keyword-only.
Its default keeps both earlier greetings intact.

```python
from typing import Literal


def greet(
    name: str,
    excited: bool = False,
    *,
    style: Literal["friendly", "formal"] = "friendly",
) -> str:
    opening = "Good day" if style == "formal" else "Hello"
    return f"{opening}, {name}" + ("!" if excited else ".")
```

```sh
hug review greet --against before.json
hug docs greet
hug run greet --help
hug run greet Ada
hug run greet Ada --excited
hug run greet Ada --excited --style formal
hug run greet Ada --style casual
```

Review reports one added optional input, `--style`, with two choices.
It compares source without running the function. Help shows
`--style {friendly,formal} (default "friendly")`. The first two calls
still work. The third prints `Good day, Ada!`. The last deliberately
fails with `invalid_choice`. A direct Python call such as
`greet("Ada", True)` still works. Python itself doesn't enforce `Literal`.

## Try the updated interfaces

Restart each app after editing. Run one at a time and close the window,
press **q** in the terminal or stop the server with Ctrl+C before continuing.

- Run `hug web --html greet` again. **Style** now defaults to **friendly**.
  With **Ada** and **Excited**, choose **formal** and submit for
  `Good day, Ada!`. Try the same steps in `hug ui greet` or `hug web greet`
  with the matching Flutter wheel.
- Run `hug tui greet` in a Linux terminal. Use Tab to reach **Name**,
  press Enter, type **Ada** and press Enter. Toggle **Excited** with Enter.
  On **Style**, press Enter, Tab to **formal** and press Enter. Tab past
  **Reset Style** to **Greet** and press Enter.
- Run `hug serve greet`. Open `/openapi.json` at the printed address.
  Only `name` is required. In a second terminal, replace the sample URL below
  with the printed address. Expect `"Hello, Ada."` and `"Good day, Ada!"`.

```sh
base=http://127.0.0.1:8000
curl --json '{"name":"Ada"}' "${base%/}/greet"
curl --json '{"name":"Ada","excited":true,"style":"formal"}' "${base%/}/greet"
```

For [MCP](mcp.md), `hug mcp greet --preview` lists the target. To inspect
the actual input schema, launch `hug mcp greet` from a local client with
the SDK installed. Reconnect after the edit and list tools again. The new
`style` enum contains `friendly` and `formal`. Call `greet` with the same
arguments as the JSON requests and check the structured `result` field.
