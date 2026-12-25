//! Exercise planner boundaries through the public, revision-only API.
use hug_author::{plan, Component, Intent, Target, Workspace};

fn target() -> Target {
    Target {
        path: "tools.py".into(),
        name: "submit".into(),
    }
}

fn form() -> Component {
    Component::Form {
        target: target(),
        binding: "entry".into(),
        button: Some("Save".into()),
        clear_on_success: vec![],
        focus_on_success: None,
    }
}

fn table() -> Component {
    Component::Table {
        target: target(),
        columns: vec!["title".into()],
        page_size: 20,
        refresh_on: None,
        refresh_every: None,
    }
}

fn intent(root: Component) -> Intent {
    Intent::CreatePage {
        path: "app.py".into(),
        name: "home".into(),
        route: "/review".into(),
        root,
    }
}

fn check(source: &str, root: Component) -> Result<hug_author::Proposal, Vec<String>> {
    let files = Workspace::from([("tools.py".into(), source.into())]);
    plan(&files, &intent(root))
}

fn rejects(source: &str, root: Component) {
    let errors = check(source, root).expect_err(source);
    assert!(!errors.is_empty());
    let message = errors.join(" ");
    assert!(
        !message.contains("private-canary") && !message.contains("_actor"),
        "{message}"
    );
}

#[test]
fn access_dependencies_cannot_be_dropped_by_moving_controls() {
    for source in [
        "def submit(*, _actor): pass",
        "def submit(_actor=None): pass",
        "def submit(*, _permission='private-canary'): pass",
        "import hug\ndef submit(): pass\nsaved = hug.post('/save', provide={'_actor': user})(submit)",
        "import hug\ndef submit(): pass\nhug.post('/save', provide={'_actor': user})(function=submit)",
        "import hug\n@hug.cli()\ndef submit(): pass",
        "import hug\ndef submit(): pass\nhug.cli()(submit)",
        "import hug\ndef submit(): pass\ncommand = hug.cli()(function=submit)",
        "def submit(): pass\nif flag: submit = other",
        "def submit(): pass\ndef submit(): pass",
        "def submit(): pass\n__all__ = []",
    ] {
        rejects(source,form());
        rejects(source,table());
    }
}

#[test]
fn unsupported_controls_and_defaults_stay_out_of_layouts() {
    for source in [
        "def submit(password: str = 'private-canary'): pass",
        "def submit(title): pass",
        "def submit(title: Unknown): pass",
        "def submit(*args): pass",
        "def submit(**kwargs): pass",
        "def submit(title: int = 'private-canary'): pass",
        "def submit(title: str = None): pass",
        "def submit(title: Literal['a'] = 'private-canary'): pass",
        "def submit(items: list[str] = []): pass",
        "def submit(count: int = {}): pass",
        "def submit(title: str): yield title",
    ] {
        rejects(source, form());
    }
    let result = check("raise RuntimeError('never import')\nasync def submit(title:str, /, *, urgent:bool=False, notes: str | None = None): pass",form()).unwrap();
    assert_eq!(result.pages[0].root.fields, ["title", "urgent", "notes"]);
    assert!(result.review.iter().any(|s| s.contains("access provider")));
    assert!(!result.files["app.py"].contains("provide="));
}

#[test]
fn table_reader_matches_the_runtime_call_convention() {
    for source in [
        "def submit(title: str): pass",
        "def submit(cursor, limit, /): pass",
        "def submit(cursor, limit, *, title: str): pass",
        "def submit(cursor: int, limit: int): pass",
        "def submit(cursor, limit: str): pass",
        "def submit() -> int: return 1",
        "def submit() -> None: pass",
        "def submit() -> hug.Page[Row]: pass",
        "def submit(cursor, limit) -> list[Row]: pass",
        "def submit(): yield {}",
    ] {
        rejects(source, table());
    }
    for source in [
        "def submit() -> list[dict]: return []",
        "def submit(limit=20) -> tuple: return ()",
        "def submit(cursor=None, limit=20): pass",
        "async def submit(*, cursor: str | None, limit: int) -> hug.Page[Row]: pass",
    ] {
        assert!(check(source, table()).is_ok(), "{source}");
    }
}

#[test]
fn binding_and_control_references_cannot_silently_change_identity() {
    let source = "def submit(title: str): pass";
    for name in ["home", "hug", "submit", "_private", "class"] {
        let mut action = form();
        let Component::Form { binding, .. } = &mut action else {
            unreachable!()
        };
        *binding = name.into();
        rejects(source, action);
    }
    let mut stale = form();
    let Component::Form {
        focus_on_success, ..
    } = &mut stale
    else {
        unreachable!()
    };
    *focus_on_success = Some("old_title".into());
    rejects(source, stale);
    let mut view = table();
    let Component::Table { refresh_on, .. } = &mut view else {
        unreachable!()
    };
    *refresh_on = Some("missing".into());
    rejects("def submit(): return []", view);
    for collision in [
        "app.py",
        "APP.PY",
        "app/__init__.py",
        "hug.py",
        "tools/__init__.py",
    ] {
        let files = Workspace::from([
            ("tools.py".into(), source.into()),
            (collision.into(), String::new()),
        ]);
        assert!(plan(&files, &intent(form())).is_err(), "{collision}");
    }
}
