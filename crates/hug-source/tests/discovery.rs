use hug_source::{candidates, discover, discover_file, resolve, resolve_local};
use std::{fs, path::Path, process::Command};
use tempfile::tempdir;

fn write(root: &Path, path: &str, source: impl AsRef<[u8]>) {
    let path = root.join(path);
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(path, source).unwrap();
}

#[test]
fn public_top_level_functions_only_without_side_effects() {
    let project = tempdir().unwrap();
    let root = project.path();
    write(
        root,
        "shipping.py",
        r#"
from missing import calculate
open("marker", "w").close()
def calculate_shipping(weight: float, international: bool = False):
    """Calculate shipping costs.
    More details.
    """
    def local_helper(): pass
    return weight * (4.50 if international else 1.25)
def _private(): pass
class C:
    def method(self): pass
if True:
    def conditional(): pass
"#,
    );
    let symbols = discover(root).unwrap();
    assert_eq!(symbols.len(), 1);
    let symbol = &symbols[0];
    assert_eq!(symbol.name, "calculate_shipping");
    assert_eq!(
        symbol.path,
        root.canonicalize().unwrap().join("shipping.py")
    );
    assert_eq!(symbol.line, 4);
    assert_eq!(symbol.doc, "Calculate shipping costs.");
    assert_eq!(
        symbol.signature,
        "(weight: float, international: bool = False)"
    );
    assert_eq!(symbol.fields[0].control, Some("number"));
    assert!(symbol.fields[0].required);
    assert_eq!(symbol.fields[1].control, Some("checkbox"));
    assert!(!symbol.fields[1].required);
    assert!(resolve(root, "calculate_shiping")
        .unwrap_err()
        .contains("Did you mean calculate_shipping"));
    assert!(resolve(root, "shipping.py:_private").is_err());
    assert!(resolve_local(root, "_private").is_err());
    assert!(resolve_local(root, "shipping.py:_private").is_ok());
    assert!(!root.join("marker").exists());
}

#[test]
fn resolution_is_sorted_fresh_and_never_guesses() {
    let project = tempdir().unwrap();
    let root = project.path();
    write(root, "z.py", "def send(): pass");
    assert!(resolve(root, "send").is_ok());
    write(root, "a/__init__.py", "def send(): pass");
    write(root, "a/nested.py", "def send(): pass");
    assert_eq!(candidates(root, "send").unwrap().len(), 3);
    let err = resolve(root, "send").unwrap_err().replace('\\', "/");
    assert!(err.find("a/__init__.py:send").unwrap() < err.find("a/nested.py:send").unwrap());
    assert!(err.contains("z.py:send"));
    assert!(resolve(root, "a.send")
        .unwrap()
        .path
        .ends_with("a/__init__.py"));
    assert!(resolve(root, "a.nested.send")
        .unwrap()
        .path
        .ends_with("a/nested.py"));
    assert!(resolve(root, "missing.py:send").is_err());
    assert!(resolve(root, "missing.send").is_err());
    write(root, "z.py", "def send(): pass\ndef send(): pass");
    assert!(discover_file(root, Path::new("z.py")).is_err());
    assert!(resolve(root, "z.py:send")
        .unwrap_err()
        .contains("lines 1 and 2"));
}

#[test]
fn malformed_neighbour_blocks_global_but_not_explicit_search() {
    let project = tempdir().unwrap();
    let root = project.path();
    write(root, "good.py", "def report(): pass");
    write(root, "bad.py", "# invalid\ndef incomplete(");
    let message = resolve(root, "report").unwrap_err();
    assert!(message.contains("bad.py:2"), "{message}");
    assert!(message.contains("file.py:name"));
    assert_eq!(discover_file(root, Path::new("good.py")).unwrap().len(), 1);
    assert!(resolve(root, "good.py:report").is_ok());
    assert!(resolve(root, "good.report").is_ok());
}

#[test]
fn ignores_hidden_files_virtualenvs_build_directories_and_symlinks() {
    let project = tempdir().unwrap();
    let root = project.path();
    write(root, "env/pyvenv.cfg", "");
    for folder in [
        "env",
        ".git",
        "__pycache__",
        "node_modules",
        "build",
        "dist",
    ] {
        write(root, &format!("{folder}/bad.py"), "invalid!");
    }
    write(root, ".hidden.py", "broken!");
    #[cfg(unix)]
    {
        std::os::unix::fs::symlink(root, root.join("loop")).unwrap();
        std::os::unix::fs::symlink(root.join(".hidden.py"), root.join("link.py")).unwrap();
    }
    assert!(discover(root).unwrap().is_empty());
}

