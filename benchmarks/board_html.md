# A protected board over HTML

How long does a member wait for
a complete page of messages? Compare Hug with FastAPI, Uvicorn and Jinja2.
This extends the [JSON comparison](board.md) with a conventional
server-rendered form, session and table. It measures the whole HTTP
request, including shared Hug storage.

## Match the applications

- Start each candidate with a copy of the same 203-row SQLite fixture.
  Use the [board](../examples/board/board.py) reader and writer, 20 rows
  per page, UTC timestamps and public columns Created and Text.
- Protect the example with the same Python membership check in a Hug
  `_actor` provider and FastAPI dependency. Generate disposable bearer
  tokens for two members and a nonmember. Members share all public posts.
  Authorize every page, fragment, submission and redirect destination.
- Use cached, autoescaped Jinja templates. Match labelled controls,
  pagination, feedback, inline CSS, enhancement script and nonce policy.
  Record response sizes and hash templates and assets.
- Establish one independent, actor-bound server session per client slot
  before timing. Pass each session cookie explicitly for loopback requests.
  Match origin, form identity and CSRF checks.

## Require parity first

On a disposable database, require 403 with no rows on full and fragment
GETs for missing, unauthorized and revoked credentials. Test revocation
with a valid cookie. Reject a foreign origin, another session's token
and an actor switch with the old token on POST. Check invalid email and
blank text together for field errors. Verify zero writes in every denial.

Submit literal HTML. Require a 303, follow it once and verify escaped
text, cleared message, retained email only on the writer's first response
and exactly one persisted row after restart. Check focus and keyboard
behavior in a browser before comparing HTTP timings.

## Time each operation separately

1. **Full GET.** Walk all 11 pages through Older links. Cycle precomputed
   cursors under load. Check every response for status, HTML, form,
   token, ordered cells, continuation and absence of fixture emails using
   the independent [row oracle](board.py). Verify the database digest.
2. **Table refresh.** Repeat those row and cursor checks on the fragment.
   Reject a full document or form.
3. **Write and redirect.** Schedule POST and GET together with one pending
   operation per session. Use unique messages, verify feedback and compare
   the exact committed set after the run. Other writers can change the
   newest page before the GET. Report duplicates and uncertain outcomes.
   Never retry a timeout.

Follow the [HTTP protocol](http.md) for fixed rates, alternating pairs,
equal resource limits, errors and recovery. Pin Jinja2, MarkupSafe and
the form decoder too. Require identical starting row counts after write
warmup. Record scheduled time through body completion and separately
through verification. Check client headroom by replaying synthetic
responses. Exclude browser rendering. Keep credentials and bodies out of
reports.

## Reproduce on Linux

Use a fresh CPython 3.12 virtual environment. Build the Hug wheel from
the same checkout as the driver so embedded CSS and JavaScript match
the FastAPI template. The optional [dependencies](html-requirements.txt)
are specific to this comparison. Running the command with no options
checks both implementations without a browser or measurements.

```sh
python -m pip install --only-binary=:all: -r benchmarks/html-requirements.txt wheelhouse/hug-*.whl
python -m playwright install --only-shell chromium
python -IB benchmarks/board_html.py
HUG_TEST_HTML_BENCHMARK=1 python -IB -m unittest discover -s tests -p test_board_html.py
```

The short test exercises the driver and its failure checks. To collect
results, use independent CPU sets on a quiet host. Replace these Linux
CPU IDs with ones suitable for your hardware. Save the checkout revision
and wheel digest alongside the reports.

```sh
for mode in full fragment write
do
    taskset -c 8-11 python -IB benchmarks/board_html.py --browser \
        --server-cpus 12 13 14 15 --measure "$mode" --rate 50 \
        --connections 8 --repeat 5 --warmup 10 --seconds 60 > "$mode.json"
done
python -IB benchmarks/summarize_html.py full.json fragment.json write.json
```

The same Python membership function reads a temporary membership file
on each request. Both applications use one serving worker, independent
opaque session cookies, the same board storage and a browser preflight
with scripts disabled. The control uses its own session, CSRF and field
checks for this workload. It is a local benchmark fixture with disposable
data. It does not implement every Hug policy.

Each timed phase follows a warmup. A write warmup must confirm every
commit before the driver removes just the synthetic warmup rows and
verifies the original seed. The process stays warm. New sessions handle
the timed writes. A failed response retires its writer slot and later
tickets on that slot count as unsent. Reconcile uncertainty after shutdown.

`body_total` measures scheduled time through receiving the last byte.
`total` also includes the Python verifier. Each read phase has a separate
replay process with synthetic responses at twice the offered rate.
Treat dropped tickets, failed verification or an incomplete replay as a
failed comparison. Writes have no equivalent replay calibration. Reports
record resident memory at phase endpoints. These samples do not measure
peak memory. Even valid fixed-rate trials cannot establish maximum capacity.
