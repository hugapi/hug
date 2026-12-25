//! More than one placement of one action needs separate, stable form identities.
use hug_author::{attach_page, plan, Component, Intent, Target, Workspace};

fn target(path: &str, name: &str) -> Target {
    Target {
        path: path.into(),
        name: name.into(),
    }
}

fn form(binding: &str) -> Component {
    Component::Form {
        target: target("tools.py", "submit"),
        binding: binding.into(),
        button: Some(format!("Send {binding}")),
        clear_on_success: vec!["message".into()],
        focus_on_success: Some("message".into()),
    }
}

fn table(reader: &str, event: &str) -> Component {
    Component::Table {
        target: target("tools.py", reader),
        columns: vec!["text".into()],
        page_size: 5,
        refresh_on: Some(event.into()),
        refresh_every: None,
    }
}

fn intent(children: Vec<Component>) -> Intent {
    Intent::CreatePage {
        path: "app.py".into(),
        name: "compose".into(),
        route: "/".into(),
        root: Component::Column { children },
    }
}

fn workspace() -> Workspace {
    let source =
        "def submit(message: str = ''): pass\ndef recent(): return []\ndef pending(): return []\n";
    Workspace::from([
        ("tools.py".into(), source.into()),
        ("other.py".into(), source.into()),
    ])
}

#[test]
fn every_repeated_action_gets_a_key_including_the_first() {
    let files = workspace();
    let edit = intent(vec![
        form("upper"),
        table("recent", "upper"),
        Component::Row {
            children: vec![form("lower"), form("middle")],
        },
        table("pending", "lower"),
    ]);
    let draft = plan(&files, &edit).unwrap();
    let output = &draft.files["app.py"];
    assert_eq!(*output, plan(&files, &edit).unwrap().files["app.py"]);
    assert_eq!(output.matches("from tools import").count(), 1);
    assert_eq!(output.matches("key=").count(), 3);
    let nodes = &draft.pages[0].root.children;
    for (node, binding) in [
        (&nodes[0], "upper"),
        (&nodes[2].children[0], "lower"),
        (&nodes[2].children[1], "middle"),
    ] {
        assert_eq!(node.target.as_deref(), Some("submit"));
        assert_eq!(node.properties["key"].value, binding);
        assert_eq!(node.binding.as_deref(), Some(binding));
        assert_eq!(node.properties["button"].value, format!("Send {binding}"));
    }
    assert_eq!(nodes[1].properties["refresh_on"].value, "upper.success");
    assert_eq!(nodes[3].properties["refresh_on"].value, "lower.success");
}

#[test]
fn unique_targets_keep_the_original_default_keys() {
    let draft = plan(
        &workspace(),
        &intent(vec![form("only"), table("recent", "only")]),
    )
    .unwrap();
    assert!(!draft.files["app.py"].contains("key="));
    let mut files = workspace();
    files.insert(
        "app.py".into(),
        "import hug\nfrom tools import submit\n".into(),
    );
    let attached = attach_page(&files, &intent(vec![form("first"), form("second")])).unwrap();
    assert_eq!(
        attached.files["app.py"]
            .matches("from tools import submit")
            .count(),
        1
    );
    assert_eq!(attached.files["app.py"].matches("key=").count(), 2);
}

#[test]
fn sharing_never_allows_name_role_or_origin_collisions() {
    let mut other = form("second");
    let Component::Form { target, .. } = &mut other else {
        unreachable!()
    };
    target.path = "other.py".into();
    for children in [
        vec![form("first"), form("first")],
        vec![form("first"), form("submit")],
        vec![form("first"), form("compose")],
        vec![form("first"), form("hug")],
        vec![form("first"), other],
        vec![form("first"), table("submit", "first")],
        vec![table("submit", "first"), form("first")],
        vec![form("first"), form("second"), table("recent", "missing")],
        vec![form("first"), form("second"), table("first", "second")],
    ] {
        assert!(
            plan(&workspace(), &intent(children.clone())).is_err(),
            "{children:?}"
        );
    }
}

#[test]
fn repeated_forms_require_the_same_explicit_actor_binding() {
    let mut files = workspace();
    files.insert(
        "tools.py".into(),
        "def member(request) -> str: return identify(request)\ndef submit(message: str, *, _actor): pass\n".into(),
    );
    let provider = target("tools.py", "member");
    let edit = intent(vec![form("first"), form("second")]);
    assert!(plan(&files, &edit).is_err());
    let guarded = hug_author::plan_with_actor(&files, &edit, &provider).unwrap();
    let code = &guarded.files["app.py"];
    assert_eq!(code.matches("key=").count(), 2);
    assert_eq!(code.matches("provide={\"_actor\": member}").count(), 1);
    let mut wrong_role = form("second");
    let Component::Form { target, .. } = &mut wrong_role else {
        unreachable!()
    };
    *target = provider.clone();
    assert!(hug_author::plan_with_actor(
        &files,
        &intent(vec![form("first"), wrong_role]),
        &provider
    )
    .is_err());
}

#[test]
fn copied_rows_keep_reader_positions_and_success_links_distinct() {
    let row = |name| Component::Row {
        children: vec![form(name), table("recent", name)],
    };
    let edit = intent(vec![row("first"), row("second")]);
    let draft = plan(&workspace(), &edit).unwrap();
    let output = &draft.files["app.py"];
    assert_eq!(output.matches("from tools import").count(), 1);
    assert_eq!(output.matches("key=").count(), 4);
    for (row, key, edge) in [
        (0, "recent_1", "first.success"),
        (1, "recent_2", "second.success"),
    ] {
        let table = &draft.pages[0].root.children[row].children[1];
        assert_eq!(table.properties["key"].value, key);
        assert_eq!(table.properties["refresh_on"].value, edge);
    }
    assert!(plan(&workspace(), &intent(vec![row("recent_1"), row("second")])).is_err());
    let mut second = table("recent", "first");
    let Component::Table { target, .. } = &mut second else {
        unreachable!()
    };
    target.path = "other.py".into();
    assert!(plan(&workspace(), &intent(vec![row("first"), second])).is_err());
}