#[test]
fn all_narrows_visibility_without_including_imports_or_classes() {
    let project = tempdir().unwrap();
    let root = project.path();
    write(
        root,
        "api.py",
        r#"
from missing import foo as alias
class Record: pass
__all__: tuple = ("visible", "_private", "alias", "Record")
def hidden(): pass
def _private(): pass
def visible(): pass
"#,
    );
    let symbols = discover(root).unwrap();
    assert_eq!(symbols.len(), 1);
    assert_eq!(symbols[0].name, "visible");
    assert!(symbols[0].warnings[0].contains("Private"));
    assert!(resolve(root, "api.py:hidden").is_err());
    write(root, "api.py", "__all__ = []\ndef visible(): pass");
    assert!(discover(root).unwrap().is_empty());
}

#[test]
fn a_replaced_function_is_not_a_local_target() {
    let project = tempdir().unwrap();
    let root = project.path();
    for replacement in [
        "from elsewhere import report",
        "import elsewhere as report",
        "class report: pass",
        "report = another",
        "report: Callable = another",
        "del report",
    ] {
        write(root, "api.py", format!("def report(): pass\n{replacement}"));
        assert!(discover(root).unwrap().is_empty(), "{replacement}");
        assert!(resolve_local(root, "api.py:report").is_err());
    }
    write(
        root,
        "api.py",
        "import report\ndef report(): pass\nreport: Callable",
    );
    assert_eq!(resolve(root, "report").unwrap().line, 2);
}

#[test]
fn ambiguous_exports_do_not_widen_to_all_functions() {
    let project = tempdir().unwrap();
    for declaration in [
        "__all__ = compute()",
        "__all__ = ['x', 'x']",
        "__all__ = ['missing']",
        "__all__ = []\n__all__.append('x')",
        "__all__ = []\n__all__ += ['x']",
        "__all__ = []\n__all__ = ['x']",
        "if enabled: __all__ = ['x']",
        "from other import __all__",
    ] {
        write(
            project.path(),
            "api.py",
            format!("def x(): pass\n{declaration}"),
        );
        assert!(
            discover(project.path()).unwrap_err().contains("__all__"),
            "{declaration}"
        );
    }
}

#[test]
fn static_inspection_keeps_unknown_defaults_and_private_arguments_out() {
    let project = tempdir().unwrap();
    write(
        project.path(),
        "f.py",
        r#"
def f(x, /, *, number=3, flag: bool, _secret=100, token=12345,
      speed: Literal["standard", "express"]="standard",
      computed: custom("confidential") = get("confidential")) -> str:
    pass
"#,
    );
    let symbol = resolve(project.path(), "f").unwrap();
    let json = serde_json::to_string(&symbol).unwrap();
    assert!(!json.contains("_secret"));
    assert!(!json.contains("12345"));
    assert!(!json.contains("confidential"));
    assert!(!json.contains(&*project.path().to_string_lossy()));
    assert_eq!(symbol.fields[1].control, Some("number"));
    assert_eq!(symbol.fields[2].control, Some("select"));
    assert_eq!(symbol.fields[4].control, Some("select"));
    assert_eq!(symbol.fields[5].control, None);
    assert!(symbol.signature.ends_with(" -> str"));
}

#[test]
fn names_and_lines_match_python_ast_without_imports() {
    let project = tempdir().unwrap();
    let root = project.path();
    write(root, "sample.py", b"#!/usr/bin/python\r\n# coding: latin-1\r\n@missing()\r\nasync def caf\xe9(\r\n  value: int = 1,\r\n):\r\n  '''caf\xe9'''\r\n  pass\r\ndef next(): pass\r\n");
    let symbols = discover(root).unwrap();
    assert!(symbols[0].is_async);
    assert_eq!(symbols[0].doc, "café");
    let expected = Command::new(if cfg!(windows) {"python"} else {"python3"})
        .args(["-c", "import ast; print([(f.name, f.lineno) for f in ast.parse(open('sample.py', 'rb').read()).body])"])
        .current_dir(root)
        .output().unwrap();
    assert!(expected.status.success());
    let actual = symbols
        .iter()
        .map(|s| format!("('{}', {})", s.name, s.line))
        .collect::<Vec<_>>()
        .join(", ");
    assert_eq!(
        String::from_utf8(expected.stdout).unwrap().trim(),
        format!("[{actual}]")
    );
    write(root, "sample.py", b"# coding: ascii\n#\xff");
    assert!(discover(root).is_err());
}

