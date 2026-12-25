#!/usr/bin/env bash
# On a Linux x86-64 host, from the checkout root.
set -euo pipefail
engine=${CONTAINER_ENGINE:-docker}
image=quay.io/pypa/manylinux_2_28_x86_64@sha256:bebc4d849e2a03ded5255f6ab2bc20accf34e892eb2f2e5d9d8341acf8836058
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work"/{source,output}
# Stage only build inputs. Never relabel the checkout or mount credentials.
cp -R --parents Cargo.toml Cargo.lock MANIFEST.in LICENSE README.md pyproject.toml setup.cfg setup.py \
    crates python/hug docs examples research tests/test_*.py tools/check_wheel.py \
    packaging/build-manylinux.sh "$work/source"
"$engine" run --rm -v "$work/source:/source:ro,Z" -v "$work/output:/output:Z" \
    "$image" bash /source/packaging/build-manylinux.sh
"$engine" run --rm --network none -v "$work/source:/source:ro,Z" \
    -v "$work/output:/output:ro,Z" "$image" bash -ec '
        for version in 311 312 313 314 315; do
            python=/opt/python/cp$version-cp$version/bin/python
            "$python" --version
            "$python" -I -B /source/tools/check_wheel.py /output
        done'
if [[ $# == 1 ]]; then
    mkdir -- "$1"
    cp "$work"/output/* "$1/"
fi
