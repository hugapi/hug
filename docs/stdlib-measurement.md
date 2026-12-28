# Reading the standard-library restrictions

Run `python -I benchmarks/stdlib.py > inventory.json` with the wheel under
test installed. The default audit describes operations without invoking
them. See [the execution samples](stdlib-eligibility.md#reproduce-the-measurements)
for separate evidence.

Under `eligibility`, start with `with_stubs.all` or `source_only.all`.
Each callable path has one status. Multiple modules may expose the same
underlying operation. The `unsupported` counts pair the first unmet
requirement with the displayed reason. A missing preview uses the
declaration reason and empty messages fall back to the status.

Only an explicit unreviewed message under `explorer_restriction` contributes
to `unreviewed`. These are inferred groups for planning reviews. The explorer
doesn't say why an operation hasn't been reviewed.

* For instance methods, look up the enclosing class by qualified name in
  the same module. Count the first applicable condition — absent class
  preview, missing signature, incomplete controls, disabled or enabled.
  The default class preview can differ from the receiver overload a
  reviewed method would use.
* For other callables, count empty signatures first, then signatures with
  only optional inputs. Among the rest, any missing required annotation
  takes precedence. The scalar group requires every required spelling to
  be `str`, `int`, `float`, `bool`, `bytes` or `None`. All others go in
  `required_other_annotations`. This comparison doesn't expand aliases.

For example, `with_stubs.unreviewed.family.xml` includes XML submodules.
Compare it with the individual module's `with_stubs_eligibility.unreviewed`.
The `unreviewed.shape.*` counts partition the same paths by the callable's
own signature, excluding receiver construction. Each split sums separately
to the same total. Even a zero-input operation can have consequential effects.
