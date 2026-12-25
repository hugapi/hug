use hug_source::{pages_from_text, symbols_from_text, Symbol};
use std::path::Path;

const IMPORTS: &str =
    "import hug\nfrom typing import Annotated\nraise RuntimeError('never import')";
const FILE: &str = "Annotated[bytes, hug.File(max_bytes=24_000, accept='image/png')]";

fn inspect(imports: &str, params: &str) -> Symbol {
    let source = format!("{imports}\ndef convert({params}): pass");
    symbols_from_text(Path::new("app.py"), &source)
        .unwrap()
        .remove(0)
}

#[test]
fn required_file_is_bounded_and_the_hint_is_optional() {
    let positional = inspect(IMPORTS, &format!("data: {FILE}, /, count: int = 1"));
    assert_eq!(positional.fields[0].binding, "positional_only");
    assert_eq!(positional.fields[0].control, Some("file"));
    let symbol = inspect(IMPORTS, &format!("size: int, *, data: {FILE}"));
    let field = &symbol.fields[1];
    assert_eq!(field.control, Some("file"));
    assert_eq!(field.annotation.as_deref(), Some("bytes"));
    assert!(field.required);
    let metadata = field.file.as_ref().unwrap();
    assert_eq!(metadata.max_bytes, 24000);
    assert_eq!(metadata.accept.as_deref(), Some("image/png"));
    assert!(symbol.signature.contains("hug.File(max_bytes=24000"));
    for n in [1, 49152] {
        let symbol = inspect(
            "import typing, hug",
            &format!("data: typing.Annotated[bytes, hug.File(max_bytes={n})]"),
        );
        let metadata = symbol.fields[0].file.as_ref().unwrap();
        assert_eq!(metadata.max_bytes, n);
        assert!(metadata.accept.is_none());
    }
    let omitted = inspect(
        IMPORTS,
        "data: Annotated[bytes, hug.File(max_bytes=1, accept=None)]",
    );
    assert!(omitted.fields[0].file.as_ref().unwrap().accept.is_none());
    for n in [127, 128] {
        let mime = format!("application/{}", "x".repeat(n - 12));
        let field = inspect(
            IMPORTS,
            &format!("data: {}", FILE.replace("image/png", &mime)),
        );
        assert_eq!(field.fields[0].control.is_some(), n == 127);
    }
}

#[test]
fn avoid_computed_inconsistent_or_shadowed_file_controls() {
    for options in [
        "",
        "12",
        "max_bytes=0",
        "max_bytes=49153",
        "max_bytes=True",
        "max_bytes=private_canary()",
        "max_bytes=12, accept='image/*'",
        "max_bytes=12, accept='IMAGE/png'",
        "max_bytes=12, accept='text/plain/x'",
        "max_bytes=12, accept='text/'",
        "max_bytes=12, accept=private_canary",
        "max_bytes=12, **options",
        "max_bytes=12, path='private_canary'",
    ] {
        let symbol = inspect(
            IMPORTS,
            &format!("data: Annotated[bytes, hug.File({options})]"),
        );
        assert!(symbol.fields[0].control.is_none(), "{options}");
        assert!(!serde_json::to_string(&symbol)
            .unwrap()
            .contains("private_canary"));
    }
    for params in [
        format!("data: {FILE} = b''"),
        format!("data: {FILE} | None"),
        format!("data: {FILE}, second: {FILE}"),
        format!("data: {FILE}, names: list[str]"),
        format!("data: {FILE}, names: list[str] | None"),
        format!("password: {FILE}"),
        format!("path: {}", FILE.replace("bytes,", "str,")),
    ] {
        assert!(
            inspect(IMPORTS, &params).fields[0].control.is_none(),
            "{params}"
        );
    }
    for name in ["hug", "Annotated", "bytes"] {
        let imports = format!("{IMPORTS}\n{name} = other");
        assert!(inspect(&imports, &format!("data: {FILE}")).fields[0]
            .control
            .is_none());
    }
}

#[test]
fn file_controls_need_an_unregistered_function() {
    let ordinary = format!("{IMPORTS}\ndef check(data: {FILE}): pass");
    let analysis = hug_source::analyze_editor(&ordinary);
    let hover = &analysis.fields[0];
    assert_eq!(hover.control, Some("file"));
    assert!(!hover.reason.contains("image/png") && !hover.reason.contains("24000"));
    for source in [
        format!("{IMPORTS}\n@hug.ui('/')\ndef check(data: {FILE}): pass"),
        format!("{IMPORTS}\ndef check(data: {FILE}): pass\nhug.cli()(check)"),
    ] {
        let symbol = symbols_from_text(Path::new("file.py"), &source)
            .unwrap()
            .remove(0);
        assert!(symbol.fields[0].control.is_none());
        assert!(symbol.fields[0].reason.contains("unregistered"));
        assert!(hug_source::analyze_editor(&source).fields[0]
            .control
            .is_none());
    }
}

#[test]
fn saved_pages_do_not_offer_standalone_file_controls() {
    let source = format!("{IMPORTS}\ndef convert(data: {FILE}): pass\n@hug.page('/')\ndef home(): return hug.form(convert)");
    assert_eq!(
        pages_from_text(Path::new("app.py"), &source)
            .unwrap()
            .remove(0)
            .root
            .kind,
        "opaque"
    );
}

#[test]
fn report_file_intent_before_launch_without_echoing_options() {
    let check = |code: &str| hug_source::check_text(Path::new("sample.py"), code);
    let source = format!("{IMPORTS}\ndef convert(data: {FILE}): pass");
    assert!(check(&source).is_empty());
    for invalid in [
        source.replace("24_000", "49_153"),
        source.replace("24_000", "secret_factory()"),
        source.replace("bytes,", "str,"),
    ] {
        let diagnostics = check(&invalid);
        assert_eq!(diagnostics.len(), 1);
        assert_eq!(diagnostics[0].code, "HUG-FILE-001");
        assert_eq!(diagnostics[0].severity, "unresolved");
        assert!(!serde_json::to_string(&diagnostics)
            .unwrap()
            .contains("secret_factory"));
    }
    for invalid in [
        source.replace("def convert", "@hug.ui('/')\ndef convert"),
        source.replace("): pass", ", tags: list[str]): pass"),
        source.replace("): pass", " = b''): pass"),
    ] {
        let diagnostics = check(&invalid);
        assert_eq!(diagnostics[0].severity, "error");
        assert_eq!(diagnostics[0].code, "HUG-FILE-001");
    }
    let composed = format!("{source}\n@hug.page('/')\ndef home(): return hug.form(convert)");
    let diagnostic = check(&composed).remove(0);
    assert_eq!(diagnostic.code, "HUG-FILE-002");
    assert_eq!(diagnostic.related.unwrap().line, 4);
    assert_eq!(
        hug_source::analyze_editor(&composed).diagnostics[0].code,
        diagnostic.code
    );
}
