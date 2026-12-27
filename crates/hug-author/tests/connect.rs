use hug_author::{connect, Workspace};

fn source(table: &str) -> String {
    format!(
        r#"# 🧁 café
import hug
def add(title: str): pass
def edit(title: str): pass
def rows(): return []
def more(): return []

@hug.page("/")
def home():
    first = hug.form(add)
    second = hug.form(edit)
    return hug.column(first, hug.row(second, {table}))
"#
    )
}

fn app(source: &str) -> Workspace {
    Workspace::from([("app.py".into(), source.into())])
}

fn change(text: &str, event: Option<&str>) -> String {
    let files = app(text);
    let proposal = connect(&files, "app.py", "home", &[1, 1], event).unwrap();
    assert_eq!(proposal.files.len(), 1);
    assert_eq!(files["app.py"], text);
    assert_eq!(
        proposal.pages[0].root.children[1].children[1]
            .properties
            .get("refresh_on")
            .map(|p| p.value.clone()),
        event.map(|e| format!("{e}.success"))
    );
    proposal.files["app.py"].clone()
}

#[test]
fn validate_existing_namespace_before_changing_a_connection() {
    for (key, valid) in [("Δ-木_caféⅧ½", true), ("left\u{345}", false)] {
        let text = source(&format!("hug.table(rows), key='{key}'"));
        let result = connect(&app(&text), "app.py", "home", &[1, 1], Some("first"));
        assert_eq!(result.is_ok(), valid, "{key:?}: {result:?}");
    }
}

#[test]
fn add_rewire_and_remove_reopen_exact_inline_and_multiline_sources() {
    for table in [
        "hug.table(rows)",
        "hug.table(rows,)",
        "hug.table(rows,\n    )",
        "hug.table(rows, columns=['first', 'second'], page_size=9)",
        "hug.table(rows, columns=('title',), )",
        "hug.table(\n        rows, # keep separator\n        columns=['title'],  # keep this\n    )",
        "hug.table(\n        rows,\n        columns=['title']  # trailing\n    )",
        "hug.table(\n        rows,\n        columns=[\n            'title',\n        ],\n    )",
    ] {
        let original = source(table).replace('\n',"\r\n");
        let first = change(&original,Some("first"));
        assert!(!first.replace("\r\n","").contains('\n'));
        let second = change(&first,Some("second"));
        assert_eq!(second,first.replacen("first.success","second.success",1));
        assert_eq!(change(&second,None),original,"{table}");
    }
}

#[test]
fn board_updates_only_the_explicit_success_link() {
    let board = include_str!("../../../examples/board/board.py");
    let result = connect(&app(board), "app.py", "home", &[2], None).unwrap();
    assert_eq!(
        result.files["app.py"],
        board.replace("            refresh_on=composer.success,\n", "")
    );
    let node = &result.pages[0].root.children[2];
    assert_eq!(node.properties["refresh_every"].value, "30");
    assert!(!node.properties.contains_key("refresh_on"));
    assert!(!result.review.join(" ").contains("_email"));
}

#[test]
fn comments_quoted_commas_and_unrelated_pages_survive() {
    let original = source("hug.table(rows, columns=['first,second'], # comma,\n        refresh_on = first . success,  # leave this comment\n        refresh_every=10)") + "\n@hug.page('/two')\ndef other(): return hug.table(rows)\n";
    let after = change(&original, Some("second"));
    assert_eq!(
        after,
        original.replacen("first . success", "second . success", 1)
    );
    let removed = change(&after, None);
    assert_eq!(
        removed,
        original.replace("refresh_on = first . success,", "")
    );
    let inside = source("hug.table(rows, refresh_on=(first  # note\n        .success))");
    assert_eq!(
        change(&inside, Some("second")),
        inside.replace("(first  #", "(second  #")
    );
    assert!(connect(&app(&inside), "app.py", "home", &[1, 1], None).is_err());
}

