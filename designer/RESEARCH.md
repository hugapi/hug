# hug designer research

Which edit can a Python developer make twice, with confidence, in a
normal project? Start with the weight label. Then try changing which
table refreshes after a post. One is presentation. The other alters what
the application does. They need different review experiences.

**25 December 2026** · [Historical source review](research/lineage.md) ·
[The original screencast](research/screencast.md) ·
[Board representation experiment](research/page-representation.md) ·
[Ten board edits and three form repairs](research/layout-edits.md) ·
[hug integration and ownership](INTEGRATION.md)

These notes distinguish product requirements from recommendations.
[HOPE 313 at revision 12a90f7](https://github.com/hugapi/HOPE/blob/12a90f755eeb979f22dc08f6e6345125364540d2/all/HOPE-313--Visual-Interface-Authoring.md)
commits to the optional designer and keeps safety gates for each capability.
External comparisons below use published
documentation and studies. They are qualitative. The board experiment
records actual source checks. We have no human completion times or
comparative speed results here.

## Three decisions to test first

1. **Share the renderer.** Use a local browser for editing and a synthetic
   hug preview. Treat field selection and device size as editor state.
   Never serialize the preview DOM. An unresolved type needs a location
   and correction. Running the app must be a separate, deliberate step.
2. **Save less.** A Weight (kg) label belongs in the function's sibling
   TOML, with no copied default, type, order or sample value. A change to
   the Python signature must still reach the UI. Distinguish removing an
   override, undoing an edit and reverting to disk.
3. **Keep behavior where a reviewer can see it.** For composed pages,
   prototype opt-in literal layout edits with an exact Python diff.
   Leave business logic and callable bindings unchanged. On the
   [real board](research/page-representation.md), a stale reset target
   produced a precise diagnostic in the original Python file. Moving the
   page into a separate module lost that evidence. A TOML sketch saved
   three nonblank lines and would require a new loader. Ask for shared
   component analysis before committing to a second document format.

## Why a quick first result can turn into an expensive tenth edit

[Al Alamin and colleagues](https://arxiv.org/abs/2103.11429) studied about
5,000 Stack Overflow posts across nine low-code platforms. More than 40%
of the questions concerned customization. Dynamic event handling stood
out among difficult topics. [Raković and colleagues](https://ae.ef.unibl.org/index.php/ae/article/view/582)
identify limited flexibility, vendor lock-in and testing support as
prominent barriers in preliminary case studies. Neither study estimates
how often people abandon a visual tool. Treat the following as hypotheses
to test with people.

| Risk | Maintenance task | Evidence to collect |
| --- | --- | --- |
| Generated code grows opaque or overwrites edits | Change a hint after someone added comments and a second target by hand. | Unrelated changed bytes, files touched, ability to recover a conflict. |
| A visual tool restricts custom behavior or locks in a team | Remove hug designer. Change the approval rule, run tests, then reopen the project. | Required packages, missed denials, lost fields and whether the developer could stay in their editor. |
| A convincing preview diverges from the application | Predict the board's failed refresh after a committed post. Repeat in a disposable real application. | Wrong predictions, writes, focus, draft retention and privacy of response bytes. |
| Debugging a connection requires opening every panel | Identify which instance refreshes which table and what happens on denial. | Time, wrong targets and locations visited before finding the Python declaration. |
| Large projects make iteration costly | Rename a parameter while a preview is pending in a thousand-field project. | Input-to-paint latency, stale results shown, memory growth and wrong-target saves. |

[Green and Blackwell's cognitive dimensions](https://www.cl.cam.ac.uk/~afb21/CognitiveDimensions/CDtutorial.pdf)
help distinguish effort to change a design from effort to understand its
dependencies. A shared theme reduces repeated edits and can make the
source of a color harder to find. Show where the effective value comes
from, what uses it, and what resetting it will reveal. In a review trial,
ask participants to predict the affected pages *before* they edit.
Record wrong predictions alongside speed on changes 2, 5 and 10.

## Interaction patterns worth adapting

| Task | Observed approach | hug designer experiment |
| --- | --- | --- |
| Arrange a page | [Figma auto layout](https://help.figma.com/hc/en-us/articles/360040451373-Guide-to-auto-layout-in-Figma) uses direction, spacing and alignment. [Interface Builder](https://developer.apple.com/library/archive/documentation/UserExperience/Conceptual/AutolayoutPG/ConflictingLayouts.html) identifies some constraint conflicts before runtime. | Drag into a row or column, show the insertion point and preserve reading order. Test wrapping with a very long hint before considering a constraint solver. |
| Change one size or instance | [Webflow breakpoints](https://help.webflow.com/hc/en-us/articles/33961300305811-Breakpoints-overview) expose cascading values. [Framer variants](https://www.framer.com/academy/lessons/component-variants-in-framer) support resetting an override to inheritance. [Penpot tokens](https://help.penpot.app/user-guide/design-systems/design-tokens/) name shared style decisions. | Keep viewport simulation separate from persisted overrides. Label the active scope. For a shared token, list affected pages before editing and show the resolved value after reset. |
| Inspect a selection | [Delphi](https://docwiki.embarcadero.com/RADStudio/Athens/en/Properties_page) exposes properties at design time. [Lazarus](https://wiki.freepascal.org/IDE_Window:_Object_Inspector) pairs an outline with property grids. [Qt Widgets Designer](https://doc.qt.io/qt-6/designer-editing-mode.html) separates appearance, connections and tab order. | Keep one selection across canvas, outline and inspector. Separate the chosen control's explanation, editable text and connection details. Offer keyboard review in reading order. |
| Move between code and design | [Qt Design Studio](https://doc.qt.io/qtdesignstudio/creator-quick-ui-forms.html) defines a supported UI subset. [Visual Studio and Visual Basic](https://learn.microsoft.com/en-us/dotnet/visual-basic/language-reference/modifiers/partial) separate designer-generated code and hand-authored code using partial classes. [Anvil](https://anvil.works/docs/editor/form-editor) links a form's events to Python methods. | Expose the exact supported region. Let unsupported code stay visible and editable in the developer's normal tools. Avoid automatic handler stubs. |
| Understand a submission | [Retool classic apps](https://docs.retool.com/classic-apps/guides/interaction-navigation/event-handlers) and [ToolJet](https://docs.tooljet.com/docs/getting-started/quickstart-guide/) associate events with actions. [Appsmith](https://docs.appsmith.com/connect-data/reference/query-settings) distinguishes manual queries from page-load execution. [Budibase](https://docs.budibase.com/docs/form-validation) shows the order of validation and saving. | Show a sentence per connection on both ends. For example, “When this form succeeds, refresh Recent posts.” Link to the source of the action and flag unknown effects. Never run the query to populate the inspector. |
| Make state changes predictable | [Streamlit forms](https://docs.streamlit.io/develop/concepts/architecture/forms) batch input. [Dash](https://dash.plotly.com/reference) distinguishes triggering inputs from state. [Reflex](https://reflex.dev/docs/state/overview/) separates user state. [NiceGUI](https://nicegui.io/documentation/refreshable) can rebuild just one region. [Gradio Blocks](https://gradio.app/docs/gradio/blocks) makes multiple flows explicit. | Show which draft belongs to each form, which value resets on success and which list reads again. Keep polling separate from the action. Test two browsers, two forms, failed reads and out-of-order responses. |
| Explore alternatives without a live application | [SwiftUI](https://developer.apple.com/documentation/swiftui/previews-in-xcode) updates previews with code. [Android Studio](https://developer.android.com/develop/ui/compose/tooling/previews) supports multiple configurations. [Storybook args](https://storybook.js.org/docs/writing-stories/args) make states reproducible. [Chrome Device Mode](https://developer.chrome.com/docs/devtools/device-mode) documents simulation limits. | Pair fictional states such as empty, denied, long and failed with width presets. Label all sample output. Compare real browsers and devices separately. Never import preview providers from a project. |

## Data, history and extension boundaries

**Editable fields.** [Plasmic](https://docs.plasmic.app/learn/code-components-ref/)
and [Builder.io](https://www.builder.io/c/docs/custom-components-setup)
describe component inputs for a visual editor. [Puck](https://puckeditor.com/docs/editor/components-and-fields/component-configuration)
separates editor configuration and saved data. Its [migration guide](https://puckeditor.com/docs/editor/migrations/data-migration)
calls out property renames. Start with a hug-owned description of supported
properties, defaults, sources, valid children and relationships. A realistic
extension test is a currency summary in the expense tracker. Let author
code choose units, rounding, visibility and permitted inputs. A static
description could offer a title and compact layout, with fictional totals.
An unknown extension version should leave authored content intact and
explain what can still be inspected.

**Source and view.** [GrapesJS](https://grapesjs.com/docs/modules/Storage.html)
documents why rendered HTML and CSS cannot restore its full project.
[Chrome local overrides](https://developer.chrome.com/docs/devtools/overrides)
demonstrate how a browser experiment can differ from the original source.
Show the actual saved diff from the server. If a new field appears while
there is a pending order override, identify the mismatch and preserve both
versions. Never quietly drop a required input or infer a rename.

**Undo.** [ProseMirror](https://prosemirror.net/docs/guide/) describes
transactions over a document. [VS Code custom editors](https://code.visualstudio.com/api/extension-guides/custom-editors)
tie dirty state, saves and backups to document edits. Treat typing within
one property as a group. End the group on a selection change, reorder or
review. Keep the native text field's own undo usable. Undoing a move
should recover the selection. Changing viewport should consume no history.
Start with bounded history and measure memory using long labels and
repeated reorders before adding a more elaborate representation.

**Collaboration.** [Ink & Switch](https://www.inkandswitch.com/essay/local-first/)
emphasizes ownership and offline work. [Yjs](https://docs.yjs.dev/api/undo-manager)
can scope history by origin. [Git's three-way merge](https://git-scm.com/docs/git-merge-file)
compares both versions against a base. Begin with separate base, draft
and current disk versions. Detect conflicts on both source and settings.
Even a clean text merge can break a connection. Recheck semantics and
request a new review. Investigate collaborative editing only with a
specific simultaneous-edit workflow and an authorization model.

## Architecture choices

These are tradeoffs to examine in prototypes. Installation cost, startup
time and responsiveness need measured comparisons.

| Candidate | Benefit | Cost or reason to revisit |
| --- | --- | --- |
| Rust service and bundled browser UI | Reuses hug's static analysis, renderer and the user's browser. Can ship without application frontend tooling. | Requires a protected loopback API, browser focus management and browser-specific tests. Preferred first experiment. |
| Native widgets with [Qt](https://doc.qt.io/qtforpython-6/deployment/index.html) | Desktop integration and native controls. | A faithful web canvas still needs a web renderer. Revisit if native file handling or assistive technology materially improves real tasks. |
| Hybrid shell with [Tauri](https://v2.tauri.app/concept/architecture/) or [Electron](https://www.electronjs.org/docs/latest/tutorial/process-model) | Dedicated window, operating system integration and explicit process boundaries. | Adds webview or Chromium distribution, update and permission concerns. Compare when a browser-only task fails. |
| Small browser modules with native controls | Direct access to focus and DOM APIs. Low initial tooling for maintainers. | Track synchronization bugs. Use [Web Components](https://developer.mozilla.org/en-US/docs/Web/API/Web_components/Using_shadow_DOM) for repeated isolated controls only after checking label and focus behavior. |
| [React](https://react.dev/learn/preserving-and-resetting-state) or [Svelte](https://svelte.dev/docs/svelte/overview) | Keyed rendering or compiled components can simplify repeated inspector and tree updates. | Compare a real nested tree with the small implementation. Verify selection, input composition and native text history after reordering. Keep any build inside the designer package. |
| [Leptos with WebAssembly](https://book.leptos.dev/csr_wrapping_up.html) | Rust models on the browser side. | Adds a separate build target. First show a useful shared computation beyond what hug already does on the host. |

For a fair comparison, replay selection, typing, moving, undo and review
on the same large document. Record latency through the next painted frame,
DOM replacements, memory after repeated edits, install size and time to
first editable field. Check that selection and unaffected drafts survive
each step before comparing times. Do not report these proposed measurements
as observed results.

## Accessibility and safe preview checks

- Pair drag with click or tap controls **and** keyboard operation.
  [WCAG 2.2 dragging guidance](https://www.w3.org/WAI/WCAG22/Understanding/dragging-movements)
  explains why keyboard access alone does not cover single-pointer use.
- Use native lists and buttons for a flat form. If a nested outline uses
  tree roles, follow the [tree keyboard pattern](https://www.w3.org/WAI/ARIA/apg/patterns/treeview/)
  and distinguish focus from selection. Test search, expansion and moving
  a node while keeping its inspector visible.
- Check that [sticky controls leave focus visible](https://www.w3.org/WAI/WCAG22/Techniques/failures/F110)
  at narrow widths and high zoom. Include forced colors, actual keyboard
  use, manual screen reader checks and error announcements.
- [MDN on frame documents](https://developer.mozilla.org/en-US/docs/Web/API/HTMLIFrameElement/srcdoc)
  and [HTML insertion](https://developer.mozilla.org/en-US/docs/Web/API/Element/innerHTML)
  identify trust boundaries. Display project text as text. Admit only
  escaped output from the agreed inert renderer to the preview. Block
  script, navigation, submission and external loading there. Test a
  hostile label, an import marker, an action that would write and a reader
  that would create a file. Require zero project execution, zero new project
  files and zero unexpected requests.
