//! Whole-page edits must preserve the actual binding, even after a sibling changed.
use hug_author::{
    duplicate_page, plan_with_actor, remove_page, rename_page, Component, Intent, Target, Workspace,
};
use hug_source::pages_with_actor_in_workspace;
use std::path::Path;

const APP: &str = r#"import hug
from auth import member
from tasks import save, recent

@hug.page("/")
def home():
    return hug.text("Home")

@hug.page(path="/drafts", title="My drafts", provide={"_actor": member})
def drafts(*, _actor):
    editor = hug.form(save)
    return hug.column(editor, hug.table(recent, columns=["text"], refresh_on=editor.success))
"#;
const PROVIDER: &str = "def member(request): return verify(request)\n";
const TASKS: &str =
    "def save(text: str, *, _actor: str): pass\ndef recent(*, _actor: str): return []\n";

fn workspace() -> Workspace {
    Workspace::from([
        ("app.py".into(), APP.into()),
        ("auth.py".into(), PROVIDER.into()),
        ("tasks.py".into(), TASKS.into()),
    ])
}

fn refuse(files: &Workspace) {
    assert!(
        duplicate_page(files, "app.py", "drafts", "copy", "/copy").is_err(),
        "{files:?}"
    );
    assert!(remove_page(files, "app.py", "drafts").is_err(), "{files:?}");
    assert!(
        rename_page(files, "app.py", "drafts", "history").is_err(),
        "{files:?}"
    );
}

#[test]
fn handwritten_spelling_stays_intact_and_does_not_relax_generation() {
    let files = workspace();
    assert!(
        pages_with_actor_in_workspace(Path::new("app.py"), APP, &files)
            .unwrap()
            .is_empty()
    );
    let copy = duplicate_page(&files, "app.py", "drafts", "copy", "/copy").unwrap();
    assert!(copy.files["app.py"]
        .contains(r#"path="/copy", title="My drafts", provide={"_actor": member}"#));
    assert_eq!(copy.pages.last().unwrap().root.kind, "opaque");
    let removed = remove_page(&files, "app.py", "drafts").unwrap();
    assert!(removed.files["app.py"].contains("from auth import member"));
    let renamed = rename_page(&files, "app.py", "drafts", "history").unwrap();
    assert_eq!(
        renamed.files["app.py"],
        APP.replace("def drafts", "def history")
    );
}

#[test]
fn arbitrary_decorator_expressions_are_not_copied_or_deleted() {
    for expression in [
        "title=record_access()",
        "title=f'{audit()}'",
        "title=label",
        "template=template()",
    ] {
        let mut files = workspace();
        files.insert(
            "app.py".into(),
            APP.replace(r#"title="My drafts""#, expression),
        );
        refuse(&files);
    }
}

#[test]
fn guarded_edits_recheck_the_current_provider_and_reader() {
    for (path, source) in [
        ("auth.py", String::new()),
        ("auth.py", format!("{PROVIDER}member = another")),
        ("auth.py", format!("async {PROVIDER}")),
        ("auth/__init__.py", PROVIDER.into()),
        ("app.py", format!("{APP}member = another")),
        (
            "app.py",
            APP.replace(
                "from auth import member",
                "from auth import other as member",
            ),
        ),
        ("tasks.py", TASKS.replace("recent(*", "recent(account, *")),
        (
            "tasks.py",
            TASKS.replace("recent(*", "recent(cursor, limit, /, *"),
        ),
        (
            "tasks.py",
            TASKS.replace("_actor: str", "_actor: str = 'guest'"),
        ),
        ("tasks.py", TASKS.replace("save(", "renamed(")),
    ] {
        let mut files = workspace();
        files.insert(path.into(), source);
        refuse(&files);
    }
}

#[test]
fn generated_guard_reopens_after_copy_and_rejects_later_rebinding() {
    let mut files = workspace();
    files.remove("app.py");
    files.insert("auth.py".into(), PROVIDER.replace("):", ") -> str:"));
    let actor = Target {
        path: "auth.py".into(),
        name: "member".into(),
    };
    let intent = Intent::CreatePage {
        path: "app.py".into(),
        name: "drafts".into(),
        route: "/drafts".into(),
        root: Component::Form {
            target: Target {
                path: "tasks.py".into(),
                name: "save".into(),
            },
            binding: "editor".into(),
            button: None,
            clear_on_success: vec![],
            focus_on_success: None,
        },
    };
    files.extend(plan_with_actor(&files, &intent, &actor).unwrap().files);
    files.extend(
        duplicate_page(&files, "app.py", "drafts", "backup", "/backup")
            .unwrap()
            .files,
    );
    let pages =
        pages_with_actor_in_workspace(Path::new("app.py"), &files["app.py"], &files).unwrap();
    assert_eq!(pages.len(), 2);
    assert!(pages.iter().all(|p| p.actor.path == actor.path
        && p.actor.name == actor.name
        && p.layout.root.fields == ["text"]));
    files
        .get_mut("auth.py")
        .unwrap()
        .push_str("member = fallback\n");
    refuse(&files);
}
