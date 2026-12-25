"""Opt-in browser rehearsal with a trusted Vim or Neovim in a disposable home."""

import os
import sys
import tempfile
import time
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from test_runtime import EXAMPLES, HUG, NAME, Project, api, server

KIND = os.environ.get("GUIBUILDER_TEST_VIM_KIND", "vim")
TOOL = os.environ.get("GUIBUILDER_TEST_VIM")
SOURCE = b"""from pathlib import Path
Path("imported").touch()

def calculate_shipping(weight: float):
    Path("called").touch()
    return weight * 1.25

# vim: set tabstop=3 :
"""
CHANGED = b"# Edited in the Python editor\n" + SOURCE.replace(b"weight", b"mass")

# These commands come from this test only. The target and line come from
# hug designer. Never interpolate a source path or project text into commands.
EDIT = """if &modeline || &exrc || &tabstop != 8
  cquit 11
endif
if getline('.') !=# 'def calculate_shipping(weight: float):'
  cquit 12
endif
let seen = [expand('%:p'), string(line('.')), getline('.')]
call setline('.', 'def calculate_shipping(mass: float):')
call setline(line('.') + 2, '    return mass * 1.25')
call append(0, '# Edited in the Python editor')
write
call writefile(seen, $OBSERVED)
quit
"""
BOARD_EDIT = """if &modeline || &exrc || &tabstop != 8
  cquit 11
endif
if getline('.') !=# 'def home():'
  cquit 12
endif
let seen = [expand('%:p'), string(line('.')), getline('.')]
let heading = search('hug.heading(', 'nW')
if !heading
  cquit 13
endif
call cursor(heading, 1)
if getline(heading) ==# '        hug.heading("Post board"),'
  normal! f"ci"Pine notices
  call append(0, '# Preserve the first shift note.')
elseif getline(heading) ==# '        hug.heading("Pine notices"),'
  normal! f"ci"Evening deliveries
else
  cquit 14
endif
write
call writefile(seen, $OBSERVED, 'a')
quit
"""
LAUNCHER = """import os, subprocess, sys
from pathlib import Path
tools = Path(__file__).parent
home = Path(os.environ['HOME'])
assert home == tools / 'home'
assert 'GUIBUILDER_TEST_SECRET' not in os.environ
line, separator, target = sys.argv[1:]
assert line.startswith('+') and line[1:].isdecimal() and separator == '--'
assert Path(target).is_absolute()
with (tools / 'calls').open('a') as log:
    print(line, file=log)
env = {
    'HOME': str(home),
    'XDG_CONFIG_HOME': str(home / '.config'),
    'XDG_DATA_HOME': str(home / '.local'),
    'XDG_STATE_HOME': str(home / '.state'),
    'XDG_CACHE_HOME': str(home / '.cache'),
    'TERM': 'dumb', 'LC_ALL': 'C',
    'OBSERVED': str(tools / 'observed'),
}
flags = ['-Z', '-es', '-N', '-X'] if kind == 'vim' else ['--headless']
child = subprocess.run([
    editor, *flags, '-u', 'NONE', '-i', 'NONE', '-n', '--noplugin',
    '--cmd', 'set nomodeline noexrc noswapfile nobackup nowritebackup noundofile',
    line, '-S', str(tools / 'change.vim'), separator, target
], env=env, timeout=5, check=False)
sys.exit(child.returncode)
"""


