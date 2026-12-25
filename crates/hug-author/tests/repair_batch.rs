use hug_author::{repair_field, repair_fields, FieldRepair, Workspace};

const APP: &str = r#"import hug
from posts import send
def notice(): return hug.text("text")

@hug.page("/")
def home():
    first = hug.form(send, key='one', clear_on_success=['text'], focus_on_success="text")
    second = hug.form(send, key='two', focus_on_success='text') # text 🪴
    return hug.column(first, hug.row(notice(), second))

@hug.page("/more")
def more():
    third = hug.form(send, clear_on_success=['text'])
    return third
"#;
const COPY: &str = r#"import hug
from posts import send

@hug.page("/archive")
def archive():
    fourth = hug.form(send, focus_on_success='text')
    return fourth
"#;

fn revisions() -> (Workspace, Workspace) {
    let before = Workspace::from([
        ("app.py".into(), APP.replace('\n', "\r\n")),
        ("archive.py".into(), COPY.into()),
        ("posts.py".into(), "def send(text: str): return text".into()),
    ]);
    let mut after = before.clone();
    after.insert(
        "posts.py".into(),
        "def send(body: str, title: str): return body".into(),
    );
    (before, after)
}

fn choices() -> Vec<FieldRepair> {
    [
        ("app.py", "home", "first", "body"),
        ("app.py", "home", "second", "title"),
        ("app.py", "more", "third", "body"),
        ("archive.py", "archive", "fourth", "title"),
    ]
    .map(|(path, page, form, new)| FieldRepair {
        path: path.into(),
        page: page.into(),
        form: form.into(),
        old: "text".into(),
        new: new.into(),
    })
    .into()
}

#[test]
fn one_candidate_for_all_named_uses_across_pages_and_sibling_imports() {
    let (before, after) = revisions();
    let mut selected = choices();
    let result = repair_fields(&before, &after, &selected).unwrap();
    assert_eq!(result.files.len(), 2);
    assert_eq!(result.pages.len(), 3);
    assert_eq!(
        result.files["app.py"],
        after["app.py"]
            .replace("['text']", "['body']")
            .replace("focus_on_success=\"text\"", "focus_on_success=\"body\"")
            .replace("focus_on_success='text'", "focus_on_success='title'")
    );
    assert_eq!(
        result.files["archive.py"],
        COPY.replace("'text'", "'title'")
    );
    assert_eq!(
        result.pages[0].root.children[0].properties["focus_on_success"].value,
        "body"
    );
    assert_eq!(
        result.pages[0].root.children[1].children[1].properties["focus_on_success"].value,
        "title"
    );
    selected.reverse();
    let again = repair_fields(&before, &after, &selected).unwrap();
    assert_eq!(result.files, again.files);
    assert_eq!(result.review, again.review);
    let mut saved = after.clone();
    saved.extend(result.files);
    assert!(repair_fields(&before, &saved, &selected).is_err());
}

#[test]
fn missing_uses_list_all_unresolved_bindings_without_a_partial_proposal() {
    let (before, after) = revisions();
    let errors = repair_field(&before, &after, "app.py", "more", "third", "text", "body")
        .unwrap_err()
        .join("\n");
    for label in ["home.first", "home.second", "archive.fourth", "archive.py"] {
        assert!(errors.contains(label), "{errors}");
    }
}

#[test]
fn reject_duplicate_unknown_or_inconsistent_selections() {
    let (before, after) = revisions();
    for field in ["_private", "text", "missing"] {
        let mut selections = choices();
        selections[1].new = field.into();
        assert!(repair_fields(&before, &after, &selections).is_err());
    }
    let mut duplicated = choices();
    duplicated.push(duplicated[1].clone());
    assert!(repair_fields(&before, &after, &duplicated).is_err());
    assert!(repair_fields(&before, &after, &[]).is_err());
    let mut concurrent = after.clone();
    concurrent.insert("archive.py".into(), COPY.replace("/archive", "/elsewhere"));
    assert!(repair_fields(&before, &concurrent, &choices()).is_err());
}

#[test]
fn protected_and_separate_actions_remain_manual_even_with_a_matching_name() {
    let (mut before, mut after) = revisions();
    let protected = r#"import hug
from posts import send

def member(request) -> str: return "staff"
@hug.page("/private",provide={"_actor":member})
def secure(*, _actor):
    fourth = hug.form(send, focus_on_success='text')
    return fourth
"#;
    for ws in [&mut before, &mut after] {
        ws.insert("protected.py".into(), protected.into());
        ws.insert(
            "separate.py".into(),
            COPY.replace("from posts", "from notes"),
        );
        ws.insert("notes.py".into(), ws["posts.py"].clone());
    }
    let mut selected = choices();
    let result = repair_fields(&before, &after, &selected).unwrap();
    let review = result.review.join("\n");
    for path in ["protected.py", "separate.py"] {
        assert!(!result.files.contains_key(path));
        assert!(review.contains(path));
    }
    selected.push(FieldRepair {
        path: "protected.py".into(),
        page: "secure".into(),
        ..selected[3].clone()
    });
    assert!(repair_fields(&before, &after, &selected).is_err());
}

#[test]
fn two_old_fields_on_one_form_require_distinct_new_destinations() {
    let base="import hug\ndef send(text:str,tags:str): pass\n@hug.page('/')\ndef home():\n    first = hug.form(send,clear_on_success=['text','tags'],focus_on_success='tags')\n    return first";
    let before = Workspace::from([("app.py".into(), base.into())]);
    let after = Workspace::from([(
        "app.py".into(),
        base.replace("text:str,tags:str", "body:str,title:str"),
    )]);
    let mut selected = choices();
    selected.truncate(2);
    selected[1].form = "first".into();
    selected[1].old = "tags".into();
    let result = repair_fields(&before, &after, &selected).unwrap();
    assert_eq!(
        result.files["app.py"],
        after["app.py"]
            .replace("'text'", "'body'")
            .replace("'tags'", "'title'")
    );
    selected[1].new = "body".into();
    assert!(repair_fields(&before, &after, &selected).is_err());
}

#[test]
fn aliases_relative_imports_and_rebindings_are_never_treated_as_direct_uses() {
    for import in [
        "from posts import send as send",
        "from .posts import send",
        "from posts import send\nif test: send = replacement",
        "from posts import send\ndef change():\n    global send\n    send = replacement",
        "from posts import send\nfrom other import handler as send",
    ] {
        let (mut before, mut after) = revisions();
        for ws in [&mut before, &mut after] {
            ws.insert(
                "archive.py".into(),
                COPY.replace("from posts import send", import),
            );
        }
        let selected = choices();
        assert!(
            repair_fields(&before, &after, &selected).is_err(),
            "{import}"
        );
        let public = repair_fields(&before, &after, &selected[..3]).unwrap();
        assert!(
            public.review.iter().any(|s| s.contains("archive.py")),
            "{import}"
        );
        assert!(!public.files.contains_key("archive.py"));
    }
}