#[test]
fn named_scan_preserves_order_suggestions_and_failures() {
    let project = tempdir().unwrap();
    let root = project.path();
    for index in (0..100).rev() {
        write(
            root,
            &format!("pkg/m{index:02}.py"),
            format!("def helper_{index}(): pass\n"),
        );
    }
    for path in ["pkg/m99.py", "pkg/m01.py"] {
        write(root, path, "def shipping(value: float): return value\n");
    }
    let names = candidates(root, "shipping").unwrap();
    assert_eq!(names.len(), 2);
    assert!(names[0].path.ends_with("m01.py"));
    assert!(names[1].path.ends_with("m99.py"));
    assert!(resolve(root, "shippin")
        .unwrap_err()
        .contains("Did you mean shipping?"));
    write(root, "pkg/m90.py", "def invalid(\n");
    write(
        root,
        "pkg/m05.py",
        "def repeated(): pass\ndef repeated(): pass\n",
    );
    for _ in 0..3 {
        let err = resolve(root, "shipping").unwrap_err();
        assert!(err.contains("m05.py defines repeated"), "{err}");
    }
}

#[test]
fn nullable_choices_text_metadata_and_typed_options_share_control_facts() {
    let project = tempdir().unwrap();
    write(
        project.path(),
        "shipping.py",
        r#"
def quote(
    speed: typing.Optional[typing.Literal["air", "ground", "air"]],
    notice: None | Annotated[str, hug.Email()],
    notes: typing.Union[typing.Annotated[str, hug.TextArea(6)], None] = None,
    pickup: Optional[datetime.date] = None,
    tags: Union[None, list[str]] = None,
    size: Literal["large", "small"] | None = "small",
) -> typing.Optional[float]: pass
"#,
    );
    let symbol = resolve(project.path(), "quote").unwrap();
    let fields = &symbol.fields;
    assert_eq!(symbol.return_type.as_deref(), Some("float | None"));
    assert_eq!(fields.len(), 6);
    assert!(fields.iter().all(|f| f.named() && f.nullable()));
    assert!(fields[0].required);
    assert_eq!(fields[0].control, Some("nullable_select"));
    assert_eq!(fields[0].choices, ["air", "ground"]);
    assert_eq!(fields[1].control, Some("nullable_email"));
    assert_eq!(fields[2].control, Some("nullable_textarea"));
    assert_eq!(fields[2].annotation.as_deref(), Some("str | None"));
    assert_eq!(fields[2].rows, Some(6));
    assert!(fields[2].reason.contains("TextArea(rows=6)"));
    assert_eq!(fields[3].control, Some("nullable_date"));
    assert_eq!(fields[4].control, Some("nullable_repeatable_text"));
    assert_eq!(fields[5].control, Some("nullable_select"));
    assert_eq!(fields[5].default.as_deref(), Some("\"small\""));
    assert!(!fields[5].required);
}

#[test]
fn nullable_wrappers_do_not_unhide_choices_or_guess_dynamic_types() {
    let project = tempdir().unwrap();
    write(
        project.path(),
        "shipping.py",
        r#"
def quote(
    key: Literal["sentinel"] | None = "sentinel",
    token: None | typing.Literal["sentinel"] = "sentinel",
    password: Optional[Literal["sentinel"]] = "sentinel",
    amount: typing.Union[float, int, None] = None,
    mode: other.Optional[int] = None,
    notes: Optional[Annotated[str, hug.TextArea(read("sentinel"))]] = None,
    unsupported: Annotated[str | None, hug.Email()] = None,
    empty: Optional[Literal[()]] = None,
    dynamic: Optional[other.Literal["sentinel"]] = None,
    alias: Optional["price"] = None,
): pass
"#,
    );
    let symbol = resolve(project.path(), "quote").unwrap();
    assert!(!serde_json::to_string(&symbol).unwrap().contains("sentinel"));
    for field in &symbol.fields {
        assert_eq!(field.control, None, "{}", field.name);
        assert!(field.choices.is_empty());
    }
}

#[test]
fn dotted_names_hide_defaults_like_python() {
    for name in ["user.pin", "USER.OTP", "client.key", "api.key"] {
        assert!(hug_source::hide_default(name), "{name}");
    }
    for name in ["user.spin", "monkey", "keyboard"] {
        assert!(!hug_source::hide_default(name), "{name}");
    }
}
