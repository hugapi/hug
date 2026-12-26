use hug_source::{resolve_local, symbols_from_text};
use std::{fs, path::Path};

#[test]
fn points_at_raise_after_multiline_signature_docstring_and_comments() {
    let text = r#"import unavailable_module
def first(): raise NotImplementedError
async def second(
    weight: float,
):
    """Déjà vu.
    More detail."""
    # Keep the note above the unfinished body.
    raise NotImplementedError()

def third():
    ""
    raise NotImplementedError
"#;
    for source in [text.to_owned(), text.replace('\n', "\r\n")] {
        let symbols = symbols_from_text(Path::new("actions.py"), &source).unwrap();
        assert_eq!(symbols.len(), 3);
        assert_eq!(symbols[0].placeholder_line, Some(2));
        assert!(symbols[1].is_async);
        assert_eq!(symbols[1].placeholder_line, Some(9));
        assert_eq!(symbols[2].placeholder_line, Some(13));
        for symbol in symbols {
            let json = serde_json::to_value(symbol).unwrap();
            assert!(json.get("placeholder_line").is_none());
        }
    }
}

#[test]
fn leaves_other_bodies_and_wrappers_alone() {
    for body in [
        "raise",
        "raise OtherError",
        "raise builtins.NotImplementedError()",
        "raise NotImplementedError('reason')",
        "raise NotImplementedError(reason=True)",
        "raise NotImplementedError(*args)",
        "raise NotImplementedError from None",
        "raise NotImplementedError() from cause",
        "log(); raise NotImplementedError",
        "raise NotImplementedError; pass",
        "if condition: raise NotImplementedError",
        "f'dynamic'; raise NotImplementedError",
        "return NotImplementedError()",
    ] {
        let source = format!("def action():\n    {body}\n");
        let symbols = symbols_from_text(Path::new("actions.py"), &source).unwrap();
        assert_eq!(symbols[0].placeholder_line, None, "{body}");
    }
    let source = "@wrapper\nasync def action(): raise NotImplementedError";
    let symbols = symbols_from_text(Path::new("actions.py"), source).unwrap();
    assert_eq!(symbols[0].placeholder_line, None);
}

#[test]
fn explicit_local_resolution_cannot_mark_nonpublic_helpers() {
    let project = tempfile::tempdir().unwrap();
    fs::write(
        project.path().join("actions.py"),
        "__all__ = ['visible']\ndef _private(): raise NotImplementedError\ndef hidden(): raise NotImplementedError\ndef visible(): raise NotImplementedError\n",
    )
    .unwrap();
    for name in ["_private", "hidden"] {
        let symbol = resolve_local(project.path(), &format!("actions.py:{name}")).unwrap();
        assert!(!symbol.public);
        assert_eq!(symbol.placeholder_line, None);
    }
}
