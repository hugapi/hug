> Historical measurements. The widget drivers were retired after `7d29a570`. Use that revision to reproduce the old procedure.

# Fresh native shipping windows on Linux

A fresh `hug ui --native calculate_shipping` process reached enabled
controls in **106.153 ms at p95** and returned the correct international
quote in **108.838 ms at p95**, measured from just before CLI launch.
Qt processed timer events during every simulated 250 ms wait. This
offscreen trial measures application state and event delivery only.
Perceived usability, physical input, painting on a display, assistive
technologies and interactions with a window manager need separate tests.

[Raw ordered observations](results/linux-native-startup-4fcfcd49.json.gz)
come from an installed Hug 3.0.0a2 release-mode wheel at `4fcfcd49`,
SHA-256 `197692dadc4492ad76299b8639364cd78e790de6566ce890530e24bf6b09d427`.
All 200 processes returned one visible, correct result of 45.0.
The driver (`7d29a570:benchmarks/native_startup.py`) ran 100 unmodified
[shipping](../examples/shipping/file.py) samples, then 100 separate
processes with a timed sleep inserted immediately before the return.
Each row below uses 100 samples and nearest-rank percentiles, in ms.

| Interval | p50 | p95 | p99 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Launch to ready | 97.448 | 106.153 | 122.985 | 125.032 |
| Launch to result | 99.903 | 108.838 | 126.387 | 127.882 |
| Submit to result | 2.294 | 3.244 | 3.555 | 3.690 |
| Slow submit to result | 252.420 | 252.773 | 252.904 | 253.006 |
| Measured sleep | 250.079 | 250.089 | 250.112 | 250.118 |
| Largest gap during each sleep | 10.146 | 10.489 | 10.559 | 12.737 |

## What the clock includes

- Every sample starts a fresh installed CLI in a temporary project.
  An instrumented package initializer creates the QApplication and queues
  a callback. This includes instrumentation overhead and changes the
  location of application creation. The worker still builds and presents
  the native window through its usual launch path.
- The callback records readiness after finding a visible window and
  visible, enabled weight, international and submit controls. It enters
  10, checks international and clicks submit. A queued callback after
  nonempty result text records completion and checks that the output is
  visible and the button enabled. Filesystem caches stay warm. Timings
  exclude installation, shutdown and human think time.
- A precise Qt timer requests a callback every 10 ms. During each slow
  handler's measured sleep the event loop delivered 24 or 25 callbacks.
  The [offline check](test_native_startup.py) counts events strictly
  inside the wait and includes the start and end when measuring gaps.
  A blocked UI followed by a late callback would record zero events and
  the entire wait as a gap. Python sleep releases the GIL. CPU-bound
  code and extensions holding the GIL could behave differently.

The shared Linux x86-64 host used an AMD Ryzen AI Max+ 395, CPython
3.15.2, Qt and PySide6 6.11.2 and Btrfs temporary storage. The client
and worker inherited logical CPUs 4, 5, 20 and 21. Other browser and
Qt checks used CPUs 8–15. Host one-minute load averages at the start
and finish were 4.91 and 6.67. These conditions and the measurement
endpoints differ from the [web measurements](release-review.md).
No relative desktop versus browser speed claim follows.

## Repeat

Use a virtual environment containing a directly installed wheel with
pip's archive metadata and PySide6 available. Choose CPUs available to
your process. The driver emits JSON with nanosecond offsets from launch.
The second command checks the bundled archive without Qt.

```sh
taskset -c 4,5,20,21 python -IB benchmarks/native_startup.py --samples 100 > native.json
python -IB -m unittest discover -s benchmarks -p test_native_startup.py
```
