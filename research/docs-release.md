# Offline manual release rehearsal

A successful export missed two broken reference commands. In the original
Linux x86_64 development wheel, both `hug run examples/timer/timer.py:seconds --help`
and `hug run python/hug/docs.py:build --help` exited 2 in the matching source
archive. The timer already declares its interfaces. The documentation builder
has inputs the static reader cannot resolve, and its package name also
collides with the installed package.

The exporter now shows `hug inspect` and Python parameter bindings for these
cases. Both commands work with the interpreter deliberately unavailable.
The two ordinary shipping references still show working `hug run … --help`
commands. Help loads the application, so run it only against trusted sources.
Registered file inputs show a correction without a temporary launch command.

## Reproduce against a candidate

From an empty directory with the trusted wheel alone in `wheelhouse`, set
`checkout` to the matching source checkout and follow the exported installation
guide. These commands assume standard CPython 3.12 on Linux.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index --find-links=wheelhouse --only-binary=:all: "hug==3.0.0a2"
python -m pip check
HUG_PYTHON=missing hug docs --manual --build "manual export"
python -IB "$checkout/tools/check_docs.py" "manual export"
python -IB -m unittest discover -s "$checkout/tests" -p test_docs_release.py
```

The reference tests use an allowlist before running commands. They also
check names containing spaces, rejected shell punctuation, decorator and
direct registrations, and an import marker. The manual does not bundle an
executable source checkout. Copy the First steps examples into separate empty
project directories to run them by short name.

## Local observations

- Both Linux cp311-abi3 wheels reported `hug 3.0.0-alpha.2` and Python
  distribution version `3.0.0a2`. The original wheel SHA-256 was
  `0599590a69f5b6c82b717e5a0bc4f22c1d2bbe96991749b5ad1a192ca442a800`.
  The corrected wheel SHA-256 was
  `e431a641b28d311390ef21f4c1630d61078415ed7a6fdb406131ad4bb18bd299`.
  The latter passed 19 installed tests across docs, release references,
  manual, site and file discovery. The final explanatory wording was also
  checked separately with a rebuilt native CLI and the same test suites.
- Each export had 72 HTML pages and four assets. Local links, 86 fragment
  references, anchors and search passed the offline checker. Of 21 external
  links, 14 point into the Hug branch and two into the pinned HOPE revision.
  All those paths existed locally. Branch URLs can drift. No external
  destination was fetched.
- In Chromium, Firefox and WebKit at 320 CSS pixels wide, open the exported
  index directly with networking disabled. With JavaScript both on and off,
  keyboard navigation to First steps, skip to content and the troubleshooting
  fragment worked. With JavaScript on, the slash shortcut, installation
  search, keyboard selection between both shipping references and qualified
  lookup worked. No page errors or failed requests were observed.
- The copied CLI examples returned 12.5 for weight 10, 45.0 internationally
  and 53.0 with express delivery. On loopback, submitting the empty form,
  correcting by keyboard and selecting international returned 45.0 in each
  browser. The JSON POST with weight 10 returned HTTP 200 and 12.5.
  These were local functional checks. Hosted deployment, other operating
  systems and real user comprehension remain separate trials.
