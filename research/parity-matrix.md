# Correct a catalog request and review a renamed book field

The [installed tests](../tests/test_parity_matrix.py) and
[keyboard check](../browser_tests/test_catalog_recovery.py) use the same
disposable Python catalog. The exercise covers parts of
[HOPEs 305, 307 and 320](https://github.com/hugapi/HOPE/tree/3171644bbc6ca99abde1b18ca1b89f3887270e49/all).
It targets only local processes started by the tests.

The test reads the required field and enumerated choice from the temporary
API's OpenAPI document. It checks the declared names, types, choices and
default against the example before mutating requests. Expected diagnostics
and public responses are independent of the schema. Every handler call
appends one character to a fresh file, visible across worker processes.

| Exercise | Expected evidence | Handler calls per attempt |
| --- | --- | --- |
| Generate docs, inspect runtime metadata, fetch schema or load form | Text and declarations only | 0 |
| Submit a form without the token | HTTP 403 | 0 |
| Omit Count | `count / required` | 0 |
| Give Count nonnumeric text | `count / invalid_integer` | 0 |
| Extend the last shelf choice with an unsupported suffix | `shelf / invalid_choice` | 0 |
| Correct the form, send JSON or run the CLI for two archive books | Two public titles and a null cursor | 1 |
| Call Python directly with count 1 | One book retaining its internal note and the next cursor | 1 |
| Rename Book.title to Book.label and request the default shelf | Changed JSON key and matching OpenAPI declaration | 1 per revision |

Each binding error must exit 2 on the CLI, return JSON with HTTP 400
and return an HTML 400 with a linked field error and the other control's
draft intact. Arbitrary strings in numeric fields and forged choices are
transport tests. The browser check uses a real empty numeric control.
It chooses Archive, submits, checks focus on the summary, tabs past its
link to Count and verifies the accessible description. Typing 1 and
submitting returns a single book without the internal note.

## Why test the bytes too?

The initial probe returned a page while OpenAPI described its result as
`{}`. The [shared visitor](../python/hug/_snapshot.py) now follows the
JSON shape of `hug.Page[Book]`. A registered POST returned these bytes
before and after renaming the field.

```json
{"items":[{"title":"<new 0>"}],"next_cursor":"next"}
```

```json
{"items":[{"label":"<new 0>"}],"next_cursor":"next"}
```

Strict runtime diff reports `items.title` removed and `items.label` added.
It exits 1 for the new public field. A page of untyped dictionaries still
has unknown output. The test does not ask a handler for sample data to
resolve it.

## Repeat the run

Activate the environment containing the installed wheel. For the browser
test use Playwright and locally installed engines. From the checkout run

```sh
python -IB -m unittest discover -s tests -p test_parity_matrix.py -v
for engine in chromium firefox webkit; do
    HUG_BROWSER=$engine python -IB -m unittest discover -s browser_tests -p test_catalog_recovery.py -v
done
```

On 2026-12-25, Linux x86-64 CPython 3.12, Hug 3.0.0a2 development wheel
SHA-256 `81373057d0475d2558e6034e8d77bec4a9e09d109f5dcdac7274280642ee6c12`, Playwright 1.66.1.
All four matrix tests passed. The keyboard check passed with scripts enabled
and disabled in headless Chromium, Firefox and WebKit.

This is one example with a required integer and a defaulted literal.
It does not establish parity for every type, live reload or pagination
navigation. The keyboard path avoids activating the error link. The
[WebKit fragment limitation](webkit-fragments.md) remains. No screen
reader, physical device or human usability trial was part of this run.
