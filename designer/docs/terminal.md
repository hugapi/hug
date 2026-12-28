# Terminal preview and Run

This development workflow follows [HOPE 336](https://github.com/hugapi/HOPE/blob/3f176a0e14584ae7a685a4b2f5ccaa265b9ffac1/all/HOPE-336--First-Class-Terminal-Applications.md).
Use an empty scratch folder containing a copy of the fictional Household Clock
`app.py` and a matching core and studio installation.

1. Run `hug design app.py` or `hug design --web app.py`. Choose a page from
   the page chooser. Open **Terminal preview** for a comparison with the
   graphical design. The usual canvas still starts with one view.
2. Switch between **80×24** and **40×16** or drag the column slider. Check the
   clipped line count. Click a synthetic row, or use Up and Down then Enter
   to inspect an addressable component. This selects design elements only.
   There is no running shell, reader, form submission or live data in this view.
3. **Terminal style sources** shows the effective accent and emphasis with
   their origins. The simulation assumes Linux and the xterm 256-color cube.
   Narrow means fewer than 60 columns. Text clips by Unicode code point.
   Combining marks and double-width characters can differ on a real terminal.
4. Close the preview. In **Page styles**, leave the renderer at **Any** for
   shared settings. To change only the terminal, use **Target filters**,
   choose **Terminal** under Renderer and set emphasis to Bold. Preview
   before saving. Choose **Review styles**, inspect the exact changes in
   `hug.layout.toml`, then confirm and save. Review **Undo** to reverse
   the edit or **Redo** to reapply it. Python is unchanged.
5. To run code, use **Run app** on the saved public page. Choose
   **Terminal**, check the route and source and choose **Trust and run**
   only for code you trust. This opens a separate local Konsole. Imports
   and the page's automatic readers can now run. Use **Stop app** or close
   that window. Alternatively run `hug tui --page /journal app.py` directly
   with the matching core in a terminal after reviewing the project.

The managed launch requires a local Linux desktop with Konsole on the
machine hosting studio, including when using a browser. It supports fixed
public component pages, with a fresh project revision check at launch.
There is no credential handoff or implicit graphical fallback.

## Remaining checks and limitations

- The projection stacks content, uses synthetic table examples and omits
  unverified menus. Use the page chooser when site verification fails.
  Simulation does not reproduce every interactive terminal control.
- Terminal layout, density, custom shortcuts and result presentation need
  separate renderer support and parity tests. Graphical settings can be ignored.
- Protected, parameterized and component-focused terminal launches, other
  terminal emulators and non-Linux desktops remain outside this trial.
- Rehearse with `flutter/rehearse_terminal.py` against a disposable launcher
  and the fictional source file. The default uses Chromium. Use `--native`
  for a nested Linux desktop or `--chromium PATH` for browser studio driving
  Konsole on that isolated desktop.

## Installed evidence

On Linux x86-64, studio revision `0194a8cd` with core wheel digest prefix
`c6eb69ff` passed the three rehearsals above with disposable Household
Clock copies. Only the core and studio wheels were installed. Neither an
app renderer wheel nor a runtime overlay was present.

- Chromium opened all four page previews, reviewed a terminal-only bold
  rule, saved, undid and redid it, and refused launch after a source edit.
- In isolated KWin sessions, Linux studio launched Home and Chromium
  studio launched Journal. Each test saw a process on a real pseudo-terminal
  after approval, one import marker, and no reviewed process attached to a
  terminal after Stop. These checks verify launch and shutdown. They do
  not exercise entry editing or storage inside the live application.
- The first fixture named its Activities function `settings`, which the
  site checker excluded. Both hosts verified the four navigation labels
  after the fixture switched to `manage` at the same route. Chromium
  checked the labels on every page. Both Konsole launches passed again
  with the same installed wheels.
- The release build passed 473 Flutter tests and analysis. The studio
  backend passed 316 Rust tests and Clippy. The installed web host passed
  14 tests. Widget checks include keyboard and pointer selection and
  Linux palette entries 60 and 208 at the two preset sizes.
