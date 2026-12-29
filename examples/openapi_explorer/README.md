# Inspect a local OpenAPI document

Use a fresh directory and the Hug development wheel. The terminal needs
Python with curses. The desktop needs the matching Hug Flutter package.
From the repository root, copy the example and the document you choose.

```sh
demo=$(mktemp -d)
cp examples/openapi_explorer/app.py "$demo/"
cp /path/to/your/document.json "$demo/openapi.json"
```

For the fictional inventory, replace the last command with this offline
export. Runtime inspection imports trusted Python.

```sh
(cd examples/inventory && hug inspect --runtime app.py --openapi) > "$demo/openapi.json"
```

Run either command in an interactive shell.

```sh
(cd "$demo" && hug tui app.py)
(cd "$demo" && hug ui app.py)
```

Choose **Operation** under **Inspect**, select **PUT /items/{sku}** and
choose **Inspect offline**. Tab moves between controls and Enter selects.
Use the arrows to move through choices. In the terminal, use Page Down
to read the result and Ctrl+U to clear an edit. Restart to load a changed
file. No server is needed for inspection.

## Send one request

Start the fictional service in another shell from the repository root
with `(cd examples/inventory && hug dev app.py)`. In **Send**, select
**PUT /items/{sku}** independently and enter the printed port number.
The only destination is HTTP on 127.0.0.1 at the port you choose.

Enter `{"sku":9}` in **Path And Query**, enter `{"stock":8}` in **Json Body**
and enable **Send Demo Bearer**. Choose **Send to loopback**. Cancel first,
then repeat and confirm. Type `yes` in the terminal. Expect HTTP 201 with
only the SKU and stock. In the terminal press End to see the response.
Choose **GET /items/{sku}**, clear the body and send again for HTTP 200.
Turn off the demo bearer to try a denial (403).

Only target a disposable service you control. Any operation can have
effects. Check uncertain outcomes before sending again. Keep this example
local to your desktop or terminal. Publishing its page would allow other
people to issue requests from your machine.

## Prototype scope

The example builds Hug form choices from a local OpenAPI 3 JSON snapshot
(up to 1 MiB, 1–32 inline operations). It ignores server declarations
and leaves all references as text. It supports simple path templates,
scalar query values, JSON bodies and one fictional bearer value. Keys
outside path templates become query parameters. The service validates
the request. No cookies, environment proxies, redirects or retries are
used. Inspection shows up to 16,384 characters per operation. Responses
show the status and up to 8 KiB as text. The socket timeout is three
seconds per blocking operation. Use fictional data only.
