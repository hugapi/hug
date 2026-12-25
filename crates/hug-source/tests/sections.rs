use hug_source::{
    pages_in_workspace, pages_with_actor_in_workspace, section_catalog, sections_in_workspace,
    ByteSpan,
};
use std::{collections::BTreeMap, path::Path};

fn extract(text: &str, span: ByteSpan) -> &str {
    &text[span.start..span.end]
}

#[test]
fn exact_calls_in_public_and_guarded_pages_do_not_change_the_default_projection() {
    let text = r#"import hug
from auth import identify
raise RuntimeError('never import')
# 📗
def welcome():
    """private notes"""
    return hug.column(hug.heading("Café", level=2), hug.row(hug.text("Welcome")))

def unused(): return hug.text("Also available")

@hug.page("/")
def home():
    return hug.row(welcome(), hug.column(hug.text("Body"), welcome( )))

@hug.page("/archive", provide={"_actor":identify})
def archive(*, _actor):
    return hug.column(welcome(), hug.heading("Archive"))
"#
    .replace('\n', "\r\n");
    let path = Path::new("app.py");
    let files = BTreeMap::from([
        ("app.py".into(), "syntax error".into()),
        (
            "auth.py".into(),
            "def identify(request) -> str: raise PermissionError('private actor')".into(),
        ),
    ]);
    let catalog = section_catalog(path, &text, &files).unwrap();
    let [section, unused] = catalog.sections.as_slice() else {
        panic!()
    };
    assert!(unused.uses.is_empty());
    assert_eq!(section.name, "welcome");
    assert_eq!(section.line, 5);
    assert!(extract(&text, section.definition).starts_with("def welcome():\r\n"));
    assert_eq!(section.root.kind, "column");
    assert_eq!(section.root.children[0].properties["text"].value, "Café");
    assert_eq!(section.root.children[0].properties["level"].value, "2");
    assert_eq!(
        section.root.children[1].children[0].properties["text"].value,
        "Welcome"
    );
    let uses: Vec<_> = section
        .uses
        .iter()
        .map(|u| (u.page.as_str(), u.path.clone(), extract(&text, u.call)))
        .collect();
    assert_eq!(
        uses,
        [
            ("home", vec![0], "welcome()"),
            ("home", vec![1, 1], "welcome( )"),
            ("archive", vec![0], "welcome()"),
        ]
    );
    let ordinary = pages_in_workspace(path, &text, &files).unwrap();
    assert_eq!(ordinary[0].root.children[0].kind, "opaque");
    assert_eq!(ordinary[0].root.children[0].span, section.uses[0].call);
    assert_eq!(ordinary[1].root.kind, "opaque");
    assert!(pages_with_actor_in_workspace(path, &text, &files)
        .unwrap()
        .is_empty());
    assert_eq!(catalog.pages[1].root.kind, "opaque");
    let [guarded] = catalog.guarded.as_slice() else {
        panic!()
    };
    assert_eq!(guarded.actor.name, "identify");
    assert!(guarded.controls.is_empty());
    let reference = &guarded.layout.root.children[0];
    assert_eq!(reference.kind, "section");
    assert!(reference.children.is_empty() && reference.target.is_none());
    assert_eq!(reference.span, section.uses[2].call);
    assert_eq!(
        extract(&text, reference.properties["section"].span),
        "welcome"
    );
    assert_eq!(reference.properties["section"].value, "welcome");
    assert!(!serde_json::to_string(&catalog).unwrap().contains("private"));
    let unknown = section_catalog(path, &text, &BTreeMap::new()).unwrap();
    assert!(unknown.guarded.is_empty());
    assert_eq!(unknown.sections[0].uses.len(), 2);
}

