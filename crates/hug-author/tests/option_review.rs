use hug_author::{set_form_success, set_table_options, Target, Workspace};

#[test]
fn record_container_is_not_a_focusable_field() {
    let source = r#"import hug
from dataclasses import dataclass

@dataclass
class Parcel:
    weight: int

def send(parcel: Parcel): pass

@hug.page("/")
def home():
    return hug.form(send)
"#;
    let files = Workspace::from([("app.py".into(), source.into())]);
    let edit = set_form_success(&files, "app.py", "home", &[], &[], Some("parcel"), None);
    assert!(edit.is_err());
    assert!(set_form_success(
        &files,
        "app.py",
        "home",
        &[],
        &["parcel".into()],
        None,
        None
    )
    .is_err());
}

#[test]
fn nested_guarded_edits_preserve_cross_links_and_refresh_spans() {
    let source = r#"import hug
from accounts import member

def save(title: str, note: str, *, _actor: str): pass
def recent(*, _actor: str): return []

@hug.page("/", provide={"_actor": member})
def home(*, _actor):
    left = hug.form(save, clear_on_success=("title",))
    right = hug.form(
        save,  # keep 🧰
        clear_on_success=(("note",)),
        focus_on_success=("note"),
    )
    items = hug.table(recent, columns=(("title"), "note"), refresh_on=right.success)
    other = hug.table(recent, columns=["note", "title"], refresh_on=left.success)
    return hug.row(hug.column(left, items, key="a"), hug.column(right, other, key="b"))
"#
    .replace('\n', "\r\n");
    let actor = Target {
        path: "accounts.py".into(),
        name: "member".into(),
    };
    let mut files = Workspace::from([
        ("app.py".into(), source.clone()),
        (
            actor.path.clone(),
            "def member(request) -> str: return verify(request)".into(),
        ),
    ]);
    let form = set_form_success(
        &files,
        "app.py",
        "home",
        &[1, 0],
        &["title".into(), "note".into()],
        Some("title"),
        Some(&actor),
    )
    .unwrap();
    files.extend(form.files);
    let table = set_table_options(
        &files,
        "app.py",
        "home",
        &[0, 1],
        &["note".into(), "title".into()],
        8,
        Some(9),
        Some(&actor),
    )
    .unwrap();
    let expected = source
        .replace(r#"("note",)"#, r#"["title", "note"]"#)
        .replace(
            r#"focus_on_success=("note")"#,
            r#"focus_on_success=("title")"#,
        )
        .replace(r#"(("title"), "note")"#, r#"(("note"), "title")"#)
        .replace(
            "refresh_on=right.success)",
            "refresh_on=right.success, page_size=8, refresh_every=9)",
        );
    assert_eq!(table.files["app.py"], expected);
    let control = &table.pages[0].root.children[0].children[1];
    let span = control.properties["refresh_on"].span;
    assert_eq!(&expected[span.start..span.end], "right.success");
    assert_eq!(control.binding.as_deref(), Some("items"));
    files.extend(table.files);
    files.insert(
        actor.path.clone(),
        "def retired(request) -> str: return 'no'".into(),
    );
    assert!(set_form_success(&files, "app.py", "home", &[1, 0], &[], None, Some(&actor)).is_err());
    assert!(set_table_options(
        &files,
        "app.py",
        "home",
        &[0, 1],
        &["note".into(), "title".into()],
        20,
        None,
        Some(&actor)
    )
    .is_err());
}

#[test]
fn explicit_empty_reset_stays_intact_and_focus_is_optional() {
    let source = r#"import hug
def save(message: str): pass
@hug.page("/")
def home():
    return hug.form(
        save,
        clear_on_success=(  # no reset
        ),
        focus_on_success="message",
    )
"#;
    let files = Workspace::from([("app.py".into(), source.into())]);
    let edit = set_form_success(&files, "app.py", "home", &[], &[], None, None).unwrap();
    let expected = source.replace("        focus_on_success=\"message\",\n", "");
    assert_eq!(edit.files["app.py"], expected);
    assert_eq!(edit.review.len(), 1);
    assert!(!edit.review[0].contains("none to none"));

    let source = source.replace("(  # no reset\n        )", "[]");
    let files = Workspace::from([("app.py".into(), source.clone())]);
    let edit = set_form_success(
        &files,
        "app.py",
        "home",
        &[],
        &["message".into()],
        None,
        None,
    )
    .unwrap();
    assert_eq!(
        edit.files["app.py"],
        source
            .replace("        focus_on_success=\"message\",\n", "")
            .replace("[]", "[\"message\"]")
    );
    let props = &edit.pages[0].root.properties;
    assert_eq!(props["clear_on_success"].value, "message");
    assert!(!props.contains_key("focus_on_success"));
}
