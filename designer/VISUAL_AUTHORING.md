# Visual application authoring

Track [the accepted HOPE 333](https://github.com/hugapi/HOPE/blob/4e39262701be933871932fb598d8f0658788728e/all/HOPE-333--Visual-Application-Authoring.md)
and [HOPE 333 at the roadmap pin](https://github.com/hugapi/HOPE/blob/3b923e53bf6c82d91608b4685cf368fe9fcf6aca/all/HOPE-333--Visual-Application-Authoring.md)
including its workshop review, against [the studio milestone](../STUDIO_GOAL.md)
at 74d7e641. **The private HOPE 333 acceptance run passed on Linux x86-64 and
Chromium through build ef.** Each check covers only the named workflow
and test environment. The paired development build is separate from
the active beta. The later persistence and modeling milestones have
their own remaining gates. Use disposable projects and
fictional data. Leave personal files, existing sessions and the active
beta installation untouched during these checks.

## Try the activity workflow

1. Copy [activities.py](flutter/fixtures/activities.py) into an empty scratch
   folder. Run `hug design .` or `hug design --web .` there with a matched
   development build. Choose **Compare** to check wide and narrow views
   together, or stay on one canvas and switch between **Desktop** and **Phone**.
2. Exclude **Export Activity**. Add a heading and use **Insert content**
   to add a paragraph. Insert a **Row**. Select **Create Activity Form**
   and choose **Nest in previous container**, then do the same for
   **Activities Result**.
3. Choose **Edit Wide result**, then **Table**. Move timestamp up once so the order is
   title, timestamp, author. Choose **Edit Narrow result**, then **Cards**. Map the
   title to `title` and the subtitle to `author`. Compare both panes.
4. Review the diff for `hug.layout.toml`, save and close studio. Run
   `hug ui .` or `hug web .` in the same folder. Enter a fictional title
   and author. Submit once, start another entry and resize.

To change a field in the same draft, select it and choose **Edit field**.
Change its label or hint and choose **Apply to draft**. Review both the
layout and the shared settings before saving. Launching the function by
name uses the shared label too. A more specific placement override wins.
Open a nested module directly for a combined save, or save the project
layout before editing the field separately.

The fixture keeps a list in memory. Each new process starts empty. Python
generates the timestamp. The exclusion changes this layout only. Opening
`hug design activities.py:export_activity` still selects the function.

## Keep a new collection on this computer

In an **empty disposable folder** run `hug design .` or `hug design --web .`
with the paired development build. Choose **Blank canvas → Add collection**,
name the record **Activity**, keep the generated timestamp and select
**Keep records in SQLite**. Choose **Open canvas**. Select **Activities
Result** to change the table or cards. **Review changes** shows the
ordinary dataclass, a working writer, the reader and its refresh declaration.
Check the database name and access implications before **Save changes**.

Close studio. From that same folder, start `hug ui activities.py` or
`hug web activities.py`. Add a fictional entry and restart. SQLite uses
`activities.sqlite3` relative to the process working directory. Switching
folders can open a different database. This local example has no login
or device sync. The latest twenty entries refresh on opening and after a
successful submission with both tools visible. Undo creation before the
database exists. Studio refuses to remove the module through that undo
once it finds the database or a SQLite sidecar. It never deletes the data.

Leave SQLite unchecked for the previous list and Python implementation
stub. Storage choice only generates new modules. Changing a layout does
not migrate an existing database.

### Inspect a connection

In a supported module open **Data and sync** to see storage declarations
and direct public calls. Select a visible function to locate its form or
result. Review its refresh connections separately. The available public
result fields can differ from the subset chosen for a card or table.
A hidden field may still be stored or transferred. On an authored page
the inspector describes its own Python module. It does not follow imports
or guess which function with a matching name a placement calls.

**Explore offline sync** shows fictional states. Compare the time of the
event, the server record and the phone update. A pending change may have
lost its acknowledgement. Retry with the same operation identity. A
conflicting correction needs a fresh decision on the latest revision.
This simulation never queues a real write, reads a record or contacts
a service.

## Find a form in a crowded module

Choose **Sidebar** for a module with several tools. Type a group, title,
Python function name or field label into **Search tools**. Try a different
query in the phone preview. Each pane keeps its own query. Selecting a
destination changes the current canvas selection in both previews. Clear
the query in a pane to see its full list again. Use the layer controls to
restore an excluded tool.

Tool search matches public descriptions and automatic table captions,
including a projected timestamp column. Field labels and mapped columns
follow the pane's current size and target. It does not search future results
of manual functions, form values or records. Typing never opens a tool.
In the running app opening an automatic table for the first time can read
records. Studio uses simulated content throughout.

## Search a loaded page of records

In a development build with result search, select **Activities Result**,
choose **Shared** and enable **Search this page**. Choose **Narrow** and
turn it off to see the difference between the two previews. **Reset search**
returns that width to its inherited setting. Review the change in
`hug.layout.toml`. The preview shows the control disabled alongside
synthetic records.

In the running app, type part of a displayed value. Matching ignores case
and surrounding spaces. **Clear search** restores the loaded rows.
Search reads the projected cells on this page. It cannot fetch older
records or match fields omitted from that projection. Charts use their label
and metric. Clocks use the underlying timestamp text. Summaries always
describe the loaded page and have no search box. The query lives in the
widget and resets when the projected field names change.

For a display-only selection, try switching to phone cards and back.
The same row returns even when several records share a label. Its details
use the fields visible at the current width. This works within one loaded
page and does not carry a prefill approval across views.
Filtering it out clears the selection. Clearing the search restores the
rows and leaves that selection empty. Refreshing the page also clears the
selection, even if the new rows look identical. To start a draft from a
row, choose it again, select **Prefill form** and review the replacements.

## Know when a result reads data

Select a result on the canvas. The caption describes the running app.
Studio shows simulated records and does not open the collection.

* **App reads list when shown** means studio recognized a direct list
  snapshot. The app checks the list at runtime. A snapshot does not call
  the reader.
* **App calls reader when shown** identifies an explicit refresh link.
  Selecting another tab or sidebar destination can defer that read.
  Returning to the result can call the function again.
* **No refresh link detected** means studio shows the form for a manual
  submission. Static inspection cannot establish every runtime value. For
  example, a list created with `list()` can still provide a snapshot.

In Properties, follow **Show form** to the writer or **Show result** back
to the reader. **Refresh connections** changes Python. Review the initial
read and linked actions before saving. A successful write refreshes a
visible result. If that read fails, retry the read without submitting the
form again.

## Resize a component for one screen

Select a column in the canvas. Drag its corner to resize it across
previews, or click the grip to enter exact dimensions. Escape cancels
a drag. One Undo reverses the entire gesture. With the grip focused,
use the arrow keys for single pixels or Shift and an arrow for ten.

For a phone layout, open **Style → Target filters**. Choose **Narrow**
under **Width**, then **Target width → Fixed**. Enter `296` and choose
**Apply**. The phone preview changes while the wide preview keeps its
shared limits. A lock replaces the shared grip whenever that preview
has a target width or height. Edit the target in Style or use the
shared sizing controls in the inspector.

- **Range** replaces both limits on one axis. For example, set only a
  maximum of 310 to release a wider inherited minimum.
- **Automatic** clears the limits on this target, even if the shared
  size changes later. The parent and content still constrain layout.
- **Reset target width** removes the override and follows inherited
  width changes again. Height is independent.

Review the diff in `hug.layout.toml`. Resize the running app across
600 logical pixels to try both layouts with a draft still open.

## Keep a collection sketch when Python arrives

Start on **Blank canvas**, add a heading and choose **Add collection**.
Name the record and fields. In **Open canvas**, choose a result layout.
If Python already exists, use **Connect to existing module**. Review
the writer and reader, then **Use these functions**. Check the preview.
You can still choose **Back to sketch** before saving.

The first version accepts a matching required dataclass parameter and
a parameterless list reader in the same module. Use matching public
field names and types, including the output-only timestamp. Both tools
must be visible and unplaced. The connection keeps existing behavior,
access and storage. Review the layout diff. An occupied Python filename
cannot be overwritten. If the fields differ, edit the sketch or correct
the implementation and reconnect.

## Compare pages and connect a reader

On an authored page choose **Compare page sizes**. Inspect the pending
content at two widths with synthetic table rows. Close the comparison to
continue editing the same draft. Actor values stay private.

On a saved page, click an input or use **Select layer** and then **Show
in page**. In the form, **Run focus** lets you switch between the whole
form, an input, the submit button and the idle result. Review the route,
placement, binding, key and provider where applicable. Run opens the saved
page in that context without submitting. A keyed form in a verified shared
section also offers **Run focus**. Open the module containing the helper,
then choose its placement on the page you intend to run. Editing still
targets the section call. Missing or opaque definitions do not expose
child launches.

On an inferred module select a writer or its record list and open
**Refresh connections**. Select the other function and choose **Review
Python**. Check which public fields will appear and when the app will
read them. Saving adds a `hug.refresh` declaration to Python. Opening the
live app can now run the reader. A successful write requests a fresh
snapshot. If that read fails, retry the read without submitting again.
Disconnecting can restore an inferred relationship. Check the review
before saving.

## Acceptance checklist through build ef

### Code first

- [x] Open the activity folder and file in Chromium, select a result in
  place, undo and redo the export exclusion, and reopen with Python
  unchanged. Check the import sentinel, private field and generated timestamp.
- [x] Review the exact layout diff without a page declaration. Reopen an
  external text edit in both previews. Record edit times and decisions below.
- [x] Run the saved activity design in independent Chromium and Linux
  desktop applications. Observe one write and one new snapshot. Preserve
  the next draft on resize. Reject invalid input in Chromium. After a
  simulated lost refresh, retry the read without repeating the write.
- [x] Open the saved design through file and folder on Linux desktop,
  place the form and result in a row and compare identical saved settings.
  Verify the result below the form at phone width and alongside it at desktop width.
- [x] In a curated module, keep a newly added function out, explicitly
  include it and undo that draft. Resolve duplicate names by module.
  Review a single stale result reset after renaming a generated field.
- [x] Verify automatic additions, persisted restoration, content-only
  layouts, assignment aliases, private replacements and ambiguous renames.
- [x] Repair jointly stale wide and narrow mappings, preserving shared settings,
  membership and access. Decline ambiguous automatic repairs.
- [x] Preserve unrelated comments on a field undo. Refuse a reviewed save
  after a recovery marker appears. Compare a draft with a concurrent
  module edit, cancel and retain both versions.
- [x] Exercise interrupted grouped creation and undo, block further edits,
  restore the files and refresh on both hosts.
- [x] Review changes to automatic reads on undo and redo in both installed
  editors. Keep the original module in the review after switching canvas.
  Test a repaired draft and malformed cross-module links in widget tests.
- [x] Compare externally edited project layout and scale, cancel and reload,
  undo and redo the next save, reject stale redo and restore the original
  annotated CRLF project settings after resetting a generated heading.

### Screen and behavior

- [x] Author nested tabs, switch without losing a draft and verify a
  timeline. Link and detach a display-only card, change one copy, reset
  its narrow setting and reopen both saved versions.
- [x] Move a responsive heading directly into a tab column in Chromium
  by keyboard and by dragging. Compare saved bytes. Repeat with desktop
  accessibility controls. Verify standalone apps.
- [x] Include a pending numeric edit in shortcut review and block an invalid
  entry. Reopen the corrected value in an installed browser editor.
- [x] Exercise rows, columns, stacks, grids, groups, cards and tabs in
  Flutter widget tests by pointer and keyboard through insertion, nesting,
  reordering, duplication, ungrouping, undo, redo and empty removal.
- [x] Inspect per-pane reading order and scroll overflow in both editors.
  Save a crowded unwrapped row, reopen it, enlarge text and verify
  standalone widths through a browser resize.
- [x] Verify alignment, padding, proportions, flexible space and size
  bounds through installed editing and both independent renderers.
- [x] Compose a page link and mounted PNG with decorative and descriptive
  alternatives. Check the optional saved-image preview, stale refusal
  and the independent app. See the platform limits below.
- [x] Extract a mounted image and local page link into a shared section.
  Run independent Flutter apps and a semantic website.
- [x] Verify labels, help, icons, buttons, dividers, images, links and
  spacers inside reusable groups, including zoom, focus and accessible names.
  See the linked group and authored section checks in di for scope.
- [x] Exercise tables, cards, timeline, calendar, chart, summary, local
  selection and projected JSON. Share a custom view and companion table
  without an extra read. Reject incompatible mappings.
- [x] Verify Automatic, list and grid in installed Chromium studio and the
  independent app, including a shared list and explicit width overrides.
- [x] Enable search in both studio hosts, save, then filter and clear a
  loaded table in independent Linux and Chromium apps. Exclude omitted
  author values. Preserve a live browser query on resize.
- [x] Check projected search and accessible text across the same twelve
  result views and verify page-local selection in Chromium and Linux.
- [x] Verify paged navigation and local search reset across all twelve
  views in Chromium and native Linux, including a one-row filtered last page.
- [x] Restore a display selection after resizing and clear it on replacement.
- [x] Check the Clear search tooltip in every searchable view and the
  projected chart label on hover and long press.
- [x] Check the declared list limit, decimal formatting, badges,
  grouping and following or detaching a view in Linux and Chromium.
- [x] Verify confirmation, clear, retain, focus, success navigation,
  guarded row correction and stale refusal. Check applied versus draft
  filters and refusal of an unavailable choice before calling the reader.
- [x] Verify an explicitly mapped selection fills a form only after
  confirmation and preserves every unmapped input without submitting.
- [x] Follow passive and declared refresh links from either end in the
  inferred module on Chromium and Linux desktop. Distinguish calls from
  snapshots. Inspect a prefill mapping at both ends in Chromium and Linux.
- [x] Follow direct authored connections in both directions in Chromium.
  Include multiple writers, correction, invalidation and navigation across
  public pages. Verify link and success return focus in Linux studio.
- [x] Traverse shared display, form and table placements on public pages
  in both installed hosts. Refuse stale targets and exclude guarded links.
- [x] From direct links and shared placements, review a fixed guarded
  destination independently, cancel, deny and return to the source.
  Verify an authorized retry in the browser app without showing the
  destination content in studio.
- [x] Verify fixed same-provider links between guarded pages without
  disclosing restricted destination paths. See dp below.
- [x] Compare unsaved heading text, level, caption and site styles in two
  authored previews. Verify synthetic table scenes without reader calls.
- [x] Bind a sketched collection to a compatible existing record reader
  while keeping mappings and overrides. Review incompatible schema changes.
- [x] Author an explicit reader refresh from its writer or its table,
  separate from passive snapshots. Check invocation, undo and failure.
- [x] Rehearse exact text undo on parenthesized and single-quoted literals.
- [x] Compare independently pinned desktop, tablet, iPhone, Android and
  browser sizes, light and dark appearance and enlarged text. Verify
  empty, single, many, long, loading, invalid, denied, offline and failed
  simulations. Record physical device checks separately.
- [x] Review, reset and reopen narrow field labels and display-only
  visibility. Resize across 599 and 600 logical pixels without an extra
  read. Verify a scoped website CSS change and an independent HTML form.
- [x] Trace authored site spacing through draft, reset and save. In the
  isolated Linux and Chromium editors at `29546d4e`, switch Compact
  to Default, Comfortable and Default again. The preview reports 37 px
  inherited, 18 px from the site and 37 px inherited again. Linux used
  project spacing and retained a draft navigation label across both
  simulated viewports. Chromium used module spacing. Review omitted the
  explicit spacing setting, preserved the layout file and never imported
  the module. Two independent browser launches measured the expected
  27 px increase between equal headings from Compact to inherited.
  This fixes an earlier preview that treated Default as Comfortable.
  The inspector also names explicit site overrides above page settings.
- [x] Explain every matching declaration for a property in a preview,
  including third and earlier matches with identical values. Check
  winners after successive resets against the app resolver.
- [x] Check package and module style history in a project with duplicate
  function names. Distinguish two identically named containers with the
  same spacing on both installed editor hosts.
- [x] On a linked group, change one style property, reset it and
  detach without losing the original's shared or narrow styles.
  See the linked placement exercise below.
- [x] Trace a field from its inferred label through a shared draft,
  save and reopen. Edit the shared setting outside studio while a narrow
  override exists. Reset that override and verify the edited parent in
  both widths of the independent app.
- [x] Trace result properties separately in each pane. Follow a view
  from another reader and detach it. Keep the reader and local search
  independent. See the field and result history checks below.
- [x] Distinguish automatic geometry from an explicit uniform setting.
  Measure grid cells after reset. Compare corners with the app theme.
- [x] Arrange the same children as a row, column or grid per target.
  Keep drafts and focus while resizing. Check reading order and run
  the saved layout independently. See dt below.
- [x] Support target-specific sibling order while keeping keyboard and
  assistive technology order consistent and retaining live state. See du below.
- [x] Place a second view of a snapshot in a different container with
  independent presentation and the same authorized read.
- [x] Promote a composed writer and reader together, preserving supported
  connections and overrides. Explain any unrepresentable choices before save.
- [x] Extend project and package picker membership with reviewed exclusions,
  curated selections and restoration. Keep direct function selection and
  authority separate. Check aliases, duplicate module names, new modules
  and an excluded writer's effect on automatic reads.
- [x] Trace each inherited value from project through package, module,
  page, nested placement and target. Check ties, authored precedence,
  parent edits and individual resets. Verify intentional differences in
  content, membership, arrangement, controls, results and style.
- [x] Verify inactive archive pickers, destructive warnings and schema
  changes in both installed editors. Verify cancellation and the stored
  identity and revision in independent apps. See dj below.
- [x] Verify typography, color, spacing, shape, interaction states,
  contrast and keyboard traversal. Check the same workshop record and picker on
  both hosts with target-specific spacing, label and visibility changes,
  no invented IDs or lookups, destructive warnings and a schema change.

- [x] Use **Filters** beside **Table settings** on a saved page. Select
  and reorder the reader's keyword-only choices for one placement and
  compare two previews. In Chromium, build 58fad687 verified save,
  exact undo and redo, reopen and canceling reset with no project import.
  Two keyed tables each read once on open. Apply on the right read only
  that table once with both choices. See `rehearse_page_filters.py`.
  Native transport transactions passed separately from GUI testing.

### Studio first and round trips

- [x] Start empty, create a typed record and stub, review, jump to a
  disposable editor, implement the writer and run independently. Carry
  a desktop-created module through a browser edit and back to desktop.
- [x] Promote a blank heading and paragraph into a Python page. Cancel
  before writing, then save, undo, redo, reopen and run independently.
- [x] Start a layout without Python, retain the sketch while selecting
  an existing function or creating and implementing a typed stub, and
  review a layout-only edit. Verify the independent browser app.
- [x] Sketch a typed form, reject a mismatched existing function and
  bind a matching one. Generate a reviewed stub in a separate trial.
- [x] Copy an unstyled display group into a public page. Extract and reuse
  a section, inspect its uses and customize one placement on that page.
- [x] Sketch public display pages and try their navigation before creating Python.
- [x] Bind multiple unimplemented interactions in a single sketch in Chromium.
  Reopen the saved layout and run both functions independently.
- [x] Repeat two-form creation and both standalone actions on Linux desktop.
- [x] Preserve placement identities, overrides, unrelated opaque Python and
  API registrations across public pages for display, form and table helpers.
  Build cy changed a nested title on loans only. Both installed editors
  verified exact CRLF bytes after reviewed save, undo and redo, including
  both routes, keyed controls, sibling titles and unrelated API code.
  Chromium checked the reopened value and refused an external edit.
  Linux followed the nested and original placements with keyboard focus.
  No imports, reads or writes by the project. See `rehearse_placement.py`
  and `rehearse_section_routes_native.py`.
- [x] Review and launch a tool, action, field, table, scalar result and
  nested heading in Chromium. Stop from a changed selection with a draft.
  Refuse stale approval and deny a guarded component sign-in. Verify a
  desktop field launch without submission.
- [x] Run a manual zero-input record action and tool from Chromium.
  Verify focus does not submit and automatic tables lack an action.
- [x] Verify an explanatory notice for focus hidden by the target viewport.
- [x] Run a nested heading in all four Linux and Chromium editor and app
  pairings. Verify the heading itself gets focus, no implicit submission,
  and Stop. Preserve a later draft and its focus across browser resizing.
- [x] Verify all four Linux and Chromium pairings for an inferred form,
  field, action, automatic table and scalar result. Require explicit review
  before import, check focus and Stop, and never submit on focus.
- [x] Explain saved and draft Run states. Refuse changes to a direct
  local dependency after directory review. Require fresh approval.
- [x] Focus a verified keyed form inside a shared section on two guarded
  pages. Verify separate sign-in, denial, retry and exact placement
  across Linux and Chromium. Refuse a changed helper before import.
- [x] On a numeric public page, open a literal heading or keyed form
  input at a freshly reviewed ID across the four Linux and Chromium
  pairings. Refuse unknown locations and changes after approval.
- [x] Select each of two linked placements with identical contents in
  all four Linux and Chromium pairings. Verify the focused copy by name
  and content, then open the whole module without a placement target.
- [x] Block a changed sibling import for an explicitly selected Python
  file across all four pairings. Check draft guidance on both editors.
- [x] Run each exact project, package, module, page, route, group, section,
  component, function, field, action and result context across the four
  editor and app host pairings. Verify parameters, dependencies, identity,
  credentials and refusal of unresolved or unsaved contexts.
- [x] Coordinate one private update and verify rollback, QuickPython and
  pinned sessions with core for build o. Core also verified the private Linux laptop kit, build ab, and retained build o as the previous slot.
- [x] Verify exact focus for the children of shared display and table sections,
  including recovery after their structure changes. Repeat approved nested
  project picker activation on both hosts with unrelated import sentinels.
- [x] Review the complete milestone independently. No public release or external trial.

## Interaction decisions

Keep the live scope visible during selection. Put overrides at the point
of change and make inheritance and reset explicit. [Webflow's breakpoint
guide](https://help.webflow.com/hc/en-us/articles/33961300305811-Breakpoints-overview)
illustrates showing the source of a style at a selected width. In studio
the first choice is shared across widths. A width-specific choice belongs
only to that width range. Use the shared Rust planner for persisted meaning
and the same Flutter controls for sample and application rendering.

## Installed evidence

All runs use disposable fictional data. The independent environment has
the core and Flutter renderer installed without studio. These private
development builds left the active beta slots unchanged.

| Studio | Core and Flutter | Installed check |
| --- | --- | --- |
| ce838328 | 8f451812 + c6eebe67 | Installed KWin and Chromium compared unsaved authored content at two widths and returned to the draft without project import. Chromium exercised guarded text, heading level, caption, denied and synthetic states. Native changed table scenes and viewport. Chromium also restored original single quotes and CRLF on undo. |
| bef481a2 | 8f451812 + c6eebe67 | Chromium board edit after stale refusal restored the double parentheses, single quotes, leading Python comment and CRLF exactly on undo. |
| bef481a2 | 8f451812 + c6eebe67 | Installed KWin and Chromium reviewed and saved an explicit refresh, reversed and reapplied the change without importing Python. Standalone clients read once on open and once after a write. Chromium rejected stale review, did not read after write failure and retried a failed read without a duplicate write. |
| e5c9eb78 | c39affd0 | Chromium opened the file and directory without importing Python. A reviewed layout excluded export, added content, rearranged tools and mapped the table and cards. Invalid input produced no write. Correction produced one write and one refresh. A resize preserved the draft. |
| e5c9eb78 | c39affd0 | Isolated Linux desktop editor under KWin saved the fictional module layout and left the source and import sentinel untouched. Independent native app showed a generated timestamp, retained the unsent second entry through a 472 px window and back. No separate native refresh count in this check. |
| 69aa6b84 | 564a8a71 | Installed Chromium repeated the activity workflow, then used a blank folder, typed record, stale-layout rejection, reviewed save, disposable Vim adapter at the stub, implementation, reopen and independent app correction. A third run nested the two tools in tabs, curated membership, added a new function, explicitly included and undid it, and kept a draft while switching tabs. |
| 69aa6b84 | 564a8a71 | Native Linux editor started blank and saved a dataclass with generated timestamp, writer stub, process-local list, reader and a separate heading override. No native editor handoff or independent blank-project run in this check. |
| 56796e21 | 6dc3118e | KWin desktop started empty, created a record, opened the exact placeholder line in a disposable Vim adapter, picked up the one-line implementation and closed. The independent desktop app submitted Welding by Ari and displayed one timestamped entry. The generated list is process-local. |
| 6e32c8e6 | 2ca0796c | Chromium cancelled a field launch without importing the module, then reviewed and ran it. Author received focus with no writes. Stop closed the app. Other trials covered a multiline input, rejected mappings, chart, summary, local selection, calendar and structured output. |
| 597a36b6 | a26563a8 | A reviewed guarded correction bound identity, revision and public fields. Two fictional sessions selected without submitting. One saved and the stale draft stayed intact in the other. A separate trial changed label, hint and rows in both previews, restored comments byte for byte with undo and rejected a stale inverse. |
| 597a36b6 | a26563a8 | A custom presentation and companion table shared a snapshot. One simulated clock minute preserved the draft and issued no requests. The next submission caused a single read. |
| 985d4cb9 | 7485ea6f | Chromium repeated the guarded correction. A public form stayed put on invalid input and navigated once after success. Back returned to a cleared field. The test used a semantics event to refocus after Back. A separate narrow result mapping kept a completed interval at 15 minutes while an open interval advanced from 10 to 11 without rereading. |
| 985d4cb9 | 7485ea6f | Twice linked and detached a shared card, changed only one heading, reset its narrow override and verified both saved states in an independent browser app at 390 and 1300 pixels. |

### Further installed checks

| Studio | Core and Flutter | Installed check |
| --- | --- | --- |
| 650cb567 | 7485ea6f | Chromium previewed six forms covering conditions, repeated records and references without imports or invented reference selections. |
| 9b0d6adb | fc9638e8 | Isolated Linux app with the saved activity layout recorded one initial snapshot, one create and one subsequent snapshot using a Python call profiler. Resizing to 472 pixels and back to 1240 kept the row and unsent draft with no further calls. |
| b1efff60 | 99184215 | Native studio selected Author, reviewed a desktop launch and focused that field. Stop returned control to studio. No submission occurred. |
| b1efff60 | 99184215 | Chromium started blank, saved a typed collection, used a disposable editor to implement the stub, excluded a new public function and repeated the activity layout. A simulated lost refresh after a successful write left the unsent draft intact. Refresh retried only the read. |
| b1efff60 | 99184215 | Chromium saved, undid, redid and reset narrow paragraph visibility. Crossing 599 and 600 pixels preserved the row and draft without new reads. Three image trials covered a mounted PNG, missing image and narrow page navigation. |
| b1efff60 | 99184215 | Two sessions exercised correction and stale rejection. Cancel on a destructive action sent no POST. Confirm submitted once. Scoped CSS refused unsafe positioning and previewed without external requests. The saved HTML site linked both pages and calculated 45.0 for the international quote. |
| 5308a576 | d8f4bcd6 | Chromium distinguished duplicate quote functions in two modules through search, review, cancellation and independent launch. A narrow field label was reset, reapplied and reopened. Resizing across the breakpoint preserved keys and values with no extra requests. One submission caused one write and one read. |

On the b1efff60 Chromium replay, automated startup took 1.25 seconds,
canvas to save took 7.85 seconds and an external edit appeared in both
reopened panes in 0.96 seconds. These are one local automation run, with
no human reading or decision time. The activity edit involved nine choices
(one exclusion, two strings, one move, table and column order, cards and
two roles), followed by explicit review and save. It required no duplicate
schema, Python edit or page declaration. Width simulations do not establish
physical device support.

### Matched Linux builds k, l and m

All three studio wheels reported the same package version. These are
the source revisions and SHA-256 digests of the installed studio wheels.
The runtime column identifies the paired Hug and Flutter revision.

| Build | Studio | Runtime | Studio wheel SHA-256 |
| --- | --- | --- | --- |
| k | ac3ff74c | 39a8e1c2 | `c13f06d18dc2222265ea01bcd737bd57d0da699ebd8d3f1d0b1d5e1b56048b47` |
| l | fa958f05 | 0090e687 | `ac504e793383ac78af262c037f70a6f17369dedaf2e78c7a2099bda79a2f4dd4` |
| m | ba02888c | 7b28f852 | `e3f3b1831848a6bde9fac88bcfa4097eb119b4fa7c3e19dbdf3ec0e50303fa47` |

**k and l · Activities and contextual Run.** Both Chromium runs compared
the saved TOML to the reviewed diff, reopened through the file and the
excluded function, and exercised the independent app. A separate copy
renamed `timestamp` to `logged_at`. Studio proposed dropping just the
stale wide mapping. Review left disk unchanged. Save preserved the
narrow cards and hand-edited Python. Reopening cleared the diagnostic.

| One local Chromium run per build | Start to canvas | Canvas to save | Edit TOML to both reopened panes |
| --- | ---: | ---: | ---: |
| k | 1.10 s | 7.15 s | 0.97 s |
| l | 1.07 s | 6.99 s | 1.06 s |

These automation timings exclude human reading and decision time. Each
used the same nine choices described above. Disk cache state was uncontrolled.

Cancelling Run left the import sentinel untouched. Trusted launches
focused a tool, its action, a field, a table, a scalar result and a nested
heading. Each app opened and read its initial snapshot without submitting.
Changing the selection and editing a draft still allowed Stop for the
running instance. Removing the scalar return annotation invalidated the
approval and cleared the result selection on refresh.

**k · Cross-host edit.** Chromium opened the earlier desktop-created
activity module, saved a paragraph and kept the existing heading.
Isolated KWin studio reopened that design. Keyboard input in the separate
desktop app added Glazing by Ari with a timestamp. This trial establishes
continuity through both editors. The independent call counts above came
from the earlier instrumented activity trial.

**l · Filters and recovery.** Excluding the writer in a draft exposed the
reader's standalone input. Undo restored the inert filter controls.
The independent workshop app kept an unapplied choice separate from its
active filter on successful writes. A rejected choice did not reach the
reader. Both saved tasks survived restart.

The recovery rehearsal staged a marker after review. Save was refused
and a second window showed the marker name without reading out the
private payload. The test moved the marker to a separate backup manually,
refreshed and compared the retained draft with a concurrent module-level
layout edit. Cancelling the comparison preserved the draft, disk edit
and backup bytes. Early attempts on k and l exposed refresh and comparison
issues. The passing replay used a module override and waited for the
rescan. It does not verify comparison of an inherited project override,
automatic restoration or a process crash.

The six input previews also checked that an existing-record picker
starts empty. Earlier previews showed a plausible numeric ID. A required
boolean selector carries string choices and a checkbox carries a boolean.
The inert projection does not run application validation.

**m · Sketch and guarded pages.** Chromium carried a blank heading and
paragraph into a reviewed `@hug.page` proposal. Back wrote nothing.
Undo removed the new module, redo restored identical Python, and the
reopened page ran in the independent app. This path accepts unstyled
text and headings in rows and columns. It refuses unsupported layers
or overrides to prevent silent loss.

From both a single file and a nested project, a guarded component review
named `/review` and required sign-in. A layout or package edit between
review and Run stopped launch. Fresh approval reached the guarded route.
One sign-in per launch was denied without exposing protected content. Stop targeted that run.
Switching from a page to a sibling function and back saved only its field
label in TOML without importing either module.

**m · Schedule.** Chromium changed Agenda from an upcoming to a relative
clock, added narrow cards, reset both choices and restored the original
mapping across three sessions. The sibling calendar bytes stayed intact.
Native KWin studio showed the agenda and calendar without creating the
database or changing layout TOML. Its preview incorrectly displayed
`earlier` for an unset optional occurrence. Verify the correction and
narrow calendar navigation on a later matched build.

**m · Local image.** In the authored page inspector, **Edit image** →
**Preview saved PNG** reads the selected saved asset on demand. Changing
the path removes the preview control until the saved path matches.
Two Chromium runs covered missing, malformed and stale images, explicit
retry, an unsaved caption and reopening without automatic loads. Only a
thumbnail crossed the bridge. The browser made no asset URL request.
The installed pipe and web bridge refused a link and a target that needed
reopening. The independent gallery app also displayed the saved image.

The inspector requires a literal mount in the same Python module. It
refuses hidden paths and links. Linux was exercised. macOS remains
untested. Non-Unix hosts keep placeholder editing only. The still PNG
limit is 1 MiB, 4,194,304 pixels and 8,192 pixels on either side. The
thumbnail is at most 384 by 384 pixels, with up to 768 KiB of base64
pixel data. A page guard does not protect a public asset mount.

### Matched Linux build n

Studio `a4b15275` with core and renderer `fd80b9c0` used separate
installed studio and app-only environments. The studio wheel SHA-256 was
`2fadeeef695f08a1aaf29a57afed1fa944f3f6712779ef05b3a22fb9e18878c4`.

* In Chromium the form and table occupied two 510-pixel columns at a
  viewport width of 1,350. At 390 the cards followed the form with an
  18-pixel gap. Resizing back retained both unsent values. The app made
  one write and one refresh. The editor showed both arrangements again
  after reopening. Measurements used Flutter accessibility bounds.
* On a fresh activity module choose **Activities Result**, **Selection**
  and `title`. Choose **Prefill a form**, select `create_activity` and
  map `activity.title` from `title`. The browser rehearsal cancelled the
  first review, saved the mapping, then submitted one record independently.
  Selecting a row and cancelling left the draft intact. **Replace fields**
  copied the title, retained the unsent author and focused the title.
  Clearing the selection issued no request. Disconnecting required a
  separate reviewed change. Only visible plain text on a shared selection
  with no width or target variants can feed this draft.
* The workshop browser rehearsal measured a 14-pixel spacing change,
  a label override and a hidden paragraph. The title, station and notes
  survived the breakpoint without requests. The station choices were
  fixed. No live lookup provider was exercised here.
* The interrupted-save simulation covered an inherited project layout
  as well as a module setting. The comparison showed the resolved change
  and cancellation preserved both the draft and the external edit.
* A private Linux desktop opened the schedule, timeline and calendar
  without changing settings or creating the schedule database. The
  optional occurrence showed **Not set** in both simulated panes.
  This is desktop evidence only. The phone sizes above are simulations.

### Project and package Run

Studio `f1df39b8` with core `30ef4669` passed installed Chromium
checks for both a five-file and a 262-file project. Review the project or
package, then select and review a module in the running application. Search
stayed inside the chosen package. Cancelling module review left import and
call sentinels untouched. The editor refused a stale catalog. The catalog
check compares the immediate entries and does not certify all transitive
dependencies. Guarded pages use a dedicated sign-in launch. A private Linux
desktop trial opened the package picker and showed its two child packages.

The core team activated studio wheel
`7570cd237664064a65db4e02544d45e87a88a0e3786796f8c53bfb658ecfd994`
with core `a1de8d6c` after a separate rehearsal including rollback. The
previous installation remains available. Later builds below are isolated.

In the gallery rehearsal, the independent Chromium application showed a
horizontal grid at 1390 logical pixels, an automatic table at 599 and
automatic cards at 370. Resetting the wide view restored the inherited
list. Resizing made no additional POST requests. The omitted shelf and
private fields stayed out of the tested projection.

### Bind a sketch to Python

Studio `d180e317` with core `a1de8d6c`, protocol 28, wheel
`c9839cc330fef23903c7bdc160a038188cc5079bddda31007111f09a68fb553b`,
passed 188 widget tests. In a scratch directory, sketch a heading and a
paragraph. Choose **Bind Python** to rescan for a function or choose
**New function**. Review and save the typed stub before opening it in the
configured editor. Implement its body and bind again. Going back restores
the sketch, with a discard decision for edits since binding. The reviewed
layout places the selected tool after the sketch and retains other tools
and membership.

The installed Chromium rehearsal exercised both routes, closed studio and
ran both apps without studio installed. The activity, responsive row,
hierarchy, blank collection, workshop targets, recovery marker and project
browser checks also passed. The prefill test mixed pointer and synthetic
input during focus changes. Using a pointer for Clear selection passed
three consecutive trials without delays or extra submissions.

### Desktop and recovery checks

On private Linux desktop p, a file and the same module in a project with
two nested packages both opened the canvas. The file exercise excluded
Export, added Workshop and Record each visit, moved Activities and saved a
wide table and narrow cards with title and author. Reopening preserved
ten lines of settings and the Python bytes. After submit the independent
app kept a second draft across 1280 → 450 → 1280. Request counts were
measured separately in Chromium.

In Chromium the preview exercise changed six sizes, platform, renderer,
appearance, text scale and ten synthetic states without invoking an app.
During grouped save and undo we interrupted the installed backend between
file changes. Both p and q retained the journal, blocked saves and Run
review and recognized manual restoration preserving a concurrent edit.

### Independent manual forms and paged history

Studio q at `5e7f8c96` and core `4fc0620a` allowed a manual form to hide
by viewport after checking for dependencies. A pending form crossing 600
pixels stayed visible for the reply. Explicit dismissal kept the draft.
This setting does not change authority. The center of a single input's
accessibility box could overlap Submit in the active beta and in q.
Use keyboard focus there. The field boundary in `09f4f30e` passed pointer
checks at 390, 600 and 1040 pixels. Initial result focus still needed a
separate boundary.

Studio r at `e20c986c`, wheel
`3854852e5b381f91b6eab831e81c458d7ed3e998277e92d1db763be19d3056da`,
with core and renderer from `09f4f30e`, passed two Chromium paging trials.
The Station filter, two synthetic records and a disabled Older action
appeared without cursor or limit inputs. Excluding the last writer was
refused. Review, save and reopen left the import marker and database absent.
After studio closed the independent app paged backward and forward, kept
the applied filter distinct from the draft and made one write and one
filtered refresh on submit.

### Typed forms, desktop layout and website delivery

In the private KWin desktop, build s (`934b3b0b` with renderer
`73d66163`) reopened the saved activity module from both the file and a
project with three modules. Inserting a row, moving Create Activity first,
nesting both tools and saving produced identical TOML. A separate app
installation showed the saved table alongside the form at 1280 pixels and
a card underneath at 450. The draft survived returning to desktop width.
A disposable probe counted the runtime snapshot operation on all threads.
The sequence was read, write, read. Adding logging inside the reader itself
makes it a manual action and changes the test. The same renderer passed
the focused heading and pointer regression tests in Chromium.

Build v (`3cec924e`, core and renderer `3c63505f`) used studio wheel
`4af7358639eed60762ec57ded182671794e637c3f8497795e8190bf8738e1c8e`.
These changes are available in the isolated test installation only.

1. Choose **Blank canvas**, add a heading, then **Sketch a form**. Choose
   an integer input named `sheets` for `price`. Both previews are inert.
2. **Bind Python** scans the project again. Choose a matching function,
   or **New function** to review and create Python. Replace the placeholder
   in an editor, save, return to the canvas and bind again.
3. Review the layout separately. The layer ID survives binding. The signature
   stays in Python. Default presence, name and type must match. Python supplies
   the actual default value.

All four Chromium binding cases passed, with and without typed inputs, for
existing and generated Python. Editing a sketch after the proposed file had
been created did not change it. The independent app calculated 18 credits
for six sheets exactly once. Curated Grid stayed Grid after adding two
unselected tools. The empty curated layout ran without importing the module.
The activity, row, blank collection, paging, manual visibility, focus and
preview rehearsals also passed. In a separate HTML test, blocking scripts
and author styles still allowed keyboard submission with one POST, a 303
redirect and a 12.5 result. Both navigation links worked without external
requests.

Build v also passed three private KWin recovery trials. Immediate close
during a transition intermittently returned status 245. The recovery
test waits 800 ms before closing and does not clear that issue.
In build w (`87cea7ab`) Chromium followed the refresh relationship both
ways at widths 1450 and 390. Excluding the writer changed the reader to a
manual action on reopen. Restoring it restored the link. Neither operation
called the reader. The isolated KWin check in `rehearse_connections_native.py` also
followed both directions with the import sentinel untouched.

### Saved sections, shared settings and recovery

The morning private beta used core `a1de8d6c` and studio `f1df39b8`.
Core reported 1,338 passing checks and 310 skips, plus rollback to
`be2eac09` and `81f678de` with existing sessions preserved. The following
runs used separate installations with core and renderer `3c63505f`.

| Build | Studio | Installed Chromium evidence |
| --- | --- | --- |
| x | `e638f543` | Copied a saved display group into an independent Python page. Cancel wrote nothing. The saved page ran with the original Python and presentation bytes unchanged. |
| y | `cb0fb243` | Extracted a shared section, added a second use, changed both and then just one via a named argument. Verified exact undo, redo, reopen and independent app twice. Both uses were on one public page. |
| z | `1a742a8f` | Renamed author to maker. Reviewed both invalid views, cancelled, rejected stale approval, reopened and saved a fresh diff. The independent app kept the shared list at both widths and refreshed once. |
| aa | `1c5c341f` | Compared a concurrent project layout and scale edit. Cancel kept the heading draft. Reload adopted disk. Saving and resetting the heading restored the CRLF project bytes including comments. A later external change blocked redo. Repeated the two-view repair. |

The editor proposes a repair only if the shared planner finds a unique
least set of removals and validates the remaining design. The author can
change the draft or cancel before saving. Inspect the fields in the
inherited view before accepting. Reset preserves hand-written comments.
A separate source regression covers returning from curated membership
alone to automatic, after build aa.

### Linked pages from a blank folder

In either studio host choose **Blank canvas**, **Add heading**, then
**Create page from sketch**. Choose **Add linked page** and type a title.
Studio suggests a route and function name. Edit either to override it.
Try the page links, review the entire Python diff and check the public
routes before saving. Close studio and run `hug ui app.py` or
`hug web app.py`. This flow creates two to sixteen public display pages
in a new Python module. It does not infer authentication or register
arbitrary functions. Add controls through the page editor separately.

Build ab uses studio `59d9bef1`, core `d5181998` and protocol 28.
The Linux x86-64 studio wheel SHA256 is
`773c7c779531410bdddcf0f60b21f7360aad29b934c54559a02c1c61a9060105`.
The release build passed 213 Flutter tests and analysis. Studio passed
201 Rust tests, Clippy and 13 installed web host checks. Chromium exercised
three pages, edited a route, reordered destinations, cancelled review,
saved, undid and redid creation, reopened and traversed the independent
app at 1280 and 390 pixels. KWin exercised two pages with title only,
return navigation and separate app-only startup. That check focuses the
destination before AT-SPI text entry. It does not cover the optional
paragraph field or an actual phone.

The same isolated installation exercised wide and compact Layer actions,
shared sections, the activity write and refresh, stale mapping repair and
project layout history. Keyboard menu item activation passed after opening
the menu with a click. A later installed Chromium run on `29546d4e`
used Tab and Enter to reach the card, move it both ways, switch to
Properties at 390 px, nest, duplicate and ungroup. The independent
app preserved order at both widths. ArrowDown alone did not reliably
focus the first menu entry in this trial.

### Separate development rehearsals after the laptop build

Build ab remains the installed laptop reference. Subsequent tests use
disposable directories and a second launcher with only the app runtime.

* On an authored board select the writing form. Follow its success
  connection to the table, disconnect it, review and undo. The Chromium
  check on build ad verified one additional read after one successful
  write and no private email in the table. Build ba adds editing for named refresh groups.
* On the activities canvas map a title and subtitle on cards, switch to
  Table, and hide the former subtitle. The build ad app hid it at both
  widths. The authorized reader still returned the field. A role inherited
  from Shared must be changed at its source before hiding its field.

### Sketch multiple forms before writing Python

In development build ae choose **Blank canvas**, **Sketch a form**, then
**Add another form**. Give each a name and typed inputs. Use **Bind Python**
to pair forms with distinct functions in one module, or **New Python module**
to review two to sixteen stubs together. **Locate** opens the editor handoff.
Implement the functions and choose **Return to sketch**, then **Bind Python**.
Review each match before previewing. The layout gets its own diff and save.
The sketch is in memory until bound and saved. Creating Python alone does
not save the layout.

Studio `f8c17e58` passed 206 Rust and 221 Flutter tests plus 13 installed
web host checks. Chromium cancelled creation, approved the module, reversed
and restored it, then used a disposable Vim adapter to replace both bodies.
Studio refused to undo the changed file. After saving and reopening the
layout, the separate app calculated 21 credits for seven sheets and
displayed the requested paper without losing the first result. The first
attempt timed out waiting for the editor. The passing check observes the
location and launch receipts separately. This does not test an actual Vim
installation.

Build af (`a7c6e375`, core `d5181998`) keeps the previous undo or redo
until a new module is approved. Chromium cancelled a replacement and
restored the original file. Deliberately choosing the opposite functions
kept both selections and showed the mismatched input. Swapping the two
then allowed review, save, reopen and independent execution. The Linux
desktop check used AT-SPI in a private KWin session to sketch two text
forms, generate Python, bind and save, close studio and run each action
in an app-only installation. It replaced only the two placeholder bodies
on disk. It did not test a desktop IDE. To repeat, put the app-only
launcher beside `start` as `app-only` and use the isolated environments
expected by `rehearse_interrupt_native.py`.

```sh
python -IB flutter/rehearse_multi_native.py "$studio"
python -IB flutter/rehearse_move_native.py "$studio"
python -IB flutter/rehearse_connections_native.py "$studio"
python -IB flutter/rehearse_measure_native.py "$studio"
```

The follow-up Layers widget test focuses a layer inside a card. Alt with
Up or Down moves that same layer repeatedly, stopping at sibling boundaries.
The Chromium check below covers repeated Alt+Up and Alt+Down on a linked group. Linux Xwayland also passed repeated Alt+Up and Alt+Down on a linked
group and its icon in build cy. Tab reached each layer, focus stayed on
the moved layer, and the boundary disabled another move. The check used
saved order because AT-SPI enumeration still reflected insertion order.
Undo restored the original bytes. See `rehearse_repeat_moves_native.py`.

### Moving between containers

Select a layer and use **Move layer** on the toolbar or press **Alt+Shift+M**
on the focused layer. Choose a destination by path and its position.
The numbers distinguish repeated names. Moving to a different column in
a tab is one undoable edit. A heading with a visibility override can
go inside the column but cannot become the tab itself. An interaction
cannot enter a decorative stack. Excluded tools keep their placements.

Build ag used studio `fceba7d9`, core `d5181998` and Linux x86-64
studio wheel SHA256
`e95659d723887709874a3363cbc8db29ae984f641afc2d47af4867326f9d08bb`.
Flutter analysis, 229 tests and 13 installed web host checks passed.

* Chromium used the mouse drag handle and the keyboard destination picker
  in separate projects. The layouts were byte-identical after undo, redo
  and save. Each app-only launch hid the heading at 390 pixels and showed
  it at 1280 pixels. Source bytes stayed unchanged.
* The KWin trial used AT-SPI actions to select the same nested destination,
  undo, redo, review and save. The independent desktop app showed the heading.
  Physical keystrokes were not tested there.
* With Gap focused, Ctrl+S proposed 28. Cancel kept the draft. Entering
  129 stopped review and left focus on Gap. Correcting it to 36 updated
  the reviewed file and the focused field after reopening. The browser
  reported an empty input value before Flutter attached its text editor.
* The installed browser also passed the compact layer, multi-form, visibility
  and nested timeline rehearsals. The timeline inspector needed scrolling
  after the title origin appeared above the subtitle picker.

A separate repeated Alt+Arrow check failed on ag. Chromium dropped focus
after the first move. Reacquiring the keyed tile after layout passed with
a locally rebuilt web client.

### Following a selection

Open **Selection path** in the canvas toolbar. Each level shows the
position among its siblings, the display label, kind and placement ID.
Choose a parent to review Run for that group. Choose the Python filename
to return to the module. Neither choice edits the layout.

Build ah used studio `618891e8` and core `d5181998`. Linux x86-64
studio wheel SHA256
`29a22ca53f2568455f60a9545d3fbbae69031856e1211610e263d99cff9ea5f7`.
The installed browser retained focus over successive Alt+Arrow moves
and opened the Insert content menu with its first command focused.
Fourteen widget cases exercised all seven containers, checked unique
copy IDs and undid six successive edits. The browser trial then
found that Ctrl+Z could stop working after canceling review with Escape.

Build ai (`112d62f5`) restored focus after canceling review. The installed
Linux AT-SPI trial selected the enclosing East column from the path,
checked its Run target, moved a heading, undid and redid the edit, then
verified the saved heading in a separate desktop application. A later
Chromium case against ai found a stale Run destination after renaming
a Python parameter with studio open.

Build aj (`9e105a63`, core `d5181998`) corrected that case. Linux x86-64
studio wheel SHA256
`9f57aae0047c011e1fcea4c94eb9f26132c14e71f4575a67a0c6ba177a1008f6`.
All 246 Flutter tests and 13 installed web host checks passed.

* In Chromium, Shift+Tab reached Selection path. Enter, Escape and Enter
  reopened it. Tab and Enter selected the intended column among two
  named Room. The reviewed launch referred to its exact ID. Cancel
  left both source and layout unchanged. A forward-only test bounded
  to 85 Tab presses did not reach the path from inside the layer list.
* Renaming a parameter externally retained its enclosing tool and removed
  the obsolete field destination on refresh. Rebinding the same placement
  to a different function cleared the selection.
* Canceling review returned focus to Gap. The keyboard-only palette
  trial inserted a paragraph, reviewed it with Ctrl+S, canceled with
  Escape and undid it with Ctrl+Z. No presentation file was created.

The subsequent source shortcut **Alt+Shift+P** opens the path directly
for the focused layer, even when the previous selection was elsewhere.
A local web rebuild passed the additional shortcut test, including
Escape and reopening via Shift+Tab. Use the matching revision of
`rehearse_selection_path.py` with earlier wheels.

### Reading a connection

Select the form in Layers. **Show result** follows a refresh to its
reader. A passive snapshot shows the list without a Python reader call.
A declared reader calls a function. **Show form** returns to the writer.
For a destination with an incoming prefill, check the listed column
and input pairs and follow **Edit prefill from** to the source. The
running application asks before replacing those draft values.

Build ak used studio `152bde62` with core `d5181998`. Linux x86-64
studio wheel SHA256
`dde64b5546f0595520f8316f0ea09d28bdf08a25a0c8aad25d64dfdf3118734c`.
All 246 Flutter tests and 13 installed web host checks passed.

* Chromium and isolated KWin followed both kinds of refresh links
  without importing Python. Chromium excluded the writer and reopened
  the manual result. The two-way prefill review matched the exact field
  pairs. Cancel kept the draft. Copy retained the unmapped author.
  One explicit submission appended once. Disconnect removed the link.
* Chromium repeated code-first activity creation with one write and
  one refresh, wide table and narrow cards. The blank trial also passed
  stale review refusal, source jump, external implementation, validation,
  exclusion, reopen and the independent application. The editor adapter
  and projects were disposable.
* The desktop trial repeated parent selection, move, undo, redo and
  independent rendering. Another desktop trial bound two forms from a
  sketch and ran both actions independently. Browser contextual launches
  covered function, action, field, table, scalar result and nested heading.

### Inspect the rendered layout

Choose **Reading order & overflow** under the display options of either
preview. Pick a layer in the report to inspect it. The report follows
mounted placement order and shows logical dimensions before fit-to-pane
scaling. For each axis it reports the longest internal scroll extent.
Content in other tabs and host zoom scrollbars are excluded. This is
a snapshot of the simulation. It does not diagnose every type of paint
clipping or certify screen reader traversal.

Build al uses studio `ca31d456`, core `d5181998` and development renderer
`62ea9b7a` with the same crowded row change as `a7a78f64`. Linux x86-64
studio wheel SHA256
`3bc4f6bccd06a9a8a027bd02a802f4ba056e75d19d0bd5d6e37fa2723f82e093`.
Flutter analysis, 249 studio tests and 13 installed web host tests passed.
The existing beta was left intact.

* Chromium reported horizontal overflow of 192 and 222 logical pixels
  for a 550-pixel minimum inside the 390 and 360 presets. It also
  reported internal vertical scrolling on the long paragraph. The 840
  preset had room for the paragraph. The report retained a usable
  label for a long paragraph after shortening its menu title. Selecting
  the caption offered Run for its exact placement. An isolated KWin
  trial selected the caption after checking the same 192-pixel extent.
  The editor made no Python imports in either test.
* The browser saved a gap of 128 between four labels. Before the
  renderer fix the labels could collapse to zero width. The reopened
  phone preview reported 48-pixel slots and 218 pixels of scrolling.
  Enlarged text changed these to 77 and 334. The 840 preview used 106
  pixels per slot. Without studio installed, Chromium measured the
  first label's accessibility bounds at 47.39, 104.65 and 47.39 CSS
  pixels across a 390 → 840 → 390 resize. The test allows two pixels
  for fractional positioning. Python stayed byte-identical.
* A visual setting such as padding on a lone tool now gets the app's
  wider layout allowance. Bare forms still use the 600-pixel cap.
  The resize handle respects a smaller maximum width. A stack no
  longer offers a gap between its overlapping children. An unused
  saved gap can be removed explicitly.
* Subsequent source adds **Shift+F10** for the focused container's
  actions. Previously the test could not reach the menu within 60 Tab
  presses after redo. All seven containers passed removal and undo
  by both pointer and keyboard. A rebuilt Chromium client exercised
  the shortcut, removal and Ctrl+Z without changing files.

### Search the current result page

Development build am used studio `0ce7b79f` (wheel prefix `ec15d697`),
core `bc2ecf3e` (`13951e3b`) and independent app renderer `9ab92b28`
(`eee6c44a`). The studio wheel embeds the earlier inert controls. The app
renderer includes both a separate accessibility node for search and a
named Clear search action. The first issue blocked a center click on a
phone-width browser. The second left an unnamed button on Linux.

In disposable folders both editors changed the shared table, reviewed
and saved the TOML without importing or changing Python. Chromium also
reversed and reapplied the edit and reopened the saved project. With
studio closed, Chromium submitted two activities and observed exactly
two writes and two refresh requests. Searching the omitted author gave
no matches. Mixed-case title search returned one match. Enter, resize
to 390 and 1230 logical pixels, and clear issued no requests. The private
KWin session used two initial records and verified the same omitted
field, title and clear through AT-SPI. Run the desktop check with the
same isolated start and app-only wrappers as the move rehearsal.

```sh
python -IB flutter/rehearse_search_native.py "$studio"
```

251 studio widget checks, 13 installed host checks and 164 app checks
passed. Widget coverage includes explicit narrow off, reset, disabled
preview, the chart projection and stale prefill review after a refresh.
Installed Chromium also checked a two-record SQLite page, selection
prefill and grouped custom cards with a companion table. A query for
an older record made no request. Older and Newest each read once and
started with an empty query. Removing the selection from the matches
cleared the prefill action without changing the draft. Searching the
group badge filtered the companion too, and the query survived a
switch to a narrow table with a live clock. Other installed presentations
and desktop combinations remain open.

### Resize the same column at two widths

Build ao pairs studio `84c2656f` with core `eee5a44b` and renderer
`eb76f079` on Linux x86-64. The frozen archive passed analysis and 261
Flutter studio tests. All 13 host checks passed in the installed environment.
A further widget check verified that the shared grip is replaced by a lock
only in a pane with its own size.

In Chromium, the end-aligned column in
[the proportions fixture](flutter/fixtures/proportions.toml) moved from 440 to
520 logical pixels. The drag was one undo step. Redo, reviewed save and
reopen kept 520. The numeric editor accepted 480 and Undo restored 520.
A separate run changed only the narrow width to 296 and kept the shared
340–440 range. At 390, 840, 600, 599 and 390 the independent app showed
an inner heading width of 276, 420, 420, 276 and 276 after padding.
Typing continued in the same focused field without any additional POST.
Two simultaneous browser trials stalled under a timeout. Both drivers
passed twice in isolation after correcting the column selector in the
target trial. Run these trials sequentially.

The Linux desktop trial set 480, undid and redid it and set 296 for
narrow screens. Across two runs the reopened previews measured 480/460
and 296/276 for the column and padded child. The private KWin session
checked the 2:1:1 row, both gaps and padding. Both editors left the
Python file unchanged and never imported it during design. The separate
desktop app exposed the three headings in order. AT-SPI extent queries timed out. The separate divider check below
measures the native app without relying on these queries.

```sh
python -IB flutter/rehearse_resize_native.py "$studio"
```

The activities run on the same trio scrolled the inspector to the timestamp
arrows, saved wide table and narrow cards and verified one write and one
refresh. The automated Chromium trial took 0.90 seconds to open and 6.73
seconds from canvas to save. These timings measure the driver only.

The installed browser editor rejected a maximum of 310 while the
minimum was 340. Clearing the minimum let the author review and save.
The independent app at width 599 measured 310 with that maximum, 567
after explicit Automatic and 440 after Reset. At width 600 all three
runs measured 440. Each change was reopened before the next edit.
The same installed build passed the blank-to-activities, workshop target,
gallery and crowded row rehearsals. The coordinated private beta update
retained the prior pair `d5181998` and `59d9bef1` for rollback.

### Trace the active rule in each pane

Development build ap uses studio `725608e3`, core `eee5a44b` and the
separate renderer built with `b41d6663`. The installed beta is unchanged.
265 studio and 167 app Flutter tests passed along with both analyzers
and 13 installed host checks.

Select a component and open **Style sources** on each preview. The
dialog shows the active rule and inherited value independently for
each property. With a narrow 296 px width it reports the shared 340–440 px
range. The inspector uses **By role** for default emphasis because the
automatic theme already uses bold headings and regular help text.
Choosing **Normal** explicitly lightens the heading. **Reset emphasis**
removes that decision and restores inheritance. An earlier renderer
ignored the heading and help settings.

In installed Chromium, a parent text size of 150% with a child override
of 125% on narrow screens produced 54 and 45 px heading heights. After
reset, undo, redo and save, both heights were 54 px. A sibling stayed
at 36 px. A separate run compared the pixels inside the same heading
for automatic, normal and bold in studio. It checked normal and reset
after independent app launches. The app read only the copied source
and reviewed layout. Widget tests cover field overrides, equal labels,
and exclusion of input defaults from the source trace.

### Measure the standalone Linux app

Use system Python with GI and Pillow with XCB support, bubblewrap, KWin
and Xwayland. The test runs an app-only installation on a disposable
display inside a private namespace. Nothing is read from the host display
and no image is stored. Dividers replace headings in the proportions
fixture to measure occupied pixels without relying on text or AT-SPI.

```sh
/usr/bin/python3 -IB flutter/rehearse_geometry_native.py "$studio"
```

Both ao and ap produced 376 and 188 px row slots in an 840 px window.
Their positions accounted for the 188 px flexible spacer, two 16 px
gaps, 12 px row padding and 16 px outer margins. Both dividers were
centered on the same line. At 390 the slots wrapped and filled 334 px.
The end-aligned column's inner divider measured 460, 276, 276, 460 and
460 px at widths 840, 390, 599, 600 and 840. This verifies native Flutter
on Xwayland. Direct Wayland accessibility geometry remains unverified.

### Filter a selection and start another search

Build ax pairs app renderer `0ece109c` (wheel prefix `0713853b`) with
core `eee5a44b` and the unchanged ap studio wheel. This is a local
development installation. The standalone tests use a second environment
without studio.

Chromium exercised Automatic, table, cards, grid, list, timeline,
calendar, chart, selection, custom with a companion table, JSON and
summary over the same two fictional inventory records. The eleven
searchable views matched visible values and ignored an omitted shelf
and a private field. The chart ignored an unused date. Summary exposed
only the aggregate and no search. The search checks observed no POSTs.
A second rehearsal launched each view with `hug ui` under private KWin.
It checked the same omitted and private values through AT-SPI, opened
selected records and calendar days, cleared the query and searched again.
The Linux and Chromium checks inspect accessible labels. Speech output
and pointer hover tooltips still need separate checks.

After a pointer click on **Clear search**, an earlier build could accept
text in the browser while leaving the old rows visible. The fix renews
the accessible input and restores focus. At 390 then 1040 logical pixels,
the installed app filtered again after clearing by mouse and by Tab and
Enter. The only app requests were open and the initial read.

A Linux app under private KWin kept Sort selected as it moved from the
second match to the first and back. Excluding Sort or refreshing cleared
selection. Cancelling a prefill kept the draft. Confirming changed only
the mapped title without submitting. Chromium also exercised the studio
mapping and disconnect, one append and one refresh. Flutter widget tests
cover duplicate titles, reordered and identical-looking replacements,
a pending copy and the selected calendar day. The app analyzer, 171
widget tests and 13 installed studio host checks passed.

```sh
python -IB flutter/rehearse_projection.py "$runtime"
python -IB flutter/rehearse_projection_native.py "$studio"
python -IB flutter/rehearse_select_native.py "$studio"
python -IB ../flutter/test_record_search_live.py --launcher "$runtime"
```

### Trace authored page connections

A form and table linked by refresh, invalidation or row editing now
offer **Show table** and **Show form**. Follow the component address
to distinguish repeated readers. Focus moves to a highlighted heading.
The link does not run or edit the page. A shared or dynamic connection
can still require a Python edit.

Build az verified the board in both installed studio hosts. Linux used
AT-SPI to check focus in each direction. Chromium used a small viewport
to check the exact heading and counted no POSTs from navigation. After
disconnect and undo, the independent board confirmed one write and
one refresh. The protected workshop in Chromium traced both writers,
the same reader and the correction mapping. Its module inspector
identified the two collections, lookup, snapshots and revision-checked
update without displaying the SQLite path. The independent two-session
trial retained the second user's accepted edit after a stale correction.
Repeated placements and ambiguous bindings have widget coverage.

Build ba used studio `5acf7b96` (wheel `0735f96d`) with the isolated core
and renderer from az. The Linux and Chromium editors added a second
writer and replaced both refresh links with a single stale notice.
Reopening preserved the comment, page size and source outside that
argument. No import sentinel fired. In Chromium the independent application
read once per linked write, skipped unrelated writes and retried a failed
read without replaying the write. Marking rows stale made no request to
the reader until explicit refresh. Separate Chromium runs repeated the
board inverse and protected workshop correction. Changes to peer audiences
remain Python-only. Guarded provider drift blocked an inverse in Rust.
The build passed 274 Flutter checks and 13 web host checks.

```sh
python -IB flutter/rehearse_table_events_native.py "$studio"
```

### Trace navigation across pages

Build bb used studio `34350426` (wheel `923cf5a2`) with the same app
wheels as ba. Choose **Design** at a form’s success destination or a
page link. The destination lists incoming connections. Choose **Show
success from** or **Show link from** to move focus back to the source.
The editor looks up the current page in the same file and checks its
route and placement again. It never submits or opens the live application.
The editor keeps the last undo for its originating page while following
these links.

Installed Linux AT-SPI and Chromium both distinguished a link at
`0.0` from a form at `0.1` pointing at the same page. Neither opened
the fixture’s import sentinel. Chromium also checked Undo on returning,
a rejected submission, successful reservation, single navigation, Back
and a cleared input in the standalone app. Table events and signed-in
correction passed again. The build passed 276 studio widget checks.
The Rust projection withholds ambiguous, out-of-scope and guarded sources.

```sh
python -IB flutter/rehearse_navigation_native.py "$studio"
```

### Inspect fields and format numbers

Build bc used studio `dd6b9ed9` (wheel `46153ae1`), core `8b0b4178`
(`c3e3f395`) and renderer with `391ae236` (`0c404cec`). Linux desktop
and Chromium each saved a shared numeric precision and a narrow override
without importing the project. Their separate Flutter applications showed
12.345 as 12.35, −1.005 as −1.01 and zero as 0.00. Chromium also restored
the original numbers on resize, searched only the projected display text,
checked undo on reopen and observed no further request while searching or
resizing. Automatic now exposes its actual field selection and order.
Chart and Summary use role pickers without ineffective column sorting.

The Chromium gallery, search, activity, post-save navigation and grouped
writer exercises passed on bc. The activity run verified one write and one
refresh. This isolated build passed 279 studio Flutter tests and 13 web host
tests. The shared libraries passed 337 source and 175 Flutter app tests.
These changes are outside the installed desktop and private laptop builds.

```sh
python -IB flutter/rehearse_decimals_native.py "$studio"
```

### Share a presentation between readers

The isolated bd pair used studio `10c99173` (wheel `7b2e892e`) and core
`8f451812` (wheels `ffbb265a` and `3884a30c`). Both installed Linux and
Chromium editors linked two inventory results, reopened the link and
detached a copy. Independent app launches read each reader once. Searching
Stock left Reserved visible, clearing restored the original rows, and no
write ran. Python stayed byte-identical. Chromium also rehearsed reviewed
unlink after a field type changed. Reuse requires matching ordered typed
public columns within the module. Chains and prefill dependencies are
refused. The editor suite passed 280 Flutter and 213 Rust checks.

```sh
python -IB flutter/rehearse_share_native.py "$studio"
```

### Authored heading levels and button captions

Isolated be used studio `8d80bd5f` (wheel `ad9c95c0`), core `ffbb265a` and
renderer `c6eebe67` (wheel `fb7d383e`). Both installed editors added a
caption and changed a level, restored omitted defaults and reversed edits.
No preview imported the file. The standalone app showed **Post message**
instead of **Send Note**. The heading's rendered ink height changed from
27 to 21 pixels in private Xwayland. Chromium exposed levels 1 and 3,
preserved CRLF and comments through undo and redo and rejected an approval
after an external edit. No form was submitted. Destructive actions require
an explicit caption. Studio passed 284 Flutter, 216 Rust and 13 host tests.
Chromium also passed activities, navigation, linked readers and table events.

The gallery trial exposed a timing bug when the new page arrived during
the same frame. Against core's isolated `eace1ae5` correction all twelve
views cleared search on page change and retained it across resize. Chromium
recorded 72 reads and zero writes. The tooltip check covers accessible text
and DOM attributes, without inspecting CanvasKit pixels.

```sh
python -IB flutter/rehearse_caption_native.py "$studio"
python -IB flutter/rehearse_paged_gallery.py "$runtime" --check-search-reset
```

### Find a shared placement and run a manual reader

Isolated bf used studio `64183c33` (wheel `634b2ee1`) with the be core and
renderer. Expand **visible placements** on a shared section. On a known
public page in the same module, **Show** moves focus to the exact address.
Linux verified both directions for a shared form and reader and two
placements of one display helper. Chromium verified all three kinds
between pages and rejected a jump after an external edit. Neither editor
imported the module or changed Python. The navigation requires a matching
file revision, helper, kind and address across pages.

A zero-input manual list reader can have effects. Chromium launched the
tool and action independently after consent, observed no export on focus,
then recorded one export per deliberate submission. The passive reader
had no action. The earlier build reproduced the missing Run control.
The bf build passed 290 Flutter tests, 217 Rust tests and 13 host checks.

```sh
python -IB flutter/rehearse_placement.py "$studio"
python3 -IB flutter/rehearse_section_routes_native.py "$studio"
python -IB flutter/rehearse_manual_focus.py "$studio"
```

### Connect existing collections and review Python history

Isolated bi used studio `4b1b4a9c` (wheel `82c37ced`), core `8f451812`
and renderer `da157f3c`. KWin verified the occupied-name connection,
cancellation and byte-exact undo and redo preserving the existing layout
comment. Chromium refused the wrong field type, rescanned after repair,
saved only the layout and reopened a table. The separate app rejected
zero and displayed a corrected submission. The original Python stayed
unchanged. Chromium also checked a contextual launch into a hidden
action. At 390 px the app explained the hidden target. After widening
and narrowing it kept the pending draft with only the open and initial
read. All 12 paged gallery views passed with six reads and no writes
each, including immediate search resets on page changes.

Isolated bj used studio `e6e64172` (wheel `13981bb8`) with the same
runtime. Both installed editors required separate consent before saving,
undoing and redoing an explicit refresh declaration. The review names
the affected module and describes the resulting automatic reads.
Chromium repeated the schema repair and independent app check.
The native fixture used CRLF and verified one initial read, one write
and one subsequent refresh.

```sh
python -IB flutter/rehearse_collection_bind.py "$studio" --app-launcher "$runtime"
python3 -IB flutter/rehearse_collection_bind_native.py "$studio"
python -IB flutter/rehearse_refresh.py "$studio" --app-launcher "$runtime"
python3 -IB flutter/rehearse_refresh_native.py "$studio"
python -IB flutter/rehearse_manual_visibility.py "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_paged_gallery.py "$runtime" --check-search-reset
```

### Inheritance and authored page selections

Development builds bk through bo pair with core `f6d75162` and renderer
`8bd81522`. Older parsers require explicit result kinds. Use these changes
only with the matching development installation.

* bk (`60e1ec8c`) and bl (`a49f61c9`) tested narrow field order and
  search following the shared presentation through a Cards reset and a
  shared Table edit. Explicit Automatic remains distinct. Installed
  Chromium checked widths 390, 1200 and 599 without new requests.
  Linux and Chromium compared 110% inherited text, 120% narrow text and a
  site accent. Guarded Run passed cancellation, stale refusal and one
  denied sign-in in folder and file modes. Guarded destinations still
  require a separate launch and fresh authorization.
* bm (`ed564cef`) added **Page styles**. Native tested 125% over 110%
  with a 150% sibling intact. Chromium measured 150% against reset in
  an independent app. Every reversal needs fresh approval after a stale
  attempt. 234 Rust checks, 328 widget tests and 13 host checks passed.
* bn (`58ac6689`) added **Select layer** and **Show in page** to saved
  comparisons. Linux AT-SPI verified table focus. Xwayland measured two
  synchronized outlines. Chromium selected a phone heading by coordinates
  then a table via the menu. No imports, reads or writes occurred in the
  fixture. Drafts stay inert. All 332 widget tests passed.
* bo (`f8157e38`) repeated the Chromium scale exercise with an external
  trailing comment. Reviews exclude the unchanged suffix and reversal
  restores exact CRLF bytes.

### Run a page field and save a layout with its input settings

bp (`b981021a`, wheel `c7b80be2`) and bq (`d1d4fb65`, `87895ab0`)
used core `f6d75162` with Flutter renderer `1e44d042` (`531388bf`).

* Chromium launched each of the nested form's field `task.code`,
  submit button and idle result on page `/`, placement `0.1.0`,
  key `log`. All three received focus without invoking the handler.
  The native editor reviewed and canceled three launches on a separate
  keyed placement. bq repeated guarded sign-in denial, stale rejection,
  project and package picker cancellation in five and 262 file projects,
  and inert comparison on a guarded page.
* Both editors switched result editing scope explicitly from Wide to
  Narrow. Undoing Cards kept the wide Table. Chromium verified the shared
  view, ordering and narrow search after reopening and resizing.
* Both bq editors staged field edits and a layout, canceled, saved,
  reversed and reapplied the pair. Native restored CRLF and the initial
  absence of the companion. Chromium refused undo after an outside edit.
  Independent Chromium verified one submit and one refresh, plus a named
  launch with the new field label and hint. Linux verified typing with
  the saved label. No studio discovery imported the fictional module.
* The bq checks include 240 Rust tests, 342 Flutter tests and 13 host
  checks. Fault injection covered interruption after each publication
  and retained recovery evidence when external edits prevented reversal.

### Launch and interaction trials through bt

* Both bq editor hosts launched both Linux and Chromium apps at a heading,
  keyed form, nested field, action and idle result. Project and nested
  package launch required separate review before import. Native studio
  passed 14 launches twice. Chromium also tested the enclosing row.
  The checks distinguished focus from submission. Missing accessible names
  on the native picker were corrected in the subsequent core build.
* The independent chart renderer (core 54255b33) passed twelve Chromium
  gallery modes with six reads and no writes each. Chart hover changed
  pixels and dismissal restored them without requests or duplicate
  accessible names. Widget checks cover long press, replacement and search.
* br (42d558ed) on core 632eab02 and renderer 298b51c4 exercised stronger
  interaction outlines, inherited style reset and exact reversal. Chromium
  checked the independent app. Linux checked seven decorative layer names,
  selected paths, label undo and inert states through AT-SPI. Automated
  accessibility checks do not establish speech output.
* bs (3d88b8ad) rejected a changed provider and required a separate sign-in
  before showing a protected destination. Canceling could lose the source
  page selection. The regression failed against bs and passed against
  bt (2d08ea94, wheel prefix 3143321e). Chromium reviewed the original
  provider again. Both hosts verified denial and return. No credential,
  draft or automatic in-app navigation crosses the boundary.
* bt passed 242 Rust, 358 widget and 13 host checks. Linux and Chromium
  verified shared field review and inverse scope, cancel, exact undo,
  redo and independent use. Chromium also refused stale history, verified
  one write and refresh, and repeated workshop target and page style checks.

### Public parameter review

bu (4294fe64, wheel 23ff4b38, core 61dd429b and renderer 9643b3fb)
tested a single public final integer segment in both editors. Choose **Run
app**, enter a disposable ID, then review the template, argument and exact
bound route. This value can appear in a local process listing. Never enter
sensitive values. The editor does not save the ID in the app or history.
Cancel clears the ID. Reopen to choose another value.

* Both installed editors declined malformed numbers and opened the
  independent Chromium app with one call receiving integer 7. Linux
  desktop approval was canceled before trust. Core independently checked
  live Linux and Chromium rendering at 0 and 7.
* Chromium refused changed source on approval. The idle preview did not
  import the project or call the computed child. Whole-template Run only.
  A follow-up removed unusable form focus controls for this case.
  Guarded and multi-parameter templates remain unsupported.
* bu passed 244 Rust, 360 widget and 13 host checks.

### Run a field with a public page ID

Open a public page such as `/books/{book_id}` in the module. Choose
**Run focus → Field · note** under a keyed form, then **Run from
component**. Enter `7` in **Public book_id**. Check the template, bound
route, form key and field before trusting the app. The ID is visible to
local process inspection. Use only public values. Choosing another
target requires a new review. Computed content, private inputs and
unverified forms have no subtarget controls. Source editing stays in
Python for these pages.

Build cn used studio `f19f720f` (wheel prefix `464ead80`) with core
and renderer `c739b813` (wheel prefixes `bba07a58` and `9865ae1c`).
All 416 studio widget tests, 284 studio Rust checks and 13 installed
web host checks passed. The initial CLI could accept both flags without
verifying the component. Studio now requires matching static placement
evidence before approval and checks again before launch. A trial with
the earlier cm CLI refused before trust or project import. The newer
CLI also checks renderer support before import.

* Both editors launched both app hosts at the heading or Note textbox
  for book 7. The app showed the right ID. The computed sibling had no
  Run control and neither form submission nor source editing occurred.
* Chromium also opened the whole form, button and idle result. Changing
  the key after review invalidated the approval. After cancellation,
  opening a review required reentry. The ID stayed out of running status.
* On fixed guarded pages, **Compare page sizes → Select layer → Show in
  page** selected Note inside the shared helper at the correct placement
  on both pages in Chromium. Rejected sign-in kept the form private.
  The user could retry in that same window.

```sh
python -IB flutter/rehearse_numeric_focus.py "$studio"
python -IB flutter/rehearse_numeric_focus_native.py "$studio" --chromium "$chromium"
```

### Copy placements and move draft content

* cb (77d98919, wheel ab691749) and cc (1b9a4648, wheel 52fa2b62)
  used the same isolated Linux core and renderer as the uniqueness trial
  below. No activation. Select **Duplicate here** beside a column that
  contains a named form and its table. Inspect the new placement key,
  the copied binding and the reader's success link. Each copied table
  adds an initial read. Use **Copy to…** to choose another position on
  the same page. Unsupported wiring stays unavailable.
* Both installed editors saved the copy and restored exact source bytes
  through Undo and Redo. Chromium also reviewed a second destination
  without saving. In a separate app-only process, two independent drafts
  survived submitting the second and then the first. Each submit refreshed
  exactly its own reader. See `rehearse_copy.py` and
  `rehearse_copy_native.py`.
* In a blank sketch add a heading and a paragraph. Choose **Create page
  from sketch → Add linked page**. Give the new page a title and check
  the paragraph under **Move canvas items here**. Uncheck to return it.
  Reordering destinations preserves this assignment. The Chromium trial
  moved the paragraph, created a third page, reviewed the generated
  module, canceled, saved, undid, redid and reopened it. The independent
  app showed the paragraph only on its destination. The narrow widget
  test also moved a complete row. See `rehearse_linked_sketch.py`.
* Both editors displayed **Review migration impact**, including a blocked
  local example and unsupported synchronized changes. The local planning
  call is accessible text. The dialog performs no database reads or writes.

### Detach one placement and review automatic reads

Use **Detach section** on a nested public display section when a change
should apply only here. Review the resolved headings, text and layout in
the Python diff. The helper stays in Python even after detaching its last
use. Calls left in place continue to inherit later Python changes.
Guarded and behavior-bearing helpers, keyed layouts and calls whose
comments would be lost stay outside this operation.

In the installed Linux and Chromium editors, the fictional workshop
kept two calls on cancellation, rejected changed source and changed one
placement on save. Undo and redo restored the exact CRLF bytes. Editing
the helper afterward updated only Evening in the independent apps,
including both browser widths. Discovery and editing never imported
the project. See the detach trials below (studio revision `9b285e9d`).

When switching a curated module back to automatic membership, check
the qualified names in the preview and review. Restoring a writer can
enable a reader when the result appears and after success. Removing
the last writer can stop these reads. The comparison uses the saved
design and the current draft. It describes known connections and
cannot infer every effect of arbitrary Python.

Both installed editors (`34fab411`) showed the initial read and success
link for `hug.refresh(stock, after=register)` before restoring Register.
Cancel preserved both files. Saving changed only presentation settings
and did not import the project. The Linux app read once on open and once
after one write. Chromium also checked removal of the last writer,
invalid input, a failed refresh after a second write and a retry that
repeated only the read. These trials used isolated core `6b80b5e1`
and renderer `36ac099d`. They did not update the beta.

### Review the effect of undo and redo

Studio `266f0975` records the public tool IDs and reader connections
alongside the verified layout inverse. This keeps the effect summary tied
to the original module and switches its direction with undo and redo.
The editor checks the saved inputs again before accepting the operation.
The Linux and Chromium trials both canceled and then applied each
direction, verified the exact restored settings and launched the app
independently. Result mapping repairs keep a separate membership
baseline so an unsaved repair cannot suppress a read warning.

The same build rejects detaching a section from a page whose address
overlaps a route pattern. Chromium checked `/books/7` against
`/books/{book_id}` without importing the file or offering Save. Rust
also checked copied page links, navigation after success, duplicate
pages and an unrelated overlap. The installation used the isolated
pair above, 279 Rust tests, 392 Flutter tests and 13 web host checks.
Studio wheel SHA256 is
`a2d3570c3b7d991a0971fc1e6787803e7e6b34cc56462a44fc0fa043c9dd93b9`.

### Check the exact Run destination

With studio `266f0975`, core `6b80b5e1` and renderer `36ac099d`,
**Run from block** reached the Workshop card but the browser focused
the banner enclosing the requested heading. Renderer `ac1f67ff`
(heading fix `96266df4`, Linux wheel digest starting `5b27a5ec`)
keeps the focus request inside the heading's accessibility boundary.
The widget test failed before and passed after the change.

* Chromium studio launched a browser app at a field, tool, action,
  automatic table, scalar result and nested heading. After launch at
  the heading, typing in Author and resizing to 390 and back to 1280
  kept focus and the draft. Only open and one initial read occurred.
  Stop still worked with an unsaved layout. Changing the Python return
  annotation invalidated the result approval before import.
* In private KWin, Linux studio launched the nested heading in both
  apps. Chromium studio launched the same heading in the Linux app.
  Each check required focus on the heading itself. Neither the card
  nor an adjacent form counted. No submission occurred.
* The Linux editor also launched both app hosts at a project picker,
  a package picker, an authored heading, form, nested field, action
  and result. Chromium studio opened the browser at those authored
  components and their row. Linux studio separately reviewed an integer
  route argument, canceled a desktop sign-in and checked a fresh denied
  browser sign-in. No protected page content was displayed.

Repeat with a disposable launcher, the Playwright Python environment
and the local Chromium headless shell. Run from the designer directory.

```sh
python -IB flutter/rehearse_focus.py "$studio"
python -IB flutter/rehearse_page_focus.py "$studio"
python -IB flutter/rehearse_page_run_native.py "$studio" --chromium "$chromium"
```

These are isolated development checks. The other scope and host
combinations remain tracked above. No beta change was made.

### Check what Run opens

Select a field in an inferred module and choose **Run details** beside
**Saved**. Check the path, automatic reads, visible writers and picker
lookups. A passive snapshot reads the list without invoking its reader.
A declared refresh can call a reader when its view appears. **Run from** focuses this
selection in the saved module. **Save before Run** explains how to review
or undo a draft while an existing app keeps its current version.

Build cl used studio `d20f6f3b` (wheel prefix `4a7fea46`), core
`6b80b5e1` and renderer `ac1f67ff`. All 395 studio widget tests, 281
studio Rust tests and 13 installed web host checks passed. In Chromium,
changing an imported sibling after reviewing an activity field blocked
launch. A fresh review opened the field with only open and read requests.
This check covers direct top-level Python import candidates in the reviewed directory
inventory. Explicit file launches had narrower coverage until dr. Nested, conditional,
transitive, dynamic and external imports can still change.

The private Linux desktop editor opened both app hosts at five inferred
targets. The author field, export tool, submit action, automatic list and
idle result received focus without submitting. Whole tool and list focus
were checked by descendants of the focused panel. Chromium studio opened
all five in both apps. Its 14 desktop launches also covered a whole module,
five authored components, a numeric route, project and package browsing.
A separate installed Chromium run repeated blank creation, independent
apps, one write and refresh, membership, duplicate module names and
protected route denial. No owner installation changed.

```sh
python -IB flutter/rehearse_run_context.py "$studio"
python -IB flutter/rehearse_cross_run.py "$studio" --chromium "$chromium"
python -IB flutter/rehearse_adaptive_run_native.py "$studio" --chromium "$chromium"
```

### Launch a shared form in context

Development build cm paired studio `9b31ec1d` (Linux wheel prefix
`966e7665`) with core `6b80b5e1` and renderer `ac1f67ff`. All 407
studio widget tests, 282 studio Rust tests and 13 installed web host
checks passed. The previous editor could focus the enclosing column
only. A single verified writer inside a section now has a separate
launch address. Studio checks the helper, writer, key, provider and
placement at review and launch.

The fictional desk and returns pages use the same helper at different
positions. In all four Linux and Chromium host combinations the note
field on the desk and submit button on returns received focus after
fresh authentication. Denial exposed no protected form. Retrying in
the same window worked. Chromium also focused the same field on returns,
the whole form and the idle result. Changing the shared key after review
blocked launch before import. No form submitted. Stop closed the app.

```sh
python -IB flutter/rehearse_section_focus.py "$studio"
python -IB flutter/rehearse_section_focus_native.py "$studio" --chromium "$chromium"
```

### Keep shared form approvals tied to visible helpers

In the installed cn editor, renaming the helper, refreshing the
catalog and restoring the original Python could leave a previous
approval usable. The page itself remained visible throughout.
Build co (studio `2ced6fe1`, wheel prefix `e132eacd`, same Flutter
clients and core pair as cn) now retires the approval when the helper
leaves scope. The installed regression checks both catalog refresh
paths. Even with the original bytes and revision restored, the request
returns 409, no project import occurs and no child starts. The previous
build started a child in this disposable test. Open the placement again
and review a fresh launch.

All 286 Rust tests and 14 installed web host checks passed. The Run
dialog also describes the limits of direct top-level import checks.
The browser rehearsal checks whole-form focus by requiring both the
textbox and the button inside the focused panel. A focused submit
button alone fails that test.

### Sidebar search across viewports

Build cq (studio `f6662eda`, wheel `e709292f`) used the same installed
core and renderer as co. Both editor hosts filtered each pane independently
and kept the selected tool synchronized. The hidden function and its
label never matched. The standalone apps retained both unfinished drafts
through navigation without submitting. Chromium also verified that searching
for a generated column caption excluded a manual reader with the same
record type. Opening the automatic table in the app sent one read.
Refining the query sent none. Studio never imported the module.

Build cs (studio `8f9f7e11`, wheel `8ca26217`) used the numeric-focus
core wheel `bba07a58` and renderer `77d303b3` built from `c739b813`
with `fd556942` and `c8e781a8`. All 195 app tests and 420 studio
tests passed, as did 14 installed host, six page and two Run checks.

In the fictional Visitor desk, a second form has a Material field
and a Warehouse group. These used to vanish from search inside the
column. Both Linux and Chromium now find the whole column from either
term in studio and the independent app. Neither the Birch default nor
a field on an excluded form matched. Studio also labels unassigned tools
**Other tools** like the app. If that group name is taken, each collision
adds a plus. This label is generated and stays out of the saved settings.

Build cr (`e23d8112`, wheel `ad5f52b5`) with the same app renderer
repeated the activity and blank workflows, hierarchy and membership.
Chromium navigated and filtered twelve paged views with 72 reads and
zero writes. Studio was absent from the standalone app environment.

```sh
python -IB flutter/rehearse_sidebar.py "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_sidebar_records.py "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_sidebar_native.py "$studio"
```

### Zoom and keyboard selection

Build cu (studio `2c95dc44`, wheel `90378695`, same app and core
as cs) passed 421 widget tests, 14 installed web host checks, six page
checks and two Run checks. Linux AT-SPI could not find **Expand Preview 1**
before the fix. An intermediate version exposed the tooltip twice during
scale changes in Chromium. The control now has one accessible name that
changes as the author expands a pane, inspects actual size, fits the
design to the pane and returns to comparison. A separate visual tooltip
continues to describe the action.

Four successive Chromium trials moved the star icon twice by keyboard,
stopped at the group boundary, moved it back without losing focus and
selected it at actual size. The same test selected the spacer in the
second pane after restoring comparison. Linux verified the seven named
decorative layers and zoom controls, renamed the icon, undid the change
and exercised the outline sample. Neither editor imported the module.
These are automated interaction checks, with no claim about speech output.

```sh
python -IB flutter/rehearse_previews.py "$studio"
python -IB flutter/rehearse_decorative_native.py "$studio"
```

### Search after resizing or restoring a tool

Independent review identified stale labels, omitted columns in the index
and restored tools appearing at the end of a group list. The installed
cs test placed Invoices below Warehouse even though Invoices belongs
to Front desk. In cv the order in both panes was Guest book, Invoices,
Shelf report, with the first two under Front desk. Chromium verified
the positions through undo, redo, reviewed save, reopen and independent
app startup. The widget test includes curated membership and explicit
placements.

Build cv uses studio `d492c556` (wheel `f09acdb9`), numeric-focus core
`bba07a58` and renderer `8db991da` from `c739b813` plus the three
tool chooser revisions `fd556942`, `c8e781a8` and `1a7a7905`. This is an
isolated Linux development installation. No active slot changed.

* The second nested form matches Material at desktop width and Stock code
  at phone width. Both studio hosts tested simultaneous panes. Chromium
  also kept the query while resizing the standalone application. A search
  for Recorded at matched the wide automatic table and missed the narrow
  cards that omit that column. The manual reader never ran. No additional
  read occurred on resize. Search indexes labels, not authorization.
* Chromium repeated both activity workflows. From the existing module the
  automated check reached save in 7.07 seconds from the canvas. A simulated
  outside edit appeared in both panes in 0.94 seconds. The app performed
  one write and one refresh. From an empty directory the check exercised
  explicit editor handoff, implementation reload, stale review refusal,
  exclusion of a new tool and independent execution. These timings are
  one automated run and say nothing about a person's learning time.
* Analysis, 425 studio and 196 application widget tests passed. Installed
  checks covered 14 web host, six page and two Run cases. Use the sidebar
  commands above with matching launchers. Phone dimensions are simulations.

### Review website styles from either studio host

Open a disposable copy of `examples/shipping/app.py`. Choose **Website CSS**
and enter `h1 { color: #6b2344; font-family: monospace; }`. Review **Scope**,
**Selectors**, **Resource loads** and both affected pages before saving.
Run `hug web --html app.py` to see the result. The stylesheet only applies
inside the HTML main content. Site styles on Flutter use separate settings.
CSS imports and URL loads are unsupported. The editor refuses these before
save, including a local image URL.

In cv, both installed editors refused the asset declaration. Both required
acknowledgement, saved the approved rule set, undid creation of the companion
and restored its exact bytes. The private Linux test used AT-SPI. Chromium
also inspected the one-use preview with no additional resource requests.
Neither editor imported the app. Each separate HTML trial verified styles
on both pages, submitted the international quote for 10 and obtained 45.0.
A second session used keyboard submission with JavaScript and styles
disabled. No live external resources were involved.

```sh
python -IB flutter/rehearse_website_native.py "$studio"
python -IB flutter/rehearse_website.py "$studio" --app-launcher "$runtime"
```

### Workshop targets and stored references in cv

Chromium reviewed and saved the workshop heading, a paragraph hidden on
narrow screens, a narrow title override and 32 px spacing. The independent
app retained both drafts and its station choice on resize. It applied the
14 px spacing difference across 599 and 600 logical pixels, submitted
once and refreshed once. The native editor reopened the same settings
on a fresh fixture and reported the matching labels, paragraph visibility
and spacing sources in its two simulated panes without importing the app.

In the private Linux Xwayland test, the standalone application switched
between **Job** and **Task · Title** at 390, 1100, 599 and 600 px while
retaining both drafts. Selecting Lathe and saving showed one matching
row in the refreshed list. The follow-up in `e4e2ad05` checked each
client width with XGetGeometry as well as AT-SPI. On direct Wayland,
private KWin reported inactive compositing. A plain GTK3 window also
acknowledged 390, 599 and 600 px configurations but never received the
first frame callback and kept its initial 1280 × 720 allocation. That
test cannot establish resize behavior on a composited Wayland desktop.

The picker test used a separate fictional form. Both editors reviewed
the change from an integer to an existing typed reference and restored
the exact CRLF source without creating a database. Chromium selected
the second identically labeled activity in the standalone app and
observed ID 2. The guarded two-session correction rehearsal passed
separately. This does not cover migrating an existing schema.

```sh
python -IB flutter/rehearse_workshop_targets_native.py "$studio"
python -IB flutter/rehearse_workshop_targets.py "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_input_link_native.py "$studio"
python -IB flutter/rehearse_input_link.py --studio "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_correction.py "$studio" --app-launcher "$runtime"
```

### Move working forms into linked pages

1. From **Blank canvas**, sketch two forms with different typed inputs.
   Use **Bind Python → New Python module**, review the placeholders and
   implement them in your editor. Bind each form and save the module
   layout. Reopen the module and choose **Copy forms to page**.
2. Check the functions listed for public submission. Studio copies
   explicitly placed visible forms and supported content. It preserves
   saved button captions. Check the warning about module-only settings.
   Review permissions, field labels, order and result presentation again
   on the proposed page. The original module remains available.
3. Choose **Set up page → Add linked page**. Give the destination a
   title and move one form there. **Review Python** lists the destination
   and public actions. Cancel to revise. After saving, open each page and
   return to the first for Undo. Saving another change replaces that undo.
4. For a writer and reader selected together in **New page**, choose
   columns and **Refresh table after success**. **Move connected form
   and table** keeps them together. The destination reads on opening.
   Changing a configured role asks before discarding affected settings.
   A public record lookup needs access review in Python before placement.

Installed isolated builds cd (269b1a5b, 986b73c8) and ce (05785008,
d33de39e) used core 6b80b5e1. In Chromium the blank sketch produced
two typed placeholders. The disposable editor implemented Price and
Stock. Studio rejected swapped bindings, restored the reviewed module,
then created Home and Supplies in a separate Python file. Linux studio
started with those functions implemented. Both installed editors
preserved a customized stock caption and the exact companion file
including its comment and CRLF. The app-only launches returned
`18 credits` and `Paper: Oak` on the respective pages. The desktop trace
contained one import and one call to each action. See
`rehearse_multi_bind.py` and `rehearse_multi_bind_native.py`.

With the board fixture in Chromium the initial page did not read posts.
Opening Messages read once. Post wrote once and refreshed its own table
once. Restarting and revisiting Messages read once and showed the public
text without the email. Renderer 9643b3fb left stale text in Chromium's
unfocused accessibility input until clicked. The independent renderer
36ac099d cleared it before focus and retained the email field.
`rehearse_linked_controls.py` checks these separately. The tests use
disposable SQLite files and leave the original Python byte-identical.

In cf (9d6f7c41, b8457f09) the public lookup check also covers new
attachments, repeated inserts and shared form sections. The 273 Rust
checks include inserting alongside an unrelated lookup. Chromium
rejected an owner-scoped public lookup without opening the database.
It also passed the code-first and blank activity rehearsals, independent
copies, linked forms and linked cards. The card trial created label,
help, named icon, divider and spacer children, then detached a copy with
fresh identities. The independent app exposed the named content twice at
both widths, before and after detachment. This exercises decorative
content. Interactive groups still require separate checks.

The installed cf rehearsal also canceled removal of the connected writer,
checked the disabled preview caption, focused the field to verify the
draft, browsed to Messages and back, then reversed and restored the
exact saved file. In Chromium the unfocused caption textbox reported
an empty DOM value even before the confirmation dialog. A candidate
that replaced its semantics boundary did not improve that behavior and
was discarded. The preview, focused input and saved Python agreed.
Keep the unfocused accessibility check open. The matched development
wheels were studio b8457f09, core 68a87c6d and renderer 43b136fb.
There was no beta switch.

### Unique text and local journals

Start in **Blank canvas → Add collection**. Choose **Keep records in
SQLite**. Enable **Unique field 1** on a text field. Select **Ignore case
for field 1** if Reading and reading should conflict. With two unique
fields each rule applies separately. Keep the choice off to allow repeats.
Open the canvas and review the Python before saving. Clearing SQLite or
changing the type requires explicitly removing the rule.

Open **Data model → Preview uniqueness** to compare fictional names and
households. Check the declaration line and alias. The simulation has no
access to stored values or credentials. A local collection reserves its
own keys. Synchronized keys belong to one collection within one household.
Pending creations can still fail when synchronized. Reconcile a lost reply
by retrying the same outbox. After a rejected duplicate, review the draft
and create a fresh operation. Confirm the new ID before linking dependents.

Adding a declaration to existing Python does not apply a migration.
[SQLite migration guidance](https://github.com/hugapi/hug/blob/6b80b5e1/docs/unique.md)
covers a separate trusted scan, handling duplicates with the previous
schema, review of affected rows, backup and explicit application.
Studio does not run those operations. Changes to an existing key's case
mode and synchronized schema migrations are unsupported.

* Development pair d72872f3 (wheel 5b63c64f), core 6b80b5e1
  (68a87c6d) and renderer 9643b3fb (d7db95e8) ran on Linux x86-64.
  Both installed hosts exercised the folded alias declaration in a
  disposable copy of `examples/unique_journal/file.py`. Both independent
  apps retained the conflicting spelling for correction. The Linux trial
  verified IDs, spelling and revision in a fresh process. Chromium observed
  one refresh per success and none after rejection. Chromium also created,
  canceled review, saved, reopened and ran two SQLite sketches, covering
  both comparison modes. See `rehearse_unique.py` and
  `rehearse_unique_native.py` in the Flutter directory.

* The link follow-up 605b030e checks module shadowing, extra scripts,
  notebooks and unverified storage paths at each transaction boundary.
  The installed Linux and Chromium trials also followed **Inspect activity
  impact** from Event to the parent record and its detected operations,
  without displaying stored titles. The Linux monitor reported zero
  database opens in studio. Existing synchronized references stay read-only.

### Data model and relationships

[HOPE 335](https://github.com/hugapi/HOPE/blob/cb1bb7da45ac4bb47caaef08a96db986839d9d29/all/HOPE-335--First-Class-Data-Modeling-and-Relationships.md)
starts with public Python dataclasses. Open **Data model** on the inferred
canvas or a supported authored page. Choose Event, preview the activity
picker, then follow the arrow to its target. Examples A and B deliberately
share a label. Neither can be submitted as a real ID.

* bv (b235a5d8) verified the identical-label choice in both installed
  hosts. A Linux file watch with a positive control detected no SQLite
  open. Both editors also opened unchanged disposable copies of the shared
  linked journal with core b6f62e0d. The app stayed unimported.
* bw (27797881, wheel 002a645e) added review of a new public non-null
  text label from a saved root module canvas. The dialog lists verified
  local uses and requires disclosure review. It changes a single literal
  in Python. It never opens the database or migrates records. Unverified
  local alias uses are refused. Check external consumers separately.
* Both installed editors saved and reversed this change. Chromium
  also canceled, redid the edit, then refused undo after an external
  change. The app-only process saw identical nicknames and saved one
  event against the second ID. The preexisting refresh edit, retry,
  undo and redo trial also passed. A later text fix separates the
  review paragraphs. bw passed 248 Rust, 362 widget and 13 host checks.
* On local SQLite, both independent apps reopened the fixture after
  retrying a lost reply and resolving a stale correction. They showed
  the renamed activity and the other member's activity. A new local
  event stayed pending through restart. Chromium observed one submit
  and one read. Linux checked the operation token, event and reference
  IDs, revisions and unchanged authority bytes. No cloud or phone trial
  is implied by these checks.

* bx (4f699c41) followed an explicit sibling model import in the linked
  journal. Both installed editors showed the two links and local replica
  operations without exposing the stored titles. The Linux file monitor
  recorded no database opens by studio. Run `rehearse_linked.py` and
  `rehearse_replica_native.py` from the Flutter rehearsal directory.
* by (f947a634, wheel 907e9b56) used the same isolated b6f62e0d core
  and 9643b3fb renderer as bx. In Data model choose Draft and drag
  Link activity onto Activity · title, or activate Link activity and
  choose the target. Review the lookup, validation, archival rule and
  affected inputs. Save and Undo each require approval. The change replaces
  only the integer annotation with the earlier ActivityID alias.
  This intentionally requires an isolated module without presentation
  sidecars and an unstored input with verifiable uses. Check external
  consumers yourself. Existing stored relationships remain read-only.
* Both installed hosts restored the exact comment and CRLF bytes without
  creating a database. Chromium also canceled, dragged, redid the change
  and selected the second of two identically labeled records in the
  independent app, which returned integer 2. See `rehearse_input_link.py`
  and `rehearse_input_link_native.py`. The build passed 366 widget and
  13 host tests. The 252 Rust tests include stale file-set refusal and
  a follow-up check that even an empty layout suppresses the link offer.

- [x] Inspect dataclasses, embedded values and typed references without
  importing code. Follow a link and distinguish identical synthetic labels
  in each installed editor.
- [ ] Review changes to cardinality, labels, constraints and archive or
  deletion policy with source diffs and conflict checks. Show migration
  effects separately and require separate authorization to apply them.
- [ ] Verify a fictional Activity, Person and Event across two disconnected
  clients, rejected parents, lost responses, rename and stale correction.
  Check membership denial and archive policy. Record local SQLite,
  emulated AWS and physical-device evidence separately.

### Local journals and portable storage

[HOPE 334](https://github.com/hugapi/HOPE/blob/bed5b7a5cce0add9b7b1b3bd854322b3701b1018/all/HOPE-334--Portable-Persistence-and-Synchronization.md)
shares its [acceptance checklist](https://github.com/hugapi/hug/blob/c6a99b1a30b3b3f29529eba4bfac78d7fc823acb/docs/portable-persistence.md) with core.
Linux development build az used studio `53c5fca0` (wheel `88f07335`),
the isolated core sync trial (`36bccb50`) and Flutter renderer `0ece109c`
(`0713853b`). No changes to the active beta or laptop installer.

- [x] In both installed hosts, cancel a new SQLite journal review, save
  the reviewed Python and settings and reopen the design without a database.
  Independently launch each app without studio, add one entry, close and
  restart. Verify the same sole identifier, payload and revision on disk.
  Chromium counted one submission and one refresh.
- [x] In both hosts inspect the shared journal with an import sentinel,
  then a copy extended with a DynamoDB declaration and a replica. Verify
  the local append, revision update, snapshot, public title and occurrence
  fields, unknown access, redacted provider details, queue and explicit
  exchange. Select pending, confirmed, conflict and failed in the simulator
  and follow the local writer. Neither test loaded the module.
- [x] Exercise the reviewed authoring transaction against existing databases
  and sidecars, changed storage consent and grouped undo and redo in Rust.
  The Chromium rehearsal also introduced a database between review and
  save. Studio refused the stale approval and left only the original bytes.
- [ ] Verify lifecycle and migration decisions for existing data. The
  inspector cannot guarantee authorization, deployment, data protection
  or retention. Direct calls do not establish a complete effect list.
- [ ] Separately verify real authenticated services and physical Android
  and iPhone clients after authorization. These studio exercises use
  synthetic states only. They do not provision AWS or simulate transport.

From the designer directory with the paired studio and app launchers,
use the core example at `689fb93e` or specify its path with `--fixture`
for the last two checks. Linux desktop checks need system Python with
GI, bubblewrap and KWin.

```sh
python -IB flutter/rehearse_sqlite.py "$studio" --app-launcher "$runtime"
python3 -IB flutter/rehearse_sqlite_native.py "$studio"
python -IB flutter/rehearse_storage_native.py "$studio" --web
python3 -IB flutter/rehearse_storage_native.py "$studio"
```

### Reproduce the browser checks

Use the scripts in this checkout from the `designer` directory. The
Python test environment needs Playwright and Chromium. Set `$studio` and
`$runtime` to isolated launchers that accept `hug` followed by CLI
arguments. Install the matched three wheels for `$studio` and just Hug
and its Flutter renderer for `$runtime`. The checks use temporary projects.

```sh
python -IB flutter/rehearse_visual.py "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_activity_row.py "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_prefill.py "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_workshop_targets.py "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_blank.py "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_nested.py "$studio" --app-launcher "$runtime"
```

The following independent workflows use the same two launchers.

```sh
for trial in proportions resize target_size target_bounds style_inheritance emphasis fields workshop views custom correction navigation elapsed reuse visibility \
    field_target hierarchy image website filters promotion bind gallery paging manual_visibility organization sections result_repairs search layers linked_sketch linked_controls copy page_edges table_events decimals share caption role_switch multi_bind layer_move flow detach membership page_styles
do
    python -IB "flutter/rehearse_${trial}.py" "$studio" --app-launcher "$runtime" || exit 1
done
# In the private Linux desktop test environment with an app-only sibling
python -IB flutter/rehearse_page_compare_native.py "$studio"
python -IB flutter/rehearse_detach_native.py "$studio"
python -IB flutter/rehearse_membership_native.py "$studio"
for trial in focus inputs recovery page_run schedule image_preview project_browser previews interrupt connections inheritance size_review insert_keys selection_path measure remove_keys
do
    python -IB "flutter/rehearse_${trial}.py" "$studio" || exit 1
done
```

### Keyboard search and draft table comparisons

Development build cw pairs studio `1c88c2cf` (wheel `bf8999d8`) with
numeric-focus core `bba07a58` and renderer `90513a6f` built from
`c739b813` with the tool chooser through `e13df6eb`. The two analyzers,
426 studio tests, 197 app tests and 14 installed web host checks passed.

* In the installed Chromium editor, type a single matching caption and
  press Enter. Both previews select that layer. Search remains local.
  The independent app retained two unfinished forms across selections,
  a width change, Enter with several matches, and Escape. No submissions.
  The private Linux rehearsal also cleared each editor filter by its
  accessible name and preserved independent app drafts.
* In Table settings change Rows per page to 1 and choose Compare page
  sizes. In Chromium two sizes showed one example each for the changed
  placement and three each for its sibling. The test then changed filters,
  saved, reversed and reapplied, reopened, and exercised the two readers
  without studio. Widget checks cover the changed order, rejection above
  100 rows and the exact placement sent for review. No polling, reader
  execution or writes occur when comparing the draft.

Build cx (studio `32fe310c`, wheel `0296d9f8`) fixed a filter loss
when an editor shrinks to one pane. In Chromium, search for Warehouse on
the left and Desk on the right. At 390 px, use **Show preview 1** and
**Show preview 2**. Return to 1680 px. Both panes retained the matching
destinations and independent text. On remount the Flutter web DOM input
can be empty until focused. The test checks the filtered set before
focus and the exact query after focus. This is temporary editor state,
excluded from saved files.

Build cy (studio `f34a3eb4`, wheel `b9f8a62b`) keeps the same development
core and standalone renderer as cw. Native AT-SPI originally reported no
name for the icon to go back from table settings. The Linux rehearsal now
moves Station above Label, compares one row per pane, closes the preview,
chooses Keep editing, verifies order and size, goes back again and discards.
The original bytes are intact. The same rehearsal connects two writers,
switches to marking stale and reopens without importing the app. The
Chromium activities run took 6.64 seconds from canvas to save under
automation. After closing studio, one write caused one refresh. A Python
edit appeared in both reopened previews. This measures scripted operation,
not a person's time to learn the editor.

On cy, `rehearse_blank.py` also passed from an empty directory through
a rejected stale review, an editor jump, a Python implementation change,
a rejected submission and corrected save. The second blank exercise saved
the activities layout with responsive results and excluded the added
tool. `rehearse_reuse.py` verified linked groups, a narrow override and
reset, detaching one placement and reopening the independent app.
`rehearse_sidebar.py` and `rehearse_page_filters.py` passed again.

Both installed editors followed the prefill from activities to
create_activity and back. Linux inspected a saved mapping with an import
sentinel and unseen sample values. Only the independent app imported it,
once. The app filtered and cleared the selection, canceled a replacement
and then copied the title, retaining the author without a submission.
Chromium created the mapping, reviewed and canceled, saved, verified
a single explicit append and disconnected. Reproduce with
`rehearse_select_native.py` and `rehearse_prefill.py` respectively.
These builds did not change the beta or the laptop installer.

### Shared workshop map in cz and da

Follow [Reuse a map and a page link](docs/sections.md#reuse-a-map-and-a-page-link).
Use the installed studio launcher and its sibling app-only launcher in
a disposable test environment. Run from the designer directory.

```sh
python -IB flutter/rehearse_media_section_native.py "$STUDIO"
python -IB flutter/rehearse_media_section.py "$STUDIO" --app-launcher "$APP"
```

Studio 33fcf335 used the new static and planner checks in 9d96fa4a
and 7b89c443. The editor showed the destination, label, mounted path
and alternative text even when inserting just a helper call. Static
facts alone cannot establish that a file exists or a user has access.
The development build passed 357 source, 256 authoring, 289 studio Rust
and 427 studio Flutter tests. Both paired installations passed 14 web
host checks.

On Linux under private KWin, a watched PNG stayed unopened through
extraction, two preview sizes, byte-exact CRLF undo and redo. The import
sentinel stayed absent. After studio closed, the independently installed
app loaded the map and opened Tools. The first renderer exposed an
unnamed Back button to AT-SPI. With 028776f8 the test found Back by
name and returned to the map. The da renderer used c739b813 plus the
ToolBrowser files from e13df6eb and this Back fix. All 197 app tests
passed. After the braces-only change in 0ef4d0c6, analysis and the five
ToolBrowser tests passed separately.

In Chromium the same section was inserted twice, followed back from
the destination to placement 0.2, detached at that placement, undone
and reopened. Studio ran without an asset directory or project import.
After creating the PNG, the Flutter app showed two images and restored
both after Back. The semantic HTML site exposed two images with alt
text and two links. Enter on the second link opened Tools. Tests use
fictional files and do not change the beta or installer.

### Protected links inside shared sections

Build db (36c8f9ca, studio wheel prefix 41589ead, da app pair) added
[separate sign-in review](docs/run.md#test-a-protected-link) for fixed
links inside display helpers. The preceding cz wheel offered this
review only on a direct link. The shared-link check failed there.
Reopening the saved origin must still show the same placement, visible
helper and destination. The destination needs a fresh review and its
own provider. Never transfer an existing identity, form or draft.

All 435 widget and 14 installed web host checks passed. The 25 route
tests include shifted placements, missing helpers, changed guards,
recovery and reduced scope. The independent review noted a gap for a
public origin. The installed Chromium exercises now include both cases.

* `flutter/rehearse_protected_link.py` opened direct and shared guarded
  links and a shared link from a public origin. Changing the provider or
  moving the call after opening caused refusal before import. Canceling
  restored the source Run review. A fresh browser launch denied the
  first sign-in and accepted a fictional second one. Only the running
  application showed the protected heading. The original provider
  sentinel remained absent. Stop returned to the original page.
* `flutter/rehearse_page_run_native.py` checked the guarded direct and
  shared cases through KWin and AT-SPI, including desktop cancellation,
  one browser denial and return. It also exercised Desktop and Browser
  Run on page controls, the project, a nested package and a heading.
* `flutter/rehearse_media_section.py` checked that public destinations
  still open in Design, with the correct return placement. Both the
  Flutter app and semantic site still followed the public page link.

These checks use disposable folders. The desktop beta and laptop kit
retain their prior builds.

### Follow a style through matching declarations

In development build dc, open **Style sources** on either preview.
[Expand the property history](flutter/README.md#find-out-where-a-style-comes-from)
to see the earlier settings that would take effect after successive
resets. The list includes matching declarations only. Equal values at
different levels still count. The same function orders matching rules
for the editor and application.

* Studio 7b0fc432 (wheel prefix 4d5960e3) passed 437 widget and 14
  installed host checks. The app renderer added 0bf83a19 to the da
  source with the ToolBrowser braces fix. Its wheel prefix is 5890a372.
  All 198 app tests and both analyzers passed. The editor host installation
  kept the da launch renderer. The separate app-only installation used
  the new renderer, both with the numeric-focus core.
* The protected Chromium comparison failed on the previous editor
  because the third declaration was inaccessible. In dc, both installed
  editors showed 120% on the page, 115% from the module and 110% from
  the project on narrow screens. Wide showed just 110%. Expanding the
  chain required no project execution. The browser tracked zero extra
  operations. Linux used AT-SPI under private KWin. Reproduce with
  `rehearse_page_compare.py` and `rehearse_page_compare_native.py`.
* `rehearse_style_inheritance.py` measured an adaptive heading in
  both previews and three independent Chromium app launches. A 150%
  parent and 125% phone override produced 54 and 45 px. Changing the
  parent to 100% changed only the wide heading to 36 px. Resetting the
  child, undoing, redoing and saving produced 36 px on both. The
  sibling stayed at 36 px throughout. Python stayed byte-identical.
* A widget test removes 12 declarations in order across project, package,
  module, page and two same-named layers, checking each new winner against
  the live resolver. This is synthetic coverage of the full hierarchy.
  The installed trials exercised page and placement chains separately.

No beta or installer changes.

### Distinguish identical layer names and package scopes

Independent review flagged a visible ambiguity in dc. In the installed
Chromium editor, both the winning and inherited 21 px spacing appeared
as `Shelf · shared`. Build dd (12d15c4b, studio wheel prefix 860c108b)
adds the layer ID on a name collision. Both editor installations and
the independent app installation used the 5890a372 renderer. Studio
analysis, 438 Flutter tests and 14 installed web host checks passed.

* Chromium and Linux AT-SPI reported `Shelf (layer inner)` separately
  from `Shelf (layer outer)`. Expanding the trace revealed the project's
  23 px spacing. Opening the trace did not import Python or change files.
  Use `rehearse_style_inheritance.py` and `rehearse_decorative_native.py`.
* `rehearse_hierarchy.py` compared the two widths after selecting a
  specific quote function. Chromium showed project 105%, package 110%,
  module 115% and narrow 120%. Neither pane included the sibling module's
  190% choice. Both quote apps still launched independently after editing
  and saving only the selected module's order.
* The parent edit, individual reset, undo, redo and three app-only
  measurements from dc passed again on dd. Neither test environment
  replaced the active beta.
* Both installed page comparisons also passed on dd, including the
  protected browser draft and native keyboard selection and Run reviews.


### Responsive record selection and paged gallery

The earlier dd browser app twice lost the third of three records labelled
Hinge after switching to cards and back. The de development renderer
(`13e87c60`, shared change `cb9456eb`) keeps only a row position within the
same immutable page. Callers must replace the row list on each new snapshot.
Neither displayed labels nor database IDs serve as selection keys.

* Run `rehearse_responsive_selection.py` with the app-only launcher and
  `rehearse_geometry_native.py` with the paired launcher and `--selection`.
  Chromium and private Linux Xwayland both restored the third record with
  31 units and date 2031-05-04. Native also crossed 599 and 600 pixels.
  A refresh in cards cleared the choice even with identical replacement
  rows. Each run made two reads including the initial one and no writes.
* `rehearse_paged_gallery.py --check-search-reset` and
  `rehearse_projection_native.py --paged` used the same fictional parts.
  Each host recorded six reads per view across all twelve views, with
  All and Bench filters, Older and Newest, and no writes. Local search
  did not fetch a page. Summary showed page totals without search.
* Native prefill cancellation and explicit review passed separately, as
  did native width measurements. The isolated app and studio Flutter suites
  passed 200 and 451 tests respectively. No beta or installer change.

### A single accessible Clear search label

The de Chromium build exposed both a button and separate tooltip text
named Clear search while hovered. The df renderer (`1458d421`, change
`1b8f907c`) keeps the visual tooltip and the button's accessible name.
Long press in each of the eleven searchable views showed the caption
without clearing the query. A subsequent tap cleared the query and
dismissed the caption. Summary has no local search. The bar tooltip
has its own projected label check.

Use the same paged gallery commands as above. Chromium checks the
accessibility tree while hovering over a query with no matches. Linux
checks pagination and local search through AT-SPI. The native check
does not inspect hover pixels. Both installed apps also repeated the
responsive selection check. The app and studio Flutter suites passed
200 and 451 tests respectively. These were isolated development builds.

### Reader timing and result presentation in dh

The isolated Linux x86-64 trial used studio `12c492c9` (wheel `075ab015`),
core wheel `bba07a58` and renderer `1458d421`. Clean release staging ran
439 studio widget tests and analysis. The separate development suite also
included 13 shared action tests. All 289 Rust tests, formatting, Clippy
and 14 installed web host tests passed. No activation.

* Installed Chromium repeated both activities journeys. The existing
  module gained reviewed presentation settings without Python edits.
  The blank project used a disposable editor adapter for implementation,
  checked stale review refusal, reopened the form and excluded the extra
  public tool. Each independent app exercised validation, a successful
  write with one refresh, a failed refresh and a read-only retry.
  These automated checks do not measure a person's first five minutes.
* In both editors, selected results identified a declared call or an
  inferred list snapshot. Native changed an unlinked reader to a declared
  one through exact Python review, then undid and redid the change.
  Chromium hid the last writer and restored it after reopening, with the
  status following the draft and undo. Neither editor imported the fixture.
* In Chromium a sidebar opened on the form without reading activities. Showing
  the result twice made two requests. The declared version called Python
  twice. A second version created its list with `list()`. Static inspection
  identified no link. The independently running app still recognized a
  passive list and requested it on each reveal. The per-view captions
  describe static evidence. Live object checks happen only on trusted Run.
* Native studio chose a title, a task icon, uppercase text, a units badge,
  a shelf group, search and a companion table. The app showed Cabinet (2)
  and Bin (1). Searching Cabinet filtered both views, then Clear restored
  them. One read, no writes. Chromium grouped by station, reused the
  badge field and changed the narrow presentation. Both hosts also
  exercised decimal overrides, following another reader's presentation
  and detaching it with independent search and data.
* The twelve paged views each used six reads without writes. In a separate
  fixture a declared list of 100 records filled the summary. A successful
  write made the next read return 101. Both apps kept the write receipt,
  showed the read error and withheld the summary. After clearing the
  fixture's overflow flag, Refresh read 100 again without replaying the
  write. This limit applies to the non-paged reader.

Run with the paired isolated launchers. The native projection check uses
the app-only launcher beside the editor launcher.

```sh
python -IB flutter/rehearse_connections.py "$studio"
python -IB flutter/rehearse_connections_native.py "$studio"
python -IB flutter/rehearse_sidebar_records.py "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_custom_native.py "$studio"
python -IB flutter/rehearse_custom.py "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_projection_native.py "$studio" --paged
python -IB flutter/rehearse_paged_gallery.py "$runtime" --check-search-reset
```

### Linked groups and authored sections in di

The isolated Linux and Chromium editors used studio `b1c4d51d` (wheel
`9ff7ec33`) with the dh core and app renderer. The clean build passed
439 widget checks, analysis and 14 installed web host tests.

* Layers now says “Star icon” once. A named icon retains its kind and the
  inspector explains what a blank label means. Both editors exercised fit
  and actual size, comparison and repeated keyboard moves. On Linux the
  editor kept focus through label changes, undid and redid the change,
  then saved after review. Only the original icon gained a label. The
  independent app exposed Favorite and the help and label twice each.
  Divider and spacer names remained in the editor. The separate keyboard
  exercise saved the new reading order and undid it byte for byte.
* In the content-only fixture `linked_tabs.toml`, the same two tab names
  occurred in both placements. At 150% text scale, Tab and Space selected
  More in the second placement. Focus and both independent selections
  survived 390 → 1200 → 390. Shift+Tab and Space restored Details and
  removed the inactive content from the accessibility tree. Linux exposed
  selected buttons and Chromium exposed checked controls. Neither app
  imported the module. The browser recorded no POST during the interaction.
* Chromium also reviewed shared edits, reset a width override and detached
  a copy. The independent app reflected the different headings. Mounted
  images and links use authored sections. The Linux map test opened the
  image only in the independent app, followed the link and returned.
  Chromium separately checked explicit PNG preview and stale refusal.
  Both editors reviewed launches of keyed form sections into both app
  hosts. After denied and successful sign-in, the chosen field or submit
  button received focus without a submission. Linked display groups
  cannot duplicate actions. These checks used programmatic accessibility
  inspection, not a human screen-reader session.

Run with the development launchers and a local Chromium headless shell.

```sh
python -IB flutter/rehearse_previews.py "$studio"
python -IB flutter/rehearse_decorative_native.py "$studio"
python -IB flutter/rehearse_repeat_moves_native.py "$studio"
python -IB flutter/rehearse_reuse.py "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_sections.py "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_media_section_native.py "$studio"
python -IB flutter/rehearse_image_preview.py "$studio"
python -IB flutter/rehearse_section_focus_native.py "$studio" --chromium "$chromium"
```

### Authored field names and archive review in dj

The installed development build used studio `1d78f690` (wheel `b136f7ea`)
with the same core and renderer as di. Analysis, 440 clean widget checks
and 14 installed host checks passed. The beta and installer are unchanged.

The authored page previews used to display raw Python names. Both editors
now use the application's default labels for ASCII field names, including
repeated record items. On Linux, both page panes showed **Task · Code**.
The review still targeted `task.code`. Chromium checked **Material** in
both panes. A separate six-preview exercise included repeated inputs and
conditional rules. The workshop record exercise repeated the width-specific
title, spacing, paragraph visibility and retained drafts on both hosts.

The archive exercise used fictional SQLite records in separate directories.
Both editors compared two disabled pickers and buttons with visible
destructive warnings. The initial inspection created no store. Only
after studio closed did a separate process seed three projects named
Bench. Both independent apps offered IDs 1 and 2 and omitted archived ID 3.
Cancellation preserved ID 2 without submission. Confirming once archived it.
A fresh Python process read revisions 1, 2, 1 and archived flags false,
true, true. The log contained only ID 2.

After adding a description field to the dataclass and renaming the action
argument, both editors showed **Choose Project Id**. During comparison,
Linux inotify observed no database open or access. File contents and
modification times stayed unchanged. No schema migration was applied.
These tests cover local SQLite and two Linux-hosted interfaces.

```sh
python -IB flutter/rehearse_archive.py "$studio"
python -IB flutter/rehearse_page_compare_native.py "$studio"
python -IB flutter/rehearse_page_compare.py "$studio"
python -IB flutter/rehearse_inputs.py "$studio"
python -IB flutter/rehearse_workshop_targets.py "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_workshop_targets_native.py "$studio"
```

The guarded section focus tests also passed in all four Linux and
Chromium editor and app combinations. One Chromium-to-desktop run timed
out waiting for the page menu after a synthetic click. The rerun used
a normal Playwright pointer click on the page selector, matching the
browser-only exercise. Focus stayed on the intended field or action
without a submission. These were independently reviewed launches.
They do not cover navigating between guarded pages within one session.

### Linked placement styles (dk through dm)

To try it, link a second copy of a styled column. Select the copy and
change only **Accent** under **Style**. Open **Style sources** for each
preview. The copy supplies the accent. The original still controls text
size and spacing. Change the original to update both columns. Use **Reset
accent** to follow its accent again. **Detach copy** gives the new column
its own rules, including rules for widths that are currently off screen.

A linked placement and its original contribute to one style layer.
Specific targets beat general ones. The copy wins for the same property
on the same target. Two different overlapping targets of equal specificity
cannot set the same property. Validate the combined rules when changing
either end of the link. Save only local changes until detachment.
Pair studio with the corresponding core and renderer. Older versions can
replace the entire style when a copy declares one property.

The independent code review checked the cascade across Rust, Python and
Dart. The installed exercise uses `flutter/fixtures/linked_style.toml`
and a disposable module with an import marker. The original has 125% text
and 24 px spacing, changing to 150% and 8 px below 600 logical pixels.
The copy changes only the accent. Studio review leaves Python untouched.

```sh
python -IB flutter/rehearse_linked_style.py "$studio" --app-launcher "$runtime"
python -IB flutter/rehearse_decorative_native.py "$studio"
```

With studio 5418a4f5 (wheel aa49383b), core e763fe8d and renderer
163e5302 in isolated Linux installs, 444 studio Flutter tests, analysis
and 14 installed host checks passed. Both editors traced both original
styles and the copy's accent. Linux AT-SPI could activate the named
reset button and undo the change. Previously the tooltip left the
button unnamed on Linux. Applying both labels in Chromium broke exact
name lookup. All inspector reset icons now use the platform's accessible
name once.

Chromium changed and reset the narrow text size, changed the original
to 100%, saved, reopened and detached. The saved copy had just an accent
before detachment. The independent web app kept both columns aligned
at 390, 1100, 599, 600 and 390 px. The wide headings changed from
45 to 36 px and the narrow ones stayed at 54 px. Both gaps survived.
No additional POST occurred on resize. The independent Linux app
announced both pairs of headings in order. Native heading bounds timed
out through AT-SPI, so pixel measurements cover Chromium only. These
development builds did not replace the private beta or laptop installer.

### Field and result history (dn and do)

Select a field and open **Style sources** on each preview. For example,
**Activity · Title** is the automatic caption for `activity.title`.
Give it a shared label in **Edit field**, save, then change only its
narrow label under **Field style**. The narrow pane can now explain
three declarations. The wide pane still follows the shared caption.
Reset the narrow label to reveal the current shared caption.

The inspector distinguishes an explicit override equal to today's
automatic value from an absent override. An unsaved reset removes that
property from the draft and reveals the automatic value. Properties
untouched in the same draft still name their saved source. Only labels,
hints and row counts participate in this history. A Python default,
sample submission or live response is never a source.

Select a record result to compare the view, fields, roles, local search
and number formatting across panes. Each property can have a different
winning target. A pane can show **Cards** on a narrow iOS target while
the inspector is editing **List** for narrow screens in general. Opening
the history never retargets an edit. The list explains matching settings,
including roles that another renderer may use. When readers share a
presentation, studio names the source reader and keeps the data separate.

From `designer/` with disposable launchers, the second one without studio,
run the following.

```sh
for check in input_sources field_target combined_fields workshop_targets share
do
    python -IB "flutter/rehearse_$check.py" "$studio" --app-launcher "$runtime"
done
python -IB flutter/rehearse_combined_native.py "$studio"
python -IB flutter/rehearse_workshop_targets_native.py "$studio"
```

Studio f10a89b9 (wheel 693574ec) paired with core e763fe8d and renderer
163e5302 in isolated Linux environments. The 291 studio Rust tests,
Clippy, 446 Flutter tests, analysis and 14 installed host checks passed.
The Chromium editor traced automatic, draft, saved and narrow overrides,
including reset, undo and reopen. After editing the shared TOML outside
studio, app-only Chromium showed the old narrow override below 600 and the
new caption at 600 and above. After reset both sizes used the new caption.
Both independent launches preserved a typed draft at 390, 600, 599
and 1100 logical pixels, with no POST during editing and resizing.

Linux AT-SPI verified table and card sources, the field before editing,
during editing, after staging and after save. Group undo and redo restored
the layout and field settings together. On the workshop fixture each
pane named its label source and the independent Linux app preserved its
draft through four widths and displayed one saved row. Chromium also
checked linked and detached inventory views with independent search,
one read per reader, no writes and a stale schema repair. These are
desktop and browser tests with simulated viewport changes, not phone
hardware tests. No private installer or active environment was updated.

### Protected navigation in dp

The installed editor offers **Review protected link**. For matching
providers, design the destination or choose which page to start from.
The app rechecks identity on navigation and Back. It retains no signed-in
draft across a transition. Public pages keep their previous behavior.
Different providers and live peer notices require separate sessions.
Labels remain visible, so authors must choose them accordingly.

The isolated Linux build paired studio 23a53b7a (wheel be044489),
core e763fe8d and renderer 7069d59c. The renderer used the b2e9189e
archive with the runtime and Flutter application and site navigation
files from 6c3968b8. The earlier build showed the history link as
unavailable. With the new build all 202 app widget tests passed,
including the accessible Back control regression, along with analysis,
29 focused studio checks and 14 installed web host tests.

```sh
python -IB flutter/rehearse_protected_link.py "$studio"
python -IB flutter/rehearse_page_run_native.py "$studio" --chromium "$chromium"
python -IB flutter/rehearse_guarded_navigation.py "$studio"
```

Chromium and private KWin reviewed both starting pages, cancelled and
opened the destination for design with no module import. The Chromium
editor also launched the browser app, signed in, followed the link and
returned without a write. Both independent apps exercised Cancel,
Leave page, a fresh form on Back and revocation. Chromium additionally
checked changed identity, one deliberate save, a stable address and no
destination paths in transition payloads. No other provider was invoked.
These tests used fictional identities, with no hardware phone trial or
change to installed beta sessions.

### Responsive keyboard and contrast checks

The dp installed trial repeated both workshop target scripts listed in
dj. After adjusting width four times, Tab reached Record and Space saved
one entry on Linux and Chromium. Chromium counted one submission followed
by one read. Linux displayed one row. The earlier dj archive trial covers
the picker, destructive confirmation and schema change separately.

The additional widget test in b29775da exposed a Flutter assertion in
both light and dark modes. A custom accent at default scale used different
text inheritance from a 125% narrow rule. Localizing both before scaling
keeps the same text geometry during animated transitions. The test changes
width from 900 to 390 and back with a focused draft, checks the monospace
font and text size, traverses the choice by keyboard, submits once and
keeps the entry after a field error. The text contrast guideline passed
at both widths and after the error. The interaction tests separately
check focus, hover, press, disabled controls and system high contrast.
All 204 Flutter app tests and analysis passed in the paired build tree.
The scale correction is source-tested and follows the dp wheels.

### Exact Run placement and imported siblings in dq and dr

A copy of Main called Annex contains the same Shelves and Returns
headings. Before `9666c113`, a focused group had no accessible name.
When Run targets a group, the app now names that placement and outlines
it until focus moves. Run from the complete module applies no such
target. The shared Flutter app suite passed 205 tests and analysis.

The installed Linux and Chromium editors each launched both app hosts.
`rehearse_group_focus.py`, `rehearse_cross_run.py` and
`rehearse_adaptive_run_native.py` distinguish Main and Annex in
`fixtures/linked_style.toml` by focused subtree, excluding adjacent
actions. The Chromium test also checks the precise heading occurrences,
a changed layout after review, and a later focused field across a width
change. A focused window alone does not count.

Opening activities.py directly used to miss an edit to prices.py
between review and Trust and run. Both installed editors reproduced
the problem in dq. Studio `931c995f` rechecks direct top-level Python
import candidates beside the selected file, including candidates that
did not exist at review. This does not scan the whole directory or
track nested, conditional, transitive, dynamic or external imports.
It cannot prevent changes after the last check.

The three drivers above and `rehearse_run_context.py` together check
refusal before import in all four host combinations and successful
launch with fresh approval. Chromium also opens a directory and repeats
the check with its inventory. Adding an unrelated page after single-file
review does not affect the launch. A draft offers save guidance without
a choice of runtime or permission to launch. Undo restores Run.

The dr replay also checked these distinctions in installed apps.

- The project and package cases open a scoped browser. Opening the
  picker does not import a module. In Chromium a 262-file exercise
  separately checked refusing a stale review, search, canceling module
  approval and stopping. See `rehearse_project_browser.py`.
- For a whole form, require both the Task code input and submit button
  inside focus and exclude the page heading. In Chromium a heading beside
  the form distinguishes its enclosing row from the form itself. See
  `rehearse_page_focus.py`, `rehearse_page_run_native.py` and the cross
  host driver. The nested row comparison is specific to Chromium.
- `rehearse_section_focus.py` and `rehearse_section_focus_native.py`
  exercised a guarded section on /shelf, a form and field on /desk,
  and the action and idle result on /returns. The Linux combinations
  deliberately failed sign-in before authorizing the selected view.
- `rehearse_numeric_focus.py` and `rehearse_numeric_focus_native.py`
  exercised the heading, form, field, action and idle result on /books/7
  in all four pairings. This is a public integer parameter trial.
  No form was submitted by focusing these placements.

The dr isolated installation used studio wheel `c02ea513`, core
`e763fe8d` and renderer `31b804c2` on protocol 28. All 293 studio Rust
tests, 450 studio widget tests and 14 installed web host tests passed.
The beta and laptop installer remain separate.

### Automatic geometry after dr

The inspector previously showed a uniform radius of 12 px and uniform
spacing of 18 px when no such setting existed. Choosing one of those
values explicitly could change the app without changing the number
shown in studio.

**By control** preserves 18 px card corners and 10 px corners for
outlined inputs and filled buttons. **By direction** preserves a 20 px
horizontal gap and an 18 px vertical gap in the automatic grid.
Choosing 18 px explicitly makes both gaps 18 px. A local group gap of
zero still wins. Reset removes the setting so a parent override or
the automatic behavior takes effect. These descriptions are never
written to the presentation file.

The shared widget checks in `flutter/test/visual_style_test.dart`
measure three actual grid cells before and after reset and check
both light and dark app themes. They also exercise the custom numeric
dialog with an unset radius, cancellation, and exact draft contents.
All 453 studio widget tests and Flutter analysis passed. This inspector
change follows the installed dr trial.

Build ds used studio caef0f89 (wheel d7e2c66b), core e763fe8d and
renderer 31b804c2. Both installed editors explicitly chose 18 px and
12 px, reset both and saved a different override. Neither geometry
setting leaked into the reviewed file. Both reopened the document
and checked exact undo and redo. Chromium also measured the independent
app and followed a parent change through a phone override and reset.
See rehearse_page_styles.py, rehearse_page_styles_native.py and
rehearse_style_inheritance.py. All 453 widget checks, 14 installed
web host checks and analysis passed.


### Responsive arrangement in dt

Studio dd4cf6bb (wheel 1542e944) used isolated core 41257a07 and
renderer a2cc29a3 with source changes 5331bd27 and e0142e9f. See
[the steps](docs/adaptive.md#place-tools-side-by-side-only-on-wide-screens).
The three packages must agree on this option. No installed beta change.

- Chromium studio created a column with the writer and reader, then
  set only Wide to Row. The wide preview changed from one 499 px column
  to two 244 px placements. The phone kept a single column. Review,
  save, reopen, reset and undo kept the same two placement IDs. The
  independent browser app rendered two 510 px placements at 1350,
  a 358 px column at 390 and the original row at 1350. The trial saw
  one save, one refresh after it, and both draft fields survived resizing.
  Use `flutter/rehearse_activity_row.py STUDIO --arrangement --app-launcher APP`.
- Linux studio used a row with 2:1 sibling proportions. It chose Column
  for Narrow, reset, reapplied and saved. Reopened measurement showed
  equal widths only in the narrow pane. The separate Linux app retained
  heading order. Live Linux pixel bounds were not measured.
  Use `flutter/rehearse_resize_native.py STUDIO` with the adjacent
  app-only launcher.
- The shared app widget test keeps a focused entry through 390 → 1040 →
  390 with an unwrapped row, one initial read and zero writes. Rust
  rejects conflicting targets, invalid container types and null settings.
  Exact reset preserves the other variant properties and original bytes.
  Flutter analysis, 455 studio and 207 app widget tests, 14 installed web
  host checks, 66 hug-source library tests and source Clippy passed.

### Reading order per target (du)

Isolated studio ad12d841 (wheel 57501f5c), core 800b26da and renderer
69b99b8c include shared changes 3979d7d0 and 82413096. See
[phone-first results](docs/adaptive.md#put-recent-entries-first-on-phones).
No beta or installer change.

- In Chromium, `flutter/rehearse_activity_row.py STUDIO --result-first --app-launcher APP`
  cancelled a move, then put the reader first on Narrow. The proposed
  diff matched the file. Reopening, resetting the arrangement and order
  separately and undoing each reset preserved the two placement IDs.
  The independently installed app showed the form first at 1350, the
  result first at 390, and the form first at 1350 again, in both geometry
  and the accessibility tree. Both draft inputs survived. The only
  requests after opening were one submit and one read. Python stayed
  byte-identical, with no imports during design.
- On Linux, `flutter/rehearse_resize_native.py STUDIO` moved Dispatch
  ahead of a spacer and Intake, only on Narrow. Both native previews
  reopened in their expected order with the earlier width edits intact.
  The separate Linux app showed the original wide heading order. The
  native trial did not measure live narrow app bounds.
- 457 studio widgets, 209 app widgets, 293 studio Rust tests and 14
  installed web host checks passed. The app widget tests include focus
  and Tab traversal through a reordered layout. The paired core run
  covered 68 source tests and six guarded runtime cases.

### Two placements of a loaded page (dv)

Studio 025775ad (wheel 5a13b828) used isolated core 17dfcd58 and
renderer 87676e46, with shared 8c8d3f9c and e97031a2. See the
[second view guide](docs/adaptive.md#show-the-same-records-in-another-part-of-the-layout).
The view can choose its own layout. It cannot expand the source fields,
supply a second cursor or submit actions. No change to installed beta.

- Run `flutter/rehearse_snapshot.py STUDIO` and repeat with `--native`
  using a sibling app-only installation. Chromium placed a second table
  in a separate column above its reader, undid and redid insertion,
  saved, reopened and selected the original. Linux studio added the
  second view through AT-SPI and saved. Neither editor imported Python.
- Each standalone app showed the same fictional inventory twice from
  one read. Searching hid a row only in the original. The omitted shelf
  stayed absent. Browser resize did no work on the server. Submitting
  once updated both views with one write and one additional read.
  The Linux trial covered opening and searching, without submitting.
- 460 studio widget, 293 studio Rust and 14 installed web host tests
  passed. The shared suite passed 366 source and 221 Flutter tests,
  including hidden-tab updates, failed paging, sign-out and access loss.
  Those lifecycle cases used widgets, not live accounts.

### Installed recovery and project selection (dw)

Studio b9f26cb2 (wheel ed1e4276), core c4be7fd4 and renderer 87676e46
used two isolated installations. Neither replaced an owner package.

- `flutter/rehearse_refresh_native.py STUDIO` on Linux installed a
  reviewed refresh connection and undid and redid it with the original CRLF
  bytes. The standalone app committed Latch, then its automatic read
  failed. Private exception text stayed hidden. A retry read once and kept
  the new draft. The trace was import → read → write Latch → read → read.
- `flutter/rehearse_project_browser.py STUDIO` used Chromium studio and
  the browser app. Each of the 6- and 263-file projects tested the root,
  package and nested package scopes. Cancellation left the files alone.
  Approval imported only the two package initializers and selected rates
  module, once each. The two forms followed project order and package
  layout. No submit or handler call occurred.
- `flutter/rehearse_promote_pair.py STUDIO` with and without `--native`
  opened the same scalar form and list reader. Both editors completed
  review, cancellation, second review, save, undo, redo and fresh reopen
  without importing the project. The browser compared the saved page
  byte for byte to the reviewed additions. Independent apps both logged
  import → read → write → read, replacing Hinge with Bolt. Python and
  layout inputs stayed unchanged. Generated timestamp fields needed the
  separate projection fix below.

### From automatic placement to a separate Python page (dx)

Isolated Linux release wheel 11f6ef60
(`2613c205713e88e76538dad5e246f08b67b9f1c007dd3cf0eaf55552722dd43a`)
with core 3e58f4eb (wheel c4be7fd4) and renderer e97031a2 (87676e46),
protocol 28. Studio analysis, 462 widgets, 296 Rust checks, Clippy and
14 installed host tests passed. The beta and laptop installer stayed pinned.

- Run `python -IB flutter/rehearse_promote_pair.py STUDIO` with and without
  `--native`. Chromium and Linux both reviewed the pair, saved, undid,
  redid, reopened and launched independently. Stale refusal has Rust coverage.
- `flutter/rehearse_promote_record.py STUDIO` passed in Chromium. This
  separate page-copy exercise starts with an explicit refresh declaration.
  The plain automatic activities exercise still needs no Python edits.
  Exclude export, add a heading, pin the form and table, review the layout
  and save. Copy the pair, check the functions and public columns, review
  Python and approve. The new app.py matched the review. Running it separately
  displayed Glazing by Ari and its timestamp after one write and one refresh.
  The general function listing omitted the generated timestamp. Copy now
  checks columns against the saved visual projection, including a regression
  rejecting a private field.
- At dx this path covered one explicit unfiltered root pair with literal headings
  and text. A passive reader, nested tools, result styling, filters and
  prefill were outside that trial. See ed and ee for the expanded path. Keep the original interface when
  that translation would lose meaning. The inheritance and page style
  rehearsals also passed on this build.

### Project and package picker membership (dy)

Linux development wheel 0831b0cb, SHA256
`e5952e8589fbc865cc4d9963e273113a933c43f9cad40a62f964550610b73ce8`,
core 672703d9 and renderer f55d6cfe. No activation. Passed 371 Rust
source tests, 299 studio Rust tests, Clippy, analysis, 463 Flutter tests
and 14 installed web host tests. The file set and settings participate
in change review. A layout edit invalidates pending picker approval.
The editor still lists hidden modules. Direct launch remains independent.

- `flutter/rehearse_module_choices.py STUDIO` in Chromium excluded one of
  two rates.py modules, verified exact undo and redo, reopened and
  switched to a curated list. A new future.py stayed out. Searching
  the managed app returned one quote. Cancel imported nothing. Trust
  loaded the selected module and two package initializers once each.
- `flutter/rehearse_module_choices_native.py STUDIO` repeated exclusion,
  search, cancel, activation, Stop and byte-exact undo in private KWin.
  No handlers ran. AT-SPI exposed Search as an unnamed button beside
  the filter in this renderer. The test used its Tap action.
- `flutter/rehearse_project_browser.py STUDIO` repeated project and two
  nested scopes with both ordinary and deferred scans in Chromium.
  Parent intersections, empty inclusion, stale files and missing paths
  have Rust tests. The core team separately checked alias filtering
  and application of search limits after exclusions. Visual selection
  only covers an inventoried scope. Deferred browsing retains its
  independent read-only tree until a scope is loaded.

### Selecting inside a saved section (dz)

Linux wheel 2e2c0958, SHA256
`5f84a128cbe683541e835c766ace99d70fcacb401c3327680519ad9cc96998e8`,
core 672703d9 and renderer 3818b195. 300 studio Rust tests, Clippy,
464 Flutter tests, analysis and 14 installed host tests passed. The
managed picker trial on private KWin now found Search whole project by
name. It passed cancellation, approval, exact imports and undo again.

The comparison and Run menu follow the exact saved use into a display
group, keyed table or form section. Editing still goes through the
existing call or definition. Numeric routes keep their narrower set.
A mismatched control, key or provider cannot authorize a new target.

- Chromium `flutter/rehearse_shared_child.py STUDIO` selected the second
  Loan desk heading at 0.2.0. Changing the helper before approval stopped
  launch without import. Reopening the nested version selected 0.2.0.0.
  The separate Gallery desk heading and shelf table received focus at
  0.1.0 and 0.1.1. All seven guarded form cases passed again via
  `flutter/rehearse_section_focus.py`.
- `flutter/rehearse_shared_child_native.py STUDIO --chromium EXECUTABLE`
  verified the two headings and table from native studio into each of
  Linux and Chromium. One read for each table page, none on display
  pages and no write. The reverse trial, `flutter/rehearse_shared_child_cross.py`,
  opened the first heading, table and second usage at 0.1.0, 0.1.1 and
  0.2.0 from browser studio in private Linux windows. Only table pages
  read data and none submitted an action.


### ea through ec · Preserving a control's identity through layout changes

In two nested uses of the same handler, only the second form had a
narrow override. Chromium input heights changed from 54 to 66 pixels
for the selected use and stayed at 54 for the other. Reordering retained
the choice by explicit key. The independent Linux app retained a 189 px
first card and changed the second from 197 to 220 px. Linux measurements
used the private XWayland window when accessibility bounds timed out.

An intermediate build let a keyed accent supersede the site's authored
accent. Build ec (`7222cb04`, studio wheel `3bef993e`, core `346a232b`,
renderer `0e75bd07`) puts explicit site choices last and explains the
source in the inspector. A missing choice still inherits. Shared,
guarded and ambiguous placements remain outside the direct key editor.
An unmatched saved rule produces a warning.

- `flutter/rehearse_page_styles.py STUDIO --app-launcher APP` verified
  the source trace, exact reversal, reset and independent Chromium app.
  `flutter/rehearse_keyed_styles_native.py STUDIO` verified a private
  Linux editor save, undo, redo, reopen and stale refusal without imports.
- `flutter/rehearse_module_choices.py STUDIO` verified package exclusion
  and byte-exact reset, curated reopening, new module handling, restricted
  search and one approved launch. Picker membership leaves direct launch
  and the underlying Python permissions unchanged.
- Build ec passed 466 widget checks, analysis and 14 installed host tests.
  The explicit system font case is a separate follow-up.

### ed and ee · Copying a responsive activity journal to a page

The initial inferred layout still needs no page or changes to Python.
[Copy a connected pair](docs/adaptive.md#copy-a-connected-form-and-table-into-a-public-page)
only when a public route is wanted. Read the invocation and column
disclosures. A passive list can be displayed without calling a function.
The new authored page calls it on opening and after success and displays
the beginning of the list. The source stays independent.

Linux x86-64 private development pair, protocol 28. Studio ed `cb5ab957`
(wheel `46d0322d`) and ee `f31fea01` (wheel `1ec68649`) used the same
core `6539209b` and renderer `b955fe05`. The standalone trial environment
contained no studio package. No owner installation or installer changes.
The ee build passed 315 Rust tests, Clippy, 468 Flutter tests, analysis
and 14 installed web host tests. The matching runtime with the installed
clients passed 16 visual and five navigation checks.

- `rehearse_promote_native.py` on private KWin and
  `rehearse_promote_views.py` in Chromium copied the fictional list
  pair, including reviewed reader effects, independent settings,
  exact two-file undo and redo, and inert reopening. The Linux trial
  used nested rows and columns and preserved CRLF. Closing studio
  and starting the app independently produced one initial read, one
  write and one refresh on each host. No more calls on resize. The
  Linux draft survived 390, 1100, 599 and 600 logical pixels.
- The Chromium trial selected the table in Compare page sizes. Each
  pane identified its own rule and the copied scope. Reset removed
  only the two view assignments. Undo, redo and a second undo restored
  the exact bytes. Reordering the declared columns or enabling row
  editing requires reset first. Custom commented assignments need
  manual review. The grouped save verifies each file and supports
  recovery after interruptions. It cannot atomically rename two files.
- `rehearse_keyed_cascade.py` followed project, package, module, page
  and nested form, including the phone rule. Changing page scale from
  130% to 90% reduced wide input height from 61 to 54 px. The phone
  stayed at 66 px until resetting its override, then measured 54.
  The independent browser app retained an unsent draft across the
  breakpoint. `rehearse_page_styles.py` also passed on ee.
- `rehearse_visual.py` completed automated Chromium startup in 1.61 s
  and the inferred canvas edit through save in 11.25 s. No human timing
  claim. The blank-folder rehearsal initially expected an unrelated
  layout comment in the diff. Its revised assertion checks the comment
  stays out of review and remains on disk. The run passed creation,
  stale refusal, a disposable editor jump, implementation, reopen,
  correction and the separate activity application.
- The refresh and website rehearsals passed on both hosts. Retrying
  the failed refresh called only the reader. The website trial rejected
  external loads and exercised the HTML routes without scripts or styles.

### Installed Run coverage in ee

From `designer/flutter`, run the `rehearse_NAME.py` scripts below with
the installed studio launcher. Add `--chromium EXECUTABLE` to the
native and cross-host drivers. They use private KWin sessions and
Chromium. Both renderers ran from each editor. These are representative
saved contexts, not every possible user program.

- `module_choices`, `module_choices_cross`, `module_choices_native` covered
  the project and package with colliding names, scoped search, cancellation
  before import, per-module approval and exact undo.
- `focus`, `group_focus`, `run_context`, `cross_run` and
  `adaptive_run_native` covered the enclosing module, matching groups,
  changed imports, form, field, action, scalar result and automatic table.
- `page_focus`, `page_run_native`, `section_focus`, `section_focus_native`,
  `shared_child`, `shared_child_cross` and `shared_child_native` covered
  nested components and sections, authenticated retry and no submission
  on focus. `numeric_focus` and `numeric_focus_native` exercised explicit
  numeric input for a single public route with opaque sibling content.
  Computed and unverified destinations remain unavailable.


### ef · Independent review and final installed regression

Independent review identified incompatible table edits, missing mapping
provenance in the page preview, a missing standalone desktop run after
copying and a stale Undo path. The reviewer signed off the scoped
Linux and Chromium matrix after the fixes. The parent run separately
checked the installed regression.

- `flutter/rehearse_stale_table.py STUDIO` reproduced the defect on ee.
  Reorder a nested page's columns and review Undo. Add a new project
  layout mapping for the new order, then approve the old Undo. Build
  ef refused it, showed the reason and kept both files intact without
  importing the module. The same layout check applies to Redo and row
  correction. A nested module and project file have different directories.
  This checks the layout immediately before commit, without locking out
  an external editor after that check.
- Studio `221d77b9` (wheel `106ef5a1`) used the unchanged ee Flutter
  clients and same core and renderer. 316 Rust tests, formatting, Clippy
  and 14 installed web host checks passed. The 468 Flutter tests and
  analyzer ran on the matching ee client sources. The installed ef
  pair repeated both promoted-page exercises, the original activities
  layout, blank-folder implementation and table events with failed
  refresh, read-only retry and independent unrelated writers.
- No physical phone, macOS or Windows signoff. Phone and tablet panes
  simulate viewports. No live cloud services, publication or external
  participants. The active private beta, laptop kit and rollback slots
  were not replaced for this trial.

To reproduce against the disposable development install, set `trial` to
the directory containing `start` and `app-only`. Use a fresh copy of
`flutter/fixtures/activities.py` or an empty folder. Run one command
at a time, closing the previous host first.

```sh
"$trial/start" hug design .
"$trial/start" hug design --web .
"$trial/app-only" hug ui activities.py
"$trial/app-only" hug web activities.py
```

For the optional copied public page, use `app.py` in the last two
commands. Neither standalone command requires the editor package.

### Single canvas and optional comparison

Build 19efc320 starts inferred designs with one fitted preview. Preview
width, renderer and platform are simulation controls. Shared styling stays
in effect until the author explicitly chooses a target. Opening **Compare
page sizes** for an authored page remains an explicit two-view request.

The isolated Linux x86-64 build passed analysis, 469 Flutter widget tests
and 14 installed web host checks. A focused rerun of 42 preview and style
checks covered slider width, Fit and the target label. In Chromium,
`rehearse_previews.py` switched sizes and platforms, toggled comparison,
checked independent sample states and moved a layer by keyboard. The
Linux AT-SPI rehearsal in `rehearse_decorative_native.py` switched to
Phone and back, entered and left comparison, checked linked styles,
reviewed a save and ran the app separately. The activities walkthrough
verified one write and one refresh in Chromium. Phone and tablet sizes
were simulated. The existing beta and installer remain separate.

## Terminal applications

See [the HOPE 336 trial](docs/terminal.md) for preview, reviewed Run, and remaining work.
