# Decode each page with one parser

A 20-row page previously constructed 20 JSON decoders. The standard
`json.loads` shortcut for an existing decoder does not apply when the
caller supplies a hook to reject duplicate keys. [The store](../python/_hug_dev/store.py)
now creates one decoder per nonempty page of text records. It still
checks every key, field type, integer bound and timestamp.

In this local trial all 12 paired blocks for each populated 20- and
100-row case had lower median time on the changed implementation.
The clock covers `recent()` and public projection of every returned row.
It excludes rendering and HTTP. These percentages cannot predict the
speedup of an entire application.

| CPython and raw samples | Memory, 20 rows | Memory, 100 rows | SQLite, 20 rows | SQLite, 100 rows |
| --- | ---: | ---: | ---: | ---: |
| [3.11.15](results/linux-store-decode-311.json.gz) | −9.6% | −10.3% | −7.7% | −9.3% |
| [3.12.16](results/linux-store-decode-312.json.gz) | −13.1% | −14.8% | −10.7% | −13.1% |
| [3.15.2](results/linux-store-decode-315.json.gz) | −13.4% | −14.5% | −10.0% | −13.0% |

The table shows the median of the twelve within-block percentage changes.
On 3.12, the medians of block medians for a 20-row SQLite read were
204.34 and 182.69 µs. With 100 rows they were 807.31 and 701.73 µs.
Single-row changes ranged from −0.1% to −2.0% across both backends
and all three interpreters. Treat small differences as inconclusive.
An early variant returned an empty tuple directly to the Page constructor.
Its empty memory read was about 0.1 µs slower in a local diagnostic.
Using a list like populated pages removed that difference. Empty SQLite
cases exercise the missing-file path, which opens no connection.

## Correctness boundaries

The parser belongs to a single read. This avoids sharing mutable parser
state between callers, including the key memo used by the pure Python
JSON scanner. Concurrent readers need no new lock. The store writes text.
If SQLite returns bytes, `json.loads` still handles encoding detection
and duplicate rejection for that row. The [storage tests](../tests/test_store.py)
cover concurrent page reads, parser construction counts, UTF-16 input,
duplicates and malformed data. All 17 tests passed on CPython 3.11 through
3.15 with the modified module overlaid on the installed wheel. Free-threaded
builds were outside the trial.

## Reproduce

Use a trusted checkout with the changed module and an environment with
the prior wheel installed by local path. The [driver](store_decode.py)
loads only the candidate store module from this checkout. Both variants
use the installed wheel's page class and projection implementation.
The Linux desktop69 wheel had SHA-256
`e19bdc596e8a435fd53f8f85e0b458213d8f0e400cd0738e6fb0872af5c2196b`.
The archives include module and driver hashes.

```sh
mkdir -p target/decode-tmp
export TMPDIR="$PWD/target/decode-tmp"
taskset -c 4,5,20,21 python -IB benchmarks/store_decode.py --run trial.json.gz
python -IB benchmarks/store_decode.py --check benchmarks/results/linux-store-decode-312.json.gz
```

Each row prints the backend, row count, installed and changed median
times in microseconds, median paired percentage change and number of
blocks with lower medians. The offline check needs only the standard
library. Running the experiment requires the wheel.

Seed 101 records for nonempty cases, including a private email, Unicode
text and an aware timestamp. Each pair reads identical content. SQLite
readers use the same file. Memory stores are populated separately. After
ten warmup reads per variant, run 12 blocks of 64 reads per variant,
alternating which runs first. Each recorded duration is in nanoseconds.
After stopping each timer, check the complete projected page against the
expected newest-first rows and cursor. Any mismatch aborts the trial.

The shared Linux x86-64 workstation used an AMD Ryzen AI Max+ 395, Btrfs,
warm filesystem caches and logical CPUs 4, 5, 20 and 21. Other work
continued. One-minute load averages at trial boundaries ranged from
7.06 to 7.50. SQLite was 3.53.1 on Python 3.11 and 3.54.1 on the others.
Each trial used a single reader. Concurrent correctness checks do not
establish throughput under contention.
