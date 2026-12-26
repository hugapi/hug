# A shared website and a private tracker

These studies compare what the editor can safely show with what a
trusted running application does. All sessions use disposable copies
and loopback. The documentation export stays in a temporary directory.
Nothing is published.

## Low Tide journal

Make a scratch copy of [the blog](../../../examples/blog/README.md)
from the repository root with the paired wheels installed.

```sh
DEMO=$(mktemp -d)
cp -R examples/blog "$DEMO/"
cd "$DEMO/blog"
hug design --web blog.py
```

1. Open **home**, then **about**. Both carry the page label. The inspector
   knows their routes, `/` and `/about`. The Jinja templates appear as
   read-only sections. Check that the sketch has no actual posts, links
   or submission controls. A template page cannot be changed through the
   literal layout editor or a synthetic form override.
2. Try `hug ui --preview home`. This shows an inert function example and
   refuses submission. It cannot show the journal's navigation or theme.
3. Stop the previews. With Jinja installed, use `hug dev blog.py`. Follow
   the **About** link with the keyboard. A shared navigation bar marks
   the current route. The illustration on the home page comes from
   `templates/inlet.html`.
4. In `templates/base.html` rename **Low Tide** to **Harbour log**. Change
   the page background in `assets/site.css` to `#f1f7fa`. Reload both
   routes. Check the shared heading and theme in a 320-pixel viewport.
   Change an entry title in `blog.py` to `Salt & <sea glass>` and confirm
   it displays literally.

The [automated study](test_sites.py) also adds a private draft to each
entry, then requests it from the template. The fallback text appears.
The draft stays hidden. An undefined template variable returns HTTP 500
without disclosing the variable, project path or draft in the response.
Repairing the shared template restores both routes. The Python source
and template URLs return HTTP 404.

**Authoring limit.** Editing the shared navigation, reusable sections,
content and stylesheet still requires their source files. A route and a
placeholder cannot establish how a template will look or handle data.

## Private issue lists

[The tracker](../../../examples/issues/README.md) permits only explicit
authenticated HTTP operations. Its empty `__all__` is intentional.
Preserve it. Run the checks below for a local exercise with disposable
credentials. No account setup is required.

| Action | Expected outcome |
| --- | --- |
| Inspect `issues.py` or open the file or project in hug studio | Zero discoverable targets, even with a live issue in the running app |
| Request `create_issue` by name in the editor or synthetic form preview | Target refused |
| Submit without a token, or try to assign an actor in a request | Denied or rejected with no issue created |
| Create an issue as Ada and read as Lin | Lin sees only Lin's own list |
| Close Ada's issue as Lin | Same HTTP 403 response as for an unknown issue |
| Close it as Ada, then try to reopen from revision 1 | The second response reports `applied: false` with revision 2 and the closed state |
| Revoke Ada's access | Ada loses read and write access. Lin can still read. |

A separate **test-only** variation adds a write restriction inside the
existing account lock. A local operator changes Ada from writer to reader.
She can still list her issue. Creating or closing one fails. Adding a
`role` parameter to a request is rejected. Restoring the writer role
allows an explicit close of the unchanged revision. The original example
has ownership and revocation checks. It has no role management, separate
reviewer view or authenticated visual editing surface.

An empty export list controls function discovery. **Review README files
before exporting documentation.** The local `hug docs . --build` rehearsal
included the tracker guide and its literal environment variable names
in the search index. The private marker and generated token values were
absent. Never put credentials in publishable text.

## Repeat and interpret the tests

Use the [two-environment setup](../../docs/runtime.md). Install
[Playwright and Chromium](../../benchmarks/browser.md) in the combined
environment and Jinja in the Hug-only runtime. From the checkout root
run the following in a POSIX shell.

```sh
"$CHECK/only/bin/python" -m pip install Jinja2
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
"$CHECK/both/bin/python" -IB designer/research/acceptance/test_sites.py -v
```

All five tests passed on 25 December 2026 with CPython 3.12.16 on Linux
x86-64, Jinja 3.1.6, Playwright 1.66.1 and Chromium 161.0.8219.4. The
editor ran in the combined environment and Hug used a separate worker.
The journal navigation check disabled JavaScript. Guarded projects kept
every file unchanged across inspection. The privacy checks look for
specific synthetic values in returned content. They cannot certify
arbitrary templates, logs or access policies.

| Installed wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 | `c109d0e7da2389ec00240c11dcd485baa08046808db655a55360f2d4ddf6c78d` |
| hug-studio 0.1.0a1 | `efc6973cd89ac7c63e6680eb402c8f96224487862e8d7dee8fe6c1f47dd2ab7a` |
