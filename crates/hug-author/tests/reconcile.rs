use hug_author::{reconcile, ImpactKind::*, Workspace};

fn local(parameters: &str) -> Workspace {
    Workspace::from([(
        "app.py".into(),
        format!(
            r#"from typing import Literal
import hug
def submit({parameters}):
    """never echo this"""
    raise RuntimeError("never call")
@hug.page("/")
def home():
    return hug.form(submit, clear_on_success=["text"], focus_on_success="text")
"#
        ),
    )])
}

#[test]
fn reports_removal_and_both_stale_properties_without_guessing_a_rename() {
    let before = local("text: str, urgent: bool = False");
    let after = local("body: str, urgent: bool, tags: list[str] | None = None");
    let old = before.clone();
    let new = after.clone();
    let report = reconcile(&before, &after);
    assert_eq!(before, old);
    assert_eq!(after, new);
    let changes = |field: &str| {
        report
            .impacts
            .iter()
            .filter(|i| i.input.as_deref() == Some(field))
            .map(|i| i.kind)
            .collect::<Vec<_>>()
    };
    assert_eq!(changes("text"), [Removed, StaleClear, StaleFocus]);
    assert_eq!(changes("body"), [Added { required: true }]);
    assert_eq!(changes("tags"), [Added { required: false }]);
    assert_eq!(
        changes("urgent"),
        [
            BecameRequired,
            ControlChanged {
                before: "checkbox",
                after: "select"
            }
        ]
    );
    assert!(report.impacts.iter().all(|i| i.path == "app.py"
        && i.page.as_deref() == Some("home")
        && i.function.as_deref() == Some("submit")));
}

#[test]
fn report_excludes_values_and_unrelated_functions() {
    let old = local("price: int, text: Literal['private-canary','two'], _private: str = 'canary'");
    let new = local(
        "price: float, text: Literal['three','secret-value'] = 'three', _private: str = 'canary'",
    );
    let report = reconcile(&old, &new);
    let kinds = report.impacts.iter().map(|i| i.kind).collect::<Vec<_>>();
    assert_eq!(kinds, [TypeChanged, BecameOptional, ChoicesChanged]);
    let encoded = serde_json::to_string(&report).unwrap();
    for value in [
        "canary",
        "two",
        "three",
        "secret-value",
        "_private",
        "never echo",
        "never call",
    ] {
        assert!(!encoded.contains(value), "{value}");
    }
    assert!(reconcile(&old, &old).impacts.is_empty());
}

fn imported() -> Workspace {
    Workspace::from([
        ("app.py".into(),"import hug\nfrom board import create_post\n@hug.page('/')\ndef home():\n    composer = hug.form(create_post, clear_on_success=['email','text'], focus_on_success='text')\n    return hug.column(composer)\n".into()),
        ("board.py".into(),"def create_post(email: str, text: str): pass".into()),
        ("unrelated.py".into(),"def create_post(email: str, text: str): pass".into())
    ])
}

#[test]
fn resolves_the_selected_sibling_only() {
    let old = imported();
    let mut new = old.clone();
    new.insert("unrelated.py".into(), "def create_post(x:str): pass".into());
    assert!(reconcile(&old, &new).impacts.is_empty());
    new.insert("board.py".into(), "def create_post(text: str): pass".into());
    let changes = reconcile(&old, &new);
    assert_eq!(
        changes.impacts.iter().map(|i| i.kind).collect::<Vec<_>>(),
        [Removed, StaleClear]
    );
    assert!(changes
        .impacts
        .iter()
        .all(|i| i.input.as_deref() == Some("email") && i.path == "app.py"));
}

#[test]
fn concurrent_changes_and_unresolved_references_are_manual_review() {
    let before = imported();
    for conflict in ["board/__init__.py", "BOARD.py", "__init__.py"] {
        let mut after = before.clone();
        after.insert(conflict.into(), String::new());
        assert_eq!(reconcile(&before, &after).impacts[0].kind, Review);
    }
    for candidate in [
        "def create_post(: private_canary",
        "def create_post(text:str): pass\ndef create_post(other:str): pass",
        "def other(): pass",
        "def create_post(text:str): pass\nif flag: create_post = wrapped",
    ] {
        let mut after = before.clone();
        after.insert("board.py".into(), candidate.into());
        let changes = reconcile(&before, &after);
        assert_eq!(changes.impacts.len(), 1);
        assert_eq!(changes.impacts[0].kind, Review);
        assert!(!serde_json::to_string(&changes)
            .unwrap()
            .contains("private_canary"));
    }
    let mut after = before.clone();
    after.insert("app.py".into(), before["app.py"].replace("text", "message"));
    after.insert(
        "board.py".into(),
        before["board.py"].replace("text", "message"),
    );
    assert_eq!(reconcile(&before, &after).impacts[0].kind, Review);
    let mut unknown = before.clone();
    unknown.remove("board.py");
    assert_eq!(reconcile(&unknown, &before).impacts[0].kind, Review);
}

#[test]
fn board_signature_change_lists_each_reset_and_focus_decision() {
    let source = include_str!("../../../examples/board/board.py");
    let before = Workspace::from([("board.py".into(), source.into())]);
    let after = Workspace::from([(
        "board.py".into(),
        source
            .replace("text: Annotated", "body: Annotated")
            .replace("Post(email, text,", "Post(email, body,"),
    )]);
    let value = serde_json::to_value(reconcile(&before, &after)).unwrap();
    let items = value["impacts"].as_array().unwrap();
    assert_eq!(items.len(), 4, "{value}");
    assert_eq!(items[0]["kind"], "added");
    assert_eq!(items[0]["required"], true);
    assert_eq!(items[1]["kind"], "removed");
    assert_eq!(items[2]["kind"], "stale_clear");
    assert_eq!(items[3]["kind"], "stale_focus");
}
