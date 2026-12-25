# Protect a page with two shared tables

Suppose team members may read open tasks and recent activity, but only
editors may save a task. Make those two decisions separately. A request
provider checks team membership. The action checks permission to write.

The following page expects a verified identity provider in `auth.py`
and three application functions in `tasks.py`.

```python
import hug
from auth import identify
from tasks import open_tasks, recent_tasks, save


@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    editor = hug.form(save, button="Save task", clear_on_success=["text"])
    return hug.column(
        editor,
        hug.table(open_tasks, columns=["text"], page_size=1, refresh_on=editor.success),
        hug.table(recent_tasks, columns=["text"], page_size=1, refresh_on=editor.success),
    )
```

## Review the four functions

* `identify(request) -> str` is a synchronous [provider](providers.md).
  Verify the credential and current membership. Return a stable account
  name and raise `PermissionError` when access is denied. Never use a
  submitted account name or return the credential itself.
* `save(text: str, *, _actor: str)` receives the verified account from Hug.
  Check its current write permission before modifying anything. Raise
  `PermissionError` on denial, even if the UI already hides the button.
* `open_tasks()` returns a list or tuple of rows. Every member admitted by
  this page must be allowed to read those rows.
* `recent_tasks(cursor: str | None = None, limit: int = 1)` returns a
  `hug.Page` with at most `limit` rows and an optional next cursor.
  Check the cursor before using it to select records.

**Generated table readers do not receive `_actor`.** If readers need
different data for each account, write the page factory in Python and
bind each reader to the verified identity before selecting rows. Keep
access decisions in the query or application code. Choosing columns
controls which values appear in the table. It does not restrict which
records a reader can access.

## Check the request sequence

On a page load Hug checks the provider before calling either reader.
A table refresh or pagination request checks it again. An enhanced
request for a single table calls only that table's reader. A full page
load can call both, so keep reads free of writes.

A successful save redirects to a separate read. Both tables above
subscribe to that success. If membership is revoked before the browser
follows the redirect, the read receives HTTP 403 and neither table runs.
The completed write still stands. Check the saved state before retrying.
Revoking access cannot erase information a browser already received.

## Reproduce the acceptance tests

From a Hug checkout with a matching installed development wheel, run the
following commands in a POSIX shell using Cargo's default target directory.

```sh
cargo build --locked -p hug-author --example readers_fixture
export HUG_READERS_FIXTURE="$PWD/target/debug/examples/readers_fixture"
python -IB -m unittest discover -s tests -p test_generated_readers.py -v
```

The tests use fictional accounts and a temporary call log. They run the
actual Rust proposal through the installed worker. The test provider
recognizes fixed test headers and is unsuitable for a deployed app.
