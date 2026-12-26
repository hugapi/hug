# The same local board on three paths

This is a **scripted reference exercise**. [The task cards](cards.md)
specify the required behavior. An observer starts with approved reference
material and known edits. No one designs a system from scratch in this
exercise. It measures installation, assembly and verification costs.
It cannot tell us how long someone takes to learn the tools, review an
access decision, write the program or deploy it.

| Path | Starting material in the empty project | How the interface appears |
| --- | --- | --- |
| Hug | Copy the trusted Python model, functions and page. | Start `hug dev app.py`. |
| hug studio (web) | Copy only the same Python model and functions. | Use the installed web editor to compose, review and save the page. Compare both files byte for byte to Hug, then start the same worker. |
| Django | Copy the [local reference](django_board) with a model, form, views, templates and command. | Create the schema with `migrate --run-syncdb`, then serve the Django WSGI application on an ephemeral loopback port. |

The two Hug paths use the [tutorial](../../docs/creation.md) and share the
[visual board procedure](../acceptance/test_board_watch.py). The visual
path explicitly picks the page heading, form function, caption, field to
clear, focus target, table reader, public columns, success event and
polling interval. It reviews the resulting Python, sees the absence of
an access provider and approves saving the **local** example. On the
two code paths the supplied files already embody these choices. Counting
the visual inputs as human decisions and the copied inputs as zero would
give a misleading result.

## Reproduce offline

The current drivers use Playwright and the web editor. They mix keyboard
actions with direct form and selection operations. The results cannot
establish keyboard-only access or native editor performance.

Use a clean checkout, Linux, Python 3.12, the [project build tools](../../tools/README.md)
and the [matching Playwright setup](../../benchmarks/browser.md). Prepare
the isolated driver, browser and trusted wheel directory ahead of time.
Keep the checkout revision with the observations. The drivers hash their
own files, but also import helpers and fixtures from the checkout.
Use a fresh directory, with exactly one version of each package. No
production database, test credentials or public endpoint are involved.

```sh
TRIAL=designer/research/trials
RUN=$(mktemp -d)
git rev-parse HEAD > "$RUN/revision"
WHEELS="$RUN/wheels"
python -IB designer/tools/check_install.py --build "$WHEELS"
python -m pip download --only-binary=:all: --no-deps --dest "$WHEELS" \
    Django==5.2.20 asgiref==3.14.0 sqlparse==0.6.1
```

Disconnect from the network, leaving loopback available. Choose available
CPUs, retain the raw observations privately and run each exercise separately.
A single batch is enough for a correctness check. The six-batch commands
run every ordering of the three paths once.

```sh
taskset -c "$CPUS" python -IB "$TRIAL/equivalent.py" "$WHEELS" --batches 6 > "$RUN/boards.jsonl"
taskset -c "$CPUS" python -IB "$TRIAL/compare_edits.py" "$WHEELS" --batches 6 > "$RUN/edits.jsonl"
python -m venv "$RUN/repair"
"$RUN/repair/bin/python" -m pip install --no-index --find-links "$WHEELS" Django==5.2.20
GUIBUILDER_DJANGO_PYTHON="$RUN/repair/bin/python" python -IB "$TRIAL/test_django_repair.py" -v
```

