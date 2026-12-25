use hug_source::{section_catalog, table_section_catalog, TableSectionCatalog};
use std::{collections::BTreeMap, path::Path};

const APP: &str = r#"import hug
from typing import Literal

def identify(request) -> str: raise PermissionError
def books(*, category: Literal["All","Fiction"]="Fiction", cursor=None, limit=20): raise AssertionError

def footer():
    return hug.text('Footer')

def inventory(*, title: str):
    return hug.column(
        hug.heading(title, level=2),
        hug.table(books, key="stock", columns=["isbn", "title"], filters=["category"], page_size=10),
    )

@hug.page("/")
def home():
    return hug.column(footer(), inventory(title="All titles"))

@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.row(hug.column(inventory(title="Desk 📚")), footer())
"#;

fn inspect(text: &str) -> TableSectionCatalog {
    table_section_catalog(Path::new("app.py"), text, &BTreeMap::new()).unwrap()
}

#[test]
fn opts_in_to_verified_reads_without_expanding_default_editors() {
    let text = APP.replace('\n', "\r\n");
    let prior = section_catalog(Path::new("app.py"), &text, &BTreeMap::new()).unwrap();
    assert_eq!(prior.sections.len(), 1);
    assert_eq!(prior.pages[0].root.children[1].kind, "opaque");
    assert!(prior.guarded.is_empty());
    let result = inspect(&text);
    assert_eq!(result.sections.len(), 1);
    assert_eq!(result.sections[0].uses.len(), 2);
    assert_eq!(result.tables.len(), 1);
    let helper = &result.tables[0];
    assert_eq!(helper.section.name, "inventory");
    assert!(helper.section.is_heading_parameter("title"));
    assert_eq!(helper.section.uses.len(), 2);
    let public = &result.pages[0].root.children[1];
    assert_eq!(public.kind, "table_section");
    assert_eq!(public.properties["section"].value, "inventory");
    assert_eq!(public.properties["arg.title"].value, "All titles");
    assert!(public.children.is_empty() && public.target.is_none());
    assert_eq!(result.pages[1].root.kind, "opaque");
    assert_eq!(helper.section.uses[1].path, [0, 0]);
    let arg = helper.section.uses[1].arguments["title"].span;
    assert_eq!(&text[arg.start..arg.end], "\"Desk 📚\"");
    let table = &helper.section.root.children[1];
    assert_eq!(table.fields, ["isbn", "title"]);
    assert_eq!(table.properties["key"].value, "stock");
    assert_eq!(table.properties["page_size"].value, "10");
    let filter = table.selected_filters().next().unwrap();
    assert_eq!(filter.name, "category");
    assert_eq!(filter.choices, ["All", "Fiction"]);
    assert_eq!(filter.default_choice, Some(1));
    assert_eq!(helper.reader.target, "books");
    assert_eq!(helper.reader.node, [1]);
    assert!(!helper.reader.receives_actor);
    let guarded = &result.guarded[0];
    assert_eq!(guarded.actor.name, "identify");
    assert_eq!(guarded.controls.len(), 1);
    assert_eq!(guarded.controls[0].node, [0, 0, 1]);
}

#[test]
fn resolves_sibling_declarations_and_rejects_unprovided_actor() {
    let source=APP.replace("def identify(request) -> str: raise PermissionError","from auth import identify")
        .replace("def books(*, category: Literal[\"All\",\"Fiction\"]=\"Fiction\", cursor=None, limit=20): raise AssertionError","from library import books");
    let mut files=BTreeMap::from([
        ("auth.py".into(),"def identify(request) -> str: raise PermissionError\n".into()),
        ("library.py".into(),"from typing import Literal\ndef books(*, _actor: str, category: Literal['All','Fiction']='All'): raise AssertionError\n".into()),
    ]);
    let read = |files: &BTreeMap<String, String>| {
        table_section_catalog(Path::new("app.py"), &source, files).unwrap()
    };
    let result = read(&files);
    assert_eq!(result.pages[0].root.kind, "opaque");
    let helper = &result.tables[0];
    assert_eq!(helper.section.uses.len(), 1);
    assert_eq!(helper.section.uses[0].page, "desk");
    assert!(helper.reader.receives_actor);
    assert_eq!(helper.reader.path, "library.py");
    let guarded = &result.guarded[0];
    assert_eq!(guarded.actor.path, "auth.py");
    assert_eq!(guarded.controls[0].path, "library.py");
    assert!(guarded.controls[0].receives_actor);
    for (file, span, name) in [
        ("auth.py", guarded.actor.definition, "identify"),
        ("library.py", helper.reader.definition, "books"),
    ] {
        assert_eq!(&files[file][span.start..span.end], name);
    }
    files.insert("auth.py".into(), "def identify(request): pass".into());
    assert!(read(&files).guarded.is_empty());
    files.insert("library/__init__.py".into(), String::new());
    assert!(read(&files).tables.is_empty());
}

