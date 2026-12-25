use hug_source::{check, discover, resolve, script_metadata};
use serde_json::json;
use std::fs;
use tempfile::tempdir;

#[test]
fn script_metadata_does_not_need_a_local_function() {
    let project = tempdir().unwrap();
    let file = project.path().join("app.py");
    fs::write(
        &file,
        "# /// script\n# dependencies=['pillow']\n# ///\nfrom elsewhere import f",
    )
    .unwrap();
    assert_eq!(
        script_metadata(&file).unwrap().unwrap().dependencies,
        ["pillow"]
    );
    assert!(discover(project.path()).unwrap().is_empty());
}

#[test]
fn declaration_is_file_scoped_and_offline() {
    let project = tempdir().unwrap();
    let root = project.path();
    let file = root.join("color.py");
    let code = r#"#!/usr/bin/env python
# /// script
# requires-python = ">=3.12,<4"
#
# dependencies = [
#   "pillow>=10",
#   "other[extra] ; platform_system == 'Linux'",
# ]
# [tool.example]
# secret = "do-not-export"
# ///
import unavailable
def red_channel(color: str): pass
def blue_channel(color: str): pass
"#
    .replace('\n', "\r\n");
    fs::write(&file, &code).unwrap();
    fs::write(
        root.join("pyproject.toml"),
        "[project]\ndependencies = ['unrelated']",
    )
    .unwrap();
    let symbols = discover(root).unwrap();
    assert_eq!(symbols.len(), 2);
    for symbol in symbols {
        let report = serde_json::to_value(symbol).unwrap();
        assert_eq!(
            report["script"],
            json!({
                "line":2, "requires_python":">=3.12,<4",
                "dependencies":["pillow>=10", "other[extra] ; platform_system == 'Linux'"]
            })
        );
        assert!(!report.to_string().contains("do-not-export"));
    }
    assert!(check(&file).unwrap().is_empty());
    assert_eq!(fs::read_to_string(file).unwrap(), code);
    assert_eq!(fs::read_dir(root).unwrap().count(), 2);
}

#[test]
fn no_metadata_in_strings_imports_other_blocks_or_indented_comments() {
    let project = tempdir().unwrap();
    fs::write(
        project.path().join("file.py"),
        r#""""A string
# /// script
# dependencies = ["pillow"]
# ///
"""
# /// future
# arbitrary = 'unknown'
# ///
from PIL import ImageColor
def f():
    # /// script
    # dependencies = ["pillow"]
    # ///
    pass
"#,
    )
    .unwrap();
    let symbol = resolve(project.path(), "f").unwrap();
    assert!(symbol.script.is_none());
    assert!(serde_json::to_value(symbol)
        .unwrap()
        .get("script")
        .is_none());
}

#[test]
fn closing_marker_can_appear_in_multiline_tool_data() {
    let project = tempdir().unwrap();
    fs::write(
        project.path().join("file.py"),
        r#"# /// script
# [tool.example]
# description = """
# ///
# abc"""
# ///
# This unrelated comment should not be parsed.
def f(): pass
"#,
    )
    .unwrap();
    let script = resolve(project.path(), "f").unwrap().script.unwrap();
    assert_eq!(script.line, 1);
    assert!(script.dependencies.is_empty());
    assert!(script.requires_python.is_none());
}

#[test]
fn duplicate_scripts_show_both_locations() {
    let project = tempdir().unwrap();
    let file = project.path().join("file.py");
    for separator in ["", "\n"] {
        let first = "# /// script\n# dependencies=[]\n# ///\n";
        let second = "# /// script\n# ///\ndef f(): pass";
        fs::write(&file, format!("{first}{separator}{second}")).unwrap();
        let diagnostics = check(&file).unwrap();
        assert_eq!(diagnostics.len(), 1);
        let d = &diagnostics[0];
        assert!(d.reason.contains("Duplicate"));
        assert_eq!(d.span.line, 4 + separator.len());
        assert_eq!(d.related.as_ref().unwrap().line, 1);
        assert!(resolve(project.path(), "file.py:f").is_err());
    }
}

#[test]
fn invalid_or_unsupported_scripts_stop_selection_without_echoing_input() {
    let project = tempdir().unwrap();
    let file = project.path().join("file.py");
    let direct_url =
        "# dependencies = [\n#   'pillow @ https://user:sentinel@example.com/pillow'\n# ]\n# ///";
    for (declaration, line) in [
        ("# dependencies = ['sentinel'\n# ///", 2),
        ("# dependencies = 'sentinel'\n# ///", 2),
        ("# dependencies = [123]\n# ///", 2),
        ("# requires-python = 'sentinel'\n# ///", 2),
        ("# dependencies = ['sentinel???']\n# ///", 2),
        (direct_url, 3),
        ("# dependencies = ['sentinel']", 1),
        ("#dependencies = ['sentinel']\n# ///", 1),
        ("# dependency = ['sentinel']\n# ///", 2),
    ] {
        fs::write(&file, format!("# /// script\n{declaration}\ndef f(): pass")).unwrap();
        let diagnostics = check(&file).unwrap();
        assert_eq!(diagnostics.len(), 1, "{declaration}");
        let d = &diagnostics[0];
        assert_eq!(d.span.line, line, "{declaration}");
        assert_eq!(d.code, "HUG-SCRIPT-001");
        assert_eq!(d.severity, "error");
        assert!(!serde_json::to_string(d).unwrap().contains("sentinel"));
        let error = resolve(project.path(), "file.py:f").unwrap_err();
        assert!(!error.contains("sentinel"));
        assert!(error.contains(&format!("file.py:{line}:")));
    }
}
