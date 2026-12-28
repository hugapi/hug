use hug_author::{
    attach_page, change_route, duplicate_page, inspect_site, set_site, Component, Intent, Workspace,
};
use hug_render::Site;

const APP: &str = r#""""Café 🧾"""
from __future__ import annotations
import hug  # keep
from auth import member

# Keep this with the page.
@hug.page("/")
def home():
    return hug.heading("Home")

@hug.page("/archive", provide={"_actor": member})
def archive(*, _actor):
    return hug.text("History")

@hug.page("/unlisted")
def unlisted():
    return hug.text("Deliberately absent")
"#;

fn files(source: &str) -> Workspace {
    Workspace::from([
        ("app.py".into(), source.into()),
        (
            "auth.py".into(),
            "def member(request) -> str: raise PermissionError('never run')".into(),
        ),
    ])
}

fn theme() -> Site {
    Site {
        navigation: vec![
            ("Café #1".into(), "/".into()),
            ("Archive \"📦\"".into(), "/archive".into()),
        ],
        accent: Some("#225e98".into()),
        font: Some("system".into()),
        spacing: Some("comfortable".into()),
    }
}

#[test]
fn add_update_and_remove_preserve_other_bytes_and_show_guarded_links() {
    let source = APP.trim_end().replace('\n', "\r\n");
    let mut workspace = files(&source);
    assert_eq!(inspect_site(&workspace, "app.py").unwrap(), None);
    let proposal = set_site(&workspace, "app.py", Some(&theme())).unwrap();
    assert_eq!(workspace["app.py"], source);
    let out = &proposal.files["app.py"];
    assert!(out.contains("from auth import member\r\nhug.site("));
    assert!(!out.replace("\r\n", "").contains('\n'));
    assert!(!out.ends_with('\n'));
    assert_eq!(out.matches("/unlisted").count(), 1);
    let review = proposal.review.join(" ");
    assert!(review.contains("/archive") && review.contains("provider"));
    assert!(!review.contains("never run"));
    assert_eq!(proposal.pages[1].root.kind, "opaque");
    workspace.extend(proposal.files);
    let mut current = inspect_site(&workspace, "app.py").unwrap().unwrap();
    assert_eq!(current, theme());
    current.font = Some("mono".into());
    workspace.extend(
        set_site(&workspace, "app.py", Some(&current))
            .unwrap()
            .files,
    );
    assert_eq!(inspect_site(&workspace, "app.py").unwrap(), Some(current));
    let cleared = set_site(&workspace, "app.py", None).unwrap();
    assert_eq!(cleared.files["app.py"], source);
}

#[test]
fn navigation_is_explicit_and_labels_cannot_inject_source() {
    let mut workspace = files(APP);
    let mut site = Site {
        accent: Some("#225e98".into()),
        ..Default::default()
    };
    workspace.extend(set_site(&workspace, "app.py", Some(&site)).unwrap().files);
    assert!(!workspace["app.py"].contains("navigation="));
    site.navigation = vec![("x\"); run() #".into(), "/".into())];
    workspace.extend(set_site(&workspace, "app.py", Some(&site)).unwrap().files);
    assert_eq!(inspect_site(&workspace, "app.py").unwrap(), Some(site));
    assert_eq!(workspace["app.py"].matches("hug.site(").count(), 1);
}

#[test]
fn ambiguous_or_dynamic_settings_are_never_overwritten() {
    for statement in [
        "hug.site()\nhug.site()",
        "if ready: hug.site()",
        "def f(): hug.site()",
        "factory = hug.site",
        "from hug import site as choose\nchoose()",
        "s = hug.site()",
        "hug.site(**options)",
        "hug.site(font=choose())",
        "hug.site(accent='#ffffff')",
        "hug.site(navigation=[('A', '/'), ('B', '/')])",
        "hug.site(navigation=[('A', route)])",
        "hug.site(navigation=[(f'{value}', '/')])",
        "hug.site(navigation=[('A','https://example.org/')])",
        "hug.site(navigation=[('A','/gone')]) # preserve this decision",
        "hug.site(navigation=[('A', '/')], css='color')",
        "__hug_site__ = config",
    ] {
        let source = format!("{APP}\n{statement}\n");
        let workspace = files(&source);
        assert!(inspect_site(&workspace, "app.py").is_err(), "{statement}");
        assert!(
            set_site(&workspace, "app.py", Some(&theme())).is_err(),
            "{statement}"
        );
        assert!(set_site(&workspace, "app.py", None).is_err(), "{statement}");
    }
}