#[test]
fn reject_unresolved_readers_dynamic_columns_and_external_behavior() {
    for (before, after) in [
        ("def books(*,", "def books(required, *,"),
        ("def books(*,", "def books(_actor, /, *,"),
        ("def books(*,", "def books(*, _actor='guest',"),
        ("def books(*,", "def books(*, _private=1,"),
        ("books", "title"),
        ("title: str", "title: str = 'Books'"),
        ("title: str", "other: str"),
        ("hug.heading(title, level=2)", "hug.text(title)"),
        ("level=2", "level=0"),
        ("key=\"stock\", ", ""),
        ("key=\"stock\"", "key=key"),
        ("key=\"stock\"", "key=\"bad.key\""),
        ("columns=[\"isbn\", \"title\"], ", ""),
        ("[\"isbn\", \"title\"]", "[]"),
        ("[\"isbn\", \"title\"]", "['title','title']"),
        ("[\"isbn\", \"title\"]", "['_email']"),
        ("[\"isbn\", \"title\"]", "fields"),
        ("filters=[\"category\"]", "filters=['missing']"),
        ("filters=[\"category\"]", "filters=selected"),
        ("page_size=10", "page_size=101"),
        ("page_size=10", "refresh_every=1"),
        ("page_size=10", "refresh_on=event.success"),
        ("page_size=10", "invalidate_on=event.success"),
        ("def books", "@wrap\ndef books"),
        ("def footer", "books = other\ndef footer"),
        ("def footer", "str = other\ndef footer"),
    ] {
        assert!(APP.contains(before));
        let result = inspect(&APP.replace(before, after));
        assert!(result.tables.is_empty(), "{after}");
        assert!(result.guarded.is_empty(), "{after}");
    }
}

#[test]
fn one_use_per_page_and_no_collision_with_existing_controls_or_keys() {
    let usage = r#"inventory(title="All titles")"#;
    for extra in [
        usage,
        "hug.row(inventory(title='Again'), key='other')",
        "hug.table(books)",
        "hug.row(hug.text('X'), key='stock')",
        "hug.table(books, key='stock')",
        "dynamic()",
    ] {
        let result = inspect(&APP.replace("footer(), inventory", &format!("{extra}, inventory")));
        assert_eq!(result.pages[0].root.kind, "opaque", "{extra}");
        assert_eq!(result.tables[0].section.uses.len(), 1);
        assert_eq!(result.tables[0].section.uses[0].page, "desk");
    }
    for extra in [
        "hug.table(books, key='other')",
        "hug.row(hug.table(books, key='stock'), key='other')",
    ] {
        let result = inspect(&APP.replace("footer(), inventory", &format!("{extra}, inventory")));
        assert_eq!(result.tables[0].section.uses.len(), 2, "{extra}");
    }
    let guarded = inspect(&APP.replace(")), footer()", ")), hug.table(books)"));
    assert!(guarded.guarded.is_empty());
}

#[test]
fn literal_title_helper_with_public_reader_can_be_shared() {
    let source = APP
        .replace("inventory(*, title: str)", "inventory()")
        .replace("heading(title,", "heading('Inventory',")
        .replace("inventory(title=\"All titles\")", "inventory()")
        .replace("inventory(title=\"Desk 📚\")", "inventory()");
    let result = inspect(&source);
    assert_eq!(result.tables[0].section.uses.len(), 2);
    assert!(result.tables[0].section.parameters.is_empty());
    assert!(inspect(&source.replace("'Inventory'", "' '"))
        .tables
        .is_empty());
    assert!(inspect(&source.replace("identify}", "unknown}"))
        .guarded
        .is_empty());
}
