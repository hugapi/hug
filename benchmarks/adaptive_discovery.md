# Browsing a nested project without importing it

On this Linux host the first catalog level took a median **1.83 ms** on a
10,000-leaf tree. Looking up a unique function by bare name took **40.91 ms**
and returning the whole inventory took **101.11 ms**. The commands answer
different questions. The strongest comparison is the same 371-byte function
description from a known file (1.85 ms) versus a bare name, which requires
checking for duplicates elsewhere. Keep the file identity after selection.

## What ran

[The driver](adaptive_discovery.py) uses the installed static CLI in fresh
processes. It creates 10 or 100 namespace groups with 100 Python leaves each
under a package with one additional initializer. The package re-exports
`tools.g000.m00.shipping` as `quote`. Two leaves both define `add`. Every file
would create an import marker in the working directory if run. No marker was
created. These are tiny modules on local storage with one re-export, so a
package that eagerly re-exports hundreds of names can cost more to inspect.

First is the first observation in the order below. Median is over 21 subsequent
rounds shuffled with seed 329. All times are milliseconds from just before
subprocess launch through exit and output transfer. Validation and Python JSON
decoding happen afterward. Each process starts cold. The trees were just
written and the wheel was read to verify its digest. **There is no cold disk
measurement.** The first observation of each command also benefits from
previous commands on the same tree.

| Static operation | 1k first | 1k median | 10k first | 10k median | 10k output bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Root children | 2.34 | 1.71 | 2.38 | 1.83 | 190 |
| Package children and re-export | 1.96 | 1.93 | 2.87 | 2.47 | 6,335 |
| Group with 100 leaves | 1.89 | 1.96 | 2.12 | 2.40 | 5,824 |
| Selected module and review hint | 1.75 | 1.87 | 2.05 | 2.14 | 1,539 |
| Inspect `tools/g000/m00.py:shipping` | 1.63 | 1.71 | 1.81 | 1.85 | 371 |
| Inspect `shipping` | 5.84 | 5.37 | 51.92 | 40.91 | 371 |
| Inspect `.` | 10.35 | 11.30 | 104.33 | 101.11 | 3,631,017 |

The first four operations use `hug library MODULE --root . --json`, starting
with an empty module. The sum of those four measurements per shuffled round
had medians of 7.59 and 9.28 ms respectively. That sum excludes the initial
`adaptive::roots` directory walk, window startup, UI work, application import
and invocation. It does not measure a user navigating between screens.
The root reply had no source revisions. The package reply included both the
initializer and the leaf needed for the re-export. The selected group's
listing stayed at 100 leaves, but walking through the parent directory can
still cost more as the number of groups increases.

## Failure and isolation checks

The driver requires both file identities in the ambiguity error for `add`,
and checks the alias's public origin. After timing, it breaks the last leaf
in a different group. Whole-tree inspection and bare-name lookup must report
an incomplete index. The unaffected root, package, group, selected module
and file-qualified lookup must still work. In this wheel selecting the broken
leaf returned warnings and no callables, **with a module review hint**.
A freshness hint does not establish that a file parses or is safe to run.
This trial did not request any trusted launch.

## Reproduce

Use an installed Linux wheel and the matching wheel file. The driver checks
the installed executable against the wheel via [library.py](library.py).
For a 200-leaf check add `--smoke --repeats 2`. Choose an available CPU and
a scratch directory on the intended filesystem.

```sh
mkdir -p target/discovery
python3.12 -m venv target/discovery/venv
target/discovery/venv/bin/python -m pip install --no-index --no-deps "$WHEEL"
TMPDIR="$PWD/target/discovery" taskset -c 6 target/discovery/venv/bin/python -IB \
    benchmarks/adaptive_discovery.py "$WHEEL" > target/discovery/report.json
```

Local desktop123 build, protocol 28, CPython 3.12.16 driver, Linux
7.3.8-300.fc45.x86_64, Ryzen AI Max+ 395, Btrfs, CPU 6. Shared workstation,
one-minute load averages 2.35 before and 2.40 after, no exclusive host or
frequency controls. Raw times are local only. The report includes tree
digests and each command's first and repeated observations in nanoseconds.

| Artifact | SHA-256 |
| --- | --- |
| Wheel | `bcc80eb8fa94b68df8b39eba47454c1d970db6e01c8b48621c3ffcd3f77aa981` |
| Installed CLI | `d86cd32ee178b537f672614f9f0396ed0612635d83db768236b450411d713430` |
| Local report | `d1541ba4ed51e0b3e1969b2396a24f5f839a1ea54fc3b3b93dda7c6dee3886c9` |

## Explicit project search

On a separate desktop127 wheel, [the search driver](adaptive_search.py)
reused the trees, timing boundaries and 21 shuffled rounds above. It ran
`hug library --search TERM --root . --json`, starting with `shipping` and
then `weight`. It checked every returned module, name, signature, doc line,
skip count and truncation flag. No import marker appeared.

| Term | 1k first ms | 1k median ms | 10k first ms | 10k median ms | Output bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| `shipping` | 9.73 | 8.11 | 85.26 | 75.11 | 141 |
| `weight` | 2.59 | 2.54 | 3.49 | 3.14 | 8,753 |

The only `shipping` definition is in the first leaf. Finding all matches
still requires scanning the rest of the project. Every leaf has a `weight`
parameter, so the 101st match establishes truncation just after the first
group. After timing, the driver broke the last leaf. The sparse query reported
one skipped source. The truncated query reported zero skips. A truncated
response says nothing about the health of unvisited modules.

Use the same Linux setup as above with this wheel installed. CPU 24 on the
same shared workstation, Btrfs, one-minute load 8.16 before and 7.83 after.
Results cover fresh CLI calls with warm filesystem caches. UI latency and
interactive typing were outside this trial.

```sh
TMPDIR="$PWD/target/discovery" taskset -c 24 target/discovery/venv/bin/python -IB \
    benchmarks/adaptive_search.py "$WHEEL" > target/discovery/search.json
```

| Artifact | SHA-256 |
| --- | --- |
| Wheel | `4551b6ddbccc6b1964867441d65a1fa20443b5a9ab38d77cc014cbabdc77a904` |
| Installed CLI | `7f6e4491abb8972a64d610be0ad3a79e6693fefcac77922ccfc5608fbb732ec7` |
| Local search report | `c08e405051ff8b9983dcf2f5ceac5a1793fb520b7dfd2e187f9bc5e37dc0d070` |
