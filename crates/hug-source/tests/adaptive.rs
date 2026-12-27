use hug_source::{adaptive::project, symbols_from_text, Symbol};
use std::path::Path;

fn symbols(code: &str) -> Vec<Symbol> {
    symbols_from_text(Path::new("tools.py"), code).unwrap()
}

#[test]
fn compact_tools_keep_source_order_without_import_or_example_data() {
    let source = symbols(
        r#"
import hug
raise RuntimeError("never import")
@hug.example(weight=10).named("private sample")
def shipping(weight: float, international: bool = False):
    """private doc"""
    return weight * (4.5 if international else 1.25)

async def add(left: int, right: int):
    return left + right
"#,
    );
    let model = project(&source);
    assert_eq!(model.layout, "grid");
    assert_eq!(model.entries.len(), 2);
    assert_eq!(model.entries[0].name, "shipping");
    assert_eq!(model.entries[1].name, "add");
    for entry in &model.entries {
        assert!(entry.eligible && entry.reason.is_none());
        assert_eq!(entry.path, Path::new("tools.py"));
        assert_eq!(entry.cost, 2);
    }
    let json = serde_json::to_string(&model).unwrap();
    assert!(!json.contains("private"));
    assert_eq!(json, serde_json::to_string(&project(&source)).unwrap());
}

#[test]
fn explain_public_exclusions_without_exposing_inputs_or_changing_the_layout() {
    let source = symbols(
        r#"
import hug
from typing import Annotated
def _hidden(): ...
def visible(): ...
@hug.cli()
def registered(x: int): ...
def assigned(x: int): ...
hug.get("/x")(assigned)
@opaque("canary")
def wrapped(x: int): ...
def required(_canary: int): ...
def optional(_canary: int = 1): ...
def secret(password: str = "canary"): ...
def unresolved(x): ...
def dynamic(x: str = canary()): ...
def variable(*xs: int): ...
def unfinished(): raise NotImplementedError
def upload(data: Annotated[bytes, hug.File(max_bytes=20)]): ...
"#,
    );
    let model = project(&source);
    assert_eq!(model.layout, "single");
    assert_eq!(model.entries.len(), 12);
    assert_eq!(model.entries[0].name, "visible");
    assert!(model.entries[0].eligible);
    for entry in &model.entries[1..] {
        assert!(!entry.eligible && entry.reason.is_some(), "{entry:?}");
        assert_eq!(entry.cost, 0);
    }
    let json = serde_json::to_string(&model).unwrap();
    assert!(!json.contains("_hidden") && !json.contains("canary"));
}

#[test]
fn dense_inputs_stack_and_many_tools_get_navigation() {
    let mut source = symbols(
        r#"
from typing import Annotated
import hug
def message(text: Annotated[str, hug.TextArea(rows=3)], count: int | None): ...
def count(lines: list[str]): ...
"#,
    );
    let model = project(&source);
    assert_eq!(model.layout, "stack");
    assert_eq!(model.entries[0].cost, 5);
    source.extend(symbols("def a(): ...\ndef b(): ...\ndef c(): ..."));
    assert_eq!(project(&source).layout, "sidebar");
    source.remove(0);
    assert_eq!(project(&source).layout, "grid");
    assert_eq!(project(&[]).layout, "stack");
}

#[test]
fn ignore_local_only_symbols_and_paths_outside_the_project() {
    let mut source = symbols("def local(): ...");
    source[0].public = false;
    for path in ["/private/file.py", "../private.py", "nested/../private.py"] {
        source.extend(symbols_from_text(Path::new(path), "def hidden(): ...").unwrap());
    }
    assert!(project(&source).entries.is_empty());
}

#[test]
fn one_pass_keeps_hidden_pages_separate_from_public_tools() {
    use hug_source::adaptive::module_from_text;
    let path = Path::new("absent.py");
    let source="import hug\n__all__=['sum']\ndef sum(x:int): return x\n@hug.page('/')\ndef private(): pass\n";
    let (symbols, has_page) = module_from_text(path, source).unwrap();
    assert!(has_page);
    assert_eq!(symbols.len(), 1);
    assert_eq!(symbols[0].name, "sum");
    assert!(module_from_text(path, "def broken(").is_err());
}