#[test]
fn only_explicit_site_repair_may_resolve_a_missing_destination() {
    let declaration = "hug.site(navigation=[('Old', '/gone')], font='mono')\n";
    let app =
        format!("import hug\n{declaration}\n@hug.page('/')\ndef home(): return hug.text('OK')\n");
    let workspace = files(&app);
    let dest = Intent::CreatePage {
        path: "app.py".into(),
        name: "new_page".into(),
        route: "/gone".into(),
        root: Component::Text { text: "New".into() },
    };
    for errors in [
        inspect_site(&workspace, "app.py").unwrap_err(),
        attach_page(&workspace, &dest).unwrap_err(),
        duplicate_page(&workspace, "app.py", "home", "copy", "/gone").unwrap_err(),
        change_route(&workspace, "app.py", "home", "/gone").unwrap_err(),
    ] {
        assert!(errors[0].contains("missing destinations"), "{errors:?}");
    }

    let mut replacement = Site {
        navigation: vec![("Home".into(), "/".into())],
        font: Some("mono".into()),
        ..Default::default()
    };
    let proposal = set_site(&workspace, "app.py", Some(&replacement)).unwrap();
    assert!(proposal.review.join(" ").contains("missing destinations"));
    let mut repaired = workspace.clone();
    repaired.extend(proposal.files);
    assert_eq!(
        inspect_site(&repaired, "app.py").unwrap(),
        Some(replacement.clone())
    );
    for proposal in [
        attach_page(&repaired, &dest).unwrap(),
        duplicate_page(&repaired, "app.py", "home", "copy", "/gone").unwrap(),
    ] {
        assert_eq!(
            inspect_site(&proposal.files, "app.py").unwrap(),
            Some(replacement.clone())
        );
    }
    replacement.navigation[0].1 = "/another-missing".into();
    assert!(set_site(&workspace, "app.py", Some(&replacement)).is_err());
    let cleared = set_site(&workspace, "app.py", None).unwrap();
    assert_eq!(cleared.files["app.py"], app.replace(declaration, ""));
    assert!(change_route(&cleared.files, "app.py", "home", "/gone").is_ok());
    assert_eq!(workspace["app.py"], app);
}

#[test]
fn missing_link_does_not_override_conflicting_or_unknown_destinations() {
    for declaration in [
        "@hug.get('/api')\ndef data(): return []",
        "@hug.page('/api')\ndef data(): return computed_layout()",
        "@hug.page('/api', template='archive.html')\ndef data(): return {}",
    ] {
        let workspace = files(&format!(
            "import hug\nhug.site(navigation=[('Old', '/gone'), ('Other', '/api')])\n\
            @hug.page('/')\ndef home(): return hug.text('Home')\n{declaration}\n"
        ));
        assert!(set_site(&workspace, "app.py", None).is_err());
        assert!(set_site(&workspace, "app.py", Some(&Site::default())).is_err());
    }
}

#[test]
fn deny_templates_other_surfaces_missing_and_conflicting_destinations() {
    for route in [
        "@hug.page('/archive', template='archive.html')\ndef archive(): return {}",
        "@hug.page('/archive')\ndef archive(): return render()",
        "@hug.get('/archive')\ndef archive(): return []",
        "@hug.ui('/archive')\ndef archive(): return 'result'",
        "@hug.page('/archive')\ndef archive(): return hug.text('OK')\n@hug.get('/archive')\ndef other(): return []",
        "@hug.page('/archive',provide=dynamic)\ndef archive(*, _actor): return hug.text('OK')",
        "",
    ] {
        let app=format!("import hug\n@hug.page('/')\ndef home(): return hug.text('OK')\n{route}\n");
        assert!(set_site(&files(&app),"app.py",Some(&theme())).is_err(),"{route}");
    }
    let mut workspace = files(APP);
    workspace.remove("auth.py");
    assert!(set_site(&workspace, "app.py", Some(&theme())).is_err());
}

