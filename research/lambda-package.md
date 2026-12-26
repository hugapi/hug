# Lambda ZIP trial · 26 December 2026

Use an **on-demand Lambda event function** with direct synchronous invocation.
A managed CPython 3.12 runtime can import Hug's CPython stable-ABI extension
and run ordinary application modules. The initial x86-64 target matches the
Linux wheel and emulator used here. Deployment does not require an HTTP
front door, a separate runtime process or a running container registry.
Hug's Rust binder remains authoritative at invocation.

## Build and review offline

From a trusted directory containing a public `greeting` in `file.py`, use
the installed Hug CLI. The build has no AWS account or dependency resolver.

```sh
hug deploy greeting --aws --build greeting.zip
python -Im zipfile -l greeting.zip
```

A source file ships in full, **including unrelated definitions, comments
and constants in that file**. Review the selected files for secrets.
An explicit function name limits invocation. It cannot make other code
in the same file private from those able to download the deployment.
The offline plan lists the contents and SHA-256 of the actual ZIP.
Files keep stable order, timestamps and permissions. Another source edit,
different dependency bytes or a changed runtime can change this digest.

When `file.py` imports `words.py`, add `--module words.py`. Repeat the flag
for other trusted Python modules below the same folder. Supply
`--module __init__.py` for a relative import from the enclosing package.
An import check catches missing direct top-level module names. It cannot
resolve dynamic imports, check every submodule or infer a lockfile.
It uses the build interpreter's standard-library names as a guide.

Pass a trusted wheel path with each `--wheel`. Use a project lock and
existing Python tooling to resolve **all** required dependencies for
CPython 3.12 on x86-64 Linux first. The package builder has no installer,
build hooks or dependency solver. It reads wheel members, screens common
platform and path errors and rejects shadowing of the runtime, startup
hooks, conflicting files and unsupported layouts such as `.data/`.
An accepted wheel may still need external shared libraries, data files
or a newer interpreter. Test it in the target environment.

[Hug's package builder](../python/hug/_lambda_package.py) ships a small
root handler, a static operation description, the selected source files
under `_app/`, explicit dependencies and wheel-recorded Hug code and
licenses. It checks installed runtime hashes against wheel RECORD.
A trusted installation is assumed. Project folders, secrets files,
local databases, installed development tools and virtual environments
are never recursively copied. The compiler and desktop dependencies
stay outside the artifact. The source and each extra module are limited
to 1 MiB. The builder limits a direct upload to 50 MiB compressed and
requires less than 250 MiB expanded, based on
[Lambda quotas](https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html).
Read [AWS Python deployment packaging](https://docs.aws.amazon.com/lambda/latest/dg/python-package.html)
for handler layout and wheel compatibility.

## Native compatibility

[Amazon Linux 2023](https://aws.amazon.com/blogs/compute/introducing-the-amazon-linux-2023-runtime-for-aws-lambda/)
uses glibc 2.34. The original workstation extension referred to glibc 2.39
symbols. The packager rejects it conservatively. Python's stable ABI alone
says nothing about the Linux libraries. A Linux wheel built against an
older glibc works here. Use the [portable build](../packaging/README.md)
or, to reproduce the development cross-link on Linux x86-64, install
`ziglang==0.14.1` into a separate build environment alongside the normal
build requirements. Use a private directory and a fresh Cargo target.

```sh
work=$(mktemp -d)
cat > "$work/zig-cc" <<'SH'
#!/bin/sh
exec python -Im ziglang cc -target x86_64-linux-gnu.2.28 -Wno-unused-command-line-argument "$@"
SH
chmod 700 "$work/zig-cc"
export CARGO_BUILD_TARGET=x86_64-unknown-linux-gnu
export CARGO_TARGET_DIR="$work/target"
export CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER="$work/zig-cc"
python -IB -m build --no-isolation -o "$work/dist"
```

This method keeps the Linux platform tag. It does not certify a manylinux
wheel. The test extension required glibc up to 2.28. A different host
build or an Arm destination needs its own checks. A custom runtime would
add maintenance for the Lambda Runtime API and interpreter lifecycle.
A layer would introduce another artifact requiring version coordination.
Reconsider a container image for dependencies that exceed ZIP limits.

## Repeat the local test

With the candidate wheel installed and Podman available, prefetch the
[official Lambda base image](https://docs.aws.amazon.com/lambda/latest/dg/python-image.html)
once. The rehearsal uses the image's Runtime Interface Emulator and
language runtime client on loopback **inside** each ephemeral container.
It has no network route, host port, AWS credentials or account calls.
Only the temporary task folder is mounted, read-only.

```sh
podman pull public.ecr.aws/lambda/python@sha256:9935ca3dbb043ffd9655914870cb24ee6700649cb69782761c630a5c4d490eb6
python -IB tools/lambda_smoke.py
```

For the extra dependency trial on a CPython 3.12 Linux x86-64 host,
fetch the two wheels once before the isolated test. Replace the download
step with the equivalent local wheelhouse when offline.

```sh
deps=$(mktemp -d)
python -m pip download --only-binary :all: --no-deps -d "$deps" six==1.17.0 MarkupSafe==3.0.3
python -IB tools/lambda_smoke.py --wheel "$deps"/six-*.whl --wheel "$deps"/markupsafe-*.whl
```

[Smoke test](../tools/lambda_smoke.py) and [inside-container client](../tools/lambda_probe.py)
use fictional data. The greeting calls a sibling module. The optional
dependency trial imports pure Python six and the compiled MarkupSafe
extension. Shipping accepts zero and ten, rejects negative weight without
writing the invocation marker, and withholds a deliberately negative result.
[Package tests](../tests/test_lambda_package.py) independently check
inert inspection, deterministic contents, refusal and clean execution.

## Measurements

Development wheel SHA-256
`b4179cbac15a1cee31e4694d0f09ea1d0337ffeebebf9890481091c23d84600a`.
The isolated base image reported CPython 3.12.16 and glibc 2.34.
The installed CLI generated a 1,815,600 byte ZIP for a standalone
two-line greeting with Unix mode 0600. A separate test with a relative
import, `--module words.py --module __init__.py`, returned Hello Ada
after extraction and execution without site packages. All five packaging
tests passed. The table shows one observed RIE session per row.

| Trial | ZIP bytes | Build ms | First session ms | Warm median ms |
| --- | ---: | ---: | ---: | ---: |
| Handwritten Python greeting | Unpacked | — | 30.75 | 0.64 |
| Hug greeting with local module | 1,815,758 | 91.31 | 70.39 | 0.71 |
| Hug greeting with module, six and MarkupSafe | 1,849,713 | 84.11 | 69.78 | 0.70 |
| Shipping with bounds | 1,815,766 | 86.23 | 72.41 | — |

The first session starts after the emulator socket accepts connections.
It includes the first invocation plus, for Hug, an initial description
request. Warm medians cover 20 subsequent invocations within one container.
The handwritten handler returns a string directly and lacks Hug's binding
and projection checks. Host load and filesystem caches were uncontrolled.
These are local implementation observations. IAM, network latency, actual
Lambda cold starts, deployment, memory allocation and cost remain unmeasured.
