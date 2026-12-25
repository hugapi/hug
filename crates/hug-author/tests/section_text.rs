use hug_author::{set_section_text, Workspace};

const SOURCE: &str = r#"import hug
from accounts import identify


def banner():
    """Display shipping terms."""
    return hug.column(
        hug.heading("Shipping 📦", level=2),
        hug.row(hug.text('Monday'), hug.text("Monday")),  # keep
    )


def summary(): return hug.text("banner")


@hug.page("/")
def home(): return hug.column(banner(), banner())


@hug.page("/orders", provide={"_actor": identify})
def orders(*, _actor):
    return hug.row(hug.heading("Orders"), banner())


@hug.page("/help")
def help_page(): return hug.column(summary())
"#;

fn app(source: &str) -> Workspace {
    Workspace::from([
        ("app.py".into(), source.into()),
        (
            "accounts.py".into(),
            "def identify(request) -> str: return verify(request)".into(),
        ),
    ])
}

#[test]
fn verify_all_original_calls_and_return_updated_public_and_guarded_layouts() {
    let source = SOURCE.replace('\n', "\r\n");
    let files = app(&source);
    let value = "Sunday 🦊\n\"), __import__('unknown') #";
    let result = set_section_text(&files, "app.py", "banner", &[1, 0], value).unwrap();
    assert_eq!(files["app.py"], source);
    assert_eq!(result.files.len(), 1);
    assert_eq!(
        result.files["app.py"],
        source.replace("'Monday'", r#""Sunday 🦊\n\"), __import__('unknown') #""#)
    );
    assert_eq!(
        result
            .pages
            .iter()
            .map(|p| p.name.as_str())
            .collect::<Vec<_>>(),
        ["home", "orders"]
    );
    assert_eq!(
        result.pages[1].root.children[1].properties["section"].value,
        "banner"
    );
    assert_eq!(result.review.len(), 4);
    assert!(result.review[1].contains("home / at [0], no provider"));
    assert!(result.review[2].contains("home / at [1], no provider"));
    assert!(result.review[3].contains("orders /orders at [1], provider accounts.py / identify"));
    assert!(!result.review.join(" ").contains("__import__"));
}

#[test]
fn edit_only_display_literals_and_preserve_heading_levels() {
    let mut files = app(SOURCE);
    files.insert("unrelated.py".into(), "label = 'banner'\n# banner()".into());
    let result = set_section_text(&files, "app.py", "banner", &[0], "Delivery").unwrap();
    assert_eq!(
        result.files["app.py"],
        SOURCE.replace("Shipping 📦", "Delivery")
    );
    let plain = set_section_text(&files, "app.py", "summary", &[], "Help").unwrap();
    assert_eq!(
        plain.files["app.py"],
        SOURCE.replace("hug.text(\"banner\")", "hug.text(\"Help\")")
    );
    for (node, text) in [
        (&[0][..], "  "),
        (&[0], "Shipping 📦"),
        (&[], "New"),
        (&[1], "New"),
        (&[1, 2], "New"),
    ] {
        assert!(set_section_text(&files, "app.py", "banner", node, text).is_err());
    }
}

#[test]
fn reject_unverified_calls_and_references_in_any_supplied_python_file() {
    let attempt =
        |files: &Workspace| set_section_text(files, "app.py", "banner", &[1, 1], "Wednesday");
    for text in [
        "from app import banner as policy",
        "from app import *",
        "import app\napp.banner()",
        "import app\ngetattr(app,'banner')()",
        "from app import ｂanner",
        "exec(code)",
        "globals()['banner']",
        "def broken(:",
    ] {
        let mut files = app(SOURCE);
        files.insert("consumer.py".into(), text.into());
        assert!(attempt(&files).is_err(), "{text}");
    }
    for text in [
        format!("{SOURCE}\npolicy = banner"),
        format!("{SOURCE}\ndef hidden(): return banner()"),
        SOURCE.replace("banner(), banner()", "banner(), banner(1)"),
        SOURCE.replace(
            "banner(), banner()",
            "banner(), banner() if allowed else summary()",
        ),
        SOURCE.replace("banner(), banner()", "banner(), hug.form(banner)"),
        SOURCE.replace("banner(), banner()", "banner(), custom()"),
        SOURCE.replace(
            "def orders(*, _actor):",
            "def orders(*, _actor):\n    audit()",
        ),
        SOURCE.replace("def banner():", "@private\ndef banner():"),
        SOURCE.replace("'Monday'", "hidden_policy()"),
        SOURCE.replace("'Monday'", "'Mon' 'day'"),
        SOURCE.replace("def banner():", "def banner():\n    audit()"),
        SOURCE
            .replace("banner(), banner()", "summary()")
            .replace(", banner()", ", summary()"),
        SOURCE.replace("/orders", "/"),
    ] {
        assert!(attempt(&app(&text)).is_err(), "{text}");
    }
    let mut missing = app(SOURCE);
    missing.remove("accounts.py");
    assert!(attempt(&missing).is_err());
}

#[test]
fn require_a_keyword_on_every_public_and_guarded_use() {
    use hug_author::{parameterize_section, set_section_argument};
    let source = SOURCE.replace('\n', "\r\n");
    let mut files = app(&source);
    let proposal = parameterize_section(&files, "app.py", "banner", &[1, 0], "day").unwrap();
    let expected = source
        .replace("banner()", r#"banner(day="Monday")"#)
        .replace(r#"def banner(day="Monday")"#, "def banner(*, day: str)")
        .replace("'Monday'", "day");
    assert_eq!(proposal.files["app.py"], expected);
    assert_eq!(proposal.pages.len(), 2);
    assert!(proposal
        .review
        .join(" ")
        .contains("provider accounts.py / identify"));
    files.extend(proposal.files);
    let second = parameterize_section(&files, "app.py", "banner", &[0], "title").unwrap();
    assert_eq!(
        second.files["app.py"]
            .matches(r#"banner(day="Monday", title="Shipping 📦")"#)
            .count(),
        3
    );
    assert!(second.files["app.py"].contains("def banner(*, day: str, title: str)"));
    files.extend(second.files);
    let edit =
        set_section_argument(&files, "app.py", "home", &[1], "day", "Tuesday", None).unwrap();
    assert_eq!(edit.files["app.py"].matches("Monday").count(), 3);
    assert_eq!(edit.files["app.py"].matches("Tuesday").count(), 1);
}

#[test]
fn refuse_unreviewed_uses_and_non_display_parameters() {
    use hug_author::parameterize_section;
    let change =
        |files: &Workspace, key: &str| parameterize_section(files, "app.py", "banner", &[0], key);
    for key in ["_private", "password", "class", "x)", "hug", "banner", ""] {
        assert!(change(&app(SOURCE), key).is_err(), "{key}");
    }
    let mut other = app(SOURCE);
    other.insert("more.py".into(), "from app import banner".into());
    assert!(change(&other, "title").is_err());
    for text in [
        format!("{SOURCE}\nother = banner"),
        SOURCE.replace("import hug", "import hug\nstr=object"),
        SOURCE.replace("banner(), banner()", "banner(), alias(banner)"),
    ] {
        assert!(change(&app(&text), "title").is_err());
    }
}

#[test]
fn preserve_earlier_calls_comments_and_escaped_values() {
    let source = r#"import hug
@hug.page("/")
def home():
    return hug.column(note(
        day="Today", # keep
    ))
def note(
    *,
    day: str,  # preserve
):
    return hug.row(hug.heading(day), hug.text('He said "yes".\n'))
"#;
    let mut files = app(source);
    let draft = hug_author::parameterize_section(&files, "app.py", "note", &[1], "quote").unwrap();
    let result = &draft.files["app.py"];
    assert!(result.contains("day: str,  # preserve\n    quote: str,"));
    assert!(result.contains("day=\"Today\", # keep\n        quote=\"He said \\\"yes\\\".\\n\","));
    files.extend(draft.files);
    assert!(hug_author::parameterize_section(&files, "app.py", "note", &[1], "other").is_err());
}