Both timed drivers write one JSON metadata line followed by a row per
completed path. Require exit status zero and all 18 rows per driver for
a six-batch comparison. Keep partial reports on failure. These scripted
records are separate from [owner scores](README.md#score-privately).
Only the disposable copies of the known fixtures should be executed.

## What the first clock measures

[The board driver](equivalent.py) uses monotonic time. Every attempt has
a new virtual environment, empty project and fresh databases. Browser
startup, Python installation, package downloads and wheel building are
outside the clock. Virtual environment creation and offline wheel
installation including `pip check` are timed separately. Application
time begins before assembly, including editor launch for the visual
path. Django's initial schema work is separately identified within it.
Hug creates its database on the first accepted write.

1. Stop the interface clock when both fields are editable in the live
   application. Reject an invalid CSRF token. Reject malformed email and
   whitespace in the browser with and without scripts. Verify live invalid
   states, the focused error summary, retained values and an empty reader.
2. Submit a valid post. Keep email, empty and focus the message, check for
   stale errors and verify reload did not add a second post. Restart the
   worker. Stop the persistence clock once the original row is visible.
3. Submit 20 more fictional posts. Check the command's default page and
   cursor, newest-first order and UTC timestamps. Inspect a fresh browser
   on the newest page and another session on an older page. Type a draft
   in each. A second Chromium process observes a new post. Wait through
   an actual 30-second polling interval. Check that only the table
   updates, drafts and focus survive, the older page stays put and the
   address stays private. Check the script-free update link in a new tab.
4. Inject an observer-only read failure into the disposable copy. Submit
   once. Observe a visible success and a retry action, prepare a new
   draft and retry the read. Verify a single POST, one corresponding
   record and the preserved draft. The total includes all checks,
   including seeding, the poll and this fault injection.

Both use SQLite, server-side validation, CSRF, a command sharing the
public reader and an explicit public projection. The Django reference
uses a session for the retained email, a model form and application-owned
template JavaScript. It redirects a successful submission to a full
page. Both apps use separate table reads during polling. The email
validators, cursor formats, error messages and transport implementations
differ. The study compares the specified outputs on the given inputs.
It does not establish equivalence on arbitrary data. Use these examples
only on loopback. The local Django key changes on process restart.
Django's schema synchronization here is for new disposable databases.
No account, deployment or authentication policy is tested.

## Maintenance and repair

[The maintenance driver](compare_edits.py) begins with a complete local
copy on each path. It reuses the [existing maintenance actions](../acceptance/test_board_maintenance.py).
The editor is open before the timer. Seven changes use the inspector
or the table dialog and three use Python with automatic reload. The
other two paths apply known, unique source replacements. The timer
includes applying each edit and checking every maintained file against
the expected bytes. Each path also runs its own project check. Hug
uses a static `hug check --strict` on the changed module. Django's
`manage.py check` imports the trusted application. Their scopes differ.

At edits 2, 5, 6 and 10 the driver starts a fresh verification copy,
including Django schema creation. It checks email and text rejection,
a multiline editor, current caption and heading, public column order,
a literal message containing markup, three successive pages of 10, 10
and 1, and the command's separate row limit. At step 10 it also checks
manual refresh with a draft. Changed timer settings are inspected in
the returned page. Only the first exercise waits for actual scheduled
reads. Cumulative times sum each path's edit, check and verification
intervals. They exclude the other paths and setup.

The [Django rename check](test_django_repair.py) independently exercises
the rename card on copies after changes 2 and 10. The input becomes
`message` and still saves to `Post.text`. One stale focus reference
remains in the success view. `manage.py check` passes. Submission returns
303 and the follow-up GET fails with 500. The command confirms the post
was saved exactly once. After repairing the reference, the test checks
the old post, rejects blank text and accepts one new message with correct
focus, reset and privacy. See the [corresponding Hug and editor repairs](../acceptance/board-maintenance.md#rename-and-repair)
for stale clear and focus references. These failure mechanisms differ,
so no repair speed comparison follows.

## Installed observations on 25 December 2026

These historical runs used the web editor packaged as `hug-designer`.
The current drivers expect a `hug_studio-*.whl` wheel. A run with the
current checkout produces new observations. Keep those results separate.

Fedora 45 x86-64, AMD Ryzen AI Max+ 395, 32 logical CPUs, CPython 3.12.16,
Playwright 1.66.1 and Chromium 161.0.8219.4. Both drivers used pinned
logical CPUs 4,5,20,21 and private Btrfs directories on a shared host.
Use the wheel digests because development versions repeat. The editor
wheel had the saved copy support of `51b57cf6` before the change to its
copy review title. These exercises did not invoke that command.

| Wheel | SHA-256 |
| --- | --- |
| Hug `9716e626` | `0c32d7d4982c48dc5191ff81763791e644a53921659c2183a4f7c8a428f00d7c` |
| hug-designer 0.1.0a1 | `870dce3406cdef5157f918a4bb3e8ecc52ddf6c05d8373eece6bef2d858712e2` |
| Django 5.2.20 | `3b06f7a4843dea6bc14e33daf2044a40dc6df8c2105765ea03a29c64b61be0e0` |
| asgiref 3.14.0 | `45b323f140cf35211151344b25541a7221a54ac103353dff0eb9ef3a70817bf9` |
| sqlparse 0.6.1 | `3be5a72d04c873d690d7c6dedd33d6fae2ef82759881ceec02fc2efd0cba564f` |

Both Hug paths produced identical code, two Python files and 42 nonblank
lines. Django used 11 files including package markers, 93 nonblank
Python lines outside settings, 25 settings lines and 97 template lines
including JavaScript and CSS. These are counts of the maintained examples.
They exclude dependencies, observer code, databases and generated files.
They are sensitive to formatting and design choices.

### Assembly and behavior

All 18 attempts completed from 17:37:00 to 17:47:25 UTC. Each row below
shows median seconds and the observed range across six runs per path.
The interface, persistence and total clocks are cumulative from the start
of assembly. The poll is included in the total. The two environment rows
precede assembly. No duration for acquiring Python, provider account setup
or deployment was measured.

| Stage | Hug | Web editor | Django |
| --- | ---: | ---: | ---: |
| Environment creation | 1.401 (1.146–1.760) | 1.456 (1.378–1.514) | 1.411 (1.213–1.834) |
| Offline install and check | 0.496 (0.385–0.660) | 0.548 (0.536–0.616) | 1.423 (1.320–1.577) |
| Assemble files | 0.0004 (0.0003–0.0006) | 0.406 (0.386–0.482) | 0.0010 (0.0009–0.0011) |
| Separate schema setup | — | — | 0.272 (0.239–0.323) |
| Editable interface | 0.086 (0.080–0.131) | 0.492 (0.470–0.591) | 0.473 (0.421–0.566) |
| Persistent post verified | 0.478 (0.401–0.616) | 0.878 (0.838–1.072) | 1.270 (1.172–1.411) |
| Poll observation | 29.950 (29.935–29.958) | 29.947 (29.944–29.962) | 29.848 (29.803–29.863) |
| Total through retry | 31.486 (31.278–31.971) | 31.824 (31.681–32.047) | 33.428 (32.935–33.620) |

The application timers include substantial observer work. The poll
dominates every total. The two direct code paths copy completed interfaces
where the visual path performs authoring operations. The comparison shows
whether the same behavior is achievable with these fixtures and provides
an automation baseline. It gives no evidence for a five-minute development
time or a fifteen-minute deployment.

The harness initially matched two success messages on Hug, the visible
result and an accessibility announcement. The smoke checks failed on
both Hug paths. The corrected selector requires the visible result for
each framework. The timing runs above began after those corrections.
No failed measurement was removed from these batches.

One-minute load averages at attempt boundaries were 2.88–16.60.
A separate observer sampled the four CPUs in `/proc/stat` roughly every
two seconds. It subtracted idle and I/O wait from total ticks over
the first eight counters and checked for any `rustc` process whose CPU
affinity intersected the set. Of 309 samples, 34 found an eligible
compiler, at 17:38:48 and 17:38:50 UTC and from 17:39:50 to 17:40:53 UTC.
Mean observed utilization was 20.5% and the highest interval was 93.8%.
These figures include the study itself. Affinity overlap signals possible
contention without determining which task ran on which CPU. We retained
all samples.

### Checkpoint observations

All 18 maintenance attempts completed from 17:48:00 to 17:49:58 UTC.
This covers 180 cumulative edits and 72 fresh-worker checkpoints. Median
seconds with ranges include the application check and the verification
copy at each checkpoint.

| Edit and timer | Hug | Web editor | Django |
| --- | ---: | ---: | ---: |
| 2, this edit | 0.801 (0.738–0.966) | 0.924 (0.784–1.044) | 2.059 (1.866–2.419) |
| 2, cumulative | 0.802 (0.739–0.968) | 1.069 (0.931–1.196) | 2.245 (2.040–2.631) |
| 5, this edit | 0.742 (0.722–0.873) | 0.871 (0.824–0.983) | 2.066 (1.943–2.252) |
| 5, cumulative | 1.557 (1.480–1.708) | 2.417 (2.167–2.460) | 4.781 (4.336–5.246) |
| 10, this edit | 0.976 (0.886–1.039) | 1.068 (0.966–1.119) | 2.174 (2.009–2.290) |
| 10, cumulative | 3.486 (3.131–3.622) | 5.129 (4.835–5.365) | 9.614 (8.739–10.343) |

The sequences below are cumulative seconds at edit 10, in batch order.

| Path | 1 | 2 | 3 | 4 | 5 | 6 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Hug | 3.131 | 3.325 | 3.622 | 3.584 | 3.462 | 3.510 |
| Web editor | 4.835 | 4.958 | 5.209 | 5.183 | 5.365 | 5.075 |
| Django | 8.739 | 9.224 | 9.805 | 9.919 | 10.343 | 9.424 |

At steps 2, 5 and 10 the two Hug paths had cumulative changes of
+2/−2, +5/−5 and +7/−7 lines. Django had +2/−2, +6/−6 and +8/−8.
Django's template moved both a table header and a data cell. Hug
changed one column list. In all six batches the edited Hug projects
matched the same expected bytes after every step.

The visual operations at 2, 5 and 10 took medians of 165, 138 and
148 ms before checking and execution. The known source replacements
took under 1 ms. At step 10 alone the median verification costs were
0.974, 0.914 and 1.972 seconds respectively. Django separately spent
a median 0.197 seconds running its project check at that step. Verification
and process startup account for most elapsed time. The two rename
repairs on the Django fixtures passed separately, outside the timing.

The CPU observer found no matching compiler in 58 samples during
maintenance. Mean utilization was 32.2% and the highest interval was
43.4%. The shared machine and the small sample preclude a ranking.
The exercise leaves human choices, concepts learned, unaided failure
rates, independent reviewer accuracy and other visual tools unmeasured.

Both drivers recorded the earlier editor arm identifier. The current
name is `designer` in both scripts and the owner template. This
identifier changed after timing and has no effect on app code or actions.
Raw trial files include the exact driver hashes. The assembly script
was `9e0f3ca3687edef84e74ba95740302f5f54bbaa47576c627fd12f7fca1ac626b`
and the maintenance script was
`cff7745ba94a0503c16b2ee60daa7a7bea432fc177a67d01ece939c66614a485`.