#[test]
fn only_the_public_summary_counts_toward_form_height_in_characters() {
    for (length, cost, layout) in [
        (80, 2, "grid"),
        (81, 3, "grid"),
        (200, 3, "grid"),
        (201, 4, "grid"),
        (320, 4, "grid"),
        (321, 5, "stack"),
    ] {
        let source = symbols(&format!(
            r#"def calculate_shipping(weight: float, international: bool = False):
    """Calculate the cost of shipping a package."""
    return weight * (4.50 if international else 1.25)

def add(left: int, right: int):
    """{}
    Longer private notes below the summary. {}
    """
    return left + right
"#,
            "界".repeat(length),
            "x".repeat(500),
        ));
        let model = project(&source);
        assert_eq!(model.entries[0].name, "calculate_shipping");
        assert_eq!(model.entries[0].cost, 2);
        assert_eq!(model.entries[1].cost, cost, "summary length {length}");
        assert_eq!(model.layout, layout, "summary length {length}");
        let json = serde_json::to_string(&model).unwrap();
        assert!(!json.contains('界') && !json.contains("private notes"));
    }
}

#[test]
fn automatic_density_uses_visible_tools_and_respects_inherited_layout() {
    use hug_source::adaptive::settings::{plan_scope, resolve_model};

    let path = "pkg/tools.py";
    let source = symbols_from_text(
        Path::new(path),
        &format!(
            r#"def add(x: int): return x + 1
def double(x: int): return x * 2
def explain(x: int):
    """{}"""
    return x
"#,
            "Detailed guidance. ".repeat(30)
        ),
    )
    .unwrap();
    let explicit = "Set by hug.layout.toml";
    let check = |text: &str, layout: &str, reason: &str| {
        let (model, origins) = resolve_model(project(&source), text, path, true).unwrap();
        assert_eq!(model.layout, layout);
        assert!(origins.layout_reason.contains(reason), "{origins:?}");
        assert_eq!(origins.layout_reason.contains(explicit), reason == explicit);
        assert!(!origins.layout_reason.contains("Detailed guidance"));
    };
    check("", "stack", "Stack.");

    let inherited = "[packages.pkg]\nlayout='grid'\n";
    check(inherited, "grid", explicit);
    let auto = plan_scope(&source, inherited, path, Some("auto"), &[]).unwrap();
    check(&auto, "stack", "Stack.");
    let reset = plan_scope(&source, &auto, path, None, &[]).unwrap();
    check(&reset, "grid", explicit);

    let hidden = "[modules.'pkg/tools.py']\nhidden=['pkg/tools.py:explain']\n";
    check(hidden, "grid", "Grid.");
    check("[modules.'pkg/tools.py']\nhidden=[]\n", "stack", "Stack.");
}

#[test]
fn complete_public_record_forms_are_independent_from_scalar_examples() {
    let source = symbols(
        r#"
from dataclasses import dataclass
import hug
@dataclass
class Place:
    city: str
@dataclass
class Event:
    where: Place
    minutes: int
@dataclass
class Private:
    _actor: str
@dataclass
class Sensitive:
    password: str
@dataclass
class Stub:
    when: Unknown

def reserve(event: Event, tags: list[str]): ...
def missing(event: Stub): ...
def private(event: Private): ...
def secret(event: Sensitive): ...
def opaque(event: Event, extra: Unknown): ...
def hidden(event: Event, _actor=None): ...
def variadic(event: Event, *rest): ...
@hug.cli()
def registered(event: Event): ...
"#,
    );
    assert!(!source[0].example_eligible);
    let model = project(&source);
    assert_eq!(model.entries.len(), 8);
    assert_eq!(model.entries[0].name, "reserve");
    assert_eq!(model.entries[0].cost, 3);
    for entry in &model.entries[1..] {
        assert!(!entry.eligible, "{entry:?}");
    }
}
