# Full editor in standalone Chrome

On 25 December 2026 we opened the installed 200-field shipping form
in two separate **Google Chrome 159.0.8154.58** sessions without a
debugging connection.
One window stayed loaded and idle. In the other, external pointer and
keyboard input changed a label, undid it, redid it and undid it again.
The [earlier two-hour trial](retention.md) included browser instrumentation.
This shorter test checks whether the visible editor accumulates memory
in a regular browser under repeated edits.

## Results

Both sessions completed 120 three-second cycles, followed by a quiet
minute. Pixel checks verified the preview and Layers after each of 480
actions. We made the same 480 checks in the idle window. There were no
overruns, source changes or missing samples. The measurement window ran
from 19:26:55 to 19:33:55 UTC. These results cover one pair of concurrent
sessions.

The active window's renderer processes used 101.98 MiB of anonymous
proportional memory at the end of editing and 43.10 MiB six seconds
later. They ended at 41.37 MiB versus 37.48 MiB in the untouched
window. We requested no cleanup. Most of the extra renderer memory was
transient in this trial. The active editor process peaked at 11.23 MiB
of resident memory in our samples.

### Memory in MiB

Each column gives the value at the specified minute after loading.
The peak is the highest of 141 observations for each row. Linux resident
set size (RSS) can count shared mappings multiple times. Proportional set
size (PSS) counts each process's share. Concurrent browsers share mapped
files, so the PSS of a single browser running alone can differ. The
renderer figures sum anonymous PSS across all its renderer processes.

| Window | Metric | Loaded | 1 min | 3 min | 6 min | 7 min | Sampled peak |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Edit | Editor RSS | 11.00 | 10.98 | 10.98 | 11.19 | 11.19 | 11.23 |
| Edit | Editor PSS | 5.54 | 5.55 | 5.55 | 5.89 | 5.89 | 5.92 |
| Edit | Chrome RSS | 1,279.30 | 1,095.71 | 1,189.95 | 1,209.64 | 1,118.21 | 1,397.56 |
| Edit | Chrome PSS | 304.88 | 360.09 | 365.67 | 379.90 | 304.05 | 400.99 |
| Edit | Renderer anonymous PSS | 66.21 | 100.01 | 100.00 | 101.98 | 41.37 | 134.52 |
| Idle | Editor RSS | 10.79 | 10.73 | 10.73 | 10.44 | 10.44 | 10.79 |
| Idle | Editor PSS | 5.33 | 5.30 | 5.30 | 5.14 | 5.14 | 5.33 |
| Idle | Chrome RSS | 1,282.85 | 984.75 | 1,090.09 | 1,093.32 | 1,093.99 | 1,282.85 |
| Idle | Chrome PSS | 306.38 | 269.86 | 281.42 | 285.66 | 286.58 | 306.38 |
| Idle | Renderer anonymous PSS | 67.01 | 34.12 | 34.48 | 36.77 | 37.48 | 67.06 |

Both Chrome instances started with twelve processes, including five
renderers. At the 27-second sample both had nine processes, including
two renderers. At 177 seconds both added a utility and a process whose role
the sampler did not recognize, bringing each total to eleven. Both
continued with two renderers. Changes in the number of browser processes
affect the totals even with the same form on screen.

Each renderer value below is the median of the 20 samples in that minute.
The first minute includes the process change and the last minute is quiet
in both windows.

| Renderer anonymous PSS by window | 1 min | 2 min | 3 min | 4 min | 5 min | 6 min | 7 min |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Edit | 102.34 | 99.22 | 100.71 | 100.01 | 100.37 | 100.79 | 41.25 |
| Idle | 34.49 | 34.12 | 34.22 | 34.81 | 35.56 | 36.46 | 37.17 |

## How to repeat it

Use the [matched wheels](../tools/README.md) in a new offline environment
and the helpers at `8b944afa`. We used CPython 3.12.16 on Fedora 45 x86-64
with an AMD Ryzen AI Max+ 395. Start the two sessions together. We pinned
editing to logical CPUs 2 and 18 and the control to 3 and 19. The machine
was shared with other development work.

1. Give each session its own temporary home, runtime directory, project,
   profile, D-Bus session, PID, IPC and network namespaces. Use an empty
   environment. We used Bubblewrap 0.13.1 with private temporary filesystems
   and checked that `lo` was the only interface. Neither session could use
   a host desktop socket. Only XTEST inside the test display sent input.
