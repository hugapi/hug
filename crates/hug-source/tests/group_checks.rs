use hug_source::{
    adaptive, analyze_editor_workspace, check, check_text, resolve, symbols_from_text,
};
use std::{collections::BTreeMap, fs, path::Path};

fn codes(text: &str) -> Vec<&'static str> {
    check_text(Path::new("app.py"), text)
        .into_iter()
        .map(|issue| issue.code)
        .collect()
}

#[test]
fn independent_groups_only_collide_on_selected_mounts() {
    let declarations = r#"import hug
one = hug.Group("items", prefix="/items")
two = hug.Group("items", prefix="/items")
@one.get("/{sku}")
@two.route("GET", "/{sku}")
@one.cli("show", aliases=["view"])
@two.cli("view")
def read(sku: int): pass
one.put("/{sku}")(read)
hug.mount(one)
"#;
    for (selection, expected) in [
        ("", vec!["HUG-ROUTE-001", "HUG-CLI-001"]),
        (", cli=False", vec!["HUG-ROUTE-001"]),
        (", http=False", vec!["HUG-CLI-001"]),
        (", http=False, cli=False", vec![]),
        (", http=enabled", vec!["HUG-GROUP-001"]),
    ] {
        let text = format!("{declarations}hug.mount(two{selection})");
        assert_eq!(codes(&text), expected);
        for issue in check_text(Path::new("app.py"), &text) {
            if issue.severity == "error" {
                assert_eq!((issue.span.line, issue.related.unwrap().line), (11, 10));
            }
        }
    }
}

#[test]
fn nested_root_route_and_command_conflicts_follow_prefixes() {
    let declarations = r#"import hug
items = hug.Group("items", prefix="/items")
app = hug.Group(prefix="/api")
@items.get("/")
@items.cli("list")
def read(): pass
app.include(items, prefix="/v1", name="stock")
hug.mount(app)
"#;
    assert!(codes(declarations).is_empty());
    for (call, code) in [
        ("hug.get('/api/v1/items')(read)", "HUG-ROUTE-001"),
        ("hug.cli('stock')(read)", "HUG-CLI-001"),
        ("hug.assets('/api',directory='public')", "HUG-ROUTE-001"),
    ] {
        assert_eq!(codes(&format!("{declarations}{call}")), [code]);
    }
}

#[test]
fn grouped_routes_use_the_direct_path_and_selection_checks() {
    let text = r#"import hug
items = hug.Group()
@items.route(method="PUT", path="/{sku}")
def read(sku: int): pass
items.put("/{sku}")(read)
items.delete("/{other}")(read)
items.route("POST", "bad")(read)
items.route("GET", "/x/y", ["_secret"])(read)
items.route("PUT", "/x")
hug.route("PATCH", "/x")
items.route(method, "bad")(read)
"#;
    assert_eq!(
        codes(text),
        [
            "HUG-ROUTE-001",
            "HUG-ROUTE-001",
            "HUG-ROUTE-004",
            "HUG-ROUTE-003",
            "HUG-OUTPUT-001",
            "HUG-BINDING-001",
            "HUG-BINDING-001",
            "HUG-ROUTE-002",
            "HUG-ROUTE-003"
        ]
    );
}

#[test]
fn sibling_evidence_is_limited_to_the_selected_revision() {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("app.py");
    let app = "from items import items as stock\n@stock.route('PUT','/x')\ndef read(): pass";
    let sibling = "import hug\nitems = hug.Group()\nraise AssertionError";
    fs::write(&path, app).unwrap();
    fs::write(dir.path().join("items.py"), sibling).unwrap();
    assert!(check_text(&path, app).is_empty());
    assert!(symbols_from_text(&path, app).unwrap()[0]
        .authored_surfaces
        .is_empty());
    assert_eq!(
        resolve(dir.path(), "app.py:read")
            .unwrap()
            .authored_surfaces,
        ["put"]
    );
    assert!(adaptive::has_registration(&path).unwrap());
    assert_eq!(check(&path).unwrap()[0].severity, "unresolved");
    for (buffer, count) in [
        (sibling, 1),
        ("items = dict()", 0),
        ("import other as hug\nitems = hug.Group()", 0),
    ] {
        let analysis =
            analyze_editor_workspace(&path, app, &BTreeMap::from([("items.py", buffer)]));
        assert!(analysis.dependencies.contains("items.py"));
        assert_eq!(analysis.diagnostics.len(), count);
    }
}

#[test]
fn explicit_mount_is_evidence_even_without_local_functions() {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("app.py");
    let app = "import hug\nfrom inventory import app\nhug.mount(app)";
    fs::write(&path, app).unwrap();
    assert!(adaptive::has_registration(&path).unwrap());
    assert_eq!(codes(app), ["HUG-GROUP-001"]);
    assert_eq!(codes("import hug\nfrom external import items\ndef read(): pass\nitems.get('/x')(read)\nhug.mount(items)"),["HUG-GROUP-001","HUG-GROUP-001"]);
    for source in [
        "import hug\nitems = dict()\nitems.get('bad')(read)",
        "import hug\nitems = hug.Group()\nitems = other\nitems.put('bad')(read)",
        "from client import items\nitems.get('bad')(read)",
        "import other as hug\nitems = hug.Group()\nitems.put('bad')(read)",
    ] {
        assert!(codes(source).is_empty());
    }
}

