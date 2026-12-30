//! Choose a host before resolving a target. Never substitute another renderer.
use std::process::Command;

const LAUNCH: &str = r#"
import importlib.util, runpy, sys
def refuse(message):
    print(message, file=sys.stderr)
    raise SystemExit(2)
tag = sys.argv.pop(1)
if importlib.util.find_spec('hug_flutter') is None:
    # Only echo a plain name. Other arguments may contain private values or
    # constraints that a different host cannot preserve.
    args = sys.argv[1:]
    if args[:1] == ['--web']:
        args = args[1:]
    target = args[0] if len(args) == 1 and args[0].isascii() and args[0].isidentifier() else 'TARGET'
    alternative = 'hug tui stdlib' if target == 'stdlib' else 'hug web --html ' + target
    refuse(f'Flutter client missing. Try {alternative} with the base wheel.\n'
           'With matching hug and hug-flutter wheels in wheelhouse, run\n'
           'python -m pip install --no-index --find-links=wheelhouse --only-binary=:all: "hug[app]==3.0.0a3"')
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
if any(arg.endswith('.py') for arg in sys.argv[1:]):
    runpy.run_module('hug._app_session', run_name='__main__', alter_sys=True)
else:
    runpy.run_module('hug_flutter.runtime', run_name='__main__', alter_sys=True)
"#;

pub(super) fn launch(browser: bool, options: impl Iterator<Item = String>) -> Result<u8, String> {
    let options: Vec<_> = options.collect();
    if options.iter().any(|arg| arg == "--preview") {
        return Err("Flutter requires a live target. Use hug web --preview TARGET.".into());
    }
    let mut cmd = Command::new(super::interpreter()?);
    cmd.args(["-I", "-B", "-c", LAUNCH, super::PROTOCOL_TAG]);
    if browser {
        cmd.arg("--web");
    }
    super::launch(cmd, options.into_iter())
}

/// Re-exports and extensions can be missing in the file-only catalog.
/// Use the explorer's static resolution without running site hooks.
pub(super) fn explorer_module(target: &str) -> Result<bool, String> {
    if !target
        .split('.')
        .all(hug_source::library::public_identifier)
    {
        return Ok(false);
    }
    let output = super::catalog(&super::interpreter()?, "hug._installed")
        .arg(target)
        .output()
        .map_err(|e| e.to_string())?;
    Ok(output.status.success())
}