#[test]
fn keep_other_helpers_actions_and_computed_content_out_of_the_catalog() {
    let text = r#"import hug
def banner(): return hug.text("Only this one")
def _private(): return hug.text("private")
def chained(): return hug.row(banner())
def recursive(): return recursive()
def costly():
    record_visit()
    return hug.heading("Header")
def with_args(text='hey'): return hug.text("yes")
def variadic(*args): return hug.text("no")
def keywords(**kwargs): return hug.text("no")
def dynamic(): return hug.text(get_title())
def guarded(): return hug.row(hug.text("ok"), hug.form(save))
def heading(): return hug.heading("Bad", level=7)
def empty(): return hug.heading("  ")
def implicit(): return hug.heading("a" "b")
def keyed(): return hug.column(hug.heading("Hi"), key="title")
def wrapped(): return hug.row(hug.table(rows))
def action(): return hug.form(banner)
async def later(): return hug.text("async")
@decorate
def decorated(): return hug.text("also hidden")
@hug.page("/")
def home():
    return hug.column(banner("argument"), banner(*args), other.external_banner(), banner() if enabled else None, wrapper(banner()))
@hug.page("/whole")
def whole(): return banner()
"#;
    let result = sections_in_workspace(Path::new("app.py"), text, &BTreeMap::new()).unwrap();
    let [section] = result.as_slice() else {
        panic!("{result:#?}")
    };
    assert_eq!(section.name, "banner");
    assert!(section.uses.is_empty());
}

#[test]
fn unstable_sources_are_never_treated_as_section_definitions() {
    let path = Path::new("app.py");
    let base = "import hug\ndef banner(): return hug.heading('Hi')\n";
    for extra in [
        "banner = alternate",
        "if test: banner = other",
        "def elsewhere(banner): pass",
        "def f():\n    global banner\n    banner = alternate",
        "hug.heading = other",
        "hidden = hug\nhidden.heading = other",
        "setattr(banner, '__code__', replacement)",
        "from package import *",
        "__all__ = []",
        "def banner(): return hug.text('Again')",
        "def elsewhere(): return (banner := other)",
    ] {
        let text = format!("{base}{extra}\n");
        if let Ok(sections) = sections_in_workspace(path, &text, &BTreeMap::new()) {
            assert!(sections.is_empty(), "{extra}");
        }
    }
    assert!(sections_in_workspace(
        path,
        &format!("# coding: latin-1\n{base}"),
        &BTreeMap::new()
    )
    .is_err());
}

#[test]
fn use_budget_spans_public_and_guarded_pages_and_fails_closed() {
    let path = Path::new("app.py");
    let name = "p".repeat(8192);
    let source = |count| {
        format!(
            r#"import hug
def info(): return hug.text("Info")
def note(): return hug.text("Note")
def member(request) -> str: return "member"
@hug.page("/")
def {name}():
    return hug.row({})
@hug.page("/guarded", provide={{"_actor":member}})
def {name}_other(*, _actor):
    return hug.column({})
"#,
            "info(),".repeat(count),
            "note(),".repeat(count)
        )
    };
    let catalog = section_catalog(path, &source(250), &BTreeMap::new()).unwrap();
    assert_eq!(catalog.sections.len(), 2);
    assert!(catalog.sections.iter().all(|s| s.uses.len() == 250));
    let error = sections_in_workspace(path, &source(256), &BTreeMap::new()).unwrap_err();
    assert!(error.contains("4 MiB"));
    assert!(!error.contains(&name));
}

#[test]
fn normalized_public_names_keep_original_spans_and_exclusions() {
    let text = r#"import hug
__all__ = ["résumé", "accueil", "_caché"]
def résumé(): return hug.text("Available")
def _caché(): return hug.text("Hidden")
def oublié(): return hug.text("Unlisted")
@hug.page("/")
def ａccueil():
    return hug.column(ｒésumé(), _caché(), oublié())
"#;
    let catalog = section_catalog(Path::new("app.py"), text, &BTreeMap::new()).unwrap();
    let [section] = catalog.sections.as_slice() else {
        panic!()
    };
    assert_eq!(section.name, "résumé");
    let [usage] = section.uses.as_slice() else {
        panic!()
    };
    assert_eq!(usage.page, "accueil");
    assert_eq!(extract(text, usage.call), "ｒésumé()");
    let children = &catalog.pages[0].root.children;
    let property = &children[0].properties["section"];
    assert_eq!(property.value, "résumé");
    assert_eq!(extract(text, property.span), "ｒésumé");
    assert_eq!(children[1].kind, "opaque");
    assert_eq!(children[2].kind, "opaque");
}

