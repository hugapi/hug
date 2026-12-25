use hug_author::{
    insert_table_section, set_section_argument, set_table_section_argument, Target, Workspace,
};
use std::collections::BTreeMap;

const APP: &str = r#"import hug
from typing import Literal

def identify(request) -> str: raise PermissionError
def shelf(*, _actor, category: Literal["All","Tools"]="All", cursor=None, limit=20): raise AssertionError

def inventory(*, title: str):
    return hug.column(
        hug.heading(title, level=2),
        hug.table(shelf, key="stock", columns=["tool", "status"], filters=["category"]),
    )

@hug.page("/")
def home():
    return hug.column(hug.heading("Library"))

@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    return hug.row(hug.heading("Desk 📚"))  # keep
"#;

fn actor() -> Target {
    Target {
        path: "app.py".into(),
        name: "identify".into(),
    }
}
fn add(
    source: &str,
    page: &str,
    provider: Option<&Target>,
) -> Result<hug_author::Proposal, Vec<String>> {
    let files = Workspace::from([("app.py".into(), source.into())]);
    insert_table_section(
        &files,
        "app.py",
        page,
        &[],
        1,
        "inventory",
        &BTreeMap::from([("title".into(), "Tools".into())]),
        provider,
    )
}

#[test]
fn disclose_reads_and_preserve_guards_when_editing_one_call() {
    let original = APP.replace('\n', "\r\n");
    let plan = add(&original, "desk", Some(&actor())).unwrap();
    let expected = original.replace("))  # keep", "), inventory(title=\"Tools\"))  # keep");
    assert_eq!(plan.files["app.py"], expected);
    for fact in [
        "shelf",
        "stock",
        r#"["tool","status"]"#,
        "category",
        "_actor",
        "identify",
    ] {
        assert!(plan.review.join(" ").contains(fact), "{fact}");
    }
    assert!(add(&expected, "desk", Some(&actor())).is_err());
    assert!(set_section_argument(
        &plan.files,
        "app.py",
        "desk",
        &[1],
        "title",
        "New",
        Some(&actor())
    )
    .is_err());
    for provider in [
        None,
        Some(&Target {
            path: "other.py".into(),
            name: "identify".into(),
        }),
    ] {
        assert!(set_table_section_argument(
            &plan.files,
            "app.py",
            "desk",
            &[1],
            "title",
            "New",
            provider
        )
        .is_err());
    }
    let edit = set_table_section_argument(
        &plan.files,
        "app.py",
        "desk",
        &[1],
        "title",
        "Tools & books",
        Some(&actor()),
    )
    .unwrap();
    assert_eq!(
        edit.files["app.py"],
        expected.replace("title=\"Tools\"", "title=\"Tools & books\"")
    );
    assert!(edit.review.join(" ").contains("identify"));
}

#[test]
fn reject_unguarded_use_and_collisions() {
    assert!(add(APP, "home", None).is_err());
    let public = APP.replace("*, _actor, category", "*, category");
    let plan = add(&public, "home", None).unwrap();
    assert!(plan.review.join(" ").contains("no account"));
    let conflict = public.replace(
        "hug.heading(\"Library\")",
        "hug.table(shelf, key=\"stock\", columns=[\"tool\"])",
    );
    assert!(add(&conflict, "home", None).is_err());
}

#[test]
fn edit_display_call_beside_an_account_bound_reader() {
    let source = APP.replace("@hug.page(\"/\")", "def note(*, instructions: str):\n    return hug.column(hug.text(instructions))\n\n@hug.page(\"/\")")
        .replace("hug.heading(\"Desk 📚\")", "hug.column(note(instructions=\"Wait\"))");
    let added = add(&source, "desk", Some(&actor())).unwrap();
    for guard in [None, Some(&actor())] {
        let edit = set_section_argument(
            &added.files,
            "app.py",
            "desk",
            &[0, 0],
            "instructions",
            "Ask",
            guard,
        );
        if guard.is_some() {
            assert_eq!(
                edit.unwrap().files["app.py"],
                added.files["app.py"].replace("Wait", "Ask")
            );
        } else {
            assert!(edit.is_err());
        }
    }
}

#[test]
fn navigation_keeps_account_requirement_for_pages_with_shared_reads() {
    let added = add(APP, "desk", Some(&actor())).unwrap();
    let site = hug_render::Site {
        navigation: vec![("Queue".into(), "/desk".into())],
        ..Default::default()
    };
    let proposal = hug_author::set_site(&added.files, "app.py", Some(&site)).unwrap();
    assert_eq!(
        hug_author::inspect_site(&proposal.files, "app.py").unwrap(),
        Some(site.clone())
    );
    let candidates = hug_author::site_routes(&proposal.files, "app.py").unwrap();
    assert!(candidates.iter().any(|r| r.route == "/desk" && r.guarded));
    let broken =
        added.files["app.py"].replace("inventory(title=\"Tools\")", "inventory(title=unknown())");
    assert!(hug_author::set_site(
        &Workspace::from([("app.py".into(), broken)]),
        "app.py",
        Some(&site)
    )
    .is_err());
}
