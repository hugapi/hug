# Completing a usable application target

In [the library](../examples/library/books.py), `rename` needs an account
and a book selected by the application. Its public signature alone cannot
supply them. Bash completion now skips `rename` for temporary calls,
endpoints and live forms. It also skips its `hug run` flags and values.
An optional private parameter with a default does not block completion.

In Bash, activate the environment with Hug installed and run
`source <(hug completion bash)`. Try each prefix in the indicated
example directory and press Tab.

| Directory | Prefix | Expected suggestion |
| --- | --- | --- |
| `examples/library` | `hug inspect ren` | `rename` |
| `examples/library` | `hug ui --preview ren` | `rename` for inert preview |
| `examples/library` | `hug ui --sign-in bo` | `books.py` |
| `examples/library` | `hug run ren` | None |
| `examples/timer` | `hug run ti` | `timer.py` |
| `examples/timer` | `hug dev ti` | `timer.py` |
| `examples/board` | `hug ui bo` | `board.py` |

Authored commands use `hug run FILE.py COMMAND`. Completion offers the
module without guessing a command name or reading decorator arguments
into the shell. On trusted code, `hug inspect --runtime timer.py` lists
the registered names. For registered web interfaces use `hug dev FILE.py`.
A standalone `hug.File` input remains available on `hug ui`.

## Checks and limits

The [completion tests](../tests/test_completion.py) run with a missing
project interpreter and check that discovery never imports the target.
Run them alongside the [Bash choice tests](../tests/test_completion_choices.py)
from the checkout with `python -IB -m unittest discover -s tests -p 'test_completion*.py' -v`.

On Linux CPython 3.12 with wheel SHA-256
`4d111ffb3d65eeab9370e93009469a65e0635c06229317b026327c47847c470f`,
all 12 passed. On temporary copies, `hug run timer.py seconds 2` returned
`120` and `hug dev timer.py` served `/timer`. The library returned 403
without credentials and 200 for its fictional Lin account. Its `rename`
preview stayed inert. A separate required bytes input with `hug.File`
rendered a file picker.

Completion is source evidence only. It cannot prove a callable will
bind, a page supports sign-in or a user has access. For example, a public
board file can appear after `--sign-in` because a page declaration alone
does not establish its provider. Dynamic registrations, ambiguous names,
unresolved types and unsafe shell words can limit the suggestions.
