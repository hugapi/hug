//! Guarded generation must refuse ambiguous authority before proposing source.
use hug_author::{
    actor_candidate, attach_with_actor, plan, plan_with_actor, Component, Intent, Target, Workspace,
};
use std::path::Path;

const PROVIDER: &str = "def identify(request) -> str: return 'member'\n";
const ACTION: &str = "def save(text: str, *, _actor: str): return text\n";

fn selectable(source: &str) -> bool {
    hug_source::symbols_from_text(Path::new("auth.py"), source)
        .unwrap()
        .iter()
        .any(|symbol| actor_candidate(source, symbol))
}

fn provider() -> Target {
    Target {
        path: "auth.py".into(),
        name: "identify".into(),
    }
}

fn workspace(auth: &str, action: &str) -> Workspace {
    Workspace::from([
        ("auth.py".into(), auth.into()),
        ("tasks.py".into(), action.into()),
    ])
}

fn editor() -> Intent {
    Intent::CreatePage {
        path: "app.py".into(),
        name: "home".into(),
        route: "/".into(),
        root: Component::Form {
            target: Target {
                path: "tasks.py".into(),
                name: "save".into(),
            },
            binding: "editor".into(),
            button: None,
            clear_on_success: vec![],
            focus_on_success: None,
        },
    }
}

#[test]
fn explicit_actor_binding_does_not_relax_public_planning() {
    for signature in ["text: str, *, _actor: str", "text: str, _actor"] {
        let files = workspace(PROVIDER, &format!("def save({signature}): return text"));
        assert!(plan(&files, &editor()).is_err());
        let result = plan_with_actor(&files, &editor(), &provider()).unwrap();
        assert_eq!(result.files.len(), 1);
        let source = &result.files["app.py"];
        assert!(source.contains("from auth import identify"));
        assert!(source.contains(r#"provide={"_actor": identify}"#));
        assert!(source.contains("def home(*, _actor):"));
        assert!(result
            .review
            .iter()
            .any(|item| item.contains("auth.identify")));
        assert!(!result
            .review
            .iter()
            .any(|item| item.contains("No access provider")));
    }
}

#[test]
fn provider_requires_one_regular_request_and_a_synchronous_string_result() {
    assert!(selectable(PROVIDER));
    for declaration in [
        "def identify() -> str: return 'member'",
        "def identify(actor) -> str: return 'member'",
        "def identify(request=None) -> str: return 'member'",
        "def identify(*, request) -> str: return 'member'",
        "def identify(request, /) -> str: return 'member'",
        "def identify(request, extra=None) -> str: return 'member'",
        "def identify(request, *args) -> str: return 'member'",
        "def identify(request, **kwargs) -> str: return 'member'",
        "def identify(request): return 'member'",
        "def identify(request) -> bool: return False",
        "async def identify(request) -> str: return 'member'",
        "def identify(request) -> str: yield 'member'",
        "@decorate\ndef identify(request) -> str: return 'member'",
    ] {
        assert!(!selectable(declaration), "{declaration}");
        let files = workspace(declaration, ACTION);
        assert!(
            plan_with_actor(&files, &editor(), &provider()).is_err(),
            "{declaration}"
        );
    }
}

#[test]
fn shadowed_or_ambiguous_provider_cannot_be_selected_in_either_module() {
    for other in [
        PROVIDER,
        "identify = alternate",
        "if flag: identify = alternate",
        "from other import identify",
        "from other import *",
    ] {
        let files = workspace(&format!("{PROVIDER}{other}\n"), ACTION);
        assert!(
            plan_with_actor(&files, &editor(), &provider()).is_err(),
            "{other}"
        );
        let mut files = workspace(PROVIDER, ACTION);
        files.insert(
            "app.py".into(),
            format!("import hug\nfrom auth import identify\n{other}\n"),
        );
        assert!(
            attach_with_actor(&files, &editor(), &provider()).is_err(),
            "{other}"
        );
    }
    let mut files = workspace(PROVIDER, ACTION);
    files.insert("Auth.py".into(), PROVIDER.into());
    assert!(plan_with_actor(&files, &editor(), &provider()).is_err());
}

#[test]
fn private_parameters_must_match_the_injected_identity() {
    for signature in [
        "_actor: str, /, text: str",
        "text: str, *, _actor: str, _database",
        "text: str, *, _actor: str, _permission='test-default'",
        "text: str, *, _actor: str, text: str",
        "text: str, *, _actor: str, _actor: str",
        "text: str, *, _actor: str = 'test-default'",
        "text: str, *, _actor: int",
        "text: str, *, _actor: str | None",
    ] {
        let files = workspace(PROVIDER, &format!("def save({signature}): return text"));
        let errors = plan_with_actor(&files, &editor(), &provider()).expect_err(signature);
        assert!(!errors.join(" ").contains("test-default"));
    }
}

#[test]
fn only_guarded_readers_may_require_the_verified_identity() {
    let files = workspace(PROVIDER, "def read(*, _actor: str): return []");
    let Intent::CreatePage {
        path, name, route, ..
    } = editor();
    let page = Intent::CreatePage {
        path,
        name,
        route,
        root: Component::Table {
            target: Target {
                path: "tasks.py".into(),
                name: "read".into(),
            },
            columns: vec!["text".into()],
            page_size: 10,
            refresh_on: None,
            refresh_every: None,
        },
    };
    assert!(plan(&files, &page).is_err());
    let proposal = plan_with_actor(&files, &page, &provider()).unwrap();
    assert!(proposal.review.join(" ").contains("tasks.read as _actor"));
    for args in [
        "_actor, /",
        "*, _actor=None",
        "*, _actor: int",
        "*, _actor, _tenant",
    ] {
        let invalid = workspace(PROVIDER, &format!("def read({args}): return []"));
        assert!(plan_with_actor(&invalid, &page, &provider()).is_err());
    }
    let shared = workspace(PROVIDER, "def read(): return []");
    let shared = plan_with_actor(&shared, &page, &provider()).unwrap();
    assert!(shared.review.join(" ").contains("Shared reader tasks.read"));
}

#[test]
fn shared_action_review_distinguishes_page_identity_from_action_inputs() {
    for (action, shared) in [("def save(text:str): return text", true), (ACTION, false)] {
        let proposal =
            plan_with_actor(&workspace(PROVIDER, action), &editor(), &provider()).unwrap();
        assert_eq!(
            proposal
                .review
                .iter()
                .any(|message| message.contains("Shared action tasks.save receives no account")),
            shared
        );
    }
}