#[test]
fn named_imported_table_keeps_definition_and_reference_distinct() {
    let mut files=Workspace::from([
        ("app.py".into(),"import hug\nfrom board import create_post, recent_posts\n@hug.page('/board')\ndef board():\n    compose = hug.form(create_post)\n    rows = hug.table(recent_posts)\n    return hug.column(rows, compose)\n".to_string()),
        ("board.py".into(),include_str!("../../../examples/board/board.py").into()),
    ]);
    let proposal = connect(&files, "app.py", "board", &[0], Some("compose")).unwrap();
    assert_eq!(
        proposal.files["app.py"],
        files["app.py"].replace(
            "(recent_posts)",
            "(recent_posts, refresh_on=compose.success)"
        )
    );
    files.extend(proposal.files);
    assert!(connect(&files, "app.py", "board", &[0], Some("compose")).is_err());
    assert!(connect(&files, "app.py", "board", &[0], None).is_ok());
    files.remove("board.py");
    assert!(connect(&files, "app.py", "board", &[0], None).is_err());
}

#[test]
fn conflicts_invalid_targets_and_ambiguous_authority_are_refused() {
    let base = source("hug.table(rows)");
    for event in [
        None,
        Some("add"),
        Some("rows"),
        Some("x.success"),
        Some("_actor"),
        Some("first()"),
    ] {
        assert!(connect(&app(&base), "app.py", "home", &[1, 1], event).is_err());
    }
    for path in [&[][..], &[0], &[1, 0], &[1, 9]] {
        assert!(connect(&app(&base), "app.py", "home", path, Some("first")).is_err());
    }
    for draft in [
        source("hug.table(rows, invalidate_on=first.success)"),
        source("hug.table(rows, refresh_on=first.success, invalidate_on=second.success)"),
        source("hug.table(rows, refresh_on=first.success, refresh_on=second.success)"),
        source("hug.table(rows, refresh_on=dynamic())"),
        source("hug.table(rows, key='add')"),
        base.replace("hug.form(edit)", "hug.form(add)"),
        base.replace("first, hug.row", "first, first, hug.row"),
        base.replace("table(rows)", "table(rows), unknown()"),
        base.replace(
            "@hug.page(\"/\")",
            "@hug.page('/', provide={'_actor': load})",
        ),
        format!("{base}\nhug.get('/')(rows)"),
    ] {
        assert!(
            connect(&app(&draft), "app.py", "home", &[1, 1], Some("first")).is_err(),
            "{draft}"
        );
    }
}

#[test]
fn repeated_actions_reconnect_by_binding_with_stable_keys() {
    let original = source("hug.table(rows)")
        .replace("form(add)", "form(add, key='top')")
        .replace("form(edit)", "form(add, key='bottom')");
    let first = change(&original, Some("first"));
    let second = change(&first, Some("second"));
    assert_eq!(second, first.replace("first.success", "second.success"));
    assert_eq!(change(&second, None), original);
    for invalid in [
        original.replace(", key='top'", ""),
        original.replace(", key='bottom'", ""),
        original.replace("key='top'", "key='bottom'"),
    ] {
        assert!(connect(&app(&invalid), "app.py", "home", &[1, 1], Some("first")).is_err());
    }
    let nested = source("hug.table(rows), key='nested'").replace("form(edit)", "form(add)");
    assert_eq!(change(&change(&nested, Some("second")), None), nested);
}

#[test]
fn guarded_link_requires_the_expected_provider_and_preserves_its_source() {
    use hug_author::{connect_with_actor, Target};
    let provider = Target {
        path: "auth.py".into(),
        name: "member".into(),
    };
    let original = source("hug.table(rows)")
        .replace("import hug", "import hug\nfrom auth import member")
        .replace(
            "@hug.page(\"/\")\ndef home():",
            "@hug.page(\"/\", provide={'_actor': member})\ndef home(*, _actor):",
        );
    let mut files = app(&original);
    files.insert(
        "auth.py".into(),
        "def member(request) -> str: return account(request)\n".into(),
    );
    assert!(connect(&files, "app.py", "home", &[1, 1], Some("first")).is_err());
    let change = |files: &Workspace, actor: &Target, event: Option<&str>| {
        connect_with_actor(files, "app.py", "home", &[1, 1], event, actor)
    };
    let group = |files: &Workspace, actor: Option<&Target>| {
        hug_author::set_table_events(
            files,
            "app.py",
            "home",
            &[1, 1],
            &["first".into(), "second".into()],
            None,
            actor,
        )
    };
    assert!(group(&files, None).is_err());
    assert_eq!(
        group(&files, Some(&provider)).unwrap().files["app.py"],
        original.replace(
            "table(rows)",
            "table(rows, refresh_on=(first.success, second.success))"
        )
    );
    let linked = change(&files, &provider, Some("first")).unwrap();
    assert_eq!(
        linked.files["app.py"],
        original.replace("table(rows)", "table(rows, refresh_on=first.success)")
    );
    files.extend(linked.files);
    assert_eq!(
        change(&files, &provider, None).unwrap().files["app.py"],
        original
    );
    for other in [
        Target {
            path: "other.py".into(),
            ..provider.clone()
        },
        Target {
            name: "other".into(),
            ..provider.clone()
        },
    ] {
        assert!(change(&files, &other, None).is_err());
        assert!(group(&files, Some(&other)).is_err());
    }
    files.remove("auth.py");
    assert!(change(&files, &provider, None).is_err());
    assert!(group(&files, Some(&provider)).is_err());
}

