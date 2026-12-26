#!/usr/bin/env bash
# On a Linux x86-64 host, from the checkout root.
set -euo pipefail
engine=${CONTAINER_ENGINE:-docker}
image=quay.io/pypa/manylinux_2_28_x86_64@sha256:bebc4d849e2a03ded5255f6ab2bc20accf34e892eb2f2e5d9d8341acf8836058
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work"/{source,output,upgrade}
if (( $# > 3 )) || { (( $# == 3 )) && [[ $3 != --protocol-upgrade ]]; }; then
    echo "Usage: bash packaging/portable.sh [new-directory [trusted-previous.whl [--protocol-upgrade]]]" >&2
    exit 2
fi
if (( $# >= 2 )); then
    # Keep the upgrade driver and old wheel out of the online build.
    [[ -f "$2" && "$2" == *.whl ]] || { echo 'Expected a previous wheel.' >&2; exit 2; }
    cp -- "$2" tools/check_upgrade.py tools/check_wheel.py "$work/upgrade/"
    cp -R "$(python -I -c 'import packaging; print(packaging.__path__[0])')" "$work/upgrade/packaging"
fi
# Stage only build inputs. Never relabel the checkout or mount credentials.
cp -R --parents Cargo.toml Cargo.lock MANIFEST.in LICENSE THIRD_PARTY_NOTICES.txt README.md pyproject.toml setup.cfg setup.py \
    crates python/hug docs examples research tests/test_*.py benchmarks/*.py \
    browser_tests/{test_library_browser,test_shipping,test_accessibility,test_unstyled,test_tracker,dev_server}.py \
    benchmarks/html_control.html benchmarks/html-requirements.txt \
    tools/check_wheel.py tools/check_upgrade.py tools/verify_pair.py tools/check_docs.py tools/check_proxy.py tools/check_interruption.py tools/compare_wheels.py \
    tools/beta/*.py tools/beta/*.bash \
    tools/check_notices.py tools/check_reproducibility.py packaging/notices/ruff-LICENSE \
    packaging/owner-guide.md packaging/build-manylinux.sh "$work/source"
"$engine" run --rm -e SOURCE_DATE_EPOCH -v "$work/source:/source:ro,Z" -v "$work/output:/output:Z" \
    "$image" bash /source/packaging/build-manylinux.sh
# Keep test output and diffs in the log. Only the short report goes to
# stdout here. The container never receives the runner's summary path.
status=0
"$engine" run --rm --network none -v "$work/source:/source:ro,Z" -v "$work/upgrade:/upgrade:ro,Z" \
    -v "$work/output:/output:ro,Z" "$image" bash -ec '
        receipts=$(mktemp -d)
        echo "### Linux portable wheel verification"
        failed() { echo "- **Failed** on ${label:-cp$version} during $stage. See the job log."; }
        trap failed ERR
        for version in 311 312 313 314 315; do
            python=/opt/python/cp$version-cp$version/bin/python
            stage="interpreter startup"
            label=$("$python" --version)
            echo "$label" >&2
            stage="offline wheel and form checks"
            "$python" -I -B /source/tools/check_wheel.py --forms /output --receipt "$receipts/$version.json" >&2
            if [[ $version != 311 ]]; then
                stage="receipt comparison with Python 3.11"
                diff -u "$receipts/311.json" "$receipts/$version.json" >&2
            fi
            if [[ -f /upgrade/check_upgrade.py ]]; then
                stage="upgrade checks"
                "$python" -I -m pip --version >&2
                "$python" -B /upgrade/check_upgrade.py "$@" /upgrade/*.whl /output/*.whl >&2
            fi
            echo "- $label passed"
        done
        echo
        echo "Verified matching artifacts and embedded manual across CPython 3.11–3.15"
        echo
        stage="receipt display"
        printf "    "
        cat "$receipts/311.json"' verify "${@:3}" > "$work/report" || status=$?
cat "$work/report"
if [[ -n ${GITHUB_STEP_SUMMARY:-} ]]; then
    cat "$work/report" >> "$GITHUB_STEP_SUMMARY"
fi
if (( status )); then exit "$status"; fi
if (( $# >= 1 )); then
    mkdir -- "$1"
    cp "$work"/output/* "$1/"
fi
