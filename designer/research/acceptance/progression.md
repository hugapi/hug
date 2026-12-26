# Small changes and visible rules in hug studio

[Progressive Complexity](https://github.com/hugapi/HOPE/blob/13d2c97bbaf8aa5552a8af559daecbe52b7ae777/all/HOPE-331--Progressive-Complexity.md) and
[First-Class Invariants](https://github.com/hugapi/HOPE/blob/13d2c97bbaf8aa5552a8af559daecbe52b7ae777/all/HOPE-332--First-Class-Invariants.md)
apply to every studio host. This is an acceptance plan and a measured
baseline. It does not specify a Python spelling, testing library or new
editor file format.

## Explicit selection in private beta 1

On 26 December 2026, Linux core `de808743` and studio `41bf69fa`
(protocol 28, Flutter preview `9496e208db188509`) opened `greeting(name)`
with no annotation. Choose the local function by name or select it in
the project editor. Preview supplies sample text and identifies the Python
type as unknown. No annotation, registration or configuration is required.
Automatic layout and library discovery keep their existing eligibility rules.

- The installed project session accepted a raw name alongside an integer
  repetition count. It refused a computed default, unknown annotation,
  password and variadic inputs. Changing the name parameter to an integer
  invalidated a reviewed save. Reopening showed a numeric control.
- Offscreen Qt and the browser editor reviewed and saved a label without
  importing the project. After explicit Run, Chromium, Firefox and WebKit
  returned the greeting with `007`, surrounding spaces and empty text intact.
- The Linux Flutter editor under private KWin saved the same label with
  Ctrl+S, Tab and Return. Chromium Flutter reviewed and saved the label
  before a separate app launch returned `Hello 007!`. The import marker
  stayed absent through each editor save.

Reproduce with the named greeting tests in `tests/test_runtime.py`,
`tests/qt_desktop.py`, `tests/test_editor.py` and `flutter/rehearse.py`.
The private compositor exercise is separate from the widget tests.

## Before the fix

On 26 December 2026 the installed Linux pair `2ee3b782` and `ec223895`
(protocol 28) ran these checks through its Rust editor session in fresh
temporary folders. No user project, renderer installation or package changed.

| Change in one file | Observed result |
| --- | --- |
| Define `greeting(name)` returning `f"Hello {name}!"` | Project discovery lists it. Both a named launch and a project selection refuse preview because the control is unresolved. The editor asks for an annotation. This is the first unnecessary step. |
| Add only `: str` to `name` | Preview opens with a required text input. A separate fixture with a top-level import marker left that marker absent throughout inspection and editing. |
| Override the label with `Who` | Review adds exactly two lines to `file.hug.toml`. Reopening returns the override. Python stays byte-identical. |
| Reset the override and reopen | The inferred label returns. A newly created settings file remains empty. A pre-existing comment with CRLF line endings survives byte for byte. |
| Review a new caption, then externally change `str` to `int` | Save refuses the stale revision and leaves the caption out of the file. |

The label change needs only this stored difference.

```toml
[greeting.fields.name]
label = "Who"
```

On the same installed pair, opening a function with
`Annotated[str, hug.NonEmpty()]` returned a text control and
`validation = nonempty` in the editor session. A second function with
`Annotated[str, probe()]` was refused as unresolved. Neither the
metadata factory nor the handler created its marker. These observations
cover the inspection path only. They say nothing about enforcement in
the rendered application.

Reset restores the label even when an empty file remains. If removal is
offered, include it in the reviewed diff and check ownership and revision.
Never remove a file just because it was empty before opening the editor.

## Acceptance walk

Use a disposable directory and an import marker. Run the walk by keyboard
in **each** studio host. Keep separate results for the installed editors
and Flutter preview. Record where someone can stop with working software.
At each step count new concepts, files, decisions, duplicate declarations
and actions to reverse it. Record what changed in the user's task. An
extra confirmation for a new effect earns its place. A second copy of the
same validation rule does not.

1. **Begin in Python.** `print("Hello world")`, then
   `name = input("Name? ")` and `print(f"Hello {name}!")` are complete
   programs. Opening the directory must never run them or prompt for input.
   With no callable, explain how a function makes reuse possible. Leave
   these scripts untouched.
2. **Extract one function.** Select `hug design greeting` and
   `hug design --web greeting`. Offer text entry without requiring an
   annotation, registration, example, page, schema or save. Identify the
   text supplied by this interface and the absence of a declared type.
   Keep explicit unsupported annotations, private bindings and dynamic
   defaults unresolved. On deliberate launch, try `hug ui greeting` and
   `hug web greeting`. Keep `007`, surrounding spaces and an empty string
   intact. A missing argument remains missing. Direct Python remains
   independently callable. Directory discovery alone must never select
   raw text for every untyped helper. Keep library origin and type review
   separate from this local convention.
3. **Make one intent explicit.** Add `: str` and see the source of the
   type change without losing the field identity. Add a docstring, one
   named example or a constraint independently. Add an optional integer
   repetition count to gain a numeric control without breaking the old
   one-argument call. Removing one feature leaves the others useful.
   Loading an example changes only the draft. It runs no validator,
   provider, handler or reader. Show simulated answers as such.
4. **Let the view grow.** Add a second function and verify automatic
   layout before any project settings exist. Change one label, undo,
   redo, save, reopen in the other editor and reset. Repeat with a module
   inheriting a package layout. Reset reveals the current parent value,
   including an intervening parent edit. Never copy inherited values to
   every child. Preserve unknown code and comments. Recheck affected
   sources and settings before save.
5. **Add state and composition independently.** A function may persist
   data without a page. A page may group two stateless tools without a
   store. A selected writer and reader need one explicit connection for
   refresh. Show imports, public columns, guard, destination, storage
   and effects when each becomes relevant. No implicit registration,
   execution or publication. Removing a connection stops refresh without
   deleting data. Undoing source edits cannot undo an application write.

## Show what a rule means before offering a change

When a rule affects the selected field, result, action or record, show
the author where it came from and when it can be checked. Navigate to
the declaration. List verified consumers and unresolved uses separately.
Changing a label or hint can never add, remove or relax a rule. A computed
predicate is opaque until a separately authorized runtime check. A preview
never calls it, even if someone has labeled it pure.

| Decision | Evidence the editor owes the author |
| --- | --- |
| Is the value a number? | Distinguish text entry, declared Python type and conversion. An inferred widget, label or sample is not a rule. |
| May this input proceed? | Identify the input or relationship, public correction and boundary that blocks invocation. Point to every affected field. Preserve safe drafts and make corrections reachable by keyboard from the error summary. |
| What does the implementation promise? | Separate output or state failures from mistakes the user can correct. Never offer a second submission as a way to check the first write. |
| Where does the rule hold? | For direct Python, CLI, HTTP, desktop and web, distinguish enforced, advisory, unsupported and unknown. A help line or schema describes only the representable part. A missing required check must block that adapter. |
| How strong is the evidence? | Separate declaration, static finding, observed example, bounded property trial and proof. Report the exact scope and revision. A skipped check or passing sample leaves all broader claims open. |

## Shipping acceptance

Use only synthetic data and a handler call counter. Compare the same
revision in inspection, studio, docs, schema, tests and each selected
adapter. Keep these criteria open until the corresponding paths run.

- [ ] A plain float accepts a signed temperature. Adding one finite,
  nonnegative weight declaration affects shipping alone. Its origin and
  inclusive zero appear beside the control and in help. Changing a label
  to “Weight (kg)” does not change the units, conversion or bounds.
- [ ] Submit zero and expect zero. Submit ten and expect 12.5 domestically
  and 45 internationally. Each valid submission invokes the handler once.
  Negative, malformed, infinite and NaN requests never reach it. Exercise
  the authoritative boundary independently of client controls. Keep
  conversion failures distinct from well-formed values outside the domain.
- [ ] Add a rule spanning two fields. Check only after both convert.
  A shared declaration has one source even when two forms display it.
  An ordinary Python call retains normal Python behavior unless the
  author explicitly arranges enforcement there. Verify this separately.
- [ ] Break an independently declared output guarantee with a controlled
  implementation returning a negative price. Count exactly one call.
  Withhold the result and success event. Report an implementation failure. Do not blame
  the inputs, display unchecked private output or infer a replacement
  expectation. If the predicate itself fails to run, report that separately.
- [ ] Tighten the lower bound. Show that the zero example and any zero
  default now conflict. Identify affected forms and callers before save,
  preserve expectations and require a fresh review after a concurrent
  change. Reverting the rule restores the earlier behavior.

## Synthetic log acceptance

Start with an empty disposable store. Give two fictional entries stable IDs.
Record a feed, then a diaper change. Correct the first entry's note.
In a trusted test, compare the records by ID before and after the operation.
Keep this exercise entirely in the test fixture.

- [ ] Both IDs remain, the count stays two and only the selected note
  changes among application fields. Preserve both event times. Verify
  after restart. Deleting and inserting under a new ID fails even when
  the visible count is correct. Pagination and filtered row counts
  cannot establish this property.
- [ ] Use two sessions with the same old revision. Commit a correction in
  the first and reject the second stale correction inside the transaction.
  Distinguish the stored ID from a row number or widget key. Reordering
  the list cannot retarget the edit. Missing ID, invalid input and denied
  access leave the store unchanged.
  Test a transactional failure before commit. Distinguish that rollback
  from a broken promise after commit or an unknown outcome after loss of
  contact. Never assert that arbitrary external effects were reversed.
- [ ] Fail the linked read after a successful correction. Show that the
  write succeeded, mark the view stale and retry only the permitted read.
  Assert the writer's call count did not increase.
- [ ] Only after separate approval, exercise generated cases or sequences
  against named adapters with a seed, finite call budget and reset plan.
  Reset between trials, retain state within each sequence and stop on
  failed reset. No new calls may start after cancellation or budget expiry.
  Shrinking consumes the same budget and requires a fresh equivalent store.
- [ ] Offer a reduced synthetic sequence for review. Exclude real records,
  credentials and private outputs. Choose the expected property independently,
  review the exact example diff, save explicitly and verify that the
  regression fails before repair and passes afterward. Discarding the
  proposal must leave no new example.

The [equipment exercise](offline-log.md) covers parts of the correction
workflow. It does not establish a general state-rule implementation,
transactional guarantees or generative test support.

## Where to look when a step costs too much

Use [the revised proposals](https://github.com/hugapi/HOPE/tree/13d2c97bbaf8aa5552a8af559daecbe52b7ae777/all)
for the canonical decisions. Check these transitions together.

| HOPEs | Cost to catch | Simplification to verify |
| --- | --- | --- |
| 300–306, 321–322, 328 | Requiring a package, types, wrappers or a second signature before seeing a local function | Use the source description and selected interpreter. Keep library provenance and trust review separate. |
| 307–311, 326, 329–330 | Rebuilding controls to change host or adding routes just to see a second tool | Use the automatic layout and shared field identity. Introduce a page only for explicit composition. |
| 312–313, 325 | Conflating a display choice with storage, reader access or an event | Review each new capability separately and preserve the writer when the connection is removed. |
| 314, 317–320, 324, 327 | Copying field rules into docs, examples, client checks or a second test oracle | Project one declaration. Report lost semantics. Keep expected results independent and disclosure explicit. |
| 315–316, 323 | Measuring only first launch or treating a lost response as a failed write | Compare first, fifth and tenth edits. Record outcomes, calls, retries and recovery without recording personal values. |
