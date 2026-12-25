//! Keep page-level authentication distinct from per-action account binding.
use hug_author::{copy_component, duplicate_page, parameterize_section, Target, Workspace};
use hug_source::section_catalog;
use std::path::Path;

const SOURCE: &str = r#"import hug
from service import identify, publish, history

def note():
    """Designer: Editor-only instructions.
    Designer.day: Choose a public delivery day.
    """
    return hug.text("Monday")

@hug.page("/")
def home():
    return hug.column(note())

@hug.page("/desk", provide={"_actor": identify})
def desk(*, _actor):
    writer = hug.form(publish, key="write")
    return hug.row(
        hug.column(note(), writer, hug.table(history, columns=["title"], refresh_on=writer.success)),
    )
"#;
const SERVICE: &str = r#"def identify(request) -> str: return verify(request)
def publish(title: str): pass
def history(*, _actor: str): return []
"#;

#[test]
fn copied_group_preserves_both_account_bindings_after_parameterization() {
    let mut files = Workspace::from([
        ("app.py".into(), SOURCE.into()),
        ("service.py".into(), SERVICE.into()),
    ]);
    let actor = Target {
        path: "service.py".into(),
        name: "identify".into(),
    };
    let edit = parameterize_section(&files, "app.py", "note", &[], "day").unwrap();
    files.extend(edit.files);
    let copy = copy_component(&files, "app.py", "desk", &[0], &[], 1, Some(&actor)).unwrap();
    files.extend(copy.files);
    let catalog = section_catalog(Path::new("app.py"), &files["app.py"], &files).unwrap();
    assert_eq!(catalog.sections[0].uses.len(), 3);
    assert_eq!(catalog.guarded.len(), 1);
    let guarded = &catalog.guarded[0];
    assert_eq!(guarded.actor.path, actor.path);
    assert_eq!(guarded.actor.name, actor.name);
    assert_eq!(guarded.controls.len(), 4);
    for [action, reader] in guarded.controls.as_chunks::<2>().0 {
        assert_eq!(action.target, "publish");
        assert!(!action.receives_actor);
        assert_eq!(reader.target, "history");
        assert!(reader.receives_actor);
    }
    let clone = duplicate_page(&files, "app.py", "desk", "mirror", "/mirror").unwrap();
    for lines in [&copy.review, &clone.review] {
        let review = lines.join(" ");
        assert!(review.contains("identify"));
        assert_eq!(
            review
                .matches("action service.py / publish receives no account")
                .count(),
            1
        );
        assert_eq!(
            review
                .matches("reader service.py / history receives _actor")
                .count(),
            1
        );
        for text in [
            "Editor-only instructions",
            "Choose a public delivery day",
            "Monday",
        ] {
            assert!(!review.contains(text));
        }
    }
    let single = copy_component(&files, "app.py", "desk", &[0, 1], &[0], 2, Some(&actor)).unwrap();
    let review = single.review.join(" ");
    assert!(review.contains("publish receives no account"));
    assert!(!review.contains("history"));
}

#[test]
fn handwritten_page_copy_reports_shared_reader_and_account_bound_action() {
    let source = SOURCE
        .replace("page(\"/desk\"", "page(path=\"/desk\"")
        .replace("note(), writer", "writer");
    let service = SERVICE
        .replace("(request) -> str", "(request)")
        .replace("publish(title: str)", "publish(title: str, *, _actor: str)")
        .replace("history(*, _actor: str)", "history()");
    let files = Workspace::from([("app.py".into(), source), ("service.py".into(), service)]);
    let result = duplicate_page(&files, "app.py", "desk", "mirror", "/mirror").unwrap();
    let review = result.review.join(" ");
    assert!(review.contains("action service.py / publish receives _actor"));
    assert!(review.contains("reader service.py / history receives no account"));
}
