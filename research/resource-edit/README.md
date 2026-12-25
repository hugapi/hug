# Can a form edit the book in its URL?

Yes. The fixed catalog in [books.py](books.py) uses a separate action
for each book. The [protocol 20 prototype](#one-writer-for-many-books)
lets the author supply the book ID explicitly to one shared writer.
Both versions leave the choice of record visible in Python.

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

## Fixed catalog and protocol 19 limits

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

## One writer for many books

With protocol 20, keep the policy and update function in `books.py`.
Replace the two wrappers, action dictionary and page with the following.

```python
from functools import partial


def save(title: str, *, _book_id, _actor):
    return rename(_book_id, title, _actor=_actor)


@hug.page("/books/{book_id}", provide={"_actor": identify})
def edit(book_id: int, *, _actor):
    with lock:
        require_editor(book_id, _actor)
        current = titles[book_id]
    return hug.column(
        hug.heading(f"Book {book_id}"),
        hug.text(f"Current title: {current}"),
        hug.form(partial(save, _book_id=book_id), button="Save title"),
    )
```

The bound ID is a private required keyword-only parameter. It does not
become an editable field. The page provider supplies the actor. The
[installed partial tests](../../tests/test_resource_partial.py) run the
same permission and tab checks with one underlying action. They also
change the selected target at a fixed URL and verify that a stale form
cannot dispatch and that its previous result stays private.

Use stable identifiers here. An exploratory test bound an integer revision,
then increased it on save. The next stale POST received 409. The redirect
showed the updated title without the success receipt because the changed
revision counted as a different action target. Treat revision checks and
confirmation of successful writes as separate design work.

Run `python -IB -m unittest discover -s tests -p test_resource_partial.py -v`.
The development wheel for this trial had SHA-256
`337bbe264328ed8febd2489d9ee8a3983e3fd12c76ebcfc9cfc45bc2735ac723`.

## When the account changes during a save

The [browser exercise](../../browser_tests/test_resource_partial.py) gives
each account a private change history. Both can edit book 7. Only Ada can
edit book 8. A marker lets the test change the account behind the same demo
header after the save commits and before the browser follows the 303.

With native navigation, the next page shows Lin's own history or denies
access. With enhancement, a redirect can succeed without a matching receipt.
The previous implementation left Ada's rows visible in all three engines.
The form now asks the user to check the outcome and removes the tables that
were present at submission. A fresh table that replaced one of them meanwhile
survives. Hug never repeats the POST.

Two more cases hold a real successful response in the browser.

* If a newer read replaced the linked table, Hug requests its current URL
  again instead of installing the buffered rows. This costs one additional
  GET in the race, keeps keyboard focus and preserves the receipt.
* On a page with a form, an enhanced read supplies the current form token in
  `X-Hug-Scope`. After the account changes, the server returns 409 before
  invoking the reader. All tables retire. The buffered success still
  confirms “Saved.” without rendering the private result. Reload to enter
  the new account's view.

These checks protect subsequent updates. A browser can retain previously
delivered content and local drafts. An application switching accounts should
navigate to a fresh page. The provider and each operation still own access
checks, including for ordinary GETs.

Follow the [browser setup](../../browser_tests/README.md), then run for each
installed engine.

```sh
for engine in chromium firefox webkit; do
    HUG_BROWSER=$engine python -IB -m unittest discover -s browser_tests -p test_resource_partial.py -v
done
```

All six browser tests passed in each engine on Linux with CPython 3.12,
Playwright 1.66.1 and the local development wheel with SHA-256
`92cbbe0b7836ee962566ed3c81b3816e56216bb0dd59fc61aba3560f8c12ca38`.
The first three tests run with scripts both disabled and enabled. The
remaining three control when the enhanced client processes a response.
The missing-receipt case supplies the body of a second GET after the
first request consumed the single-use confirmation.
