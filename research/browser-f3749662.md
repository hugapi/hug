# Protected pages, board writes and keyboard recovery

Linux x86-64, CPython 3.12.16, Playwright 1.66.1. The CLI and Python
package came from the same Hug 3.0.0a2 wheel built from the source archive
at `f3749662`, protocol 28. The installed files matched the wheel, SHA-256
`0449eea9123832b5b6b2e40c479e25d4f97d7b4905d9cafaacebec4c533df11a`.
Each headless engine used its own temporary home and loopback servers.
The tracker checks used local axe-core 4.10.3.

| Engine | Passed | Expected failure | Skipped |
| --- | ---: | ---: | ---: |
| Chromium 161.0.8219.4 | 48 | 0 | 0 |
| Firefox 162.0.1 | 48 | 0 | 0 |
| WebKit 27.2 | 47 | 1 | 0 |

There were no unexpected failures or retries. The one expected failure
was the immediate typing probe described below.

## What the checks exercise

- [Page revocation](../browser_tests/test_revocation.py) retires protected
  rows, discards a pending sibling response and stops polling. A missing
  table alone retires only that placement. [Changed accounts](../browser_tests/test_form_identity.py)
  cannot submit the old form. Recovery checks access again without
  replaying a write. [Bound controls](../browser_tests/test_resource_partial.py)
  cover late receipts and changing resources across tabs.
- [Board storage](../browser_tests/test_board_storage.py) forces SQLite to
  ignore an insert. With scripts on and off, the POST returns 500, the
  summary gets focus, the draft survives and the database still contains
  one row. Removing the trigger and deliberately submitting again yields
  exactly two rows and restores focus to the cleared field.
  Three [direct integrity tests](../tests/test_board_integrity.py) also
  passed, including a missing collection definition and a duplicate key
  in a stored record.
- [Shipping](../browser_tests/test_shipping.py) and [composed forms](../browser_tests/test_error_recovery.py)
  check keyboard corrections. In script-free WebKit, following a native
  fragment can focus the field without accepting typing. From the shipping
  summary, Tab twice reaches Weight. After following its link, Shift+Tab
  then Tab restores editing. Check the selection before typing over a
  retained value. See the [minimal probe](webkit-keyboard.md).

## Repeat

Use a fresh environment containing that wheel, Playwright and its local
browser binaries. Activate it so `hug` resolves to the installed CLI. Set
`HUG_AXE_JS` to the local axe-core 4.10.3 script and run from the frozen
source checkout.

```bash
set -e
python -IB -m unittest discover -s tests -p test_board_integrity.py -v
for engine in chromium firefox webkit; do
    HUG_BROWSER="$engine" python -IB -c \
        'import sys, unittest; sys.path.insert(0,"browser_tests"); unittest.main(module=None, verbosity=2)' \
        test_revocation test_board_storage test_shipping test_error_recovery \
        test_form_identity test_guarded_library test_tracker test_resource_partial \
        test_board test_table_sections test_page_paths test_unstyled
done
```

This is a targeted automated check. Physical keyboard, screen reader,
mobile Safari and deployed proxy behavior remain outside its scope.
