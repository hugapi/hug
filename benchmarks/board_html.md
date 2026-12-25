# A protected board over HTML

**Proposed workload, no measurements.** How long does a member wait for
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
  before timing. Configure test cookie jars to accept loopback IP cookies.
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
