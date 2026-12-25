use hug_author::{insert_repeated_component, Component, Proposal, Target, Workspace};
use hug_source::pages_with_actor_in_workspace;
use std::path::Path;

const APP: &str = r#"import hug
from accounts import identify
from tasks import save, mine, shared

@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    editor = hug.form(
        save,
        button="Post 📦",  # keep
    )
    return hug.column(
        hug.row(
            editor,
            hug.table(mine, columns=['text'], refresh_on=editor.success),  # recent
            key="left",
        ),
        hug.table(shared, columns=['label']),  # unchanged
    )
"#;

fn app() -> Workspace {
    Workspace::from([
        ("app.py".into(), APP.replace('\n',"\r\n")),
        ("accounts.py".into(),"def identify(request) -> str: return verify(request)".into()),
        ("tasks.py".into(),"def save(text: str, *, _actor: str): pass\ndef mine(*, _actor: str): return []\ndef shared(): return []".into()),
        ("other.py".into(),"def identify(request) -> str: return 'anonymous'\ndef save(text: str): pass\ndef mine(): return []".into()),
    ])
}

fn target(path: &str, name: &str) -> Target {
    Target {
        path: path.into(),
        name: name.into(),
    }
}
fn actor() -> Target {
    target("accounts.py", "identify")
}
fn row(binding: &str) -> Component {
    Component::Row {
        children: vec![
            Component::Form {
                target: target("tasks.py", "save"),
                binding: binding.into(),
                button: None,
                clear_on_success: vec![],
                focus_on_success: None,
            },
            Component::Table {
                target: target("tasks.py", "mine"),
                columns: vec!["text".into()],
                page_size: 10,
                refresh_on: Some(binding.into()),
                refresh_every: None,
            },
        ],
    }
}
fn copy(
    files: &Workspace,
    component: &Component,
    provider: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    insert_repeated_component(files, "app.py", "home", &[0], 2, component, provider)
}

#[test]
fn copied_rows_keep_account_scopes_comments_and_saved_links() {
    let mut files = app();
    for (name, key) in [("second", "mine_1"), ("third", "mine_2")] {
        let edit = copy(&files, &row(name), Some(&actor())).unwrap();
        assert_eq!(edit.files.len(), 1);
        let source = &edit.files["app.py"];
        assert!(!source.replace("\r\n", "").contains('\n'));
        for preserved in [
            "button=\"Post 📦\",  # keep\r\n",
            "refresh_on=editor.success, key=\"mine\"),  # recent\r\n",
            "hug.table(shared, columns=['label']),  # unchanged\r\n",
        ] {
            assert_eq!(source.matches(preserved).count(), 1, "{source}");
        }
        let root = &edit.pages[0].root;
        let controls = &root.children[0].children;
        assert_eq!(controls[0].properties["key"].value, "save");
        assert_eq!(controls[1].properties["key"].value, "mine");
        for (row, binding, reader) in [
            (&controls[2], name, key),
            (controls.last().unwrap(), "second", "mine_1"),
        ] {
            assert_eq!(row.children[0].properties["key"].value, binding);
            assert_eq!(row.children[1].properties["key"].value, reader);
            assert_eq!(
                row.children[1].properties["refresh_on"].value,
                format!("{binding}.success")
            );
        }
        files.extend(edit.files);
        let layouts =
            pages_with_actor_in_workspace(Path::new("app.py"), &files["app.py"], &files).unwrap();
        assert_eq!(layouts.len(), 1);
        let page = &layouts[0];
        assert_eq!(page.actor.path, "accounts.py");
        assert_eq!(page.actor.name, "identify");
        assert_eq!(page.controls.len(), if name == "second" { 5 } else { 7 });
        for control in &page.controls {
            assert_eq!(control.path, "tasks.py");
            assert_eq!(control.receives_actor, control.target != "shared");
        }
    }
}

#[test]
fn same_spelling_never_authorizes_a_different_provider_or_action() {
    let files = app();
    assert!(copy(&files, &row("second"), None).is_err());
    assert!(copy(
        &files,
        &row("second"),
        Some(&target("other.py", "identify"))
    )
    .is_err());
    for index in [0, 1] {
        let mut component = row("second");
        let Component::Row { children } = &mut component else {
            unreachable!()
        };
        let (Component::Form { target, .. } | Component::Table { target, .. }) =
            &mut children[index]
        else {
            unreachable!()
        };
        target.path = "other.py".into();
        assert!(copy(&files, &component, Some(&actor())).is_err());
    }
    assert_eq!(files, app());
}

#[test]
fn same_handler_in_sibling_namespace_keeps_its_original_call() {
    let mut files = app();
    let sibling = "hug.row(hug.form(save), hug.table(mine, columns=['text']), key='right'),";
    files.insert(
        "app.py".into(),
        APP.replace(
            "hug.table(shared",
            &format!("{sibling}\n        hug.table(shared"),
        ),
    );
    let edit = copy(&files, &row("second"), Some(&actor())).unwrap();
    assert!(
        edit.files["app.py"].contains(sibling),
        "{}",
        edit.files["app.py"]
    );
}

#[test]
fn unkeyed_groups_share_the_nearest_keyed_ancestor_only() {
    let mut files = app();
    let sibling =
        "hug.row(hug.form(save), hug.table(mine, key='mine_1', columns=['text']), key='right'),";
    files.insert(
        "app.py".into(),
        APP.replace("            editor,", "            hug.column(editor),")
            .replace(
                "hug.table(shared",
                &format!("{sibling}\n        hug.table(shared"),
            ),
    );
    let insert = |name| {
        insert_repeated_component(
            &files,
            "app.py",
            "home",
            &[0, 0],
            1,
            &row(name),
            Some(&actor()),
        )
    };
    assert!(insert("editor").is_err());
    let edit = insert("another").unwrap();
    let left = &edit.pages[0].root.children[0].children;
    assert_eq!(left[0].children[0].properties["key"].value, "save");
    assert_eq!(left[1].properties["key"].value, "mine");
    assert_eq!(
        left[0].children[1].children[1].properties["key"].value,
        "mine_1"
    );
    assert!(edit.files["app.py"].contains(sibling));
    assert_eq!(
        edit.review
            .iter()
            .filter(|note| note.contains("default key"))
            .count(),
        2
    );
}
