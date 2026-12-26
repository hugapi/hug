# New visitors and session retention

The [reload control](reload_retention.md) showed private memory growth
when one board worker served repeated GETs without cookies. We kept
one worker alive per run for 512 sequential reads. We used the
[board](../examples/board/board.py) with 25 synthetic posts, the
[Jinja journal](../examples/blog/blog.py) and a simple component page.

```python
import hug


@hug.page("/")
def home():
    return hug.column(hug.text("Hello"))
```

**On 70157f9e, even the Hello page refused a new visitor after 512
distinct sessions.** Both it and the board returned an empty HTTP 503
after five seconds without requests. The first visitor could still read
the page with the original cookie. A new visitor succeeded after a clean
restart. The journal issued no cookies, so both journal runs were
equivalent independent controls.

| Page and cookie handling | Distinct cookies in 512 reads | Fresh visitor | Original visitor | Fresh after restart | CPU, s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Board, reuse | 1 | 200 | 200 | 200 | 0.260 |
| Board, discard | 512 | 503 | 200 | 200 | 0.253 |
| Journal, reuse if issued | 0 | 200 | — | 200 | 1.243 |
| Journal, discard | 0 | 200 | — | 200 | 1.153 |
| Hello, reuse | 1 | 200 | 200 | 200 | 0.074 |
| Hello, discard | 512 | 503 | 200 | 200 | 0.070 |

Worker private clean plus dirty pages in KiB from Linux `smaps_rollup`

| Page and cookie handling | Read 1 | 100 | 256 | 384 | 512 | 5 s later | Change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Board, reuse | 11,324 | 11,568 | 11,588 | 11,588 | 11,588 | 11,588 | +264 |
| Board, discard | 11,400 | 11,740 | 11,988 | 12,164 | 12,364 | 12,364 | +964 |
| Journal, reuse if issued | 17,800 | 18,064 | 18,272 | 18,296 | 18,312 | 18,312 | +512 |
| Journal, discard | 17,804 | 18,072 | 18,276 | 18,300 | 18,316 | 18,316 | +512 |
| Hello, reuse | 10,608 | 10,776 | 10,784 | 10,788 | 10,788 | 10,788 | +180 |
| Hello, discard | 10,612 | 10,812 | 10,896 | 10,948 | 11,008 | 11,008 | +396 |

The differences in board and Hello growth are consistent with
[retaining separate sessions](../crates/hug-python/src/web.rs). Both
journal runs also grew despite zero cookies. These process totals cannot
identify the size of one session. The session lifetime was 30 minutes.
We verified recovery after restart only. Restart discards in-memory state
and would interrupt active users.

## Follow-up on desktop72

Repeating Hello with the updated wheel issued **zero cookies in both
runs**. After the same 512 reads and five seconds without requests,
a fresh visitor received 200 in each run. Worker private memory grew
112 KiB each time, from 10,612 to 10,724 KiB and from 10,608 to 10,720 KiB.
The restart checks passed. The [follow-up samples](results/linux-display-sessions-desktop72.json.gz)
use wheel SHA-256 `4d111ffb3d65eeab9370e93009469a65e0635c06229317b026327c47847c470f`.
This follow-up covers only the display page.

## Scope and reproduction

The [driver](page_sessions.py) starts each installed `hug dev app.py`
on loopback in a disposable directory. Reuse sends the first cookie
on subsequent reads if the page issued one. Discard omits the cookie,
saving the first only for the returning visitor check. Every GET opens
a fresh connection. Check the journal heading and three articles,
Hello text without a form, or board controls and latest 20 public messages
including the private-email exclusion. Check unchanged persisted records
after restart. Send just one fresh visitor probe after 512 reads and
the quiet interval, then one returning visitor probe where applicable.
No form submissions. The archived reports exclude cookies and response bodies.

CPU includes supervisor and worker startup through shutdown, five quiet
seconds and the visitor probes, excluding the client, database seeding
and restart. One run per condition on a shared Linux machine does not
establish throughput, peak memory or a leak.

Install the same Linux wheel at `70157f9e` as the [reload trial](reload_retention.md),
with Jinja2 3.1.6 and MarkupSafe 3.0.4. The host, CPU masks, Btrfs and
CPython 3.12.16 match that trial. Adjust affinity as needed.

```sh
mkdir -p target/reload-tmp
export TMPDIR="$PWD/target/reload-tmp"
taskset -c 4,5,20,21 python -IB benchmarks/page_sessions.py pages.json.gz
taskset -c 4,5,20,21 python -IB benchmarks/page_sessions.py --display-only display.json.gz
python -IB -m unittest discover -s benchmarks -p test_page_sessions.py
```

Repeat the display command in the second environment with a separate output
path. The offline test checks the [board and journal](results/linux-page-sessions-70157f9e.json.gz)
and [Hello](results/linux-display-sessions-70157f9e.json.gz) reports and the
follow-up for stable process identity, quiet interval, cookie counts,
boundary response and restart.

## HTTP payloads on desktop73

