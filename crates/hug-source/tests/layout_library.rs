use hug_source::{pages_from_text, pages_with_actor_in_workspace, LayoutNode};
use std::{collections::BTreeMap, path::Path};

const CODE: &str = "import hug
from calendar import isleap
leap = hug.library.bind(isleap, year=int)
@hug.page('/')
def home(): return hug.form(leap)
";

fn root(code: &str) -> LayoutNode {
    pages_from_text(Path::new("app.py"), code)
        .unwrap()
        .remove(0)
        .root
}

#[test]
fn preserves_the_local_action_and_only_declared_scalar_controls() {
    let node = root(CODE);
    assert_eq!(node.kind, "form");
    assert_eq!(node.target.as_deref(), Some("leap"));
    assert_eq!(node.library_target.as_deref(), Some("calendar.isleap"));
    assert_eq!(node.fields, ["year"]);
    assert!(node.accepts_success_field("year"));
    assert_eq!(node.form_fields()[0].annotation.as_deref(), Some("int"));
    let text = CODE
        .replace("calendar", "missing.library")
        .replace("year=int", "weight=float, name=str, urgent=bool");
    let second = root(&text);
    assert_eq!(second.fields, ["weight", "name", "urgent"]);
    assert_eq!(
        second
            .form_fields()
            .iter()
            .map(|f| f.control.unwrap())
            .collect::<Vec<_>>(),
        ["number", "text", "select"]
    );
    assert_eq!(
        serde_json::to_value(second).unwrap()["library_target"],
        "missing.library.isleap"
    );
    let plain = root(&CODE.replace(
        "leap = hug.library.bind(isleap, year=int)",
        "def leap(year: int): pass",
    ));
    assert!(serde_json::to_value(plain)
        .unwrap()
        .get("library_target")
        .is_none());
}

#[test]
fn actor_guard_stays_on_page_and_never_flows_to_the_library() {
    let source = CODE.replace("@hug.page('/')\ndef home()", "def identify(request) -> str: raise PermissionError\n@hug.page('/', provide={'_actor': identify})\ndef home(*, _actor)");
    assert_eq!(root(&source).kind, "opaque");
    let inspect =
        |s: &str| pages_with_actor_in_workspace(Path::new("app.py"), s, &BTreeMap::new()).unwrap();
    let page = inspect(&source).remove(0);
    assert_eq!(page.actor.name, "identify");
    assert_eq!(
        page.layout.root.library_target.as_deref(),
        Some("calendar.isleap")
    );
    assert_eq!(page.controls.len(), 1);
    let action = &page.controls[0];
    assert!(!action.receives_actor);
    assert_eq!(action.path, "app.py");
    assert_eq!(
        &source[action.definition.start..action.definition.end],
        "leap"
    );
    assert!(inspect(&source.replace(": identify}", ": leap}")).is_empty());
    assert!(inspect(&source.replace("year=int", "_actor=str")).is_empty());
}

#[test]
fn uncertain_or_private_bindings_are_opaque() {
    let inputs = |n| {
        (0..n)
            .map(|i| format!("x{i}=int"))
            .collect::<Vec<_>>()
            .join(",")
    };
    assert_eq!(
        root(&CODE.replace("year=int", &inputs(32))).fields.len(),
        32
    );
    for code in [
        CODE.replace("year=int", &inputs(33)),
        CODE.replace(", year=int", ""),
        CODE.replace("year=int", "year=int, year=bool"),
        CODE.replace("year=int", "**fields"),
        CODE.replace("year=int", "token=str"),
        CODE.replace("year=int", "_actor=str"),
        CODE.replace("year=int", "year=bytes"),
        CODE.replace("year=int", "year=kind()"),
        CODE.replace("calendar", "wanted._private"),
        CODE.replace("calendar", ".calendar"),
        CODE.replace("isleap", "_isleap"),
        CODE.replace("import isleap", "import leapyear as isleap"),
        CODE.replace("import isleap", "import isleap\nisleap=other"),
        CODE.replace("import hug", "import hug\nint=str"),
        CODE.replace("import hug", "import hug\nhug.library.bind = other"),
        CODE.replace("@hug.page", "leap = other\n@hug.page"),
        CODE.replace("hug.form(leap)", "hug.table(leap, columns=['year'])"),
        CODE.replace("hug.library.bind", "other.library.bind"),
        CODE.replace("hug.library.bind", "hug.other.bind"),
        CODE.replace("import hug\nfrom calendar import isleap\n", "import hug\n")
            + "from calendar import isleap\n",
    ] {
        let node = root(&code);
        assert_eq!(node.kind, "opaque", "{code}");
        assert!(node.library_target.is_none() && node.fields.is_empty());
    }
}
