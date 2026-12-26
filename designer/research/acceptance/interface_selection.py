"""Run the same named shipping example through one explicitly selected UI."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from hug_studio.session import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from test_runtime import EXAMPLES, HUG, SCRIPTS, SUFFIX, protocol_args, source_argument


class InterfaceSelection(unittest.TestCase):
    def check_adapter(self, adapter):
        with tempfile.TemporaryDirectory(prefix="interface trial ") as root:
            project = Path(root)
            source = project / "file.py"
            shutil.copyfile(EXAMPLES / "quotes" / "file.py", source)
            fixture = source.with_suffix(".quote_shipping.hug.json")
            data = json.loads((EXAMPLES / "quotes" / fixture.name).read_text())
            data["cases"][1]["adapters"].extend(["native", "browser"])
            fixture.write_text(json.dumps(data))
            source.with_suffix(".hug.toml").write_text(
                '[quote_shipping.fields.weight]\nlabel = "Parcel weight"\n'
            )
            args = [
                "--source",
                source_argument(source),
                "--function",
                "quote_shipping",
                "--hug",
                str(HUG),
                *protocol_args(),
            ]
            with Session(SCRIPTS / f"hug-studio{SUFFIX}", args, native=True) as editor:
                for rate, passed in (("4.50", True), ("4.75", False)):
                    source.write_text(source.read_text().replace("4.50", rate))
                    target = {
                        "target": 0,
                        "revision": editor.request("open", target=0)["revision"],
                    }
                    plan = editor.request("interfacetest", **target)
                    self.assertTrue(plan["presentation"])
                    self.assertIn(adapter, plan["cases"][1]["adapters"])
                    result = editor.request(
                        "interfacetest",
                        **target,
                        case=2,
                        adapter=adapter,
                        approval=plan["approval"],
                        trust=True,
                    )
                    self.assertEqual(
                        result, {"case": 2, "adapter": adapter, "passed": passed}
                    )
                    self.assertIn(".returns(45)", source.read_text())

    def test_native(self):
        self.check_adapter("native")

    def test_browser(self):
        self.check_adapter("browser")


if __name__ == "__main__":
    unittest.main()
