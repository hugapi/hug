use hug_author::{
    asset_mounts, asset_prefixes, attach_page, copy_component, duplicate_page, insert_component,
    move_component, remove_component, set_image, Component, Intent, Target, Workspace,
};

const APP: &str = r#"import hug

hug.assets('/assets', directory="not-on-disk")
hug.assets(prefix='/gallery/media', directory='public/photos')

def identify(request) -> str: raise PermissionError

@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.image("/assets/door.jpg", alt="Entrance")

@hug.page("/")
def home():
    return hug.column(
        hug.text("Library"),
        hug.image('/assets/desk\x2epng',  # Keep 📦
                  alt='Return slot'),
    )
"#;

fn app(text: &str) -> Workspace {
    Workspace::from([("app.py".into(), text.into())])
}

fn image(path: &str, alt: &str) -> Component {
    Component::Image {
        path: path.into(),
        alt: alt.into(),
    }
}

#[test]
fn mount_discovery_and_authoring_need_no_files_or_directory_disclosure() {
    let files = app(APP);
    assert_eq!(
        asset_mounts(&files, "app.py").unwrap(),
        [
            ("/assets".into(), "not-on-disk".into()),
            ("/gallery/media".into(), "public/photos".into())
        ]
    );
    assert_eq!(
        asset_prefixes(&files, "app.py").unwrap(),
        ["/assets", "/gallery/media"]
    );
    let proposal = attach_page(
        &files,
        &Intent::CreatePage {
            path: "app.py".into(),
            name: "photos".into(),
            route: "/photos".into(),
            root: Component::Row {
                children: vec![
                    image("/gallery/media/room.WEBP", "Room \"A\""),
                    image("/assets/star.gif", ""),
                ],
            },
        },
    )
    .unwrap();
    let text = &proposal.files["app.py"];
    assert!(text.starts_with(APP));
    assert!(text.contains(r#"hug.image("/gallery/media/room.WEBP", alt="Room \"A\"")"#));
    assert!(text.contains(r#"hug.image("/assets/star.gif", alt="")"#));
    let review = proposal.review.join("\n");
    for expected in ["/gallery/media/room.WEBP", "decorative", "does not protect"] {
        assert!(review.contains(expected), "{review}");
    }
    assert!(!review.contains("not-on-disk") && !review.contains("public/photos"));
    let insert = insert_component(
        &files,
        "app.py",
        "home",
        &[],
        0,
        &image("/assets/front.JpEg", "Door"),
        None,
    )
    .unwrap();
    assert_eq!(insert.files["app.py"].matches("hug.assets(").count(), 2);
}

#[test]
fn reject_unknown_hidden_ambiguous_and_conditional_mounts() {
    for mount in [
        "hug.assets('/assets', directory=lookup())",
        "hug.assets(prefix, directory='public')",
        "hug.assets('/assets')",
        "hug.assets('/assets', directory='../private')",
        "hug.assets('/assets', directory='/private')",
        "hug.assets('/assets', directory='.hidden')",
        "hug.assets('/assets', directory='public', **opts)",
        "hug.assets('/assets', directory='public', allow=True)",
        "if enabled: hug.assets('/assets', directory='public')",
        "hug.assets('/assets', directory='public')\nhug.assets('/assets/sub', directory='more')",
        "hug.assets('/assets', directory='public')\n@hug.get('/assets/{name}')\ndef get(name: str): pass",
    ] {
        let text=format!("import hug\n{mount}\n");
        assert!(asset_prefixes(&app(&text),"app.py").is_err(),"{text}");
    }
    for text in [
        "hug.assets('/assets', directory='public')\nimport hug",
        "import hug\nhug = app\nhug.assets('/assets',directory='public')",
    ] {
        assert!(asset_prefixes(&app(text), "app.py").is_err());
    }
}

#[test]
fn edit_only_changed_literals_and_preserve_guarded_sources() {
    let source = APP.replace('\n', "\r\n");
    let files = app(&source);
    let decorative =
        set_image(&files, "app.py", "home", &[1], "/assets/desk.png", "", None).unwrap();
    assert_eq!(
        decorative.files["app.py"],
        source.replace("'Return slot'", r#""""#)
    );
    let both = set_image(
        &files,
        "app.py",
        "home",
        &[1],
        "/gallery/media/book.JPG",
        "Book 📖",
        None,
    )
    .unwrap();
    assert_eq!(
        both.files["app.py"],
        source
            .replace(r#"'/assets/desk\x2epng'"#, r#""/gallery/media/book.JPG""#)
            .replace("'Return slot'", r#""Book 📖""#)
    );
    let edit = |actor| {
        set_image(
            &files,
            "app.py",
            "desk",
            &[],
            "/assets/new.jpg",
            "Entrance",
            actor,
        )
    };
    assert!(edit(None).is_err());
    let actor = Target {
        path: "app.py".into(),
        name: "identify".into(),
    };
    assert_eq!(
        edit(Some(&actor)).unwrap().files["app.py"],
        source.replace("door.jpg", "new.jpg")
    );
    let wrong = Target {
        path: "app.py".into(),
        name: "wrong".into(),
    };
    assert!(edit(Some(&wrong)).is_err());
}

#[test]
fn invalid_unmounted_and_opaque_edits_are_refused() {
    let mut files = app(APP);
    files.insert(
        "other.py".into(),
        "import hug\nhug.assets('/other', directory='public')".into(),
    );
    for (path, alt) in [
        ("/assets2/desk.png", "a"),
        ("/other/desk.png", "a"),
        ("/assets/.hidden.png", "a"),
        ("/assets/desk.svg", "a"),
        ("/assets/desk.png", " "),
        ("/assets/desk.png", "a\nb"),
        ("/assets/%2e.png", "a"),
        ("/assets/desk.png?x=1", "a"),
        ("//host/desk.png", "a"),
    ] {
        assert!(
            set_image(&files, "app.py", "home", &[1], path, alt, None).is_err(),
            "{path}"
        );
        assert!(
            insert_component(&files, "app.py", "home", &[], 0, &image(path, alt), None).is_err(),
            "{path}"
        );
    }
    assert!(set_image(
        &files,
        "app.py",
        "home",
        &[1],
        "/assets/desk.png",
        "Return slot",
        None
    )
    .is_err());
    let dynamic = app(&APP.replace("'Return slot'", "description()"));
    assert!(set_image(
        &dynamic,
        "app.py",
        "home",
        &[1],
        "/assets/desk.png",
        "Return slot",
        None
    )
    .is_err());
}

#[test]
fn moving_and_copying_recheck_mounts_while_removal_preserves_the_registration() {
    let source = APP.replace("  # Keep 📦", "");
    let files = app(&source);
    let stale = app(&source.replace("'/assets'", "'/archive'"));
    for (input, ok) in [(&files, true), (&stale, false)] {
        assert_eq!(
            copy_component(input, "app.py", "home", &[1], &[], 0, None).is_ok(),
            ok
        );
        assert_eq!(
            move_component(input, "app.py", "home", &[1], &[], 0, None).is_ok(),
            ok
        );
        assert_eq!(
            duplicate_page(input, "app.py", "home", "catalog", "/catalog").is_ok(),
            ok
        );
    }
    let removed = remove_component(&files, "app.py", "home", &[1], None).unwrap();
    assert_eq!(
        asset_prefixes(&removed.files, "app.py").unwrap(),
        ["/assets", "/gallery/media"]
    );
    let repair = set_image(
        &stale,
        "app.py",
        "home",
        &[1],
        "/archive/desk.png",
        "Return slot",
        None,
    )
    .unwrap();
    assert!(repair.files["app.py"].contains("/archive/desk.png"));
}
