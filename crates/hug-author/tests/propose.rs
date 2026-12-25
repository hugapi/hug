use hug_author::{plan, propose, Component, Intent, Target, Workspace};

fn target(path: &str, name: &str) -> Target {
    Target {
        path: path.into(),
        name: name.into(),
    }
}

#[test]
fn shipping_uses_the_source_controls_and_a_reviewable_intent() {
    let files = Workspace::from([(
        "file.py".into(),
        include_str!("../../../examples/shipping/file.py").into(),
    )]);
    let targets = [target("file.py", "calculate_shipping")];
    let result = propose(&files, "app.py", "home", "/quote", &targets).unwrap();
    let candidate = &result.suggestions.candidates[0];
    assert_eq!(
        candidate
            .controls
            .iter()
            .map(|c| c.control)
            .collect::<Vec<_>>(),
        ["number", "checkbox"]
    );
    assert!(result.deferred.is_empty());
    assert!(result
        .review
        .iter()
        .any(|r| r.contains("No access provider")));
    let intent = result.intent.unwrap();
    let draft = plan(&files, &intent).unwrap();
    assert_eq!(draft.pages[0].route.as_deref(), Some("/quote"));
    let output = &draft.files["app.py"];
    assert!(output.contains("hug.form(calculate_shipping)"));
    assert!(!output.contains("weight") && !output.contains("international"));
    assert!(!files.contains_key("app.py"));
}

#[test]
fn independent_forms_keep_selection_order_and_avoid_name_collisions() {
    let files = Workspace::from([
        (
            "quote.py".into(),
            r#"from typing import Literal
raise RuntimeError('no import')
def price(speed: Literal['private-canary','slow']): pass
def price_form(amount:int): pass
def omitted(secret:str): pass
"#
            .to_string(),
        ),
        (
            "duration.py".into(),
            "def seconds(minutes:int): return minutes * 60".into(),
        ),
    ]);
    let targets = [
        target("duration.py", "seconds"),
        target("quote.py", "price"),
        target("quote.py", "price_form"),
    ];
    let request = || propose(&files, "app.py", "calculators", "/tools", &targets).unwrap();
    let first = request();
    let json = serde_json::to_string(&first).unwrap();
    assert_eq!(json, serde_json::to_string(&request()).unwrap());
    assert!(!json.contains("private-canary") && !json.contains("omitted"));
    let Intent::CreatePage {
        root: Component::Column { children },
        ..
    } = first.intent.as_ref().unwrap()
    else {
        panic!()
    };
    let forms = children
        .iter()
        .filter_map(|c| match c {
            Component::Form {
                target,
                binding,
                button,
                clear_on_success,
                focus_on_success,
            } => {
                assert!(
                    button.is_none() && clear_on_success.is_empty() && focus_on_success.is_none()
                );
                Some((target.name.as_str(), binding.as_str()))
            }
            Component::Heading { .. } => None,
            _ => panic!("unexpected inferred component"),
        })
        .collect::<Vec<_>>();
    assert_eq!(
        forms,
        [
            ("seconds", "seconds_form"),
            ("price", "price_form_2"),
            ("price_form", "price_form_form")
        ]
    );
}

#[test]
fn readers_and_existing_interfaces_require_manual_choices() {
    let files = Workspace::from([(
        "board.py".into(),
        include_str!("../../../examples/board/board.py").into(),
    )]);
    let mut targets = vec![
        target("board.py", "recent_posts"),
        target("board.py", "home"),
    ];
    let request =
        |targets: &[Target]| propose(&files, "app.py", "workspace", "/tasks", targets).unwrap();
    let pending = request(&targets);
    assert!(pending.intent.is_none());
    assert_eq!(pending.deferred.len(), 2);
    targets.push(target("board.py", "create_post"));
    let mixed = request(&targets);
    assert_eq!(mixed.deferred.len(), 2);
    assert!(mixed.review.iter().any(|s| s.contains("column")));
    let draft = plan(&files, mixed.intent.as_ref().unwrap()).unwrap();
    let python = &draft.files["app.py"];
    assert!(python.contains("hug.form(create_post)"));
    for forbidden in [
        "recent_posts",
        "refresh_on",
        "columns=",
        "provide=",
        "hug.table(",
    ] {
        assert!(!python.contains(forbidden));
    }
}

#[test]
fn malformed_private_and_ambiguous_targets_never_become_drafts() {
    let files = Workspace::from([(
        "tools.py".into(),
        "def add(n:int): pass\ndef _helper(n:int): pass\ndef save(n:int, _actor=None): pass".into(),
    )]);
    let add = target("tools.py", "add");
    for selection in [
        vec![],
        vec![add.clone(), add.clone()],
        vec![target("tools.py", "_helper")],
        vec![target("tools.py", "missing")],
        vec![target("tools.py", "save")],
        vec![target("../tools.py", "add")],
    ] {
        assert!(propose(&files, "app.py", "home", "/", &selection).is_err());
    }
    for (path, name, route) in [
        ("tools.py", "home", "/"),
        ("app.py", "add", "/"),
        ("app.py", "🌱", "/"),
        ("app.py", "home", "//other"),
    ] {
        assert!(propose(&files, path, name, route, std::slice::from_ref(&add)).is_err());
    }
}

#[test]
fn many_forms_share_the_source_budget_for_one_module() {
    let mut source = format!("# {}\n", "x".repeat(1024 * 1024));
    let mut selected = Vec::new();
    for index in 1..=17 {
        let name = format!("convert_{index}");
        source.push_str(&format!("def {name}(value: int): return value * {index}\n"));
        selected.push(target("units.py", &name));
    }
    let files = Workspace::from([("units.py".into(), source)]);
    let batch = propose(&files, "app.py", "home", "/", &selected).unwrap();
    assert_eq!(batch.suggestions.candidates.len(), selected.len());
    assert!(batch.deferred.is_empty());
    assert!(batch.intent.is_some());
}
