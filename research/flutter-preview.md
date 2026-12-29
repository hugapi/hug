# Private Flutter trial on Linux x86-64

The [owner launcher](../PRIVATE_BETA.md#flutter-preview) has a local,
opt-in Flutter bundle. No packages were published. The existing protocol
28 wheels remain core `2ee3b782` and studio `ec223895`. Their previous
versions and the current slot selection were unchanged by installation.
Use the [checkout build and rehearsal instructions](../flutter/BUILD.md)
for the separate clients.

The shared widgets and application clients came from `3a354103`, the
runtime from `ea1d3f83`, the launcher from `38f9b869` and the studio
client from `03b24ffb` on the studio branch. The staging rehearsal and
installed copy matched on all 115 manifest files. These are local build
identities, with no claim that an independent build repeats the hashes.

| Artifact | SHA-256 |
| --- | --- |
| Manifest | `549a75c2297307e88c75c619988440dcda2c8164f42bf036146c30b515fe3c23` |
| Application Linux libapp.so | `4c50e8b6edb616798fca148311ee27aaefdcfb1e9d3fe50d271783a193bed0c6` |
| Application web main.dart.js | `c27a4e97a80b758e074263c62fbba86683c03401f853d287794b921b6ff0d18d` |
| Studio Linux libapp.so | `4f2504c8d3d798483ac47571cc54b74d96719042a7ba7ac6dd7df1427cc6bba0` |
| Studio web main.dart.js | `0f5cec47a5911caa1195b0032bb6b96eb36be988131956089a93048a56838a8a` |

## Results

All trials used disposable files and fictional values.

- Eleven Flutter widget tests passed. Seventeen [bridge tests](../flutter/test_runtime.py)
  passed with the installed interpreter, including import refusal, pending
  saves, origin and session requirements, hidden fields and invalid inputs.
  Five launcher tests (`8f19684a:tests/test_flutter_preview.py`) checked dispatch,
  failed installation, preserved edits, shell help and completion.
- [Chromium](../flutter/test_browser.py) ran the installed applications.
  Weight 10 returned 12.5, addition returned 20, and choosing International
  changed only the quote to 45.0. Both drafts survived 1100 → 360 → 1100
  pixels. Null, false and empty notes reached Python as distinct values.
  Separate Linux Firefox and WebKit trials also exercised reflow and editing.
- The workshop trial saved a timestamped row, rejected an unknown ID,
  corrected the note, refreshed the table and reopened the same SQLite
  history. A separate exercise added a third Literal choice and preserved
  old rows. The general collection supports adding and listing. We used
  Python sqlite3 with stable IDs for edits. A table listens to one form's
  success. A second writer needs manual refresh or explicit polling.
- The [installed native trial](../flutter/native_smoke.py) used a private
  KWin compositor and AT-SPI. It calculated 45.0, retained a rejected
  draft, cleared and refocused the saved message, observed a second process
  through polling, omitted email addresses and reopened both posts. Closing
  during an in-flight read let it finish and the process exited cleanly.
- Both studio hosts created a function in a blank folder after source
  review. A developer edit replaced the placeholder. The standalone app
  then ran without studio. The [paired Chromium test](../flutter/test_pair.py)
  saved a presentation change without importing the project. Flutter and
  semantic HTML independently reopened the unchanged Python and returned
  12.5. The studio team also verified stale save refusal.

## Limits

Keep the existing interfaces available. Flutter studio has function
creation and scalar presentation editing. The full page designer remains
on the established hosts. A Flutter app can show a public root page and
recent rows. Use the established renderer for authentication, paging,
complex controls and saved project layouts. Browser startup requires the
local server and JavaScript. A narrow viewport does not establish phone
support. Native controls with several disabled fields can combine their
accessible names. Some browser automation reads the active field only
after focus and two frames. No screen-reader speech, physical phone,
cross-platform certification or human usability result is claimed.
