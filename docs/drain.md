# When a client stops sending or reading

A client can send half a JSON body and stop, or request a stream and
leave the connection open without reading it. **Hug gives outstanding
HTTP connections one second to finish when the worker receives its stop
signal.** If connections remain, the worker warns on stderr and closes
them. Check the outcome of any pending write before trying again.

The clock starts on shutdown. It places no time limit on ordinary uploads,
downloads or handlers. Set request and response timeouts at the
[proxy](proxy.md) and bound the time spent waiting for databases and
other services. A [callback deadline](deadlines.md) covers a separate
part of the request.

## What can still finish

| Phase at shutdown | What to expect |
| --- | --- |
| Incomplete JSON upload | An incomplete body cannot invoke the handler. HTTP 100 Continue only means the server is ready to read the body. |
| Awaiting admission | The worker stops admitting callbacks. Hug does not replay requests on a replacement worker. |
| Running Python | Async cancellation is cooperative. A synchronous operation can still finish and commit after the HTTP connection closes. A missing response leaves the outcome unknown. |
| Stalled stream | The producer stops when it observes cancellation or a closed channel. Clients can receive only part of a stream, even after HTTP 200. |
| Releasing resources | The worker waits for running callbacks, including provider cleanup, before exiting application [lifespans](lifespan.md). A forced process stop can interrupt any of these steps. |

## Coordinate the process deadline

- `hug dev` gives an old worker **two seconds total** when stopping or
  reloading. The one-second HTTP window falls inside that budget. A
  blocked callback or slow cleanup can still force the supervisor to
  kill the process. Check durable state on restart.
- A ready Unix `hug start` worker responds to SIGTERM or SIGINT. Its HTTP
  window is bounded, but Python cleanup can take longer. Configure an
  external process deadline that accounts for the application. Wait for
  exit before replacing the worker. A signal during setup can interrupt
  the process before the graceful handlers are active.
- For `hug ui --web`, `hug serve` and `hug profile`, use Ctrl+C to request a
  graceful stop. These standalone commands have no development
  supervisor enforcing a two-second process deadline.

## Reproduce the checks

From the checkout, use a Unix environment containing the matching Hug
build. The tests use disposable files, a private Unix socket and IPv4
loopback. They need no external proxy.

```sh
python -IB -m unittest discover -s tests -p test_drain.py -v
python -IB -m unittest discover -s tests -p test_start.py -v
```

The tests hold back the last byte of a POST after 100 Continue and stop
reading a stream until its producer is waiting. Both worker types must
reach lifespan teardown without the client closing first. Two private
worker checks delay an admitted write and the exit of a nested async
provider past the HTTP deadline. They verify a single commit and
inside-out provider cleanup before teardown. These are local lifecycle
checks. They do not measure proxy behavior or guarantee that arbitrary
application cleanup will complete.
