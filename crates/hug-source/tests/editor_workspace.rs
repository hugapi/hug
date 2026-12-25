//! A reset's literal lives in the page. Its field indices live in the
//! analysis of exactly one document from the same in-memory snapshot.
use hug_source::{analyze_editor, analyze_editor_workspace, EditorAnalysis};
use std::{collections::BTreeMap, path::Path};

const APP: &str = "from actions import save as submit\nhug.form(submit, focus_on_success='text')";
const ACTIONS: &str = "def save(email, _token, text='default-canary'): pass";

fn analyze<'a>(app: &'a str, actions: &str) -> EditorAnalysis<'a> {
    analyze_editor_workspace(
        Path::new("board.py"),
        app,
        &BTreeMap::from([("actions.py", actions)]),
    )
}

#[test]
fn aliases_and_local_declarations_address_their_own_normalized_documents() {
    let app = concat!(
        "from actions import save as submit\r\n",
        "def local(title): pass\r\n",
        "hug.form(local, focus_on_success='title')\r\n",
        "hug.form(submit, clear_on_success=['text', ''], focus_on_success='text')"
    );
    let actions = format!(
        "raise RuntimeError('never execute')\r\ndef before(𐐀): pass\r\n{ACTIONS}\r\ndef after(other): pass"
    );
    let page = analyze(app, &actions);
    let sibling = analyze_editor(&actions);
    assert_eq!(page.fields.len(), 1);
    let [local, clear, empty, focus] = page.reset_targets.as_slice() else {
        panic!("{:?}", page.diagnostics);
    };
    assert!(local.sibling.is_none());
    assert_eq!(page.fields[local.selected.unwrap()].name, "title");
    assert_eq!(local.fields, 0..1);
    assert_eq!(clear.group, empty.group);
    assert_ne!(clear.group, focus.group);
    assert_eq!(empty.selected, None);
    assert_eq!(&page.text[empty.span.clone()], "");
    for target in [clear, empty, focus] {
        assert_eq!(target.sibling.as_deref(), Some("actions.py"));
        let candidates: Vec<_> = sibling.fields[target.fields.clone()]
            .iter()
            .map(|f| &sibling.text[f.span.clone()])
            .collect();
        assert_eq!(candidates, ["email", "text"]);
    }
    for target in [clear, focus] {
        assert_eq!(&page.text[target.span.clone()], "text");
        assert_eq!(sibling.fields[target.selected.unwrap()].name, "text");
    }
}

#[test]
fn replacing_or_closing_a_buffer_never_falls_back_to_saved_sources() {
    let tmp = tempfile::tempdir().unwrap();
    let path = tmp.path().join("board.py");
    std::fs::write(tmp.path().join("actions.py"), ACTIONS).unwrap();
    std::fs::write(&path, "invalid syntax!").unwrap();
    for files in [
        BTreeMap::new(),
        BTreeMap::from([("actions.py", "def save(")]),
        BTreeMap::from([("elsewhere/actions.py", ACTIONS)]),
        BTreeMap::from([("__init__.py", ""), ("actions.py", ACTIONS)]),
    ] {
        let page = analyze_editor_workspace(&path, APP, &files);
        assert!(page.reset_targets.is_empty());
        assert_eq!(page.diagnostics[0].code, "HUG-FORM-002");
    }
    std::fs::write(tmp.path().join("__init__.py"), "").unwrap();
    let files = BTreeMap::from([("actions.py", "def save(message): pass")]);
    let page = analyze_editor_workspace(&path, APP, &files);
    assert_eq!(page.diagnostics[0].code, "HUG-FORM-001");
    assert!(page.diagnostics[0].correction.contains("message"));
    assert_eq!(page.reset_targets[0].selected, None);
    assert_eq!(page.reset_targets[0].fields, 0..1);
    assert!(analyze_editor(APP).reset_targets.is_empty());
}

#[test]
fn private_fields_and_values_are_never_part_of_a_correction_or_link() {
    let app = APP.replace("'text'", "'_token'");
    let page = analyze(&app, ACTIONS);
    assert!(page.reset_targets.is_empty());
    assert_eq!(page.diagnostics[0].code, "HUG-FORM-001");
    let report = serde_json::to_string(&page.diagnostics).unwrap();
    assert!(!report.contains("_token"));
    assert!(!report.contains("default-canary"));
    assert!(report.contains("email"));
    assert!(report.contains("text"));
}