**Hello's HTML shrank by 16,382 bytes (66.8%).** The script element
accounted for 16,344 bytes, with the rest due to surrounding markup.
The whole HTTP response shrank by 16,621 bytes (66.1%), including
changes in CSP and cookie headers. The Jinja journal remained script-free.

| Request | 70157f9e HTTP bytes | desktop73 HTTP bytes | 70157f9e HTML bytes | desktop73 HTML bytes |
| --- | ---: | ---: | ---: | ---: |
| Hello | 25,130 | 8,509 | 24,539 | 8,157 |
| Journal | 4,815 | 4,815 | 4,496 | 4,496 |
| Table alone | 27,062 | 27,062 | 26,471 | 26,471 |
| Table refresh | 2,265 | 2,265 | 1,970 | 1,970 |

The [earlier](results/linux-page-payload-70157f9e.json) and
[later](results/linux-page-payload-desktop73.json) samples are individual
GETs on loopback. Count the HTTP/1.1 status line, headers, separator and
uncompressed body. Check Content-Length and count script elements including
tags. Exclude TCP framing and subsequent asset requests. The later wheel
SHA-256 is `b0c77e812d35b08b0724702d9d6058b6ecda51c790422ee3d054249139b01fbe`.

For a read-only table, the driver keeps the board reader and replaces
the page body with `hug.table(recent_posts, columns=["created", "text"],
page_size=20, refresh_every=30)`. Both builds sent a cookie and a script
on each full table page. Both also returned correct first and older
fragments without any cookies, 20 and five public rows respectively.
[The client](../crates/hug-render/src/components.js) takes a scope token
from a form when available. Table refresh and pagination still benefit
from scripts.

## Table-only follow-up on desktop74

[The third build](results/linux-page-payload-desktop74.json) returned
both full table pages **without a cookie**. Their HTML and script sizes
were unchanged. HTTP response size fell by 133 bytes per document to
26,929 and 25,933 bytes respectively. Both fragments had unchanged
sizes, remained cookie-free and returned the expected public rows.
The wheel SHA-256 is
`77c265f8cd7b47b50720236772c3ab53cb5c23ea3ff3a3e73499290263045bd3`.

This public fixture checks page and fragment responses. It does not run
a browser timer or cover account changes, stale forms or shared pages
with both readers and writers.

Run the first command in each environment with a distinct output path.
The second command checks the installed desktop74 wheel and archives.

```sh
python -IB benchmarks/page_sessions.py --payload bytes.json
HUG_TEST_PAGE_PAYLOAD=1 python -IB -m unittest discover -s benchmarks -p test_page_sessions.py
```

## Paired session-cap check on desktop75

**Both read-only page types stayed available for a new visitor after
512 independent GETs.** Neither issued cookies. Repeating the frozen
70157f9e build reproduced the earlier Hello refusal and also produced
HTTP 503 with a table alone. Where the old build issued cookies, the
returning visitor received HTTP 200. Every restart check passed.

Each cell gives reuse first and discard second. Memory is the change
in private worker KiB between the first read and the end of the five-second
quiet period. Rows follow the order of the trials.

| Build and page | Distinct cookies | Fresh HTTP status | Private KiB change | Total CPU, s |
| --- | ---: | ---: | ---: | ---: |
| [70157f9e table](results/linux-cap-table-70157f9e.json.gz) | 1 / 512 | 200 / 503 | +220 / +492 | 0.253 / 0.263 |
| [desktop75 table](results/linux-cap-table-desktop75.json.gz) | 0 / 0 | 200 / 200 | +256 / +244 | 0.243 / 0.238 |
| [desktop75 Hello](results/linux-cap-display-desktop75.json.gz) | 0 / 0 | 200 / 200 | +96 / +96 | 0.055 / 0.056 |
| [70157f9e Hello](results/linux-cap-display-70157f9e.json.gz) | 1 / 512 | 200 / 503 | +180 / +392 | 0.055 / 0.060 |

The table-only fixture uses the same 25 seeded posts as the board.
Every successful document contains the newest 20 messages in order,
with private email excluded. The database digest matched after restart.
The desktop75 table reuse run grew 36 KiB more than its control despite
avoiding session allocation. These single pairs demonstrate a change in
availability, with insufficient evidence for CPU or memory guarantees.

Use separate environments with the same host and interpreter as above.
The updated wheel SHA-256 is
`dfa19259654bacb0b74f9310e6e470747812b47d598c5439189bff80ff139c8e`.

```sh
taskset -c 4,5,20,21 before/bin/python -IB benchmarks/page_sessions.py --table-only table-old.json.gz
taskset -c 4,5,20,21 after/bin/python -IB benchmarks/page_sessions.py --table-only table-new.json.gz
taskset -c 4,5,20,21 after/bin/python -IB benchmarks/page_sessions.py --display-only hello-new.json.gz
taskset -c 4,5,20,21 before/bin/python -IB benchmarks/page_sessions.py --display-only hello-old.json.gz
```
