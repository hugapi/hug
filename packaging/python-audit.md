# Python dependency advisory review

Rechecked on **2026-12-25 UTC** for the Hug 3.0.0a2 development wheel
and the Ubuntu browser job. The [dependency inventory](dependencies.md)
identifies the local wheel and its optional extras. The core wheel has
no mandatory third-party Python packages.

## Release decisions

**Track Pillow separately.** PyPI listed one active advisory for the
image example's CI version, Pillow 13.0.0. The
[reviewed advisory for CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)
covers releases through 13.0.0 and lists no patched version. It concerns
`ImageMath`. The [example](../examples/image_tool/file.py) imports
`PIL.Image` for PNG conversion. A source search of the examples, tests
and framework found no `ImageMath` usage. Pillow is installed for that
example in CI and stays outside Hug's core and extras. Both the pasted
and file-based PNG adapters pass images to the same converter. Neither
uses `ImageMath`. The [PyPI metadata for 13.0.0](https://pypi.org/pypi/Pillow/13.0.0/json)
still lists the advisory without a fixed version. Recheck the advisory
before release, keep the finding open, and move the CI pin to a patched
release once available. Downgrading would remain in the affected range.

**Browser refresh.** The reviewed CI pin, Playwright 1.56.0,
selected Chromium headless shell 141.0.7390.37, build 1194. CI now uses
`playwright==1.66.1` with its
[matching shell](https://github.com/microsoft/playwright/blob/v1.66.1/packages/playwright-core/browsers.json),
161.0.8219.4, build 1260. [Playwright versions select specific browser
builds](https://playwright.dev/python/docs/browsers). Updating the Python
package requires installing its matching browser and rerunning the tests.
The recommendation follows browser freshness and dependency reduction.
Neither Python release had a PyPI advisory in this check.

A clean CPython 3.12 environment installed Playwright 1.66.1, greenlet
3.5.6, Jinja2 3.1.6 and MarkupSafe 3.0.4. It passed `pip check` and
downloaded shell 1260 and FFmpeg 1013. On Fedora the installer selected its
Ubuntu 24.04 x86-64 fallback. The new environment no longer needed pyee
or typing_extensions. Keep the existing Jinja2 and Ruff pins based on the
results below. All 17 Chromium checks passed locally on the rebuilt
development wheel. Repeat with the candidate wheel before release.

## Exact checks

The 3.0.0a2 review repeated the metadata requests for all 13 releases
below. The recorded active findings and current versions were unchanged.
The browser and Chromium test results above describe the earlier browser
refresh. Repeat those tests for the release candidate.

For each public project and version below, request
`https://pypi.org/pypi/PROJECT/VERSION/json` and inspect
`info.version`, `info.yanked` and `vulnerabilities`. Compare with
`https://pypi.org/pypi/PROJECT/json` for the current release and its
declared dependencies. See the [PyPI JSON API](https://docs.pypi.org/api/json/).
All queried versions were unyanked. No project manifests, application
code or installed-environment lists were submitted.

| Public package | Versions checked | Current on PyPI | Active findings |
| --- | --- | --- | --- |
| [packaging](https://pypi.org/project/packaging/) | 24.2, 26.4 | 26.4 | None |
| [Jinja2](https://pypi.org/project/Jinja2/) | 3.1.6 | 3.1.6 | None |
| [MarkupSafe](https://pypi.org/project/MarkupSafe/) | 3.0.4 | 3.0.4 | None |
| [playwright](https://pypi.org/project/playwright/) | 1.49.0, 1.56.0, 1.66.1 | 1.66.1 | None |
| [greenlet](https://pypi.org/project/greenlet/) | 3.5.6 | 3.5.6 | None |
| [pyee](https://pypi.org/project/pyee/) | 13.0.1, 16.1.2 | 16.1.2 | None |
| [typing-extensions](https://pypi.org/project/typing-extensions/) | 4.16.0 | 4.16.0 | None |
| [Pillow](https://pypi.org/project/Pillow/) | 13.0.0 | 13.0.0 | CVE-2026-137940 |
| [ruff](https://pypi.org/project/ruff/) | 0.17.8 | 0.17.8 | None |

The checks cover specific Python releases, including the direct extras'
minimum versions. They cannot certify every version allowed by a range,
every platform, Chromium, FFmpeg, the bundled Node runtime or system
libraries. Recheck the versions actually resolved before distributing
an environment. A failed metadata request leaves the result unknown.
