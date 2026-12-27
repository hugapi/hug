# Open a library function in Flutter

In a folder without a local function called `calendar`, run `hug ui calendar`.
Filter for `isleap` and select it. Choose **int** for `year`. Review the function,
its origin and your type choice. If you trust the module, open the form and
submit `2024`. The answer is `true`. Use `hug web calendar` for the same
workflow in a local browser.

| Try | Choose | Submit | Expected |
| --- | --- | --- | --- |
| `hug ui calendar.isleap` | `year` as int | 2023 | false |
| `hug web colorsys.rgb_to_hsv` | `r`, `g`, `b` as float | 1, 0.5, 0 | hue about 0.0833, saturation 1, value 1 |
| `hug ui statistics.mode` | `data` as str | abac | a |
| `hug web math` | Enter `sqrt` and review inspection, then choose `x` as float | 81 | 9.0 |

Browsing reads source or stubs without importing the target. A compiled
extension without a readable signature requires a separate decision to
inspect it. Inspection imports the extension in a child process. Opening a
form imports the selected library in the app process. Both can run code
with your permissions. Only proceed with code you trust. Selecting or
reviewing a form never submits it.

A plain local function wins over a module of the same name. Use a dotted
library name for a specific export. Use `file.py:function` to select a local
function directly. Look at the origin before opening a re-export. If the
source changes during review, refresh and review again.

Type suggestions need your confirmation. They apply to this session and do
not change the library. A string supplies characters to `mode`. For a sequence
of numbers or another structured input, write a typed Python wrapper. Use
the app's own interface for a registered or protected handler. Each session
opens one callable. Relaunch to choose a different function.
