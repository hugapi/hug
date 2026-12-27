//! A literal property belongs to one control only when all its uses are known.
use hug_source::{pages_from_text, LayoutNode};
use std::path::Path;

fn root(setup: &str, body: &str) -> LayoutNode {
    let source = format!(
        r#"import hug
def save(title: str, _internal: int = 1): pass
def recent(): return []
{setup}
@hug.page("/")
def home():
    {body}
"#
    );
    pages_from_text(Path::new("board.py"), &source)
        .unwrap()
        .remove(0)
        .root
}

#[test]
fn opaque_uses_prevent_independent_edits_of_the_same_control() {
    for child in [
        "guarded(draft)",
        "draft if allowed() else fallback()",
        "hug.row(*[draft])",
        "hug.text(draft.button)",
        "hug.row(hug.column(wrap(**{'child': draft})))",
    ] {
        let page = root(
            "",
            &format!(
                "draft = hug.form(save, button='Save')\n    return hug.column(draft, {child})"
            ),
        );
        assert_eq!(page.kind, "opaque", "{child}");
        assert!(!serde_json::to_string(&page).unwrap().contains("Save"));
    }
}

#[test]
fn direct_alias_mutations_make_the_literal_component_uncertain() {
    for setup in [
        "ui = hug\nsetattr(ui, 'heading', replacement)",
        "import hug as ui\ndef install(): ui.heading = replacement\ninstall()",
        "ui = hug\nwidgets = ui\ndef install(): widgets.heading = replacement\ninstall()",
        "def install():\n    ui = hug\n    ui.heading = replacement\ninstall()",
        "action = save\nsetattr(action, '__signature__', custom)",
    ] {
        let page = root(
            setup,
            "return hug.column(hug.heading('Home'), hug.form(save))",
        );
        assert_eq!(page.kind, "opaque", "{setup}");
    }
}

#[test]
fn an_alias_in_a_different_function_does_not_own_unrelated_objects() {
    let page = root(
        "def describe():\n    ui = hug\n    return ui\ndef configure(ui): ui.heading = 'Home'",
        "return hug.heading('Welcome')",
    );
    assert_eq!(page.properties["text"].value, "Welcome");
}

#[test]
fn independent_unknown_children_leave_the_known_form_and_success_link_intact() {
    let page = root(
        "ui = hug",
        r#"draft = hug.form(save, button="Save", clear_on_success=["title"])
    return hug.column(
        draft,
        ui.heading("Unresolved alias"),
        hug.row(*widgets),
        hug.text("Conditional") if enabled else fallback(),
        hug.table(recent, columns=["contact._email"]),
        hug.form(save, key="dynamic", button="Unknown", destructive=policy()),
        hug.form(save, key="remove", button="Remove", destructive=True),
        hug.table(recent, columns=["title"], refresh_on=draft.success),
    )"#,
    );
    assert_eq!(page.kind, "column");
    let [form, unknown @ .., removal, table] = page.children.as_slice() else {
        panic!("expected separate children")
    };
    assert_eq!(form.fields, ["title"]);
    assert_eq!(form.properties["clear_on_success"].value, "title");
    assert_eq!(table.fields, ["title"]);
    assert_eq!(table.properties["refresh_on"].value, "draft.success");
    assert_eq!(removal.kind, "form");
    assert_eq!(removal.properties["destructive"].value, "true");
    assert_eq!(unknown.len(), 5);
    for child in unknown {
        assert_eq!(child.kind, "opaque");
        assert!(child.properties.is_empty() && child.fields.is_empty());
    }
}