#[test]
fn required_display_parameters_keep_their_own_keyword_spans() {
    let text = r#"import hug
raise RuntimeError("no preview import")
def pickup(*, location: str, hours: str):
    """Tell visitors where to collect a parcel."""
    return hug.column(hug.heading(location, level=2), hug.row(hug.text(hours), hug.text(location)))

@hug.page("/")
def quote():
    return hug.column(
        pickup(hours='9–5', location="Café"),
        pickup(location="A & B", hours="Weekends"),
    )
"#;
    let catalog = section_catalog(Path::new("app.py"), text, &BTreeMap::new()).unwrap();
    let [helper] = catalog.sections.as_slice() else {
        panic!()
    };
    assert_eq!(helper.parameters, ["location", "hours"]);
    assert_eq!(
        helper.docstring.as_deref(),
        Some("Tell visitors where to collect a parcel.")
    );
    let heading = &helper.root.children[0];
    assert!(!heading.properties.contains_key("text"));
    assert_eq!(
        extract(text, heading.properties["parameter"].span),
        "location"
    );
    let [first, second] = helper.uses.as_slice() else {
        panic!()
    };
    assert_eq!(first.arguments["location"].value, "Café");
    assert_eq!(extract(text, first.arguments["hours"].span), "'9–5'");
    assert_eq!(second.arguments["hours"].value, "Weekends");
    let node = &catalog.pages[0].root.children[1];
    assert_eq!(
        node.properties["arg.location"].span,
        second.arguments["location"].span
    );
    assert_eq!(node.properties["arg.location"].value, "A & B");
    assert!(!serde_json::to_string(&catalog)
        .unwrap()
        .contains("Tell visitors"));
}

#[test]
fn computed_or_incomplete_section_arguments_are_opaque() {
    for call in [
        r#"pickup("here")"#,
        "pickup()",
        "pickup(place=source)",
        "pickup(**data)",
        r#"pickup(place="a" "b")"#,
        r#"pickup(place="  ")"#,
        r#"pickup(place="a", extra="b")"#,
        r#"pickup(other="a")"#,
        r#"pickup(place=f"{x}")"#,
        r#"pickup(place="\x00")"#,
    ] {
        let text=format!("import hug\ndef pickup(*, place: str): return hug.heading(place)\n@hug.page('/')\ndef home(): return hug.row({call})");
        let catalog = section_catalog(Path::new("app.py"), &text, &BTreeMap::new()).unwrap();
        assert_eq!(catalog.pages[0].root.children[0].kind, "opaque", "{call}");
        assert!(catalog.sections[0].uses.is_empty());
    }
}

#[test]
fn section_parameters_cannot_capture_application_values_or_change_structure() {
    for definition in [
        "def pick(place: str): return hug.heading(place)",
        "def pick(*, place: str='x'): return hug.heading(place)",
        "def pick(*, place: str): return hug.heading(other)",
        "def pick(*, hug: str): return hug.heading(hug)",
        "def pick(*, _actor: str): return hug.text(_actor)",
        "def pick(*, level: str): return hug.heading('ok', level=level)",
        "def pick(*, place: str): return hug.text(place.upper())",
        "def pick(*, place: str, ignored: str): return hug.text(place)",
        "def pick(*, place: int): return hug.text(place)",
        "def pick(*, place: str): return hug.form(place)",
        "str = int\ndef pick(*, place: str): return hug.text(place)",
    ] {
        let text = format!("import hug\n{definition}\n");
        assert!(
            sections_in_workspace(Path::new("app.py"), &text, &BTreeMap::new())
                .unwrap()
                .is_empty(),
            "{definition}"
        );
    }
}
