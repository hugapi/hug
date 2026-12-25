use hug_source::{pages_in_workspace, pages_with_actor_in_workspace, ActorPageLayout};
use std::{collections::BTreeMap, path::Path};

const APP: &str = r#"# Café
import hug
from auth import member
from actions import save, recent

@hug.page("/", title="Drafts", provide={"_actor": member})
def home(*, _actor):
    editor = hug.form(save)
    return hug.column(editor, hug.table(recent, columns=["title"], refresh_on=editor.success))
"#;
const AUTH: &str =
    "# 🔑\r\ndef member(request) -> str:\r\n    raise PermissionError('development only')\r\n";
const ACTIONS: &str =
    "def save(title: str, *, _actor: str): pass\ndef recent(*, _actor: str): return []\n";
fn files() -> BTreeMap<String, String> {
    BTreeMap::from([
        ("app.py".into(), "invalid previous draft!".into()),
        ("auth.py".into(), AUTH.into()),
        ("actions.py".into(), ACTIONS.into()),
    ])
}

fn read(text: &str, sources: &BTreeMap<String, String>) -> Vec<ActorPageLayout> {
    pages_with_actor_in_workspace(Path::new("app.py"), text, sources).unwrap()
}

#[test]
fn only_opt_in_projection_reports_cross_file_identity_and_public_controls() {
    let text = format!("{APP}\n@hug.page('/about')\ndef about(): return hug.text('About')\n")
        .replace('\n', "\r\n");
    let pages = pages_in_workspace(Path::new("app.py"), &text, &files()).unwrap();
    assert_eq!(pages[0].root.kind, "opaque");
    assert_eq!(pages[1].root.kind, "text");
    let guarded = read(&text, &files());
    let [page] = &guarded[..] else {
        panic!("{guarded:?}")
    };
    let actor = &page.actor;
    assert_eq!(actor.name, "member");
    assert_eq!(actor.path, "auth.py");
    assert_eq!(
        &AUTH[actor.definition.start..actor.definition.end],
        "member"
    );
    assert_eq!(&text[actor.reference.start..actor.reference.end], "member");
    assert!(text[..actor.reference.start].ends_with(r#""_actor": "#));
    assert_eq!(page.layout.root.children[0].fields, ["title"]);
    assert_eq!(
        page.layout.root.children[1].properties["refresh_on"].value,
        "editor.success"
    );
    assert!(!serde_json::to_string(page)
        .unwrap()
        .contains("development only"));
}

#[test]
fn provider_must_already_be_bound_when_the_decorator_runs() {
    let local = APP
        .replace("from auth import member", AUTH)
        .replace("from actions import save, recent", ACTIONS);
    let page = read(&local, &BTreeMap::new()).remove(0);
    assert_eq!(page.actor.path, "app.py");
    let id = page.actor.definition;
    assert_eq!(&local[id.start..id.end], "member");
    let no_auth = APP.replace("from auth import member", "");
    for source in [
        format!("{no_auth}{AUTH}"),
        format!("{no_auth}from auth import member"),
        format!("{APP}member = other"),
    ] {
        assert!(read(&source, &files()).is_empty());
    }
}

#[test]
fn unresolved_siblings_and_unexpected_private_inputs_are_excluded() {
    for path in ["auth.py", "actions.py"] {
        let mut workspace = files();
        workspace.remove(path);
        assert!(read(APP, &workspace).is_empty());
    }
    for (path, text) in [
        ("auth.py", AUTH.replace("def member", "async def member")),
        ("auth.py", AUTH.replace("def member", "@wrap\ndef member")),
        ("auth.py", AUTH.replace(" -> str", "")),
        ("auth.py", format!("{AUTH}\n__all__ = []")),
        ("auth.py", format!("{AUTH}\nif flag: member = other")),
        (
            "auth.py",
            "def member(request) -> str: yield 'actor'".into(),
        ),
        ("auth/__init__.py", AUTH.into()),
        ("actions.so", String::new()),
        ("auth.py", format!("from .policy import allow\n{AUTH}")),
        (
            "actions.py",
            ACTIONS.replace("recent(*, _actor: str)", "recent(_actor=None)"),
        ),
        (
            "actions.py",
            ACTIONS.replace("_actor: str", "_actor: str = 'guest'"),
        ),
        ("actions.py", ACTIONS.replace("_actor: str", "_other")),
    ] {
        let mut workspace = files();
        workspace.insert(path.into(), text);
        assert!(read(APP, &workspace).is_empty(), "{workspace:?}");
    }
}

#[test]
fn no_partial_projection_for_dynamic_controls_or_authority() {
    for (before, after) in [
        (
            "from auth import member",
            "from auth import other as member",
        ),
        ("provide=", "template='view', provide="),
        ("provide=", "**opts, provide="),
        ("member}", "choose()}"),
        ("member}", "member, **extra}"),
        ("member}", "member, '_other': second}"),
        ("*, _actor", "_actor"),
        ("*, _actor", "*, _actor=None"),
        ("def home", "@wrapper\ndef home"),
        (
            "    editor =",
            "    if not _actor: raise PermissionError\n    editor =",
        ),
        ("hug.column(", "hug.column(hug.text(_actor), "),
        ("hug.column(", "hug.column(*other, "),
        ("hug.form(save)", "hug.form(member)"),
        ("hug.form(save)", "hug.form(missing)"),
    ] {
        let text = APP.replace(before, after);
        assert!(read(&text, &files()).is_empty(), "{text}");
    }
}