@unittest.skipUnless(TOOL and os.name == "posix", "Set GUIBUILDER_TEST_VIM on POSIX")
class SourceWorkflow(Project):
    @classmethod
    def setUpClass(cls):
        if KIND not in ("vim", "nvim") or not Path(TOOL).is_absolute():
            raise ValueError("Choose an absolute path to a trusted Vim or Neovim")
        cls.program = Path(TOOL).resolve(strict=True)
        if not cls.program.is_file() or not os.access(cls.program, os.X_OK):
            raise ValueError("Choose an executable editor")
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = getattr(
            driver, os.getenv("GUIBUILDER_BROWSER", "chromium")
        ).launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        super().setUp()
        self.source = self.source.rename(self.project / "shipping rates.py")
        self.source.write_bytes(SOURCE)
        self.settings = self.source.with_suffix(".hug.toml")
        self.tools = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.home = self.tools / "home"
        self.home.mkdir()
        self.launcher = self.tools / "fixture"
        interpreter = Path(sys.executable).resolve()
        if " " in str(interpreter) or len(str(interpreter)) > 110:
            self.fail("Test interpreter needs a path suitable for a POSIX shebang")
        self.launcher.write_text(
            f"#!{interpreter} -I\neditor={str(self.program)!r}\nkind={KIND!r}\n"
            + LAUNCHER
        )
        self.launcher.chmod(0o700)
        (self.tools / "change.vim").write_text(EDIT)
        # Even the disposable home and executable directory have canaries.
        for config in [
            self.home / ".vimrc",
            self.tools / ".exrc",
            self.home / ".config/nvim/init.vim",
        ]:
            config.parent.mkdir(parents=True, exist_ok=True)
            config.write_text("call writefile(['loaded'], $HOME . '/unexpected')\n")
        self.errors = []
        self.addCleanup(self.assertEqual, self.errors, [])

    def start(self, label="Weight", *, name=NAME):
        env = {
            "HOME": str(self.home),
            "PATH": "",
            "LANG": "C",
            "HUG_DESIGNER_EDITOR": str(self.launcher),
            "HUG_DESIGNER_EDITOR_KIND": KIND,
            "GUIBUILDER_TEST_SECRET": "fixture",
        }
        with patch.dict(os.environ, env, clear=True):
            self.url = self.enterContext(
                server(
                    self.project,
                    HUG,
                    "design",
                    f"{self.source.name}:{name}",
                    "--no-open",
                    python=sys.executable,
                )
            )
        self.page = p = self.browser.new_page()
        self.addCleanup(p.close)
        p.set_default_timeout(6000)
        p.on("pageerror", lambda err: self.errors.append(str(err)))
        p.goto(self.url.geturl())
        if name == NAME:
            expect(p.locator("#prop-label")).to_have_value(label)
        else:
            expect(p.locator("#function")).to_have_text(name)
        return p

    def jump(self, line=4, calls=""):
        p = self.page
        p.locator("#source").press("Enter")
        where = p.get_by_label("Source location")
        expect(where).to_have_value(f"{self.source.name}:{line}")
        record = self.tools / "calls"
        if calls:
            self.assertEqual(record.read_text(), calls)
        else:
            self.assertFalse(record.exists())
        label = "Vim" if KIND == "vim" else "Neovim"
        p.get_by_role("button", name="Open in " + label).press("Enter")

    def check_edit(self, changed=CHANGED, lines=None, calls="+4\n"):
        if lines is None:
            lines = [
                str(self.source.resolve()),
                "4",
                "def calculate_shipping(weight: float):",
            ]
        record = self.tools / "observed"
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            if record.exists() and len(record.read_text().splitlines()) == len(lines):
                break
            time.sleep(0.02)
        self.assertEqual(record.read_text().splitlines(), lines)
        self.assertEqual(self.source.read_bytes(), changed)
        self.assertEqual((self.tools / "calls").read_text(), calls)
        self.assertFalse((self.home / "unexpected").exists())
        for location in (self.tools, self.project):
            for name in ("imported", "called"):
                self.assertFalse((location / name).exists())

    def test_clean_selection_reloads_and_old_line_cannot_be_launched(self):
        p = self.start()
        previous = api(self.url, "open", target=0)
        self.jump()
        expect(p.locator("#prop-label")).to_have_value("Mass")
        api(self.url, "jump", status=409, target=0, revision=previous["revision"])
        p.locator("#source").press("Enter")
        expect(p.get_by_label("Source location")).to_have_value(self.source.name + ":5")
        self.check_edit()
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_external_edit_preserves_draft_until_explicit_reapply_and_save(self):
        p = self.start()
        p.locator('#tree [data-key="@button"]').press("Enter")
        p.locator("#prop-button").fill("Get rates")
        self.jump()
        expect(p.locator("#compare")).to_be_visible()
        expect(p.locator("#prop-button")).to_have_value("Get rates")
        self.assertFalse(self.settings.exists())
        p.locator("#compare").press("Enter")
        p.get_by_role("button", name="Reapply and review").press("Enter")
        expect(p.locator("#title")).to_have_text("Review changes")
        expect(p.locator("#body pre")).to_contain_text("Get rates")
        self.assertFalse(self.settings.exists())
        p.get_by_role("button", name="Save changes").press("Enter")
        expect(p.locator("#status")).to_have_text("Saved")
        self.check_edit()
        self.assertEqual(
            tomllib.loads(self.settings.read_text()), {NAME: {"button": "Get rates"}}
        )
        self.assertCountEqual(self.project.iterdir(), [self.source, self.settings])

    def test_saved_label_requires_explicit_remap_to_the_renamed_input(self):
        saved = b'[calculate_shipping.fields.weight]\nlabel = "Parcel weight"\n'
        self.settings.write_bytes(saved)
        p = self.start(label="Parcel weight")
        self.jump()
        expect(p.locator("#empty")).to_contain_text("Repair saved settings")
        mapping = p.get_by_role("combobox", name="weight · label")
        expect(mapping).to_have_value("")
        mapping.select_option("mass")
        p.get_by_role("button", name="Review repair").press("Enter")
        expect(p.locator("#body pre")).to_contain_text("fields.mass")
        expect(p.frame_locator("#preview").locator("main")).to_contain_text(
            "Parcel weight"
        )
        self.assertEqual(self.settings.read_bytes(), saved)
        p.get_by_role("button", name="Save changes").press("Enter")
        expect(p.locator("#status")).to_have_text("Saved")
        self.check_edit()
        self.assertEqual(
            tomllib.loads(self.settings.read_text()),
            {NAME: {"fields": {"mass": {"label": "Parcel weight"}}}},
        )
        self.assertCountEqual(self.project.iterdir(), [self.source, self.settings])

    def test_page_reloads_then_the_same_heading_conflicts_at_the_moved_definition(self):
        self.source = self.source.rename(self.project / "district board.py")
        source = (EXAMPLES / "board/board.py").read_bytes().replace(b"\r\n", b"\n")
        source += b'\nfrom pathlib import Path\nPath("imported").touch()\n# vim: set tabstop=3 :\n'
        first = b"# Preserve the first shift note.\n" + source.replace(
            b'"Post board"', b'"Pine notices"'
        )
        second = first.replace(b'"Pine notices"', b'"Evening deliveries"')
        line = source.splitlines().index(b"def home():") + 1
        self.source.write_bytes(source)
        (self.tools / "change.vim").write_text(BOARD_EDIT)
        p = self.start(name="home")
        heading = p.frame_locator("#preview").locator("h1")
        expect(heading).to_have_text("Post board")
        previous = api(self.url, "open", target=0)
        self.jump(line)
        expect(heading).to_have_text("Pine notices", timeout=8000)
        expected = [str(self.source.resolve()), str(line), "def home():"]
        calls = f"+{line}\n"
        self.check_edit(first, expected, calls)
        api(self.url, "jump", target=0, revision=previous["revision"], status=409)

        def draft(title):
            p.locator('#tree [data-key="0.0"]').press("Enter")
            p.get_by_role("button", name="Edit layout").press("Enter")
            p.locator("#prop-text").fill(title)
            expect(heading).to_have_text(title)

        draft("Morning deliveries")
        self.jump(line + 1, calls)
        expect(p.locator("#compare")).to_be_visible(timeout=8000)
        expected.extend([str(self.source.resolve()), str(line + 1), "def home():"])
        calls += f"+{line + 1}\n"
        self.check_edit(second, expected, calls)
        expect(p.locator("#run")).to_be_disabled()
        p.keyboard.press("Control+s")
        dialog = p.get_by_role("dialog")
        for title in ("Morning deliveries", "Evening deliveries"):
            expect(dialog).to_contain_text(title)
        expect(dialog.get_by_role("button", name="Save changes")).to_have_count(0)
        dialog.get_by_role("button", name="Keep draft").press("Enter")
        expect(p.locator("#prop-text")).to_have_value("Morning deliveries")
        self.assertEqual(self.source.read_bytes(), second)
        p.locator("#compare").press("Enter")
        dialog.get_by_role("button", name="Discard draft and reopen").press("Enter")
        expect(heading).to_have_text("Evening deliveries")

        draft("Morning and evening deliveries")
        p.keyboard.press("Control+s")
        expect(dialog.locator("pre")).to_contain_text("Evening deliveries")
        expect(dialog.locator("pre")).to_contain_text("Morning and evening deliveries")
        self.assertEqual(self.source.read_bytes(), second)
        dialog.get_by_role("button", name="Save changes").press("Enter")
        expect(p.locator("#status")).to_have_text("Saved")
        self.check_edit(
            second.replace(
                b'"Evening deliveries"', b'"Morning and evening deliveries"'
            ),
            expected,
            calls,
        )
        self.assertEqual(list(self.project.iterdir()), [self.source])

    def test_missing_launcher_interpreter_keeps_copyable_location(self):
        self.launcher.write_text("#!/no-such-hug-designer-editor-interpreter\n")
        p = self.start()
        self.jump()
        expect(p.get_by_role("dialog").get_by_role("alert")).to_contain_text(
            "Could not start"
        )
        expect(p.get_by_label("Source location")).to_have_value(self.source.name + ":4")
        self.assertEqual(self.source.read_bytes(), SOURCE)
        self.assertEqual(list(self.project.iterdir()), [self.source])


if __name__ == "__main__":
    unittest.main()
