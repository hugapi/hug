# Adaptive application trials

The Linux x86-64 pair uses protocol 28. Both package versions are alpha builds.

| Input | Commit | SHA-256 |
| --- | --- | --- |
| hug source | ab02a697 | `a52757228b310a30578598db7dbb11dfdac4f6373c83ab520f5c69ea77137d71` |
| hug wheel | ab02a697 | `3fe942379b03c4acff06959c92cd423eb29ba45c958c14b488eda09b317e9131` |
| hug studio wheel | 7ff84c12 | `5abccbe1fccced301d870738d6491a390755f60324c45b323496944ebc8c5bb6` |

The [candidate checks](../packaging/candidate.md) passed, including crossed
protocol refusals and a quote of 45.0. A disposable copy updated from
1b32536c and 3622566d, rolled back and refused a mismatched pair. Completion
worked and a running process and local edits survived.

Core verification used CPython 3.12 and PySide6 Essentials 6.12.1.
The isolated launch observer could not see Qt through a separate
environment. With Qt installed directly, 53 checks passed and one skipped.
Chromium, Firefox and WebKit each passed 12 adaptive and project cases.
The studio team reported 18 Qt, 15 service, 13 session and 16 browser cases
per engine, plus three nested launches. These are automated checks.

See [native tests](../tests/test_project_desktop.py),
[web tests](../browser_tests/test_project_browser.py) and
[authority checks](../tests/test_adaptive_authority.py). Project-wide
search and named groups came after this archive. Physical desktop and
screen-reader checks remain separate from offscreen Qt.
