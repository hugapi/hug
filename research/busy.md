# Decline work before it starts

Raise `hug.Busy()` inside a handler when the application knows it cannot
take the work **and has made no changes**. This is a promise from the
author. Hug cannot detect or roll back a write already made by Python.

Try this in a disposable empty directory. Save the following as `app.py`.

```python
from pathlib import Path

import hug


def reserve(title: str, copies: int = 1):
    if Path("paused").exists():
        raise hug.Busy()
    if copies < 1:
        raise hug.InputError("copies", "Choose at least one copy.")
    with Path("orders").open("a", encoding="utf-8") as orders:
        print(copies, title, file=orders)
    return "Reserved"
```

Create an empty file named `paused` next to `app.py`. Run `hug ui --web reserve`,
enter a title and press Enter. Expect **Temporarily unavailable**. Remove
`paused` and check that no `orders` file appeared. Press Tab to return to
the draft. Submit again once and check that `orders` contains one entry.
This file is a local demonstration of an application decision. It provides
no coordination between concurrent writers.

## What callers see

* Ordinary Python callers can catch `hug.Busy`.
* `hug run reserve Atlas` exits with status 75 and writes the fixed
  explanation to standard error.
* `hug serve reserve` responds to a valid POST to `/reserve` with HTTP
  503 and the following JSON.

```json
{"code":"busy","error":"The application is busy. Wait a moment, then submit again."}
```

Forms retain ordinary submitted fields. File inputs always require a new
selection. A composed form does not trigger success actions or table reads
on refusal. A full native response omits tables. Enhanced pages retain
the existing rows. Hug never resubmits the action automatically.

Use `hug.InputError` for a field the caller can correct. Leave an unexpected
failure as an error, especially when a write or external call may already
have succeeded. Never convert an ambiguous outcome into `Busy`. A caller
might repeat an irreversible operation. A server refusing admission before
dispatch can also return HTTP 503. Its message describes a different event.

## Check the refusal

Only the exact no-argument exception from the handler has this meaning.
Raising it during provider acquisition, result conversion or cleanup leaves
a server error. A cleanup failure after the handler refused also stays an
error. The [installed tests](../tests/test_busy.py) cover direct calls,
CLI, HTTP, forms, and both synchronous and asynchronous providers.

The [browser tests](../browser_tests/test_busy.py) exercise the retained
draft at 320 CSS pixels with and without enhancement. They count actual
POSTs, advance the enhanced browser clock by one minute, check reader
calls and verify one saved entry after deliberate resubmission. A separate
native upload test checks the empty picker and a fresh selection.

With the wheel installed, follow [browser setup](../browser_tests/README.md)
and run from the checkout.

```sh
python -IB -m unittest discover -s tests -p test_busy.py -v
for engine in chromium firefox webkit; do
    HUG_BROWSER=$engine python -IB -m unittest discover -s browser_tests -p test_busy.py -v
done
```

Six installed tests and two browser tests per engine passed on Linux,
CPython 3.12 and Playwright 1.66.1 with development wheel SHA-256
`506bd12fa2fc6017852d918c89129d4f77a12cbefc19166e663ae89c38ed6082`.