2. Use [generate](startup.py) to create 100 modules. Replace the shipping
   file with the 200-field [form fixture](browser.py), and the first
   other module with `short_quote`, as in [retention.py](retention.py).
   Use the [installed server helper](../tests/test_runtime.py) with
   `hug design calculate_shipping --no-open` in the project root. Choose
   the function directly so both sessions start on the same form.
3. Use KWin 6.8.4 with `--virtual --width 1520 --height 1080` and software
   rendering. Start a private Xwayland 24.1.15 with `-noreset -shm`,
   `-geometry 1460x1010` and `-nolisten tcp`. Start regular stable Chrome
   in app mode at the server's private loopback link. Use the X11 backend,
   a new user data directory, a 1440 × 985 window at (5, 5), basic password
   storage and no first-run, default-browser, search-choice or translation
   prompts. Disable background networking, proxies and sync. Keep the
   browser sandbox and normal cache settings. [Editor responses](../src/main.rs)
   use `Cache-Control: no-store`. We used no debugging port or pipe, browser
   automation library, page script injection or forced collection.
4. Calibrate visible labels in a separate disposable session. We checked
   the pixels for **Weight** and **mass** in both the Layers row and the
   canvas against manually inspected frames. The preview rectangle was
   147 × 21 at (465, 379) and the Layers rectangle 119 × 22 at (73, 270).
   Fonts, window placement and scale affect these coordinates. Verify
   both patches before relying on them.
5. Wait five seconds after starting each browser, verify **Weight**, and
   measure. Every three seconds for six minutes, start these four actions
   at offsets of 0, 550, 1,100 and 1,650 ms in the active window.

   | Action | Expected label |
   | --- | --- |
   | Click Label at (1193, 256), press Ctrl+A, type `mass` and press Tab | mass |
   | Ctrl+Z | Weight |
   | Ctrl+Shift+Z | mass |
   | Ctrl+Z | Weight |

   Check both rectangles 400 ms after each scheduled action, allowing up
   to 1.5 seconds for a repaint. The control made the same checks expecting
   **Weight** throughout and received no input. After 120 cycles leave both
   windows alone for one more minute. Check the original label and the
   project fingerprint every three seconds through this final minute.
   The fixture records imports or handler calls in the project. Both
   fingerprints also matched after shutdown.
6. Use the [Linux memory helpers](pss.py) to read `smaps_rollup` after
   loading and at each three-second boundary. Verify ownership and process
   identity around each read. Group the `chrome` processes within each
   private namespace by role. Sum their memory and separately measure
   `hug-designer`. Exclude crash reporting, the CLI, display server and
   driver. Keep both sessions running for ten more seconds after the final
   sample so closing one cannot inflate the other's final share of mapped
   files. Check a completion marker for each report.

The project, browser profiles, private displays and network namespaces
were disposable. The private reports contain aggregate measurements and
input identities. No project was saved or run.

## Scope

This is one pair of seven-minute trials with the regular browser binary
on a software-rendered virtual display. Chrome app mode omits the browser
toolbar. Active editing reused the same label and never switched targets
or opened extra tabs. The [two-hour retention study](retention.md) used
a different build, headless shell, automation, tab activity, navigation
and collection schedule. The [replay controls](renderer.md) used a
stripped page. Their measurements cannot be subtracted from these figures.
The observed memory levels do not establish a long-run ceiling or rule
out a slower leak.

## Provenance

The table identifies the offline installation, generated input, private
measurement script and two private JSON Lines reports. Recalibrate the
screen checks when repeating this test on another system.

| Artifact | SHA-256 |
| --- | --- |
| hug `7fd1c2fa` | `80b1c43ae7d13c1c8c23aa5d74cb34c2a73bbe4796ec34a7201e1d227bcd6fb1` |
| hug designer `8b944afa` | `e829bddfbd3a43bdbc33eec5215dd92be2571b3ed9d7a99eb592d015bc8d31d1` |
| Generated project | `b8cd3e4c3486c1438d091c132ab404386f1dc6d2828e4f697e0aa4b398b11b40` |
| Private driver | `e05eeba67909c83f1e6d6bf82cba7aa0f82db8e62aba36ca86e91b71ef4321e1` |
| Interaction report | `aad008ab639171d9037db689f620c05a5cf59d514ab84b14e2a09ab056ce23ad` |
| Idle report | `137cbf4c76e1cf9904edcfdf405f1aaa9018bcb2e974349debd8108cac49086c` |
