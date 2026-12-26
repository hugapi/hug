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

#[test]
fn unicode_and_quoted_paths_round_trip_without_extra_toml_keys() {
    let source = symbols_from_text(Path::new("café.py"), "def जोड़(a: int, b: int): ...").unwrap();
    let order = ["café.py:जोड़".to_owned()];
    let text = plan(&source, "", None, &order).unwrap();
    assert_eq!(preferences(&text).unwrap(), (None, order.to_vec()));
    assert!(plan(&source, "", None, &["bad.py:secret\"\n[other]".into()]).is_err());
    assert!(plan(&source, &"#".repeat(65_536), Some("stack"), &[]).is_err());
}

use hug_source::adaptive::settings::{
    explain, module_with_settings, package_scope, plan_scope, scope_preferences,
    scoped_with_settings,
};

const FILE: &str = "pkg/sub/ops.py";
const SETUP: &str = r#"[project]
layout = "grid"
order = ["tools.py:total", "pkg/sub/ops.py:d"]
[packages."pkg"]
layout = "sidebar"
order = ["pkg/sub/ops.py:c"]
[packages."pkg/sub"]
order = ["pkg/sub/ops.py:b"]
[modules."pkg/sub/ops.py"]
layout = "auto" # keep
order = ["pkg/sub/ops.py:a"]
"#;

fn nested() -> Vec<Symbol> {
    symbols_from_text(
        Path::new(FILE),
        "def a(): ...\ndef b(): ...\ndef c(): ...\ndef d(): ...\ndef added(): ...",
    )
    .unwrap()
}

#[test]
fn child_orders_pin_prefix_and_auto_can_be_reset_to_inherited_layout() {
    let mut source = tools();
    source.extend(nested());
    let model = scoped_with_settings(&source, SETUP, FILE).unwrap();
    assert_eq!(model.layout, "sidebar");
    assert_eq!(
        model
            .entries
            .iter()
            .map(|e| e.name.as_str())
            .collect::<Vec<_>>(),
        ["a", "b", "c", "d", "added"]
    );
    let origins = explain(&source, SETUP, FILE).unwrap();
    assert_eq!(origins.layout.as_deref(), Some(FILE));
    assert_eq!(origins.order, ["project", "pkg", "pkg/sub", FILE]);
    assert_eq!(
        scope_preferences(SETUP, FILE).unwrap().0.as_deref(),
        Some("auto")
    );
    let reset = plan_scope(&source, SETUP, FILE, None, &[]).unwrap();
    assert!(reset.contains("# keep"));
    assert_eq!(scope_preferences(&reset, FILE).unwrap(), (None, vec![]));
    assert_eq!(
        explain(&source, &reset, FILE).unwrap().layout.as_deref(),
        Some("pkg")
    );
    let model = scoped_with_settings(&source, &reset, FILE).unwrap();
    assert_eq!(
        model
            .entries
            .iter()
            .map(|e| e.name.as_str())
            .collect::<Vec<_>>(),
        ["b", "c", "d", "a", "added"]
    );
}

#[test]
fn explicit_file_skips_stale_siblings_but_never_stale_selected_names() {
    let source = nested();
    assert!(scoped_with_settings(&source, SETUP, FILE).is_err());
    assert!(module_with_settings(&source, SETUP, FILE).is_ok());
    assert!(
        module_with_settings(&source, &SETUP.replace("ops.py:d", "ops.py:gone"), FILE).is_err()
    );
    assert!(module_with_settings(&source, SETUP, "pkg").is_err());
}

