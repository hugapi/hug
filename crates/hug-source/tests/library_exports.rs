//! The shapes used by pathlib, xml and posixpath, without requiring a
//! particular Python installation or importing any module.
use hug_source::library::{browse, resolve};
use std::fs;
use tempfile::tempdir;

#[test]
fn class_only_exports_explain_the_limit_and_keep_children_visible() {
    let dir = tempdir().unwrap();
    let pkg = dir.path().join("paths");
    fs::create_dir(&pkg).unwrap();
    fs::write(
        pkg.join("__init__.py"),
        r#"
from constants import *
lazy import shutil
__all__ = ["Path", "UnsupportedOperation"]
class Path:
    def exists(self): ...
class UnsupportedOperation(Exception): ...
def _copy_info(info): ...
"#,
    )
    .unwrap();
    fs::write(pkg.join("types.py"), "raise RuntimeError()").unwrap();
    let paths = browse(dir.path(), "paths").unwrap();
    assert!(paths.callables.is_empty());
    assert_eq!(paths.modules[0].name, "paths.types");
    assert!(paths.warnings[0].contains("Only classes"));
    assert_eq!(paths.revisions.len(), 1);
    assert!(resolve(dir.path(), "paths.Path").is_err());
}

#[test]
fn only_a_public_unshadowed_member_of_both_modules_is_a_star_reexport() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    let pkg = root.join("formats");
    fs::create_dir(&pkg).unwrap();
    fs::write(
        pkg.join("__init__.py"),
        r#"
from .utils import *
__all__ = ["check", "local", "unlisted", "conditional", "replaced", "_hidden"]
def local(count): ...
if enabled:
    conditional = alternative
replaced = 42
"#,
    )
    .unwrap();
    fs::write(
        pkg.join("utils.py"),
        r#"
raise RuntimeError()
__all__ = ["check", "local", "other", "conditional", "replaced", "_hidden"]
def check(value): return value.strip()
def local(other): ...
def conditional(value): ...
def replaced(value): ...
def unlisted(value): ...
def other(value): ...
def _hidden(value): ...
"#,
    )
    .unwrap();
    let catalog = browse(root, "formats").unwrap();
    assert_eq!(
        catalog
            .callables
            .iter()
            .map(|c| c.name.as_str())
            .collect::<Vec<_>>(),
        ["check", "local"]
    );
    assert_eq!(catalog.callables[0].origin, "formats.utils.check");
    assert_eq!(catalog.callables[0].evidence, "reexport");
    assert_eq!(catalog.callables[0].suggestions[0].annotation, "str");
    assert_eq!(catalog.callables[1].origin, "formats.local");
    assert_eq!(catalog.callables[1].signature.as_deref(), Some("(count)"));
    assert_eq!(catalog.revisions.len(), 2);
    assert_eq!(
        serde_json::to_string(&catalog).unwrap(),
        serde_json::to_string(&browse(root, "formats").unwrap()).unwrap()
    );
}

#[test]
fn competing_or_unbounded_star_imports_never_select_a_provider() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    for name in ["first", "second"] {
        fs::write(root.join(format!("{name}.py")), "def public(value): ...").unwrap();
    }
    for code in [
        "from first import *",
        "from first import *\n__all__=['public']\nif enabled:\n    from second import *",
        "from first import *\nfrom second import *\n__all__ = ['public']",
        "__all__=['public']\nfrom first import *",
        "from first import *\n__all__=['public']\n__all__.clear()",
    ] {
        fs::write(root.join("app.py"), code).unwrap();
        let app = browse(root, "app").unwrap();
        assert!(app.callables.is_empty() && !app.warnings.is_empty());
        assert_eq!(app.revisions.len(), 1);
        assert!(resolve(root, "app.public").is_err());
    }
}
