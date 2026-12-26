# Nested discovery in the installed studio process

The [driver](adaptive_discovery.py) calls the [core generator](../../benchmarks/adaptive_discovery.py).
It writes 1,000 or 10,000 small Python leaves across namespace groups of 100,
plus one package initializer. Two modules define `add`. The initializer
re-exports `shipping`. Each file would create an import marker if run.

For the current folder browser, see [installed results](#installed-folder-browser-results).

With 10,000 leaves, studio `7ff84c12` took a median **174 ms** to
deliver and decode the first full project response. Opening the shipping form by
its existing ID then took **0.39 ms**. Choosing its module through
`adaptive_scope` took **36 ms**. That reply contained two tool entries
and the list of all 10,102 project, package and module scopes. The response used 565,820 bytes before the change below.

## Results

Each time pair gives the first observation and the median of three
subsequent observations in milliseconds, including Python UTF-8 and JSON
decoding. Bytes include the envelope and final newline. Each start uses
a fresh child. The following rows reuse that child until the next start.

| Studio | Operation | 1k first / median | 1k bytes | 10k first / median | 10k bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| `f7d7d941` | Start on folder | 14.39 / 13.24 | 313,666 | 168.13 / 154.42 | 3,139,668 |
| `f7d7d941` | Open shipping by ID | 0.49 / 0.42 | 669 | 0.34 / 0.34 | 669 |
| `f7d7d941` | Refresh folder | 12.97 / 12.57 | 313,703 | 165.06 / 161.76 | 3,139,705 |
| `f7d7d941` | Start on one file | 0.95 / 0.83 | 739 | 1.40 / 1.37 | 739 |
| `f7d7d941` | Open shipping by ID | 0.15 / 0.12 | 669 | 0.17 / 0.17 | 669 |
| `7ff84c12` | Start on folder | 17.44 / 15.77 | 370,367 | 178.86 / 174.20 | 3,705,051 |
| `7ff84c12` | Open shipping by ID | 0.67 / 0.66 | 669 | 0.37 / 0.39 | 669 |
| `7ff84c12` | Refresh folder | 20.67 / 13.98 | 370,404 | 189.29 / 189.23 | 3,705,088 |
| `7ff84c12` | Select module | 3.68 / 3.22 | 57,138 | 39.27 / 36.14 | 565,820 |
| `7ff84c12` | Start on one file | 1.40 / 1.20 | 873 | 1.44 / 1.32 | 873 |
| `7ff84c12` | Open shipping by ID | 0.21 / 0.21 | 669 | 0.20 / 0.21 | 669 |

Only the newer studio supports a module selection within the full
project session. Median JSON decoding for its 10k project reply was
21.88 ms. The earlier build took 17.17 ms. Both versions handled
1,002 and 10,002 distinct source targets with identical tree digests.

## Method and reproduction

Run on Linux from the repository root with the matching installed pair.
Set `BASE` and `NEXT` to the two virtual environments and `BASE_WHEELS`
and `NEXT_WHEELS` to directories containing one matching pair each. The
driver checks the installed executables against the archived bytes and
verifies the protocol. Choose a free CPU and a temporary filesystem.
`--smoke --repeats 1` selects 200 leaves for a quick check.

```sh
taskset -c 2 "$BASE/bin/python" -IB designer/benchmarks/adaptive_discovery.py "$BASE_WHEELS" > base.json
taskset -c 2 "$NEXT/bin/python" -IB designer/benchmarks/adaptive_discovery.py "$NEXT_WHEELS" --scoped > scoped.json
```

The first interval starts just before launching `hug-studio --studio-native-pipe`
and includes sending `project`. Subsequent intervals start at the request
write. The driver checks that each target retains its relative file and
public name, opens `tools/g000/m00.py:shipping`, refreshes the unchanged
tree, and optionally requests `adaptive_scope` for the same module.
A separate `--source` process selects only that file and its two functions.
There is no editor UI, Python launcher, application import or execution in
these timings. Reports retain raw nanoseconds through response transfer and
for decoding, output sizes, checksums, CPU affinity and host load.

An untimed trial breaks the last leaf in the last group. Refresh refused
the incomplete scan and still allowed opening shipping. A fresh folder
launch failed with the broken path. Only `f7d7d941` also suggested
selecting a qualified name. The file-only launch still worked.
No import marker appeared. Restoring the malformed file yielded the
original generated tree digest.

The driver ran on CPython 3.12.16, Linux 7.3.8 x86-64, AMD Ryzen AI Max+
395, pinned to logical CPU 2. Temporary files were on tmpfs. The fixture
had just been written and the wheel files had just been read. Nothing
here measures cold disk access. These small batches on a shared machine
do not establish tail latency or a release threshold.

One-minute load averages ranged from 4.67 to 4.78 at the baseline
boundaries and 7.83 to 7.92 for the later run. Both pairs used protocol 28.
The [driver](adaptive_discovery.py) records raw observations locally.
The table identifies each verified wheel by SHA-256.

| Studio | hug wheel | hug studio wheel |
| --- | --- | --- |
| `f7d7d941` | `d5a82a1b50dcdf055d51934c66c8f5b25aa005b9c303ce9bb67ab29c9d14c654` | `589962031f7d76c043cddf06eb0d256a98648f40343cbc85fd43eb68555ba44a` |
| `7ff84c12` | `3fe942379b03c4acff06959c92cd423eb29ba45c958c14b488eda09b317e9131` | `5abccbe1fccced301d870738d6491a390755f60324c45b323496944ebc8c5bb6` |

## Reuse the scope list

Studio `be3d71d8` sends the revision of the scope names and counts
already shown in the editor. A matching selection omits the repeated
list. If another tab refreshed a changed list, the old selection fails
and the editor can refresh. The revision only identifies the navigation
list. Saving and running retain their independent source checks.

With the same hug wheel as `7ff84c12`, the installed editor returned
**593 bytes** for the two-function module in both fixtures. Median
selection took 2.18 ms at 1,000 leaves and 21.81 ms at 10,000. The latter
project still took 176.15 ms to open and 187.50 ms to refresh. The editor
continues to parse the project on startup. The benchmark covers the
service response, excluding widget construction.

The same tmpfs procedure and CPU affinity were used. The one-minute
load average was 10.99 at both boundaries. The short shared-host runs
support a comparison of response sizes more strongly than timing.
The studio wheel SHA-256 was
`c685e68c2e50a1ba1b200678e4520fabc237d7bf99640484fed3f98a2945de9a`.

## Browse before opening the full project

For releases with deferred project browsing, include `--browse` alongside
`--scoped`. A smoke run uses 300 leaves to exceed the 256 Python file
threshold. The representative runs still generate 1,000 and 10,000 leaves.

```sh
taskset -c 2 "$NEXT/bin/python" -IB designer/benchmarks/adaptive_discovery.py "$NEXT_WHEELS" --scoped --browse > browse.json
```

Each sample keeps the direct full scan and single-file controls. A fresh
child then serves the folder browser. The first interval starts before
process launch and ends after decoding the root listing. Three more
requests select `tools`, `tools.g000` and `tools.g000.m00`, checking the
package re-export and both public functions on the leaf. The driver
checks three searches independently. Shipping is unique, add occurs in
two modules and cost exceeds the 100-result limit. A full project
request in that same child must return every target, then the child
opens shipping by ID.

The fixture has just been written and read, so timing reflects a warm
filesystem. Opening the root may still visit directories and check for
interrupted saves. Search can inspect many files, even for one result.
A separate untimed check introduces a syntax error in the last group.
The browser must still list the selected module, search must count
the skipped source and a full open must refuse. The driver restores
the original bytes and retries the full open in the same child. This
checks behavior with incomplete source and leaves no broken fixture
behind. The driver checks for the import marker after each response and
verifies the tree digest at the end of each run.

## Installed folder browser results

With studio `ec223895` and hug `2ee3b782`, opening the root of the
10,000-leaf fixture took a median **6.04 ms**. A direct full inventory
took **204.01 ms**. Summing the four browse intervals per sample from
startup through the selected module gave medians of **2.50 ms** at 1k
and **19.50 ms** at 10k. These intervals exclude UI rendering and user
input. A search with one match still examined the whole fixture.

Times are milliseconds through JSON decoding, first observation followed
by the median of three more. Bytes include the complete reply line.

| Operation | 1k first / median | 1k bytes | 10k first / median | 10k bytes |
| --- | ---: | ---: | ---: | ---: |
| Start on root | 1.33 / 1.41 | 163 | 6.08 / 6.04 | 163 |
| Select `tools` | 0.38 / 0.41 | 773 | 5.34 / 5.26 | 5,633 |
| Select `tools.g000` | 0.41 / 0.40 | 5,628 | 4.72 / 4.53 | 5,628 |
| Select `tools.g000.m00` | 0.24 / 0.28 | 348 | 4.60 / 4.05 | 348 |
| Search `shipping` | 7.82 / 7.98 | 150 | 90.60 / 86.79 | 150 |
| Search `add` | 8.06 / 8.21 | 227 | 97.40 / 93.24 | 227 |
| Search `cost`, first 100 | 1.38 / 1.49 | 8,764 | 6.61 / 6.81 | 8,764 |
| Open full project after browsing | 14.30 / 14.66 | 370,492 | 220.83 / 205.92 | 3,705,176 |
| Start on full project | 16.33 / 16.04 | 370,492 | 198.17 / 204.01 | 3,705,176 |
| Refresh full project | 16.34 / 15.82 | 370,529 | 212.37 / 217.64 | 3,705,213 |

Both sizes passed the syntax-error, repair, retry and fixture digest
checks. No import marker appeared. The warm tmpfs run used CPython
3.12.16, Linux 7.3.8, protocol 28 and CPU 2. The host also ran GUI and
installation tests. One-minute load averages were 4.42 before and 4.94
after. The driver matched each installed executable to its wheel.

| Wheel | SHA-256 |
| --- | --- |
| hug | `e26eaf51f6d8792a60552edde3448b45a2924a6561250a568b431ff0773679f0` |
| hug studio | `58f84808f49f178d1e15d7de3e613a7384761a2a632bc0a461ec852d85025ba1` |

## Recheck authored pages at Run review

Studio `77e17d9e` checks the project directory for newly authored
pages before offering a module Run approval. The extra scan added
**2.88 ms** at 1k and **41.84 ms** at 10k in this warm tmpfs trial.
Each successful reply remained 208 bytes.

| Python leaves | `ec223895` median | `77e17d9e` median | `77e17d9e` range |
| --- | ---: | ---: | ---: |
| 1,000 | 0.72 ms | 3.60 ms | 3.48–3.62 ms |
| 10,000 | 10.39 ms | 52.22 ms | 48.95–54.56 ms |

For each fixture, two private installations used the same hug wheel
as above. The driver’s `pipe` helper opened one child per build on CPU 2.
After a full `project` in each child, time only `adaptive_run_review`
with scope `tools/g000/m00.py` and surface `web`, from request write
through JSON decoding. Warm up once, then take five samples per build,
alternating which build goes first in each pair. The shared host’s
one-minute load average went from 4.65 to 4.75. The new studio wheel
SHA-256 was `05f07ef96acc2e56b85d14897ef82c241f55a3b3a8e1914cac0cc808b136c5e4`.

After timing, adding a protected page to the last leaf without refreshing
left the earlier build offering approval. The new build refused review
at both sizes. Neither child received a launch request. No import marker
appeared, and restoring the leaf reproduced the original fixture digest.
The separate check at launch remains outside these timings.
