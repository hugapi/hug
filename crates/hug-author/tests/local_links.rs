use hug_author::{
    attach_page, change_route, copy_component, duplicate_page, insert_component, move_component,
    remove_component, remove_page, Component, Intent, Proposal, Target, Workspace,
};

const APP: &str = r#"import hug

def identify(request) -> str: raise PermissionError

@hug.page("/shop", provide={"_actor": identify})
def shop(*, _actor):
    return hug.text("Inventory")

@hug.page("/")
def home():
    return hug.column(
        hug.text("Welcome"),
        hug.link("Browse", "/sh\x6fp"),
    )
"#;

fn app(source: &str) -> Workspace {
    Workspace::from([("app.py".into(), source.into())])
}

fn link(label: &str, path: &str) -> Component {
    Component::Link {
        label: label.into(),
        path: path.into(),
    }
}

fn guarded(proposal: Proposal) {
    let review = proposal.review.join("\n");
    assert!(
        review.contains("/shop")
            && review.contains("guarded")
            && review.contains("grants no access"),
        "{review}"
    );
}

#[test]
fn review_existing_local_destinations_and_quote_labels() {
    let files = app(APP);
    let intent = Intent::CreatePage {
        path: "app.py".into(),
        name: "catalog".into(),
        route: "/catalog".into(),
        root: Component::Row {
            children: vec![link("Back", "/"), link("Book \"A\" 📕", "/shop")],
        },
    };
    let proposal = attach_page(&files, &intent).unwrap();
    assert!(proposal.files["app.py"].contains(r#"hug.link("Book \"A\" 📕", "/shop")"#));
    assert!(proposal
        .review
        .join("\n")
        .contains("no page access provider"));
    guarded(proposal);
    guarded(
        insert_component(
            &files,
            "app.py",
            "home",
            &[],
            0,
            &link("Enter", "/shop"),
            None,
        )
        .unwrap(),
    );
}

#[test]
fn protected_source_requires_the_exact_provider() {
    let files = app(APP);
    let insert =
        |actor| insert_component(&files, "app.py", "shop", &[], 1, &link("Home", "/"), actor);
    let actor = Target {
        path: "app.py".into(),
        name: "identify".into(),
    };
    assert!(insert(None).is_err());
    assert!(insert(Some(&actor)).is_ok());
    let actor = Target {
        path: "app.py".into(),
        name: "wrong".into(),
    };
    assert!(insert(Some(&actor)).is_err());
}

#[test]
fn moves_copies_and_duplication_retain_escaped_guarded_links() {
    let files = app(APP);
    for proposal in [
        copy_component(&files, "app.py", "home", &[1], &[], 0, None),
        move_component(&files, "app.py", "home", &[1], &[], 0, None),
        duplicate_page(&files, "app.py", "home", "another", "/another"),
    ] {
        let change = proposal.unwrap();
        assert!(change.files["app.py"].contains(r#"hug.link("Browse", "/sh\x6fp")"#));
        guarded(change);
    }
}

#[test]
fn route_changes_require_resolving_incoming_links_first() {
    for expr in [r#""/shop""#, r#""/sh\x6fp""#, r#""/sh" "op""#, "value"] {
        let files = app(&APP.replace(r#""/sh\x6fp""#, expr));
        assert!(
            change_route(&files, "app.py", "shop", "/store").is_err(),
            "{expr}"
        );
        assert!(remove_page(&files, "app.py", "shop").is_err(), "{expr}");
        if expr != "value" {
            assert!(change_route(&files, "app.py", "home", "/welcome").is_ok());
        }
    }
    let files = app(APP);
    let removed = remove_component(&files, "app.py", "home", &[1], None)
        .unwrap()
        .files;
    assert!(change_route(&removed, "app.py", "shop", "/store").is_ok());
    assert!(remove_page(&removed, "app.py", "shop").is_ok());
}

#[test]
fn incoming_link_inside_a_conditional_is_read_only_and_protects_the_route() {
    let files = app(&APP.replace(
        "    return hug.column(",
        "    if hidden(): return hug.text('Closed')\n    return hug.column(",
    ));
    assert!(change_route(&files, "app.py", "shop", "/store")
        .unwrap_err()
        .join(" ")
        .contains("links"));
    assert!(remove_page(&files, "app.py", "shop").is_err());
    assert!(duplicate_page(&files, "app.py", "home", "another", "/another").is_err());
}

#[test]
fn no_guessing_unknown_external_or_unverified_destinations() {
    let mut files = app(&format!("{APP}\n@hug.get('/api')\ndef api(): return 1\n"));
    files.insert(
        "other.py".into(),
        "import hug\n@hug.page('/other')\ndef other(): return hug.text('Elsewhere')\n".into(),
    );
    for (label, path) in [
        ("", "/"),
        ("a\nb", "/"),
        ("Open", "/other"),
        ("Open", "//elsewhere"),
        ("Open", "/api"),
        ("Open", "/shop/"),
        ("Open", "/{id}"),
    ] {
        assert!(
            insert_component(&files, "app.py", "home", &[], 0, &link(label, path), None).is_err(),
            "{label:?} {path}"
        );
    }
    for source in [
        APP.replace("identify}", "resolve()}"),
        APP.replace(r#""/sh\x6fp""#, "dynamic()"),
        APP.replace("/shop", "/store"),
    ] {
        let files = app(&source);
        assert!(copy_component(&files, "app.py", "home", &[1], &[], 0, None).is_err());
        assert!(duplicate_page(&files, "app.py", "home", "another", "/another").is_err());
    }
}

#[test]
fn saved_edit_keeps_comments_and_unmodified_spelling_and_repairs_missing_destinations() {
    let source = APP
        .replace(r#""Browse", "#, "'Browse',  # Keep 📚\n            ")
        .replace('\n', "\r\n");
    let files = app(&source);
    let edit =
        |label, path| hug_author::set_link(&files, "app.py", "home", &[1], label, path, None);
    let changed = edit("Buy \"books\"", "/shop").unwrap();
    assert_eq!(
        changed.files["app.py"],
        source.replace("'Browse'", r#""Buy \"books\"""#)
    );
    guarded(changed);
    let home = edit("Home", "/").unwrap();
    assert_eq!(
        home.files["app.py"],
        source
            .replace("'Browse'", "\"Home\"")
            .replace(r#""/sh\x6fp""#, "\"/\"")
    );
    assert!(change_route(&home.files, "app.py", "shop", "/store").is_ok());
    let stale = app(&source.replace("/shop", "/store"));
    let repair =
        hug_author::set_link(&stale, "app.py", "home", &[1], "Browse", "/store", None).unwrap();
    assert_eq!(
        repair.files["app.py"],
        stale["app.py"].replace(r#""/sh\x6fp""#, "\"/store\"")
    );
    for (label, dest) in [
        ("Browse", "/shop"),
        ("Browse", "/missing"),
        ("Browse", "//host"),
        (" ", "/"),
        ("a\nb", "/"),
    ] {
        assert!(edit(label, dest).is_err());
    }
    assert!(hug_author::set_link(&files, "app.py", "home", &[0], "Home", "/", None).is_err());
}

#[test]
fn saved_edits_refuse_opaque_calls_and_require_the_page_provider() {
    let actor = Target {
        path: "app.py".into(),
        name: "identify".into(),
    };
    let files = app(&APP.replace("hug.text(\"Inventory\")", "hug.link('Back', '/')"));
    assert!(hug_author::set_link(&files, "app.py", "shop", &[], "Home", "/", None).is_err());
    let edit =
        hug_author::set_link(&files, "app.py", "shop", &[], "Home", "/", Some(&actor)).unwrap();
    assert_eq!(
        edit.files["app.py"],
        files["app.py"].replace("'Back'", "\"Home\"")
    );
    let opaque = app(&APP.replace(r#""/sh\x6fp""#, "destination()"));
    assert!(hug_author::set_link(&opaque, "app.py", "home", &[1], "Home", "/", None).is_err());
}