#[test]
fn versioned_aliases_reserve_their_published_paths() {
    let routes = r#"import hug
api = hug.Group(prefix="/api")
@api.get(("/items", "/item"), versions=(False, 0, "02"))
def read(): pass
@api.get("/item", versions=range(5,2,-1))
def recent(): pass
@hug.get(versions=1)
def item(): pass
hug.mount(api)
"#;
    assert!(codes(routes).is_empty());
    for path in [
        "/api/items",
        "/api/v0/item",
        "/api/v2/items",
        "/api/v3/item",
        "/api/v5/item",
        "/v1/item",
    ] {
        let text = format!("{routes}hug.get('{path}')(other)");
        let diagnostics = check_text(Path::new("app.py"), &text);
        assert_eq!(codes(&text), ["HUG-ROUTE-001"]);
        assert_eq!(diagnostics[0].span.line, 10);
        assert!(diagnostics[0].related.is_some());
    }
    for path in ["/item", "/api/v1/item", "/api/v4/items", "/api/v6/item"] {
        assert!(codes(&format!("{routes}hug.get('{path}')(other)")).is_empty());
    }
}

#[test]
fn unknown_or_excessive_versions_do_not_claim_the_unversioned_path() {
    for value in [
        "pick()",
        "range(101)",
        "range(3,1)",
        "range(1,4,0)",
        "range(10**100)",
        "(None,1)",
        "True",
        "'private-value'",
    ] {
        let source = format!("hug.get('/a')(a)\nhug.get('/a',versions={value})(b)");
        let diagnostics = check_text(Path::new("app.py"), &source);
        assert_eq!(codes(&source), ["HUG-ROUTE-002"]);
        assert_eq!(diagnostics[0].severity, "unresolved");
        assert!(!diagnostics[0].reason.contains("private-value"));
    }
}

#[test]
fn independent_path_checks_survive_unknown_versions_and_expansion_limits() {
    for (label, expected) in [
        ("bad//path", "HUG-ROUTE-003"),
        ("/x/{missing}", "HUG-ROUTE-004"),
    ] {
        let text = format!("@hug.get('{label}', versions=choose())\ndef show(): pass");
        let diagnostics = check_text(Path::new("app.py"), &text);
        assert!(diagnostics
            .iter()
            .any(|d| d.code == expected && d.severity == "error"));
        assert!(diagnostics.iter().any(|d| d.code == "HUG-ROUTE-002"));
    }
    let aliases = (0..43)
        .map(|n| format!("'/item{n}'"))
        .collect::<Vec<_>>()
        .join(",");
    let text = format!("hug.get(({aliases}, 'bad//path'), versions=range(100))(show)");
    assert!(codes(&text).contains(&"HUG-ROUTE-003"));
}

#[test]
fn path_aliases_use_literal_converter_evidence() {
    let invalid = "@hug.get('/{i}', args=make_args())\ndef show(i:list[str]): pass";
    let issues = check_text(Path::new("app.py"), invalid);
    assert_eq!(issues[0].severity, "error");
    for (args, severity) in [
        ("{'i':int}", None),
        ("{'i':list[str]}", Some("error")),
        ("dynamic", Some("unresolved")),
        ("{'i':int, **more}", Some("unresolved")),
    ] {
        let text = format!("@hug.get(('/u/{{i}}','/user/{{i}}'), args={args})\ndef show(i):pass");
        let diagnostics = check_text(Path::new("app.py"), &text);
        assert_eq!(diagnostics.len(), if severity.is_some() { 2 } else { 0 });
        for d in diagnostics {
            assert_eq!((d.code, Some(d.severity)), ("HUG-ROUTE-004", severity));
        }
    }
}

#[test]
fn required_legacy_captures_default_to_strings_only_with_evidence() {
    for option in [
        "versions=0",
        "versions=False",
        "versions=range(1,3)",
        "examples='i=x'",
    ] {
        let text = format!("@hug.get('/u/{{i}}', {option})\ndef show(i):pass");
        assert!(codes(&text).is_empty());
    }
    for (option, severity) in [
        ("versions=V", "unresolved"),
        ("examples=query", "unresolved"),
        ("examples=''", "error"),
        ("versions=None", "error"),
        ("args={'i':'int'}", "error"),
        ("versions=1, args={'i':list[str]}", "error"),
    ] {
        let text = format!("@hug.get('/u/{{i}}', {option})\ndef show(i):pass");
        let issues = check_text(Path::new("app.py"), &text);
        assert!(
            issues
                .iter()
                .any(|d| d.code == "HUG-ROUTE-004" && d.severity == severity),
            "{option}"
        );
    }
    for option in ["args={'i':int}", "versions=1"] {
        let text = format!("@hug.route(M, '/u/{{i}}', {option})\ndef show(i):pass");
        assert!(!codes(&text).contains(&"HUG-ROUTE-004"));
    }
    let text = "@hug.get('/{i}',args={'i':str})\ndef show(i:date):pass";
    assert_eq!(codes(text), ["HUG-ROUTE-004"]);
}

#[test]
fn computed_methods_leave_the_claim_budget_for_known_routes() {
    // 41 * 99 + 37 would consume every additional claim if charged.
    let mut text = String::new();
    for index in 0..42 {
        let count = if index == 41 { 38 } else { 100 };
        text.push_str(&format!(
            "@hug.route(M, '/r{index}', versions=range({count}))\ndef r{index}(): pass\n"
        ));
    }
    text.push_str(
        "@hug.get('/x', versions=(1,2))\ndef one(): pass\n@hug.get('/v2/x')\ndef two(): pass",
    );
    let findings = codes(&text);
    assert!(findings.contains(&"HUG-ROUTE-001"));
    assert!(!findings.contains(&"HUG-GROUP-001"));
}
