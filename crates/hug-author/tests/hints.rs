use hug_author::{connect, connection_hints, ConnectionHint, Workspace};

const BOARD: &str = include_str!("../../../examples/board/board.py");
const LINK: &str = "            refresh_on=composer.success,\n";

fn workspace(source: &str) -> Workspace {
    Workspace::from([("board.py".into(), source.into())])
}

fn hints(source: &str) -> Vec<ConnectionHint> {
    connection_hints(&workspace(source), "board.py", "home").unwrap()
}

#[test]
fn board_hint_is_review_only_reproducible_and_connectable() {
    assert!(hints(BOARD).is_empty());
    let draft = BOARD.replace(LINK, "");
    let files = workspace(&draft);
    let suggestions = connection_hints(&files, "board.py", "home").unwrap();
    assert_eq!(files, workspace(&draft));
    assert_eq!(suggestions, hints(&draft));
    let [hint] = &suggestions[..] else {
        panic!("{suggestions:?}")
    };
    assert_eq!(hint.form, "composer");
    assert_eq!(hint.table, [2]);
    assert!(hint.review_required);
    for fact in ["posts.add", "posts.recent", "composer.success"] {
        assert!(hint.explanation.contains(fact));
    }
    for value in ["_email", "board.sqlite3", "Share a message", "Post board"] {
        assert!(!serde_json::to_string(hint).unwrap().contains(value));
    }
    let proposal = connect(&files, "board.py", "home", &hint.table, Some(&hint.form)).unwrap();
    let after = &proposal.files["board.py"];
    assert!(after.contains("refresh_on=composer.success"));
    assert!(after.contains("refresh_every=30"));
    assert!(hints(after).is_empty());
}

#[test]
fn unrelated_names_and_nested_direct_reads_follow_the_binding() {
    let draft = BOARD
        .replace(LINK, "")
        .replace("create_post", "publish")
        .replace("recent_posts", "dashboard")
        .replace(
            concat!(
                "    page = posts.recent(cursor=cursor, limit=limit)\n",
                "    return hug.Page(page.items, next_cursor=page.next_cursor)"
            ),
            "    return posts.recent(limit=limit, cursor=cursor)",
        )
        .replace(
            "        hug.table(",
            "        hug.row(hug.text('Display'), hug.table(",
        )
        .replace("        ),\n    )", "        )),\n    )")
        .replace("board.sqlite3", "private-literal");
    let result = hints(&draft);
    assert_eq!(result[0].table, [2, 1]);
    assert!(result[0].explanation.contains("publish"));
    assert!(result[0].explanation.contains("dashboard"));
    assert!(!result[0].explanation.contains("private-literal"));
}

#[test]
fn no_name_guessing_or_ambiguous_writes() {
    let draft = BOARD.replace(LINK, "");
    for (from, to) in [
        ("from hug import store", "from other import store"),
        ("store.sqlite", "store.other"),
        ("posts.add", "archive.add"),
        ("posts.recent", "other.recent"),
        ("posts.add", "delegate"),
        ("posts.add", "if allowed: posts.add"),
        ("    page =", "    posts.add(current)\n    page ="),
        ("    page =", "    posts = other\n    page ="),
        (
            "    page = posts.recent",
            "    # posts.recent()\n    page = other.recent",
        ),
        ("    return hug.Page", "    return replacement"),
        ("cursor=cursor", "cursor=change()"),
    ] {
        assert!(hints(&draft.replace(from, to)).is_empty(), "{to}");
    }
    assert!(hints(&format!("{draft}\nposts = alternative")).is_empty());
    assert!(hints(&BOARD.replace("refresh_on=", "invalidate_on=")).is_empty());
}

#[test]
fn leave_repeated_writer_selection_to_the_author() {
    let source = BOARD
        .replace(LINK, "")
        .replace(
            "    composer = hug.form(",
            "    first = hug.form(create_post, key='first')\n    composer = hug.form(",
        )
        .replace("        create_post,", "        create_post, key='second',")
        .replace("        composer,", "        composer, first,");
    assert!(hints(&source).is_empty());
    assert!(connect(&workspace(&source), "board.py", "home", &[3], Some("first")).is_ok());
}

fn generated() -> Workspace {
    let mut files = workspace(BOARD);
    let intent = serde_json::from_value(serde_json::json!({
        "kind":"create_page", "name":"drafts", "path":"app.py", "route":"/drafts",
        "root":{"kind":"column", "children":[
            {"kind":"form","binding":"editor","target":{"name":"create_post","path":"board.py"},
             "clear_on_success":["text"]},
            {"kind":"table","columns":["text"],"page_size":20,
             "target":{"name":"recent_posts","path":"board.py"}}
        ]}
    }))
    .unwrap();
    files.extend(hug_author::plan(&files, &intent).unwrap().files);
    files
}

#[test]
fn generated_page_uses_its_own_bindings_and_sibling_storage_evidence() {
    let mut files = generated();
    let mut suggestions = connection_hints(&files, "app.py", "drafts").unwrap();
    assert_eq!(suggestions.len(), 1);
    let hint = suggestions.pop().unwrap();
    assert_eq!(hint.form, "editor");
    assert_eq!(hint.table, [1]);
    assert!(hint.explanation.contains("board.py"));
    files.extend(
        connect(&files, "app.py", "drafts", &hint.table, Some(&hint.form))
            .unwrap()
            .files,
    );
    assert!(files["app.py"].contains("refresh_on=editor.success"));
    assert_eq!(files["board.py"], BOARD);
    assert!(connection_hints(&files, "app.py", "drafts")
        .unwrap()
        .is_empty());
}

#[test]
fn sibling_changes_collisions_and_split_sources_decline_the_hint() {
    let files = generated();
    for (path, source) in [
        ("board.py", BOARD.replace("posts.add", "elsewhere.add")),
        ("board.py", format!("import app\n{BOARD}")),
        ("board.py", format!("{BOARD}\nposts = fake")),
        ("board.py", format!("{BOARD}\nrecent_posts = other")),
        ("board.cpython-312-x86_64-linux-gnu.so", String::new()),
        ("board/__init__.py", String::new()),
        ("BOARD.py", BOARD.to_owned()),
    ] {
        let mut changed = files.clone();
        changed.insert(path.into(), source);
        assert!(
            connection_hints(&changed, "app.py", "drafts")
                .unwrap()
                .is_empty(),
            "{path}"
        );
    }
    let mut split = files.clone();
    split.insert("other.py".into(), BOARD.into());
    split.insert(
        "app.py".into(),
        files["app.py"].replace(
            "from board import create_post, recent_posts",
            "from board import create_post\nfrom other import recent_posts",
        ),
    );
    assert!(connection_hints(&split, "app.py", "drafts")
        .unwrap()
        .is_empty());
}

#[test]
fn sibling_without_a_page_can_return_a_direct_read() {
    let mut files = generated();
    let (definitions, _) = BOARD.split_once("    page = posts.recent(").unwrap();
    files.insert(
        "board.py".into(),
        format!(
            "{}    return posts.recent(cursor=cursor, limit=limit)\n",
            definitions.replace("import hug\n", "")
        ),
    );
    let result = connection_hints(&files, "app.py", "drafts").unwrap();
    assert_eq!(result.len(), 1);
    files.insert(
        "board.py".into(),
        BOARD.replace("import hug\n", "import another as hug\n"),
    );
    assert!(connection_hints(&files, "app.py", "drafts")
        .unwrap()
        .is_empty());
}