fn events(text: &str, names: &[&str], stale: Option<&str>) -> Result<String, Vec<String>> {
    hug_author::set_table_events(
        &app(text),
        "app.py",
        "home",
        &[1, 1],
        &names.iter().map(|s| s.to_string()).collect::<Vec<_>>(),
        stale,
        None,
    )
    .map(|p| p.files["app.py"].clone())
}

#[test]
fn transitions_preserve_order_comments_keys_and_polling() {
    let original=source("hug.table(\n        rows, # keep\n        key='log', refresh_every=20,\n        refresh_on = first.success, # linked\n    )")
        .replace("form(add)", "form(add, key='top')")
        .replace("form(edit)", "form(add, key='bottom')")
        .replace('\n',"\r\n");
    let group = events(&original, &["second", "first"], None).unwrap();
    assert_eq!(
        group,
        original.replace("first.success", "(second.success, first.success)")
    );
    assert!(connect(&app(&group), "app.py", "home", &[1, 1], Some("second")).is_err());
    let stale = events(&group, &[], Some("second")).unwrap();
    assert_eq!(
        stale,
        original.replace(
            "refresh_on = first.success",
            "invalidate_on = second.success"
        )
    );
    assert_eq!(events(&stale, &["second", "first"], None).unwrap(), group);
    assert_eq!(events(&group, &["first"], None).unwrap(), original);
    assert_eq!(events(&stale, &["first"], None).unwrap(), original);
    assert_eq!(events(&group, &[], None), events(&stale, &[], None));
    for (names, stale) in [(&["first", "second"][..], None), (&[][..], Some("first"))] {
        let base = source("hug.table(rows, key='log')");
        let linked = events(&base, names, stale).unwrap();
        assert!(events(&linked, names, stale).is_err());
        assert_eq!(events(&linked, &[], None).unwrap(), base);
    }
}

#[test]
fn reject_ambiguous_event_edits_or_loss_of_comments() {
    let base = source("hug.table(rows)");
    for names in [
        &["first", "first"][..],
        &["first", "edit"],
        &["first.success"],
        &["rows"],
    ] {
        assert!(events(&base, names, None).is_err());
    }
    assert!(events(&base, &["first"], Some("second")).is_err());
    assert!(events(&base, &[], Some("missing")).is_err());
    for text in [
        source("hug.table(rows, refresh_on=(first.success, # keep\n second.success))"),
        source("hug.table(rows, refresh_on=first.success, notify_peers='workshop')"),
        source("hug.table(rows, refresh_on=first.success, invalidate_on=second.success)"),
        source("hug.table(rows, invalidate_on=(first.success,))"),
        source("hug.table(rows, refresh_on=unknown.success)"),
        source("hug.table(rows, refresh_on=(first.success,first.success))"),
        source("hug.table(rows, **options)"),
        base.replace("hug.form(edit)", "hug.form(add)"),
        base.replace("first, hug.row", "first, first, hug.row"),
        base.replace("second, hug.table", "hug.table"),
        base.replace("hug.table(rows)", "unknown(), hug.table(rows)"),
    ] {
        assert!(events(&text, &["second"], None).is_err(), "{text}");
        assert!(events(&text, &[], None).is_err(), "{text}");
    }
}
