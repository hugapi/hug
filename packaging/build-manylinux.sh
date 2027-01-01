#!/usr/bin/env bash
# Inside the pinned PyPA build container.
set -euo pipefail
cd "$(mktemp -d)"
cp -R /source/. .

curl -fsSLo rustup-init https://static.rust-lang.org/rustup/archive/1.29.4/x86_64-unknown-linux-gnu/rustup-init
echo 'dd881cd289f588cae10e098b675fe77e2dc66cba7246a2ef2381f33a0f363c13  rustup-init' | sha256sum -c -
chmod +x rustup-init
./rustup-init -y --no-modify-path --profile minimal --default-toolchain 1.100.0
export PATH="/opt/python/cp312-cp312/bin:$HOME/.cargo/bin:$PATH"
export PYO3_PYTHON=/opt/python/cp312-cp312/bin/python
python -m venv /tmp/build
export PATH="/tmp/build/bin:$PATH"
python -m pip install --only-binary=:all: hatchling==1.33.0 build==1.6.1 setuptools==84.2.1 setuptools-rust==1.14.0
rustc -vV
cargo -V
python --version
auditwheel -V
cargo fetch --locked
export CARGO_NET_OFFLINE=true
python -I -m build --no-isolation --outdir /tmp/dist
auditwheel show /tmp/dist/*.whl
auditwheel repair --only-plat --plat manylinux_2_28_x86_64 -w /output /tmp/dist/*.whl
auditwheel show /output/hug_dev-*-cp311-abi3-manylinux_2_28_x86_64.whl
cp /tmp/dist/*.tar.gz /output/
for part in core cli; do
    python -I -m build --no-isolation --wheel --outdir /output "packages/$part"
done
sha256sum /output/*