#[test]
fn indirect_hidden_and_ambiguous_targets_have_no_public_field_evidence() {
    for sibling in [
        "__all__ = []\ndef save(text): pass",
        "__all__ = dynamic\ndef save(text): pass",
        "def save(text): pass\ndef save(other): pass",
        "def save(text): pass\nif flag: save = other",
        "@wrap\ndef save(text): pass",
        "def save(text, **options): pass",
        "from other import save",
        "def save(text): pass\nalias = save\nalias.__code__ = custom",
        "def save(text): pass\nbuiltins.setattr(save, '__code__', replacement)",
    ] {
        let page = analyze(APP, sibling);
        assert!(page.reset_targets.is_empty(), "{sibling}");
        assert_eq!(page.diagnostics[0].code, "HUG-FORM-002", "{sibling}");
    }
    for app in [
        APP.replace("import save", "import _save"),
        APP.replace("from actions", "from .actions"),
        APP.replace("from actions", "from pkg.actions"),
        APP.replace("from actions", "from board"),
        format!("{APP}\nfrom other import submit"),
        format!("{APP}\nfrom other import *"),
        format!("{APP}\nsubmit = replacement"),
        format!("{APP}\nalias = submit\nalias.__code__ = replacement"),
    ] {
        let both = format!("{ACTIONS}\ndef _save(text): pass");
        let files = BTreeMap::from([("actions.py", both.as_str()), ("board.py", ACTIONS)]);
        let page = analyze_editor_workspace(Path::new("board.py"), &app, &files);
        assert!(page.reset_targets.is_empty(), "{app}");
        assert_eq!(page.diagnostics[0].code, "HUG-FORM-002", "{app}");
    }
}

#[test]
fn dependencies_include_missing_direct_readers_but_no_unrelated_imports() {
    let page = concat!(
        "from actions import save as submit, other\n",
        "from reports import recent as rows\n",
        "from package.nested import deep\n",
        "from unrelated import helper\n",
        "hug.form(submit, focus_on_success='text')\n",
        "hug.form(other, clear_on_success=['text'])\n",
        "hug.table(rows, columns=['title'], filters=['category'])\n",
        "hug.form(deep, focus_on_success='title')\n",
        "hug.form(helper)\n",
    );
    for files in [
        BTreeMap::new(),
        BTreeMap::from([("actions.py", ACTIONS), ("reports.py", "broken !!!")]),
    ] {
        let analysis = analyze_editor_workspace(Path::new("board.py"), page, &files);
        assert_eq!(
            analysis.dependencies.into_iter().collect::<Vec<_>>(),
            ["actions.py", "reports.py"]
        );
    }
    assert!(analyze_editor(page).dependencies.is_empty());
}

#[test]
fn dynamic_bindings_never_offer_fields_or_links() {
    for change in [
        "exec(code)",
        "setattr(save, 'name', value)",
        "globals().update(values)",
    ] {
        let app = format!("{APP}\n{change}");
        let sibling = format!("{ACTIONS}\n{change}");
        let local = format!("{ACTIONS}\n{change}\nhug.form(save, focus_on_success='text')");
        for page in [
            analyze(&app, ACTIONS),
            analyze(APP, &sibling),
            analyze_editor(&local),
        ] {
            assert!(page.reset_targets.is_empty());
            assert_eq!(page.diagnostics[0].code, "HUG-FORM-002");
            assert!(!page.diagnostics[0].correction.contains("email"));
        }
    }
}

#[test]
fn repeated_aliases_keep_full_completion_indices_and_bounded_corrections() {
    let fields = (0..500)
        .map(|i| format!("field_{i}"))
        .collect::<Vec<_>>()
        .join(", ");
    let actions = format!("def save({fields}): pass");
    let app = concat!(
        "from actions import save as first, save as second\n",
        "hug.form(first, clear_on_success=['stale', 'field_499'])\n",
        "hug.form(second, clear_on_success=['stale', 'field_499'])"
    );
    let page = analyze(app, &actions);
    assert_eq!(page.reset_targets.len(), 4);
    for pair in page.reset_targets.as_chunks::<2>().0 {
        assert_eq!(pair[0].fields, 0..500);
        assert_eq!(pair[1].selected, Some(499));
    }
    assert_eq!(page.diagnostics.len(), 2);
    for d in page.diagnostics {
        assert!(d.correction.len() < 300);
        assert!(d.correction.contains("field_0"));
        assert!(!d.correction.contains("field_499"));
    }
}