#[test]
fn decline_edits_that_could_drop_comments_or_other_statements() {
    for declaration in [
        "hug.site( # keep\n    font='mono',\n)",
        "hug.site(font='mono') # keep",
        "# keep\nhug.site(font='mono')",
        "hug.site(font='mono'); other()",
    ] {
        let source = format!("{APP}\n{declaration}\n");
        let workspace = files(&source);
        assert!(
            set_site(&workspace, "app.py", Some(&theme())).is_err(),
            "{declaration}"
        );
        assert!(
            set_site(&workspace, "app.py", None).is_err(),
            "{declaration}"
        );
    }
}

#[test]
fn route_move_requires_explicit_link_removal_first() {
    let mut workspace = files(APP);
    workspace.extend(
        set_site(&workspace, "app.py", Some(&theme()))
            .unwrap()
            .files,
    );
    let err = hug_author::change_route(&workspace, "app.py", "archive", "/past").unwrap_err();
    assert!(err[0].contains("navigation"));
    let mut trimmed = theme();
    trimmed.navigation.pop();
    workspace.extend(
        set_site(&workspace, "app.py", Some(&trimmed))
            .unwrap()
            .files,
    );
    workspace.extend(
        hug_author::change_route(&workspace, "app.py", "archive", "/past")
            .unwrap()
            .files,
    );
    assert_eq!(inspect_site(&workspace, "app.py").unwrap(), Some(trimmed));
}

#[test]
fn templates_and_asset_prefixes_cannot_supply_destinations() {
    let only_template = "import hug\n@hug.page('/', template='home.html')\ndef home(): return {}\n";
    assert!(set_site(&files(only_template), "app.py", Some(&Site::default())).is_err());
    let app = format!(
        "{}\nhug.assets('/docs',directory='static')",
        APP.replace("/archive", "/docs/archive")
    );
    let mut site = theme();
    site.navigation[1].1 = "/docs/archive".into();
    assert!(set_site(&files(&app), "app.py", Some(&site)).is_err());
}

#[test]
fn removal_respects_the_last_composed_page_even_when_no_navigation_is_set() {
    let app="import hug\nhug.site(accent=None,font='mono')\n@hug.page('/home')\ndef home(): return hug.text('OK')\n@hug.get('/ping')\ndef ping(): return 'pong'\n";
    let mut workspace = files(app);
    let current = inspect_site(&workspace, "app.py").unwrap().unwrap();
    assert_eq!(current.accent, None);
    assert_eq!(current.font.as_deref(), Some("mono"));
    let err = hug_author::remove_page(&workspace, "app.py", "home").unwrap_err();
    assert!(
        err[0].contains("at least one literal composed page"),
        "{err:?}"
    );
    workspace.extend(set_site(&workspace, "app.py", None).unwrap().files);
    assert!(hug_author::remove_page(&workspace, "app.py", "home").is_ok());
}

#[test]
fn route_edits_without_site_keep_their_original_source_requirements() {
    let app="VERSION = 3\nimport hug\n@hug.page('/home')\ndef home(): return hug.text('site')\n@hug.get('/ping')\ndef ping(): return 'pong'\n";
    let workspace = files(app);
    assert!(hug_author::change_route(&workspace, "app.py", "home", "/new").is_ok());
    assert!(hug_author::remove_page(&workspace, "app.py", "home").is_ok());
}

