use hug_author::{change_route, duplicate_page, remove_page, rename_page, Workspace};

fn app(option: &str) -> Workspace {
    let source = format!(
        r#"import hug
from accounts import identify

@hug.page('/help')
def help_page(): return hug.text("Help")

@hug.page('/', {option})
def home(*, _actor): return hug.text('Home')
"#
    );
    Workspace::from([
        ("app.py".into(), source),
        (
            "accounts.py".into(),
            "def identify(request) -> str: return authorized(request)".into(),
        ),
    ])
}

fn reject_all(files: &Workspace) {
    for result in [
        change_route(files, "app.py", "home", "/new"),
        duplicate_page(files, "app.py", "home", "backup", "/backup"),
        remove_page(files, "app.py", "home"),
        rename_page(files, "app.py", "home", "portal"),
    ] {
        let errors = result.unwrap_err();
        assert!(!errors.join(" ").contains("private-canary"));
    }
}

#[test]
fn never_return_computed_access_expressions_in_a_route_proposal() {
    for option in [
        "provide=configuration('private-canary')",
        "provide={'_actor': configuration('private-canary')}",
        "provide={configuration('private-canary'): identify}",
        "provide={**configuration('private-canary')}",
        "provide={'_actor': settings.identify}",
        "provide={'_actor': identify, '_other': second}",
        "provide=providers",
        "provide={'_actor': identify}, title=configuration('private-canary')",
    ] {
        let mut files = app(option);
        reject_all(&files);
        let public = files["app.py"].replace("home(*, _actor)", "home()");
        files.insert("app.py".into(), public);
        reject_all(&files);
    }
    for option in [
        "title=configuration('private-canary')",
        "template=configuration('private-canary')",
    ] {
        let mut files = app(option);
        *files.get_mut("app.py").unwrap() = files["app.py"].replace("home(*, _actor)", "home()");
        reject_all(&files);
    }
}

#[test]
fn missing_rebound_or_unverified_providers_block_every_page_management_edit() {
    let original = app("provide={'_actor': identify}");
    for provider in [
        "",
        "identify = factory()",
        "async def identify(request): return None",
        "def identify(request): return verify(request)\nidentify = alternate",
    ] {
        let mut current = original.clone();
        current.insert("accounts.py".into(), provider.into());
        reject_all(&current);
    }
    let mut missing = original;
    missing.remove("accounts.py");
    reject_all(&missing);
    let mut handwritten = app("provide={'_actor': identify}");
    handwritten.insert(
        "app.py".into(),
        r#"import hug
@hug.page(path='/old', provide={'_actor': identify})
def home(*, _actor):
    return hug.text("/old") if allowed(_actor) else fallback()
"#
        .into(),
    );
    assert!(change_route(&handwritten, "app.py", "home", "/new").is_err());
    let unresolved = handwritten["app.py"].replace(" if allowed(_actor) else fallback()", "");
    handwritten.insert("app.py".into(), unresolved);
    assert!(change_route(&handwritten, "app.py", "home", "/new").is_err());
}

#[test]
fn require_a_resolved_guard_and_literal_body_but_retain_public_templates() {
    let mut files = app("provide={'_actor': identify}");
    let source = files["app.py"].clone();
    let moved = change_route(&files, "app.py", "home", "/new").unwrap();
    assert!(moved.review.join(" ").contains("identify in accounts.py"));
    assert_eq!(
        moved.files["app.py"],
        source.replace("page('/',", "page('/new',")
    );
    files.insert(
        "app.py".into(),
        source.replace("hug.text('Home')", "page_for(_actor)"),
    );
    assert!(change_route(&files, "app.py", "home", "/new").is_err());
    for option in [
        "template='index.html'",
        "title='Hello'",
        "provide=None",
        "provide={}",
    ] {
        let mut public = app(option);
        let source = public["app.py"]
            .replace("home(*, _actor)", "home()")
            .replace("hug.text('Home')", "build_page()");
        public.insert("app.py".into(), source.clone());
        let moved = change_route(&public, "app.py", "home", "/new").unwrap();
        assert_eq!(
            moved.files["app.py"],
            source.replace("page('/',", "page('/new',")
        );
    }
}

#[test]
fn keep_shared_sections_and_their_guarded_callers() {
    let mut files = app("provide={'_actor': identify}");
    let source = files["app.py"]
        .replace(
            "@hug.page('/help')",
            "def note(): return hug.text('Note')\n\n@hug.page('/help')",
        )
        .replace("hug.text('Home')", "hug.column(note())")
        .replace("hug.text(\"Help\")", "hug.column(note())");
    files.insert("app.py".into(), source.clone());
    let moved = change_route(&files, "app.py", "home", "/new").unwrap();
    assert_eq!(
        moved.files["app.py"],
        source.replace("page('/',", "page('/new',")
    );
    assert_eq!(moved.pages[0].root.children[0].kind, "section");
    assert_eq!(moved.pages[1].root.kind, "opaque");
}
