use hug_author::{inspect_site, set_site, Workspace};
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
        "hug.site(navigation=[('A','/gone')])",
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