#[test]
fn displaying_unstyled_pages_does_not_require_a_clean_import_gap() {
    use hug_author::existing_site;
    let app = "VERSION = 3\nimport hug\n@hug.page('/')\ndef home(): return hug.heading('Home')\n";
    let mut files = Workspace::from([("app.py".into(), app.into())]);
    assert_eq!(existing_site(&files, "app.py").unwrap(), None);
    assert!(inspect_site(&files, "app.py").is_err());
    files.insert(
        "app.py".into(),
        format!("{app}hug.site(font=preference())\n"),
    );
    assert!(existing_site(&files, "app.py").is_err());
    files.insert(
        "app.py".into(),
        format!(
            "{}hug.site(font='mono')\n",
            app.trim_start_matches("VERSION = 3\n")
        ),
    );
    assert_eq!(
        existing_site(&files, "app.py")
            .unwrap()
            .unwrap()
            .font
            .as_deref(),
        Some("mono")
    );
}

#[test]
fn navigation_candidates_preserve_source_order_without_activating_routes() {
    let source=format!("{APP}\n@hug.get('/api')\ndef api(): return 1\n@hug.page('/blog',template='a.html')\ndef blog(): return {{}}\n");
    let workspace = files(&source);
    let routes = hug_author::site_routes(&workspace, "app.py").unwrap();
    let summary = routes
        .iter()
        .map(|r| (r.name.as_str(), r.route.as_str(), r.guarded))
        .collect::<Vec<_>>();
    assert_eq!(
        summary,
        [
            ("home", "/", false),
            ("archive", "/archive", true),
            ("unlisted", "/unlisted", false)
        ]
    );
    assert_eq!(workspace["app.py"], source);
    let stale = files(&format!(
        "{source}\nhug.site(navigation=[('Lost','/lost')])\n"
    ));
    assert_eq!(hug_author::site_routes(&stale, "app.py").unwrap(), routes);
    assert!(inspect_site(&stale, "app.py").is_err());
    let mut absent = workspace;
    absent.remove("auth.py");
    assert!(hug_author::site_routes(&absent, "app.py")
        .unwrap()
        .iter()
        .all(|c| c.name != "archive"));
}

#[test]
fn shared_sections_are_eligible_without_inlining_their_contents() {
    let source = APP
        .replace(
            "# Keep this with the page.",
            "def credit(): return hug.text('Copyright')",
        )
        .replace(
            "return hug.heading(\"Home\")",
            "return hug.column(hug.heading('Home'), credit())",
        )
        .replace(
            "return hug.text(\"History\")",
            "return hug.column(credit(), hug.text('History'))",
        );
    let workspace = files(&source);
    let proposal = set_site(&workspace, "app.py", Some(&theme())).unwrap();
    assert_eq!(proposal.files["app.py"].matches("credit()").count(), 3);
    assert!(proposal.review.join(" ").contains("/archive"));
}

#[test]
fn repair_dialog_gets_exact_literal_settings_but_cannot_authorize_a_broken_preview() {
    let mut workspace = files(APP);
    assert_eq!(
        hug_author::site_for_repair(&workspace, "app.py").unwrap(),
        None
    );
    workspace.extend(
        set_site(&workspace, "app.py", Some(&theme()))
            .unwrap()
            .files,
    );
    let mut changed =
        workspace["app.py"].replace("@hug.page(\"/archive\"", "@hug.page(\"/history\"");
    workspace.insert("app.py".into(), changed.clone());
    assert!(inspect_site(&workspace, "app.py").is_err());
    assert_eq!(
        hug_author::site_for_repair(&workspace, "app.py").unwrap(),
        Some(theme())
    );
    changed = changed.replace("font=\"system\"", "font=pick_font()");
    workspace.insert("app.py".into(), changed);
    assert!(hug_author::site_for_repair(&workspace, "app.py").is_err());
}

#[test]
fn household_clock_has_four_verified_destinations_without_importing_python() {
    let app = include_str!("../../../examples/household_clock/app.py");
    let files = Workspace::from([("app.py".to_string(), app.to_string())]);
    let site = inspect_site(&files, "app.py").unwrap().unwrap();
    assert_eq!(site.navigation.len(), 4);
}
