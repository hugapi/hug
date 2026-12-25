# Can a form edit the book in its URL?

Yes for the fixed catalog in [books.py](books.py). It needs a separate
module-level action for each book. There is no automatic path binding
from a page to its writer in the wheel tested here.

Ada can edit both books. Lin can edit only book 7. The page checks access
before reading a title. Each action accepts only a title and the verified
actor, supplies its own book ID and checks permission again under the same
lock as the update. Both forms use the key `rename`. No shared variable
holds a visitor's current book.

These are hardcoded test identities. Anyone can send either header.
Use only fictional data on loopback. Restarting the server discards edits.

## Try the local exercise

With a Hug 3 development wheel installed, run from the checkout.

```sh
python -IB -m unittest discover -s tests -p test_resource_edit.py -v
```

The [three tests](../../tests/test_resource_edit.py) start disposable
servers, submit the actual form token with its cookie, and read both
book pages to check what changed. They also exercise the writer directly
after permission is revoked.

To inspect the forms yourself, run `hug dev research/resource-edit/books.py`.
In a second terminal set `BASE` to the printed loopback URL, without its
trailing slash. Compare Ada's editable page with Lin's refusal.

```sh
curl -i -H 'Authorization: Demo Ada' "$BASE/books/8"
curl -i -H 'Authorization: Demo Lin' "$BASE/books/8"
```

A normal browser tab without the test header receives 403. Stop the local
server with Ctrl+C.

## What the tests establish

| Attempt | Observed outcome |
| --- | --- |
| Submit book 7's current token to book 8 as Ada | 409 and neither title changes |
| Add a book ID or actor to the title form | 400 and neither title changes |
| Open book 8 in another tab with Ada's cookie and retry the old token against either book | 403 |
| Submit the fresh book 8 form as Ada | 303 and only book 8 changes |
| Use Lin's book 7 session to edit book 8 | 403 |
| Change identity on a valid book 7 submission | 409 |
| Submit a blank title as Lin, then correct it | 400 with field guidance, then 303 and only book 7 changes |

## Where it stops working

On 2026-12-25 the three installed tests passed on Linux x86-64 CPython
3.12 with Hug 3.0.0a2, protocol 19, wheel SHA-256
`78461570a1935ceecfe7debbe13d76d9aacd0f4dc47189febdf5f60e64a0a647`.
Separate disposable probes on that wheel showed why the wrappers matter.

- Replacing the action with a function defined inside `edit` or with
  `functools.partial(rename, book_id)` passed `hug check --runtime`
  and returned 500 on the first GET. Runtime checking does not construct
  pages. The [form adapter](../../python/hug/_pages.py) requires a module-level
  function and [dispatch](../../crates/hug-python/src/web/pages.rs) checks
  the original action's identity.
- Passing `rename` directly exposed an editable `book_id` input. Ada's
  POST to `/books/7` with body field `book_id=8` returned 303 and changed
  book 8. She had permission to edit both. Scope checks compare the
  requested address with the rendered form. They cannot infer which
  argument the writer uses to choose a record.
- Opening **the same book** twice with one session, then submitting the
  newer tab followed by the older tab, returned 303 twice. The older
  draft won. The lock serializes writes. Detecting a stale revision
  requires an expected version checked atomically with the write.

For a catalog that grows at runtime, the missing feature is a reviewable
way to supply a writer argument from the current page's validated path.
That value should stay outside editable form fields. The writer still
owns permissions, revision checks and persistence.
