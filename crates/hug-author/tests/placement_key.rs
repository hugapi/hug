use hug_author::{connect, set_component_key, Target, Workspace};

const BOARD: &str = include_str!("../../../examples/board/board.py");
const PAGE: &str = r#"import hug
def save(text: str): pass
def recent(): return []
@hug.page("/")
def home():
    left = hug.form(save, key='a')
    right = hug.form(save, key='b')
    posts = hug.table(recent, key = ('first'), refresh_on=left.success)  # 📦
    return hug.column(
        hug.row(left, posts),
        hug.row(right, hug.table(recent, key="last", refresh_on=right.success)),
        key="board",
    )
"#;
fn app(code: &str) -> Workspace {
    Workspace::from([("app.py".into(), code.into())])
}

#[test]
fn board_preserves_comments_events_and_line_endings() {
    let input = BOARD
        .replace(
            "focus_on_success=\"text\",",
            "focus_on_success=\"text\",  # 📦",
        )
        .replace('\n', "\r\n");
    let form = set_component_key(&app(&input), "app.py", "home", &[1], "new-post", None).unwrap();
    assert_eq!(
        form.files["app.py"],
        input.replace("# 📦", "# 📦\r\n        key=\"new-post\",")
    );
    assert!(form.review.join(" ").contains("session"));
    let table = set_component_key(&form.files, "app.py", "home", &[2], "posts", None).unwrap();
    let expected = form.files["app.py"].replace(
        "refresh_every=30,",
        "refresh_every=30,\r\n            key=\"posts\",",
    );
    assert_eq!(table.files["app.py"], expected);
    let detached = connect(&table.files, "app.py", "home", &[2], None).unwrap();
    let attached = connect(&detached.files, "app.py", "home", &[2], Some("composer")).unwrap();
    assert_eq!(
        attached.files["app.py"],
        expected
            .replace("            refresh_on=composer.success,\r\n", "")
            .replace(
                "key=\"posts\",",
                "key=\"posts\",\r\n            refresh_on=composer.success,"
            )
    );
}

#[test]
fn scoped_identity_changes_just_one_repeated_placement() {
    for (path, literal) in [([0, 1], "'first'"), ([1, 1], "\"last\""), ([0, 0], "'a'")] {
        let result = set_component_key(&app(PAGE), "app.py", "home", &path, "new_1", None).unwrap();
        assert_eq!(result.files["app.py"], PAGE.replace(literal, "\"new_1\""));
        let prop = &result.pages[0].root.children[path[0]].children[path[1]].properties["key"];
        assert_eq!(
            &result.files["app.py"][prop.span.start..prop.span.end],
            "\"new_1\""
        );
        assert!(result.review.join(" ").contains(if path[1] == 1 {
            "cursor.board.new_1"
        } else {
            "board.new_1"
        }));
    }
}

#[test]
fn root_can_pin_its_default_without_resetting_identity() {
    let input="import hug\ndef save(text: str): pass\n@hug.page('/')\ndef home(): return hug.form((save),)\n";
    let result = set_component_key(&app(input), "app.py", "home", &[], "save", None).unwrap();
    assert_eq!(
        result.files["app.py"],
        input.replace("(save),)", "(save), key=\"save\",)")
    );
    assert!(!result.review.join(" ").contains("session"));
    assert!(set_component_key(&result.files, "app.py", "home", &[], "save", None).is_err());
}

#[test]
fn guarded_page_still_requires_the_exact_provider() {
    let input="import hug\ndef identify(request) -> str: return verify(request)\ndef save(text: str, *, _actor: str): pass\n@hug.page('/', provide={'_actor': identify})\ndef home(*, _actor): return hug.form(save)\n";
    let provider = Target {
        path: "app.py".into(),
        name: "identify".into(),
    };
    let files = app(input);
    let edit = |actor| set_component_key(&files, "app.py", "home", &[], "save-one", actor);
    assert!(edit(None).is_err());
    assert_eq!(
        edit(Some(&provider)).unwrap().files["app.py"],
        input.replace("hug.form(save)", "hug.form(save, key=\"save-one\")")
    );
    let provider = Target {
        name: "other".into(),
        path: "app.py".into(),
    };
    assert!(edit(Some(&provider)).is_err());
}

#[test]
fn reject_unknown_paths_collisions_and_nonliteral_ownership() {
    for key in ["", "a", "last", "first", "a.b", "x')", "a\nb"] {
        assert!(set_component_key(&app(PAGE), "app.py", "home", &[0, 1], key, None).is_err());
    }
    for path in [&[][..], &[0], &[0, 3], &[1, 1, 0]] {
        assert!(set_component_key(&app(PAGE), "app.py", "home", path, "x", None).is_err());
    }
    for code in [
        PAGE.replace("'first'", "dynamic()"),
        PAGE.replace("'first'", "'fir' # keep\n        'st'"),
        PAGE.replace("hug.row(right", "hug.row(custom(), right"),
    ] {
        assert!(set_component_key(&app(&code), "app.py", "home", &[0, 1], "x", None).is_err());
    }
}

#[test]
fn pin_first_placement_before_reusing_the_imported_handler() {
    use hug_author::{insert_component, Component};
    let mut files=app("import hug\nfrom actions import save, recent\n@hug.page('/')\ndef home():\n    editor = hug.form(save)\n    return hug.column(editor, hug.table(recent, columns=['title'], refresh_on=editor.success))\n");
    files.insert(
        "actions.py".into(),
        "def save(title: str): pass\ndef recent(): return []\n".into(),
    );
    let form = Component::Form {
        target: Target {
            path: "actions.py".into(),
            name: "save".into(),
        },
        binding: "other".into(),
        button: None,
        clear_on_success: vec![],
        focus_on_success: None,
    };
    let table = Component::Table {
        target: Target {
            path: "actions.py".into(),
            name: "recent".into(),
        },
        columns: vec!["title".into()],
        page_size: 20,
        refresh_on: Some("other".into()),
        refresh_every: None,
    };
    for (index, component, key) in [(0, &form, "save"), (1, &table, "recent")] {
        let insert = |workspace: &Workspace| {
            insert_component(workspace, "app.py", "home", &[], index + 2, component, None)
        };
        assert!(insert(&files).is_err());
        let pinned = set_component_key(&files, "app.py", "home", &[index], key, None).unwrap();
        files.extend(pinned.files);
        let added = insert(&files).unwrap();
        let children = &added.pages[0].root.children;
        assert_eq!(children[index].properties["key"].value, key);
        assert_ne!(children[index + 2].properties["key"].value, key);
        assert_eq!(children[1].properties["refresh_on"].value, "editor.success");
        if index == 1 {
            assert_eq!(children[3].properties["refresh_on"].value, "other.success");
        }
        files.extend(added.files);
    }
}
