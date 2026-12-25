# Bind an edit to the resource the user saw

**Proposal for [HOPE 309](https://github.com/hugapi/HOPE/blob/3171644bbc6ca99abde1b18ca1b89f3887270e49/all/HOPE-309--Composable-Interfaces.md)
and [HOPE 310](https://github.com/hugapi/HOPE/blob/3171644bbc6ca99abde1b18ca1b89f3887270e49/all/HOPE-310--Reactive-Interfaces.md).**
Try an explicit mapping from a declared path to a private keyword-only
input. Protocol 19 does not implement this syntax.

```python
@hug.page("/books/{book_id}", provide={"_actor": identify})
def edit(book_id: int, *, _actor):
    require_editor(book_id, _actor)
    resource = {"_book_id": "book_id"}
    editor = hug.form(rename, bind=resource, button="Save title")
    return hug.column(
        editor,
        hug.table(history, bind=resource, columns=["title"], refresh_on=editor.success),
    )
```

Here `rename(title: str, *, _book_id, _actor)` and
`history(*, _book_id, _actor, cursor, limit)` receive the same typed ID.
The page author selects the resource. The writer must check permission
for that ID and actor inside the transaction. The reader must independently
authorize its rows. A URL selects a resource and never grants access.

## Why explicit names

- **Current behavior.** The [two-book example](resource-edit/books.py)
  uses a stable wrapper per book. A public or hidden writer input lets
  an editor of both books change book 8 from the form on book 7.
- **Ordinary Python partials.** In an installed CPython 3.12 protocol 19
  probe, a keyed table accepted `partial(read, _book_id=7)` with an
  injected actor. Omitting the key lost the callable name. A keyed form
  failed the module-level function check in [page planning](../python/hug/_pages.py).
  Recreating a partial per render also breaks [target identity](../crates/hug-python/src/web/pages.rs).
- **A bound keyword is a Python default.** It can be overridden at call
  time. The reader rejected a keyword-bound actor. Binding Ada positionally
  to `read(_actor, *, _book_id)` erased that parameter from the signature.
  Lin then saw Ada's test rows because trusted application code fixed the actor.
- **Automatic forwarding** makes an input rename change which values a
  client controls. Passing raw values such as `bind={"_book_id": book_id}`
  reads naturally but loses provenance at runtime. Mapping names lets
  Hug explain and validate the connection without running the page.

## Implementation boundary

1. Validate a copied mapping against the original function and route.
   Start with required keyword-only private destinations and exact
   integer or string path values. Exclude booleans, defaults, providers,
   `_actor`, framework names, query fields, filters and cursors.
   [Private annotations](../python/hug/_signatures.py) are deliberately
   ignored. Use the path plan for conversion. Reject client attempts to
   supply either side in a form or override a capture in the query.
2. Keep the function and public input plan reusable across resources.
   Inject current values separately at dispatch. Never cache an actor,
   record, bound closure or ID in a reusable plan. Include the normalized
   mapping in the target comparison beside callback identity and destructive
   label. Keep the existing actor, concrete path, page query, placement key
   and token checks. Table navigation stays independent. With path-only
   sources, the concrete path already identifies the bound values.
3. If partial syntax is later justified, normalize only exact partials of
   stable functions. Inspect the original signature. Reject positional
   arguments, actor binding, public defaults and arbitrary objects. Copy
   typed values into target identity. Keep dynamic expressions opaque
   in the editor.

## Evidence needed before adoption

Extend the [fixed-resource tests](../tests/test_resource_edit.py) using
one callable and one key for both IDs. Verify the actual rows and write
count after each case.

- An editor of both books posts the first form to the second URL. Reject
  the changed scope with 409. After visiting book 8, refuse the old token
  with 403. Reject forged public or private IDs and actors with 400.
- Change the mapping under the same URL and key. Refuse stale dispatch
  and discard previous notices. Revoke access between render and write,
  then separately between commit and linked refresh. Show no protected
  rows and never repeat the write.
- Run normal HTML and enhanced submissions. One accepted POST redirects
  to the concrete URL. Refresh the linked reader with its own cursor and
  filters. Preserve a sibling draft. Retry only the read on failure.
  Alternate accounts and IDs in the [plan counters](../tests/test_page_plans.py)
  and require one compilation per stable shape with fresh authorization.
