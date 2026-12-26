# Opening a protected form at session capacity

Run the [installed regression](../tests/test_session_limit.py) from the
checkout with a trusted Hug wheel in an isolated environment. It starts
its own temporary loopback application using that interpreter's `hug dev`.
It sends over a thousand local GET requests, so ordinary test runs skip it.

```sh
HUG_TEST_SESSION_LIMIT=1 python -IB -m unittest discover -s tests -p test_session_limit.py -v
```

The sample has a protected standalone form and a protected book page
with an embedded form. For each route the test opens 512 sessions
without reusing cookies and keeps the first cookie. It checks the
following conditions while the route is full.

| Request | Expected response |
| --- | --- |
| Authorized new visit asking for HTML | 503 with a static notice and no new cookie, protected content or replay action |
| Authorized new visit asking for JSON or any type | 503 with an empty body |
| Authorized book form fragment asking for HTML | 503 with an empty body |
| No authorization, even with the first cookie | 403 without the protected title or capacity notice |
| Authorized visit with the first cookie | 200 with the original form and a submission token |

The fixture checks that neither writer ran. Providers and the page builder
can run on GET. A real visit can follow a submission, so the notice advises
checking the outcome before submitting again.

On CPython 3.12.16, Linux x86-64, both HTML cases caught the blank 503
on the earlier wheel, SHA-256
`4d111ffb3d65eeab9370e93009469a65e0635c06229317b026327c47847c470f`.
Both passed on
`77c265f8cd7b47b50720236772c3ab53cb5c23ea3ff3a3e73499290263045bd3`.
The rehearsal covers sequential requests and reuse of existing sessions.
It does not measure throughput or wait for expiry.
