use hug_source::{
    adaptive::settings::{plan, preferences, project_with_settings},
    symbols_from_text, Symbol,
};
use std::path::Path;

fn tools() -> Vec<Symbol> {
    let mut source = symbols_from_text(
        Path::new("tools.py"),
        "def total(x: int): ...\ndef unknown(x): ...\ndef _hidden(): ...",
    )
    .unwrap();
    source.extend(
        symbols_from_text(
            &Path::new("nested").join("tools.py"),
            "def total(x: int): ...\ndef later(): ...",
        )
        .unwrap(),
    );
    source
}

#[test]
fn reviewed_prefix_resolves_by_file_and_unlisted_tools_stay_in_source_order() {
    let source = tools();
    let order = ["nested/tools.py:total".into()];
    let text = plan(&source, "", Some("sidebar"), &order).unwrap();
    assert_eq!(
        text,
        "[project]\nlayout = \"sidebar\"\norder = [\"nested/tools.py:total\"]\n"
    );
    assert_eq!(
        preferences(&text).unwrap(),
        (Some("sidebar".into()), order.to_vec())
    );
    let model = project_with_settings(&source, &text).unwrap();
    assert_eq!(model.layout, "sidebar");
    assert_eq!(model.entries[0].path, source[2].path);
    assert_eq!(model.entries[1].path, source[0].path);
    assert!(!model.entries[2].eligible);
    assert_eq!(model.entries[3].name, "later");
    assert_eq!(plan(&source, &text, Some("sidebar"), &order).unwrap(), text);
    let reset = plan(&source, &text, None, &[]).unwrap();
    assert_eq!(preferences(&reset).unwrap(), (None, vec![]));
    let auto = project_with_settings(&source, &reset).unwrap();
    assert_eq!(auto.layout, "grid");
    assert_eq!(auto.entries[0].path, source[0].path);
    assert_eq!(plan(&source, "", None, &[]).unwrap(), "");
}

#[test]
fn stale_private_unsupported_duplicate_and_malformed_orders_never_select_tools() {
    let source = tools();
    for item in [
        "../tools.py:total",
        "tools.py:_hidden",
        "tools.py:unknown",
        "missing.py:canary",
        "nested\\tools.py:total",
        "tools.py:total",
    ] {
        let err = plan(
            &source,
            "",
            Some("auto"),
            &["tools.py:total".into(), item.into()],
        )
        .unwrap_err();
        assert!(err.contains("item 2"), "{err}");
        assert!(!err.contains(item));
    }
    let stale = "[project]\norder=['removed.py:canary'] # retain\n";
    assert!(project_with_settings(&source, stale).is_err());
    assert_eq!(
        plan(&source, stale, None, &[]).unwrap(),
        "[project]\norder=[] # retain\n"
    );
    for text in [
        "[project]\nlayout='single'",
        "[project]\norder='canary'",
        "[project]\npermit=true",
        "[project]\nlayout='auto'\nlayout='grid'",
        "[project",
        "[project]\norder=['tools.py:_secret']",
    ] {
        let err = preferences(text).unwrap_err();
        assert!(!err.contains("canary"));
    }
    assert!(plan(&source, "", Some("rows"), &[]).is_err());
}

#[test]
fn preserve_header_comments_line_endings_and_unrelated_tables_exactly() {
    let source = tools();
    let text =
        "# title\r\n[project] # keep\r\nlayout   = 'stack' # old\r\n[other]\r\norder = ['x']";
    let output = plan(&source, text, Some("grid"), &["tools.py:total".into()]).unwrap();
    assert_eq!(output, "# title\r\n[project] # keep\r\norder = [\"tools.py:total\"]\r\nlayout   = \"grid\" # old\r\n[other]\r\norder = ['x']");
    assert_eq!(
        plan(&source, "[other]\nn=2", Some("grid"), &[]).unwrap(),
        "[other]\nn=2\n[project]\nlayout = \"grid\"\n"
    );
    assert_eq!(
        plan(&source, "[project] # note", Some("stack"), &[]).unwrap(),
        "[project] # note\nlayout = \"stack\"\n"
    );
}

#[test]
fn refuse_lossy_changes_and_keep_untouched_multiline_arrays() {
    let source = tools();
    let text = "[project]\norder = [\n  'tools.py:total', # pinned\n]\n";
    assert!(plan(&source, text, None, &[]).is_err());
    let output = plan(&source, text, Some("sidebar"), &["tools.py:total".into()]).unwrap();
    assert!(output.ends_with(text.strip_prefix("[project]\n").unwrap()));
    for unusual in ["project={layout='stack'}", "project.layout='stack'"] {
        assert!(plan(&source, unusual, Some("grid"), &["tools.py:total".into()]).is_err());
    }
}