#[test]
fn new_package_and_module_settings_remain_separate_and_reject_out_of_scope_entries() {
    let source = tools();
    let package = plan_scope(&source, "", "nested", Some("stack"), &[]).unwrap();
    let module = plan_scope(
        &source,
        &package,
        "nested/tools.py",
        Some("auto"),
        &["nested/tools.py:later".into()],
    )
    .unwrap();
    assert!(module
        .starts_with("[packages.\"nested\"]\nlayout = \"stack\"\n[modules.\"nested/tools.py\"]"));
    assert_eq!(
        scoped_with_settings(&source, &module, "nested/tools.py")
            .unwrap()
            .layout,
        "grid"
    );
    assert_eq!(
        scoped_with_settings(&source, &module, "nested")
            .unwrap()
            .layout,
        "stack"
    );
    assert_eq!(
        scoped_with_settings(&source, &module, "tools.py")
            .unwrap()
            .layout,
        "single"
    );
    for bad in [
        "nested/",
        "nested/..",
        "/root",
        "nest",
        "./nested",
        "nested\\tools.py",
        "nested/no.py",
    ] {
        assert!(plan_scope(&source, &module, bad, Some("stack"), &[]).is_err());
    }
    assert!(plan_scope(&source, &module, "nested", None, &["tools.py:total".into()]).is_err());
    assert!(plan_scope(
        &source,
        &module,
        "nested/tools.py",
        None,
        &["tools.py:total".into()]
    )
    .is_err());
}

#[test]
fn precomputed_model_matches_the_symbol_projection_and_origins() {
    use hug_source::adaptive::{project, settings::resolve_model};
    let source = nested();
    let model = project(&source);
    assert!(resolve_model(model.clone(), SETUP, FILE, false).is_err());
    assert!(resolve_model(model.clone(), SETUP, "project", true).is_err());
    let (resolved, origin) = resolve_model(model, SETUP, FILE, true).unwrap();
    let expected = module_with_settings(&source, SETUP, FILE).unwrap();
    assert_eq!(
        serde_json::to_value(resolved).unwrap(),
        serde_json::to_value(expected).unwrap()
    );
    assert_eq!(origin.layout.as_deref(), Some(FILE));
    assert_eq!(origin.order, ["project", "pkg", "pkg/sub", FILE]);
}

#[test]
fn reserved_directory_names_keep_package_settings_distinct_from_root_and_modules() {
    let file = "project/archive.py/tools.py";
    let mut source = tools();
    let module = symbols_from_text(Path::new(file), "def a(): ...\ndef b(): ...").unwrap();
    source.extend(module.clone());
    assert_eq!(package_scope("nested/project"), "nested/project");
    let parent = package_scope("project");
    let child = package_scope("project/archive.py");
    assert_eq!(parent, "project:");
    assert_eq!(child, "project/archive.py:");

    let root = "[project]\nlayout = \"grid\" # root\n";
    let order = [format!("{file}:b")];
    let text = plan_scope(&source, root, &parent, Some("sidebar"), &order).unwrap();
    assert_eq!(
        text,
        format!("{root}[packages.\"project\"]\nlayout = \"sidebar\"\norder = [\"{file}:b\"]\n")
    );
    assert_eq!(preferences(&text).unwrap(), (Some("grid".into()), vec![]));
    let inherited = module_with_settings(&module, &text, file).unwrap();
    assert_eq!(inherited.layout, "sidebar");
    assert_eq!(inherited.entries[0].name, "b");
    assert_eq!(
        scoped_with_settings(&source, &text, &parent)
            .unwrap()
            .entries
            .len(),
        2
    );
    assert!(plan_scope(&source, &text, &parent, None, &["tools.py:total".into()]).is_err());

    let text = plan_scope(&source, &text, &child, Some("stack"), &[]).unwrap();
    assert!(text.contains("[packages.\"project/archive.py\"]"));
    let origins = explain(&source, &text, file).unwrap();
    assert_eq!(origins.layout.as_deref(), Some(child.as_str()));
    assert_eq!(origins.order, [parent]);
    let reset = plan_scope(&source, &text, &child, None, &[]).unwrap();
    assert_eq!(
        module_with_settings(&module, &reset, file).unwrap().layout,
        "sidebar"
    );
    assert!(reset.starts_with(root));
    for invalid in [
        "nested:",
        "project::",
        "project:/archive.py",
        "a:b.py:",
        "../a.py:",
    ] {
        assert!(scope_preferences(&text, invalid).is_err(), "{invalid}");
    }
}
