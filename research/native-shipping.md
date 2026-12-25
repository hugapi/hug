# One shipping function, two interfaces

The [HOPE 326](https://github.com/hugapi/HOPE/blob/f488691924e21f4afa7265550ded2b1d96ee46e2/all/HOPE-326--Native-and-Web-Interfaces.md)
trial used an installed Linux x86-64 Hug 3.0.0a2 wheel, SHA-256
`e0cc372a3dc9c4e1bb4a2c9e413f772c392e40a927620cdce5ac409301fd7d23`.
All five [installed tests](../tests/test_desktop_shipping.py) passed with
CPython 3.15.2, PySide6 6.11.2 and Qt 6.11.2. The two commands used
byte-identical copies of each [ordinary](../examples/shipping/file.py) and
[express](../examples/express/file.py) function.

| Input | `hug ui --native calculate_shipping` | `hug ui --web --no-open calculate_shipping` |
| --- | --- | --- |
| Weight `bad` | Weight retained with focus and correction | HTTP 400 |
| Correct to 10 | 12.5 | 12.5 |
| Select international | 45.0 | 45.0 |
| Also choose express on the second example | 53.0 | 53.0 |

The Qt test places a timer in the temporary package initializer to drive
the installed CLI's event loop. It finds real widgets by name, uses
Space to submit and toggle international, and uses Down to change speed.
After a valid quote, submitting an empty weight with Return clears the old
result and returns focus to weight. The express test sets the window
title, button, weight label, hint and result label through presentation
settings. The hint returns after correction. Labels use plain text.
The CLI ran with the offscreen platform and an empty search path, emitted
no HTTP URL or HTML document, and loaded no Python WebEngine module.
The web test uses the generated cookie and CSRF token without JavaScript.

Separate instrumented functions check that invalid input and closing
before submission leave the call log empty. A valid submission that
raises an unexpected exception logs one call and advises checking the
outcome. A permission denial requests access. Both suppress exception
details. A preview built without a submit callback disables its controls.

## Repeat

In a fresh environment with the candidate wheel and PySide6 available,
run from the repository root.

```sh
python -IB -m unittest discover -s tests -p test_desktop_shipping.py -v
```

Check that all five tests ran. With PySide6 absent the native cases skip.
The explicit web case requires local loopback. The native driver supplies
an existing QApplication to control the widgets. These checks leave cold
interactive startup, real platform focus and screen reader behavior,
in-flight cancellation, and other operating systems open for verification.
