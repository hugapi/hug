//! Editor navigation uses only the current source snapshot and the exact form binding.

use hug_source::{pages_in_workspace, symbols_from_text, LayoutNode};
use std::{collections::BTreeMap, path::Path};

const PAGE: &str = "import hug
from actions import save

@hug.page('/')
def home():
    return hug.form(save)
";

const ACTION: &str = r#"async def save(note: str):
    """Add a note."""
    raise NotImplementedError()
"#;

fn root(path: &str, text: &str, files: &BTreeMap<String, String>) -> LayoutNode {
    pages_in_workspace(Path::new(path), text, files)
        .unwrap()
        .remove(0)
        .root
}

#[test]
fn resolve_exact_sibling_then_find_the_placeholder_in_its_current_source() {
    let mut files = BTreeMap::from([
        (
            "site/actions.py".into(),
            format!("def other(): pass\n{ACTION}"),
        ),
        ("actions.py".into(), "def save(wrong): pass".into()),
        ("site/app.py".into(), "outdated text".into()),
    ]);
    let form = root("site/app.py", PAGE, &files);
    let path = form.form_source().unwrap();
    assert_eq!(path, "site/actions.py");
    assert_eq!(form.fields, ["note"]);
    let placeholder = |files: &BTreeMap<String, String>| {
        symbols_from_text(Path::new(path), &files[path])
            .unwrap()
            .into_iter()
            .find(|symbol| Some(&symbol.name) == form.target.as_ref())
            .unwrap()
            .placeholder_line
    };
    assert_eq!(placeholder(&files), Some(4));
    files.insert(path.into(), "def save(note: str): return note".into());
    assert_eq!(placeholder(&files), None);
    assert_eq!(root("site/app.py", PAGE, &files).form_source(), Some(path));
    let json = serde_json::to_string(&form).unwrap();
    assert!(!json.contains("actions.py") && !json.contains("form_source"));
}

#[test]
fn local_forms_keep_the_page_path_across_distinct_placements() {
    let page = format!(
        "import hug
{ACTION}
@hug.page('/')
def home():
    first = hug.form(save, key='first')
    return hug.column(first, hug.form(save, key='second'))
"
    );
    let tree = root("pages/notes.py", &page, &BTreeMap::new());
    assert_eq!(tree.kind, "column");
    assert_eq!(tree.form_source(), None);
    assert_eq!(tree.children.len(), 2);
    for form in &tree.children {
        assert_eq!(form.form_source(), Some("pages/notes.py"));
        assert_eq!(form.target.as_deref(), Some("save"));
    }
    assert!(!serde_json::to_string(&tree).unwrap().contains("notes.py"));
}

#[test]
fn never_offer_navigation_through_opaque_or_ambiguous_bindings() {
    let mut files = BTreeMap::from([("site/actions.py".into(), ACTION.into())]);
    for marker in [
        "site/actions/__init__.py",
        "site/actions.cpython-312-x86_64-linux-gnu.so",
        "site/Actions.pyd",
        "site/__init__.py",
    ] {
        files.insert(marker.into(), String::new());
        assert_eq!(
            root("site/app.py", PAGE, &files).form_source(),
            None,
            "{marker}"
        );
        files.remove(marker);
    }
    for app in [
        PAGE.replace("import save", "import save as save"),
        PAGE.replace("from actions", "from .actions"),
        PAGE.replace("hug.form(save)", "hug.form(choose())"),
        format!("{PAGE}\nsave = replacement"),
    ] {
        assert_eq!(
            root("site/app.py", &app, &files).form_source(),
            None,
            "{app}"
        );
    }
    for body in [
        "from elsewhere import save".to_owned(),
        format!("__all__ = []\n{ACTION}"),
        format!("@wrapper\n{ACTION}"),
        format!("{ACTION}\nsave = replacement"),
    ] {
        files.insert("site/actions.py".into(), body);
        assert_eq!(root("site/app.py", PAGE, &files).form_source(), None);
    }
}

#[test]
fn no_path_for_library_forms_tables_or_non_workspace_inputs() {
    let files = BTreeMap::new();
    let library = PAGE.replace(
        "from actions import save",
        "from calendar import isleap\nsave = hug.library.bind(isleap, year=int)",
    );
    let form = root("app.py", &library, &files);
    assert_eq!(form.library_target.as_deref(), Some("calendar.isleap"));
    assert_eq!(form.form_source(), None);
    let local = PAGE.replace("from actions import save", ACTION);
    for path in ["/private/app.py", "C:\\private\\app.py", "../outside.py"] {
        let form = root(path, &local, &files);
        assert_eq!(form.kind, "form");
        assert_eq!(form.form_source(), None, "{path}");
    }
    let table = PAGE
        .replace(
            "from actions import save",
            "def read(cursor=None, limit=20): pass",
        )
        .replace("hug.form(save)", "hug.table(read, columns=['note'])");
    let table = root("app.py", &table, &files);
    assert_eq!(table.kind, "table");
    assert_eq!(table.form_source(), None);
}
