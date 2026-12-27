//! Choose a host before resolving a target. Never substitute another renderer.
use std::process::Command;

const LAUNCH: &str = r#"
import importlib.util, runpy, sys
tag = sys.argv.pop(1)
if importlib.util.find_spec('hug_flutter') is None:
    sys.exit('Flutter client missing. Install the matching hug-flutter wheel in the selected Python environment.')
import hug_flutter
if getattr(hug_flutter, 'PROTOCOL_TAG', None) != tag:
    sys.exit('Incompatible Flutter client. Reinstall matching hug and hug-flutter wheels.')
from hug._worker import _handshake
_handshake(tag)
runpy.run_module('hug_flutter.runtime', run_name='__main__', alter_sys=True)
"#;

pub(super) fn launch(browser: bool, options: impl Iterator<Item = String>) -> Result<u8, String> {
    let mut cmd = Command::new(super::interpreter()?);
    cmd.args(["-I", "-B", "-c", LAUNCH, super::PROTOCOL_TAG]);
    if browser {
        cmd.arg("--web");
    }
    super::launch(cmd, options)
}
