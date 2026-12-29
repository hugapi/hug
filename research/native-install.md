# Cost of the optional native interface on Linux

Keep Qt optional. An offline install of `hug[native]` added **84,884,804
wheel bytes** and **240.65 MiB of installed files** to this build. A plain
CLI quote loaded no PySide6 modules in either environment.

| Measure | Base Hug | Hug with native extra |
| --- | ---: | ---: |
| Combined wheel bytes | 5,755,294 | 90,640,098 |
| Installed file lengths | 14.75 MiB | 255.40 MiB |
| Offline install, ms | 349.05 (346.73–434.56) | 865.61 (861.47–885.50) |
| CLI peak RSS, MiB | 16.58 (16.52–16.59) | 16.58 (16.51–16.58) |
| Qt peak RSS, MiB | n/a | 74.34 (74.20–74.39) |

Timing and RSS report the median with the full range in parentheses.

Seven paired trials alternated base-first and native-first. Each used a
new CPython 3.12.16 virtual environment without system site packages or
seeded pip. External pip 26.1.2 installed from three local wheels with
the index and pip cache disabled. Installation time includes pip startup,
dependency resolution, unpacking and bytecode compilation. Downloads,
host libraries and environment creation are excluded. The host was a
shared Linux x86-64 workstation with glibc 2.44, Btrfs and warm filesystem
caches. The driver and children inherited logical CPUs 2 and 3.

Disk numbers sum regular file lengths added to the environment, excluding
symlinks. They do not predict allocated blocks or filesystem compression.
Each quote used a fresh process. Linux `VmHWM` at Python exit measures
the worker's high-water RSS including shared pages. It excludes other
processes. CLI and offscreen Qt workloads check 12.5 and 45.0 respectively
on the [same function](../examples/shipping/file.py). The desktop probe
uses the event-loop driver (`7d29a570:benchmarks/native_startup.py`) with the
optional packages installed from wheels. This is a local footprint
measurement, independent of the [startup study](../benchmarks/native_startup.md).

## Linux libraries

The install resolved PySide6 Essentials and Shiboken 6.12.1, both tagged
`cp310-abi3-manylinux_2_34_x86_64`. The wheels include Qt itself. No
system PySide package, Addons package, browser or running display server
was needed for the offscreen checks.

Host shared libraries still matter. Inspection with `readelf -d` and
`ldd` on this installation found the following dependencies among others.

- Bundled Qt Gui declares `libEGL.so.1`, `libGL.so.1`, `libX11.so.6`,
  `libxkbcommon.so.0`, FreeType, Fontconfig, GLib and GThread. Bundled
  Qt DBus links `libdbus-1.so.3`. An offscreen setting cannot fix a
  missing EGL library during Python import.
- The offscreen plugin still links X11, GL and xkbcommon. The XCB
  plugin additionally needs libraries including xkbcommon-x11,
  xcb-cursor, xcb-icccm, xcb-image and xcb-keysyms. The Wayland plugin
  links wayland-client and wayland-cursor. Their dependencies resolved
  on this machine. Interactive X11 and Wayland sessions remain untested.
- A successful Python dependency check alone cannot establish that a
  runner can initialize Qt. Import QtWidgets, construct a window and
  exercise the selected platform plugin before distribution.

## Reproduce from a checkout

Use a trusted wheelhouse containing only the three wheels below. Choose
a CPython 3.12 driver environment with pip. Adapt the CPU mask to the
host. The driver (`7d29a570:tools/check_native_install.py`) checks installed
distribution locations, quote results and optional imports and emits
ordered samples and wheel digests. It uses no network.

```sh
taskset -c 2,3 python -IB tools/check_native_install.py wheelhouse --samples 7
```

| Artifact | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 release-mode Linux x86-64 from 4fcfcd49 | `197692dadc4492ad76299b8639364cd78e790de6566ce890530e24bf6b09d427` |
| PySide6-Essentials 6.12.1 | `a00502f8690532b30eb5a40fc2b9268cb43448c668030812f29b542c09f5cec2` |
| shiboken6 6.12.1 | `d03e14ac31e1c14929ac3962120000165a14d87ffef518c6b06457786c1b6f03` |

A separate fresh CPython 3.12 environment using these two Qt wheels and
Hug wheel `2d55e739d82e9827498b01a612ed82f835f72064c799021f898a3a6eca7ac858`
passed 55 installed desktop tests including generated board, keyboard
and [accessibility](native-accessibility.md) checks. The base-only
missing-extra case and an image conversion test requiring Pillow and
packaging skipped. This independent trial checks a newer desktop build.
