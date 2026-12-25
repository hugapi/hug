//! Adversarial in-memory source only. A page-shaped expression is not
//! sufficient evidence that Hug owns the surrounding layout or its spans.
use hug_source::{pages_from_text, LayoutNode, PageLayout};
use std::path::Path;

fn read(text: &str) -> Result<Vec<PageLayout>, String> {
    pages_from_text(Path::new("app.py"), text)
}

fn assert_opaque(node: &LayoutNode) {
    assert_eq!(node.kind, "opaque", "{node:?}");
    assert!(node.properties.is_empty() && node.children.is_empty());
    assert!(node.arguments.is_none() && node.reference.is_none());
    assert!(node.target.is_none() && node.binding.is_none() && node.fields.is_empty());
}

fn read_only(text: &str) {
    // Unsupported input may also be rejected or omitted from the page list.
    if let Ok(pages) = read(text) {
        for page in pages {
            assert_opaque(&page.root);
        }
    }
}

#[test]
fn shadowed_hug_cannot_supply_layout_properties() {
    for prefix in [
        "import other as hug",
        "from custom import hug",
        "import hug\nhug = custom",
        "import hug\nif experimental:\n    hug = custom",
        "import hug\nexperimental and (hug := custom)",
        "import hug\nhug.heading = custom",
        "import hug\nsetattr(hug, 'heading', custom)",
        "import hug\nimport builtins\nbuiltins.delattr(hug, 'heading')",
        "import hug\ndef install():\n    hug.heading = custom\ninstall()",
        "import hug\nexec(custom_source)",
        "import hug\nfrom custom import *",
    ] {
        read_only(&format!(
            "{prefix}\n@hug.page('/')\ndef home(): return hug.heading('Public')"
        ));
    }
}

#[test]
fn ambiguous_page_options_do_not_expose_a_body_for_builtin_layout_edits() {
    for route in [
        "hug.page('/', **options)",
        "hug.page('/', template='detail.html')",
        "hug.page('/', provide={'_actor': resolve})",
        "hug.page('/', path='/other')",
    ] {
        read_only(&format!(
            "import hug\n@{route}\ndef home(): return hug.text('Page copy')"
        ));
    }
}

#[test]
fn conditional_target_replacement_invalidates_its_form_identity() {
    for replace in [
        "if experimental:\n    submit = other",
        "enabled = experimental and (submit := other)",
        "def swap():\n    global submit\n    submit = other\nswap()",
    ] {
        read_only(&format!(
            r#"import hug
def submit(title: str): pass
{replace}
@hug.page("/")
def home():
    return hug.form(submit, button="Save")
"#,
        ));
    }
}

#[test]
fn a_dynamic_sibling_can_rebind_a_later_literal_reference() {
    read_only(
        r#"import hug
def submit(title: str): pass
@hug.page("/")
def home():
    return hug.column(
        label(submit := alternate),
        hug.form(submit, button="Save"),
    )
"#,
    );
}

#[test]
fn unrelated_handler_state_does_not_hide_literal_form_properties() {
    let text = r#"import hug
calls = 0
def submit(title: str):
    global calls
    calls += 1
    if clean := title.strip():
        return clean
@hug.page(path="/")
def home():
    return hug.form(submit, button="Save")
"#;
    let page = read(text).unwrap().remove(0);
    assert_eq!(page.root.target.as_deref(), Some("submit"));
    assert_eq!(page.root.properties["button"].value, "Save");
}

#[test]
fn one_form_definition_cannot_supply_two_independently_editable_buttons() {
    let text = r#"import hug
def submit(title: str): pass
@hug.page("/")
def home():
    draft = hug.form(submit, key="draft", button="Save")
    return hug.column(hug.row(draft, key="left"), hug.row(draft, key="right"))
"#;
    read_only(text);

    // Repeating a handler with two explicit bindings is a different case.
    let distinct = r#"import hug
def submit(title: str): pass
@hug.page("/")
def home():
    return hug.column(
        hug.form(submit, key="left", button="Save"),
        hug.form(submit, key="right", button="Save"),
    )
"#;
    let page = read(distinct).unwrap().remove(0);
    let [left, right] = page.root.children.as_slice() else {
        panic!("expected two independently authored controls")
    };
    let first = left.properties["button"].span;
    let second = right.properties["button"].span;
    assert!(first.end <= second.start);
    assert_eq!(&distinct[first.start..first.end], r#""Save""#);
    assert_eq!(&distinct[second.start..second.end], r#""Save""#);
}

#[test]
fn unsupported_subtrees_do_not_leak_properties_from_protected_descendants() {
    let text = r#"import hug
def submit(title: str): pass
@hug.page("/")
def home():
    return hug.column(
        hug.heading("Public"),
        guard(hug.form(submit, button="Private"), actor),
        hug.heading("Priv" "ate"),
        hug.text(f"Private {actor}"),
    )
"#;
    let page = read(text).unwrap().remove(0);
    let [heading, rest @ ..] = page.root.children.as_slice() else {
        panic!("expected the literal heading")
    };
    assert_eq!(heading.properties["text"].value, "Public");
    assert_eq!(rest.len(), 3);
    for child in rest {
        assert_opaque(child);
    }
    assert!(!serde_json::to_string(&page).unwrap().contains("Private"));
}

#[test]
fn byte_spans_require_unambiguous_decoding() {
    for prefix in [
        "\u{feff}",
        "# coding: latin-1\n",
        "#!/usr/bin/python\n# coding note, coding: latin-1\n",
    ] {
        let text =
            format!("{prefix}import hug\n@hug.page('/')\ndef home(): return hug.text('café')");
        assert!(read(&text).is_err(), "accepted {prefix:?}");
    }
}

#[test]
fn old_mac_line_endings_must_not_silently_point_to_line_one() {
    let text = "import hug\r@hug.page('/')\rdef home(): return hug.text('café')\r";
    if let Ok(pages) = read(text) {
        let page = &pages[0];
        assert_eq!(page.line, 3);
        let span = page.root.properties["text"].span;
        assert_eq!(&text[span.start..span.end], "'café'");
    }
}
