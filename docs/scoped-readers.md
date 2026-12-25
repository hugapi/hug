# Read rows for the current account

Use a required `_actor` parameter when each account should see its own
rows. On a protected component page Hug passes the account returned by
the page's [identity provider](providers.md) into that reader. The
application decides which records the account may read.

This example expects `auth.py` to define a synchronous
`identify(request) -> str` that checks the request, returns a verified
account name and raises `PermissionError` on denial. The tasks are
fictional.

```python
import hug
from auth import identify

tasks = {
    "Ada": ["Plan workshop", "Reserve room"],
    "Lin": ["Edit invitation"],
}


def mine(*, _actor: str):
    if _actor not in tasks:
        raise PermissionError
    return [{"title": title} for title in tasks[_actor]]


@hug.page("/tasks", provide={"_actor": identify})
def home(*, _actor):
    return hug.table(mine, columns=["title"], page_size=1)
```

In ordinary Python, `mine(_actor="Lin")` returns only the invitation.
In the browser the account comes from the provider. A query parameter
named `_actor` is rejected. A session cookie, table name or client-supplied
account header cannot stand in for the provider.

## Choose the reader signature

* For small collections, return a list or tuple. Hug slices the authorized
  rows for the requested page.
* For larger collections, accept `cursor` and `limit` by keyword and return
  a `hug.Page` containing at most `limit` rows. Sync and async readers use
  the same contract. Scope the query to `_actor` before applying pagination.
  Treat cursors as untrusted. Verify that a cursor is valid for the
  current account, ordering and filters before fetching its page.
* Use a required keyword-capable parameter named `_actor`. A default
  value, positional-only argument or variadic parameter named `_actor`
  is invalid. Use a fresh wrapper if an existing reader already binds
  an account as a default. A plain `**kwargs` receives no identity.
* A reader without `_actor` can still serve [shared rows](guarded-readers.md).
  Choose that shape only when all authorized viewers may see the result.

## Check access after the first render

A reader requiring `_actor` on a page without an identity provider
returns HTTP 403 before the reader runs. The provider runs again for
each page request, including enhanced table refreshes and pagination.
Hug binds the account to the current request. A cached reader description
does not store the account or its rows.

When testing, open the page as two accounts, then change accounts in
the same browser and revisit an earlier page link. Verify that each
request shows only the current account's records or denies access.
Also revoke access before refreshing. The reader should receive no
call if the provider denies the request.
