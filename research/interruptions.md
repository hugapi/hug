# Did my post save after the connection broke?

Two interrupted POSTs returned the same empty HTTP 502 response through
Caddy. **Only the second post was saved.** Retrying it with a fresh form
would have created a duplicate.

## Reproduce locally

Use a Unix virtual environment containing the development wheel, with
Caddy and OpenSSL on PATH. From the project root run the proxy and
interruption trials, then the log, database and shutdown regressions.

```sh
umask 077
hug --protocol
python -IB tools/check_proxy.py
python -IB tools/check_interruption.py
HUG_TEST_INTERRUPTION=1 python -IB -m unittest discover -s tests -p test_interruption.py -v
python -IB -m unittest discover -s tests -p test_drain.py -v
```

The [trial](../tools/check_interruption.py) uses a temporary copy of the
[board](../examples/board/board.py), fictional messages and the
[local HTTPS proxy](../docs/proxy.md). The proxy only listens on IPv4
loopback. The script verifies the imported application's PID before
sending SIGKILL to its own worker. It keeps Caddy running and reopens
the same SQLite file across three worker launches.

## Protocol 25 replay

The frozen Linux x86-64 checkout and installed development wheel came
from `c36c5871c277cc9779b7add02d0cf4aa89a4ac04`. The wheel was
`hug-3.0.0a2-cp311-abi3-linux_x86_64.whl`, SHA-256
`04df2dd4abf6f52b911f4b22c7c1095388c0092145f3e4e4e122e03d069b1f33`.
`hug --protocol` reported `3.0.0-alpha.2+protocol.25`. The run used
CPython 3.12.16, SQLite 3.54.1, Caddy 2.11.9 and OpenSSL 4.0.3.
Each Python command ran under `taskset -c 0-3`. Both scripts passed,
as did all three interruption and four shutdown tests. The opt-in test
repeated the two interrupted submissions in a fresh project.

| Submission | HTTP | Reconciled result |
| --- | --- | --- |
| Initial successful post | 303 | One row remained through both restarts |
| Worker killed while trying to commit | 502 | No row |
| Worker killed after commit, before response | 502 | One row persisted |
| Each old form submitted to the next worker | 403 | Neither reached the writer |
| New post in a fresh session | 303 | One additional row |

The first interruption used SQLite's DELETE journal mode. The trial held
a read transaction open and waited for the rollback journal and a separate
reader process reporting SQLITE_BUSY. That combination put the writer at
the commit lock. For the second interruption a pause in the fixture after
`posts.add` let an independent connection confirm the new row before the
kill. The worker recorded each handler start separately from the database.
There were exactly four starts, including the interrupted calls. No
automatic replay occurred.

Each database check required a successful integrity check and the exact
ordered messages and private emails. New sessions saw escaped messages
without the addresses. Both active and stale socket paths prevented
startup before application import. Only after reaping the child and
checking that the private socket was the same inode did the trial unlink
it. The final graceful shutdown removed its socket normally.

The proxy originally recorded the temporary access header on upstream
errors even though it stripped the header before forwarding. The trial
now deletes the entire request header map from Caddy's default log.
It checks that both POST errors remain and scans worker and proxy logs
for the trial credential, session values, form tokens, email addresses
and tracebacks. This check covers the trial configuration and fixture
values only. Keep secrets out of URLs and review any other logging sinks
separately.

## Access loss, restart and shutdown

The [HTTPS trial](../tools/check_proxy.py) revoked the page grant with the
same worker, session and form still active. The next page load, table
refresh and submission all returned 403. Neither the reader nor the
writer ran during denial. Restoring the grant allowed one deliberate
submission, which returned 303. The grant is a local fixture file.
No external identity service participated.

The board survived a graceful restart on the same socket. Opening its
earlier snapshot in another directory preserved the earlier row,
excluded the later row and accepted a new write. See the
[issue tracker drill](issue-recovery.md) for restoring account decisions.

The [direct shutdown tests](../tests/test_drain.py) used a stalled upload
and a stalled stream in both `hug start` and `hug dev`. Shutdown closed
the connections and cleaned up resources. In `hug start`, an admitted
writer signalled completion after HTTP grace expired and before teardown.
This case checks fixture event order. The interrupted board exercise
above checks actual database commits.

## Before retrying an uncertain write

1. Stop automatic retries and establish whether the original writer has
   finished. If socket ownership is unclear, leave the path alone and
   investigate before starting another writer.
2. Have an authorized operator check the authoritative store privately.
   Match the operation by a stable application identifier if available.
   This board has no idempotency key. Its unique test messages and known
   starting state let the trial count matches exactly. A missing row on
   the first public page or a rejected old session cannot prove absence.
3. If the write committed once, confirm it without sending it again. If
   it definitively failed, review and resubmit once from a fresh session.
   If evidence is ambiguous or duplicated, reconcile with the application
   owner first. Keep private fields out of tickets and logs.

This exercise covers two process interruptions on one host. Other proxies
may report different errors. It does not establish exactly-once execution,
automatic supervisor recovery, WAL behavior, disk failure or host loss.

## Protocol 26 replay

The [numeric correction kit](studio-pair26.md#numeric-correction-kit)
installed the Linux x86-64 wheel at `70157f9e` in a new CPython 3.12
environment. The two proxy scripts, three interruption tests and four
shutdown tests above passed with Caddy 2.11.9 and OpenSSL 4.0.3. The
native Rust server listened on a private Unix socket behind the loopback
proxy. The trial included denial without the test credential, wrong
origin and invalid form token, invalid email before storage, ordinary
restart and snapshot restoration. Both interrupted posts again returned
502. Only the post committed before interruption survived. Old forms
were refused and a new post succeeded. This checks local recovery on
one host with fictional data.
