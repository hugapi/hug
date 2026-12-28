//! Choose a host before resolving a target. Never substitute another renderer.
use std::process::Command;

const LAUNCH: &str = r#"
import importlib.util, runpy, sys
def refuse(message):
    print(message, file=sys.stderr)
    raise SystemExit(2)
tag = sys.argv.pop(1)
if importlib.util.find_spec('hug_flutter') is None:
    refuse('Flutter client missing. Install hug[app] with the matching hug-flutter wheel or use hug web --html TARGET for a semantic form.')
import hug_flutter
if getattr(hug_flutter, 'PROTOCOL_TAG', None) != tag:
    refuse('Incompatible Flutter client. Reinstall matching hug and hug-flutter wheels.')
options = {arg.partition('=')[0] for arg in sys.argv[1:]}
if '--page-param' in options and any(flag.startswith('--focus-') for flag in options):
    if getattr(hug_flutter, 'REVIEWED_NUMERIC_FOCUS', None) is not True:
        refuse('Update hug-flutter before focusing a location on a numeric page.')
from hug._worker import _handshake
_handshake(tag)
from hug._explorer import explorer_target
try:
    target = explorer_target(sys.argv[1:])
except ValueError as exc:
    refuse(str(exc))
if target:
    from hug._flutter_explorer import launch
    raise SystemExit(launch('--web' in sys.argv, target, [arg for arg in sys.argv[1:] if arg != target and arg != '--web']))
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

/// Built-ins and compiled libraries may have no source catalog. Ask only for
/// interpreter metadata, without loading site packages or the target.
pub(super) fn standard_module(target: &str) -> Result<bool, String> {
    if !target
        .split('.')
        .all(hug_source::library::public_identifier)
    {
        return Ok(false);
    }
    let output = Command::new(super::interpreter()?)
        .args([
            "-I",
            "-S",
            "-c",
            "import sys; sys.exit(sys.argv[1] not in sys.stdlib_module_names)",
        ])
        .arg(target.split('.').next().unwrap_or_default())
        .output()
        .map_err(|e| e.to_string())?;
    Ok(output.status.success())
}
