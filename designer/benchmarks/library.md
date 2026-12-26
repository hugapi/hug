# Browsing a package with 1,000 modules

The [driver](library.py) starts a fresh editor for each observation. It
opens a re-export, lists a branch with 1,000 immediate modules and selects
the final module with 1,000 functions. Each review is measured on its
second request in that process. The package includes a malformed sibling.
The driver checks the listing and selected origin, verifies the stale
revision refusal, compares the Python tree and checks for import and
invocation markers. It never redeems a launch approval or saves a page.

Use the [installed wheel pair](../INTEGRATION.md#trusted-signature-inspection-protocol-28)
with this checkout. From the designer directory on Linux run

```sh
taskset -c 4,5,20,21 python -IB benchmarks/library.py --modules 1000 --functions 1000 --samples 100
```

One launch warms caches and is discarded. The shared host ran Linux
x86-64 and CPython 3.15.2. Its one-minute load average was 1.14 at the
start and 1.13 at the end. The [raw observations](library-linux-79974018.json)
include executable and driver hashes, response sizes and nanoseconds.

| Phase | Median ms | p95 ms | p99 ms |
| --- | ---: | ---: | ---: |
| Launch through parsed first catalog | 25.68 | 32.04 | 33.24 |
| List 1,000 modules | 2.48 | 2.93 | 3.00 |
| Fetch 1,000 functions | 10.16 | 12.59 | 13.23 |
| Parse the 1,000 functions as JSON | 2.58 | 3.84 | 4.26 |
| Review the last function | 7.99 | 9.76 | 9.90 |
| Review the re-export | 0.30 | 0.40 | 0.45 |
| Review a page containing the re-export | 0.53 | 0.64 | 0.68 |

List, fetch and review include a new loopback connection, the request,
response transfer and UTF-8 decoding. JSON parsing is timed separately.
The initial catalog returned 1,315 bytes, the branch 72,258 bytes and the
selected child 662,274 bytes. This measures which data crossed the editor
connection. It does not trace file reads, measure visible rendering or
predict the time a person needs to find a function.
