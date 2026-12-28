# Rebuild the product compatibility report

Use Python 3.12 from the Hug checkout. The generator reads local evidence
and the checked-in benchmark manifests. It needs no installed Hug package,
does not import benchmark code and never invokes a target. The resulting
HTML file works directly from disk. Search across sections by package,
callable, module or status. With scripting disabled, use the browser's Find
command in the expanded report.

## Compare two builds

Keep each trial in a fresh directory with a file named `revision` containing
the tested Git commit. Supply the actual source identity for **each**
receipt. Include renderer pins or overlay descriptions in that label when
applicable. Exact label equality with `--revision` determines freshness.
The tool cannot independently attest which code produced a receipt.

For example, from the repository root with `before` and `after` set to
your evidence directories, run

```sh
base=$(cat "$before/revision")
trial=$(cat "$after/revision")
python -IB tools/compatibility_report.py "$after/product.html" \
  --revision "$trial" \
  --baseline-matrix "$base" "$before/matrix.json" \
  --matrix "$trial" "$after/matrix.json" \
  --baseline-generated "$base" "$before/generated.json" \
  --generated "$trial" "$after/generated.json" \
  --baseline-stdlib "$base" "$before/stdlib.json" \
  --stdlib "$trial" "$after/stdlib.json" \
  --baseline-rendered "$base" "$before/rendered.json" \
  --rendered "$trial" "$after/rendered.json" \
  --holdout "$trial" "$after/holdout.json" \
  --composition "$trial" "$after/composition.json" \
  --session "$trial" "$after/session.json" \
  --pty "$trial" "$after/pty.json" \
  --seven "$trial" "$after/seven/local.json" \
  --seven "$trial" "$after/seven/adapted.json" \
  --seven "$trial" "$after/seven/stub.json" \
  --seven "$trial" "$after/seven/objects.json"
```

Omit unavailable options. Missing sections stay visible. A supplied file
that cannot be read is an error. To retain a historical measurement, pass
its original label. For example, if holdout selection happened *after*
the installed baseline, add `--baseline-holdout "$first_dev_revision"
"$first_dev/holdout.json"` for the original development run. Preserve
first attempts and serial retries separately.

Repeat `--artifact REV FILE` to hash supporting files such as core and
Flutter wheels. Sources shows file names, SHA-256 digests and available
interpreter, platform, dependency and manifest identifiers. Only use
reviewed public fixtures. Labels, names, options, rendered run notes, expected object displays
and package metadata appear in the file. The report omits raw call replies,
exception messages, absolute input paths and generated source.

## Evidence contracts

Follow the ecosystem trial instructions in `benchmarks/ecosystem/README.md` in the source checkout
for the installed-wheel measurements. Keep execution in disposable
environments with the reviewed dependency lock. Preserve the frozen
inputs and expected outcomes. The report checks package and target sets,
manifest digests, the holdout lock and the supplied inputs and expectations
where recorded. Counts come from rows. Signatures with at least one typed
input may still lack other annotations.

| Option | Evidence and interpretation |
| --- | --- |
| `--matrix` | Full `audit.py` JSON. CLI success, literal display, reviewed semantic match, direct transport responses and handwritten adapter outcomes have separate denominators or columns. Direct-only receipts lack wrapper evidence. |
| `--holdout` | `holdout.py` JSON. The independent oracle uses exact JSON values. A parsed wrapper and a displayed terminal result each measure a separate step. |
| `--generated` | `generated.py` JSON. Count each target once across default and selected recipes. An optional generated method arm has its own expanded score. |
| `--composition` | `composition.py` list of explicit local projections. A missing match or an error cannot earn credit. |
| `--seven` | One `seven.py` JSON file per fixture, all from the same build. The plan must be inert. Require all seven named checks, the deliberate failure exit and restoration of the planned fixture revision. |
| `--stdlib` | Standard library audit (`benchmarks/stdlib.md` in the source checkout) JSON from `--exercise`. Paths include aliases. Executed examples are a separate sample. |
| `--distinct` | Optional list of pairs `[enabled_path, canonical_name]`. Group the static declared origin, original name and method owner. This only estimates distinct operations. A different source must carry its own label. |
| `--rendered` | Host summaries keyed by `native` and `web` with `rows` containing `module`, `symbol` and `status`. Optional `native_supplement` and `combined_native` retain their own rows. Preserve interrupted `native_first`, `web_first` and `web_repeat` attempts with every planned row, marking the interrupted step `blocked` and later steps `unmeasured`. Document any combined runs in a public `run_note`. Count unique passing module names within each group. |
| `--visual` | Real host object journeys as a JSON list with public `host`, `journey`, `observation` and `status` fields. Only `passed` earns credit. Label the actual core and renderer pair. |
| `--session` | Worker journey list with `target`, `method`, `expected` and boolean `matched`. No rendering claim. |
| `--pty` | `terminal_objects.py` journey list, or a summary's `pty` list. Uses `passed` for the visible follow-up check. |

Use `--baseline-` variants for matrix, holdout, generated, stdlib, distinct
and rendered inputs. The two measurement sets can use different directories
for every option. Never relabel an older receipt as current.

## Check a rebuild

Run `python -IB -m unittest discover -s tests -p test_compatibility_report.py`.
Open the HTML in an offline Chromium context at desktop and phone widths.
Check every section for horizontal overflow, search for a target shared
by multiple sections, try an unmatched query, clear it and navigate by
keyboard. Confirm the rendered suite's source labels and inspect the
limitations before sharing any total.
