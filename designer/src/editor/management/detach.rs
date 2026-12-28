//! Replace one verified helper call. Never move the helper's docstring,
//! comments or arbitrary Python into a page.
use hug_author::{Proposal, Workspace};
use hug_source::{LayoutNode, SectionUse, TableSectionCatalog};
use ruff_python_ast::token::TokenKind;
use std::{collections::BTreeSet, path::Path};

const SELECT: &str = "Select a visible display section on a literal public page.";
const VERIFY: &str =
    "Could not verify this section in place. Keep the shared call and check the page in Python.";
const DISPLAY: &str =
    "Detach only headings, text, links, images, rows and columns without keys or behavior.";

fn selected<'a>(root: &'a LayoutNode, path: &[usize]) -> Result<&'a LayoutNode, String> {
    let mut node = root;
    for &index in path {
        node = node.children.get(index).ok_or(SELECT)?;
    }
    Ok(node)
}

fn literal(node: &LayoutNode) -> bool {
    node.kind != "opaque" && node.children.iter().all(literal)
}

// Use only verified display values. One keyword may occur many times in
// the returned tree, so bound the expanded output before each descent.
fn render(
    node: &LayoutNode,
    usage: Option<&SectionUse>,
    newline: &str,
    indent: &str,
    result: &mut String,
) -> Result<(), String> {
    let props = &node.properties;
    match node.kind.as_str() {
        "row" | "column" if props.is_empty() && !node.children.is_empty() => {
            result.push_str(&format!("hug.{}(", node.kind));
            let inner = format!("{indent}    ");
            for child in &node.children {
                result.push_str(newline);
                result.push_str(&inner);
                render(child, usage, newline, &inner, result)?;
                result.push(',');
            }
            result.push_str(newline);
            result.push_str(indent);
            result.push(')');
        }
        "text" | "heading" => {
            let text = if let Some(parameter) = props.get("parameter") {
                usage.and_then(|u| u.arguments.get(&parameter.value))
            } else {
                props.get("text")
            }
            .ok_or(DISPLAY)?;
            let quoted = serde_json::to_string(&text.value).map_err(|_| VERIFY)?;
            result.push_str(&format!("hug.{}({quoted}", node.kind));
            if let Some(level) = props.get("level") {
                if node.kind != "heading"
                    || !matches!(level.value.as_str(), "1" | "2" | "3" | "4" | "5" | "6")
                {
                    return Err(DISPLAY.into());
                }
                result.push_str(&format!(", level={}", level.value));
            }
            result.push(')');
        }
        "link" | "image" => {
            let quote = |key: &str| -> Result<String, String> {
                serde_json::to_string(&props.get(key).ok_or(DISPLAY)?.value)
                    .map_err(|_| VERIFY.into())
            };
            let path = quote("path")?;
            if node.kind == "link" {
                let label = quote("label")?;
                result.push_str(&format!("hug.link({label}, {path})"));
            } else {
                let alt = quote("alt")?;
                result.push_str(&format!("hug.image({path}, alt={alt})"));
            }
        }
        _ => return Err(DISPLAY.into()),
    }
    if result.len() > 1024 * 1024 {
        return Err("Choose a smaller display section. Expanded content exceeds 1 MiB.".into());
    }
    Ok(())
}

pub(super) fn detach(
    files: &Workspace,
    path: &str,
    page: &hug_source::PageLayout,
    catalog: &TableSectionCatalog,
    indices: &[usize],
    visible: &BTreeSet<String>,
) -> Result<Proposal, String> {
    if indices.is_empty()
        || page.route_span.is_none()
        || !literal(&page.root)
        || super::provider(files, path, &page.name)?.is_some()
        || !hug_author::site_routes(files, path)?
            .iter()
            .any(|r| r.name == page.name && !r.guarded)
    {
        return Err(SELECT.into());
    }
    super::check_address(
        &hug_author::routes::inspect(path, &files[path])?,
        &page.name,
        page.route.as_deref().ok_or(SELECT)?,
    )?;
    let call = selected(&page.root, indices)?;
    if call.kind != "section" {
        return Err(SELECT.into());
    }
    let name = &call.properties.get("section").ok_or(SELECT)?.value;
    if !visible.contains(name) {
        return Err("Open the full module to detach this section.".into());
    }
    let section = catalog
        .sections
        .iter()
        .find(|s| s.name == *name)
        .ok_or(SELECT)?;
    let usage = section
        .uses
        .iter()
        .find(|u| u.page == page.name && u.path == indices && u.call == call.span)
        .ok_or(SELECT)?;
    let source = &files[path];
    let span = call.span.start..call.span.end;
    let expression = source.get(span.clone()).ok_or(SELECT)?;
    let parsed = ruff_python_parser::parse_module(expression).map_err(|_| SELECT)?;
    if parsed
        .tokens()
        .iter()
        .any(|t| t.kind() == TokenKind::Comment)
    {
        return Err("Move comments outside the selected call before detaching it.".into());
    }
    let line = source[..span.start].rsplit('\n').next().unwrap_or_default();
    let indent = &line[..line.len() - line.trim_start_matches([' ', '\t']).len()];
    if indent.len() > 256 {
        return Err(SELECT.into());
    }
    let newline = if source.contains("\r\n") {
        "\r\n"
    } else {
        "\n"
    };
    let mut replacement = String::new();
    render(
        &section.root,
        Some(usage),
        newline,
        indent,
        &mut replacement,
    )?;
    let mut updated = source.clone();
    updated.replace_range(span, &replacement);

    let after = hug_source::control_section_catalog(Path::new(path), &updated, files)?;
    let current = after
        .pages
        .iter()
        .find(|p| p.name == page.name && p.route == page.route)
        .ok_or(VERIFY)?;
    let inline = selected(&current.root, indices)?;
    let mut verified = String::new();
    render(inline, None, newline, indent, &mut verified)?;
    let helper = after
        .sections
        .iter()
        .find(|s| s.name == *name)
        .ok_or(VERIFY)?;
    if !literal(&current.root)
        || verified != replacement
        || inline.span.start != call.span.start
        || inline.span.end != call.span.start + replacement.len()
        || !helper.uses.iter().map(|u| (&u.page, &u.path)).eq(section
            .uses
            .iter()
            .filter(|u| u.call != call.span)
            .map(|u| (&u.page, &u.path)))
    {
        return Err(VERIFY.into());
    }
    let address = indices
        .iter()
        .fold("0".to_owned(), |s, n| format!("{s}.{n}"));
    let mut review = vec![
        format!("Detach {name} at {address} on {}. This page keeps the current text and layout as local Python.", page.name),
        "Changes to the shared definition will no longer update this placement. The definition and all other calls stay unchanged.".into(),
        "Undo restores this placement's connection to the shared section.".into()
    ];
    review.extend(hug_author::review_section_media(files, path, name)?);
    Ok(Proposal {
        files: Workspace::from([(path.into(), updated)]),
        pages: after.pages,
        review,
    })
}

#[cfg(test)]
mod tests {
    use super::super::{Mode, Operation, Project};
    use serde_json::{json, Value};
    use std::fs;

    const SOURCE: &str = r#"import hug

def intro(*, label: str):
    """Keep this documentation in Python."""
    return hug.column(
        hug.heading(label, level=2),  # Keep definition notes
        hug.row(hug.text("Open today"), hug.text(label)),
    )

@hug.page("/")
def home():
    return hug.column(
        intro(label="First"),
        hug.row(
            intro(label='A"\\\n🐨'),  # Keep placement notes
            hug.text("After"),
        ),
    )

@hug.page("/other")
def another():
    return hug.column(intro(label="Another"))
"#;

    fn op() -> Operation {
        serde_json::from_value(json!({"kind":"detach_section","path":[1,0]})).unwrap()
    }

    fn history(project: &Project, change: &Value) -> Value {
        let token = change["reverse"].as_str().unwrap();
        let review = project.reverse(token, None, false).unwrap();
        assert!(review["review"].to_string().contains("Undo restores"));
        let digest = review["digest"].as_str().unwrap().to_owned();
        project.reverse(token, Some(digest), true).unwrap()
    }

    #[test]
    fn review_one_use_recheck_before_save_and_restore_exact_bytes() {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().canonicalize().unwrap().join("app.py");
        let source = SOURCE.replace('\n', "\r\n");
        fs::write(&file, &source).unwrap();
        let project = Project::file(&file).unwrap();
        let opened = project.open_target(1).unwrap();
        let rev = opened["revision"].as_str().unwrap();
        let preview = project
            .manage(1, rev, op(), Mode::Preview, None, false)
            .unwrap();
        assert!(preview.get("digest").is_none());
        assert_eq!(
            preview["page"]["root"]["children"][1]["children"][0]["kind"],
            "column"
        );
        let review = project
            .manage(1, rev, op(), Mode::Review, None, false)
            .unwrap();
        assert!(!review.to_string().contains("Keep this documentation"));
        assert!(review["review"]
            .to_string()
            .contains("Detach intro at 0.1.0"));
        let digest = review["digest"].as_str().unwrap();
        let save = |ack| project.manage(1, rev, op(), Mode::Save, Some(digest.to_owned()), ack);
        assert!(save(false).is_err());
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
        fs::write(&file, source.replace("First", "Other")).unwrap();
        assert!(save(true).is_err());
        fs::write(&file, &source).unwrap();
        let saved = save(true).unwrap();
        let new = r#"hug.column(
                hug.heading("A\"\\\n🐨", level=2),
                hug.row(
                    hug.text("Open today"),
                    hug.text("A\"\\\n🐨"),
                ),
            )"#;
        let expected = source.replace(r#"intro(label='A"\\\n🐨')"#, &new.replace('\n', "\r\n"));
        assert_eq!(fs::read_to_string(&file).unwrap(), expected);
        let undo = history(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
        history(&project, &undo);
        assert_eq!(fs::read_to_string(file).unwrap(), expected);
    }

    #[test]
    fn detach_rechecks_media_and_preserves_shared_definition() {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().canonicalize().unwrap().join("app.py");
        let source = r#"import hug
hug.assets('/assets', directory='unread')

def banner():
    return hug.row(hug.link('Open "today"', '/de\x73k'), hug.image('/assets/a.png', alt='Door'), hug.image('/assets/b.png', alt=''))  # original

@hug.page('/')
def home():
    return hug.column(banner(), hug.text('After'))

def identify(request) -> str: raise PermissionError

@hug.page('/desk', provide={'_actor': identify})
def desk(*, _actor):
    return hug.column(hug.text('Guarded'))
"#.replace('\n', "\r\n");
        fs::write(&file, &source).unwrap();
        let project = Project::file(&file).unwrap();
        let opened = project.open_target(1).unwrap();
        let rev = opened["revision"].as_str().unwrap();
        let action = || Operation::DetachSection { path: vec![0] };
        let review = project
            .manage(1, rev, action(), Mode::Review, None, false)
            .unwrap();
        let messages = review["review"].to_string();
        for label in [
            "grants no access",
            "/desk",
            "Open",
            "does not protect",
            "Door",
            "decorative",
        ] {
            assert!(messages.contains(label), "{messages}");
        }
        assert!(!messages.contains("unread"));
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
        let digest = review["digest"].as_str().unwrap().to_owned();
        let saved = project
            .manage(1, rev, action(), Mode::Save, Some(digest), true)
            .unwrap();
        let expected = source.replace(
            "column(banner(),",
            &r#"column(hug.row(
        hug.link("Open \"today\"", "/desk"),
        hug.image("/assets/a.png", alt="Door"),
        hug.image("/assets/b.png", alt=""),
    ),"#
            .replace('\n', "\r\n"),
        );
        assert_eq!(fs::read_to_string(&file).unwrap(), expected);
        let undo = history(&project, &saved);
        assert_eq!(fs::read_to_string(&file).unwrap(), source);
        history(&project, &undo);
        assert_eq!(fs::read_to_string(&file).unwrap(), expected);

        for invalid in [
            source.replace("hug.assets('/assets'", "hug.assets('/other'"),
            source.replace("@hug.page('/desk'", "@hug.page('/lost'"),
        ] {
            fs::write(&file, &invalid).unwrap();
            let project = Project::file(&file).unwrap();
            let opened = project.open_target(1).unwrap();
            let rev = opened["revision"].as_str().unwrap();
            assert!(project
                .manage(1, rev, action(), Mode::Review, None, false)
                .is_err());
            assert_eq!(fs::read_to_string(&file).unwrap(), invalid);
        }
    }

    #[test]
    fn last_use_keeps_the_helper_with_or_without_a_site() {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().canonicalize().unwrap().join("app.py");
        for site in ["", "hug.site(navigation=[('Home', '/')])\n"] {
            let source = format!(
                r#"import hug
{site}
def banner():
    return hug.text("Open #1")

@hug.page("/")
def home():
    return hug.column(banner())  # public
"#
            );
            fs::write(&file, &source).unwrap();
            let project = Project::file(&file).unwrap();
            let opened = project.open_target(1).unwrap();
            let rev = opened["revision"].as_str().unwrap();
            let action = || Operation::DetachSection { path: vec![0] };
            let review = project
                .manage(1, rev, action(), Mode::Review, None, false)
                .unwrap();
            let digest = review["digest"].as_str().unwrap().to_owned();
            let saved = project
                .manage(1, rev, action(), Mode::Save, Some(digest), true)
                .unwrap();
            let expected = source.replace("column(banner())", r#"column(hug.text("Open #1"))"#);
            assert_eq!(fs::read_to_string(&file).unwrap(), expected);
            let reopened = Project::file(&file).unwrap();
            assert_eq!(
                reopened.open_target(1).unwrap()["page"]["root"]["children"][0]["kind"],
                "text"
            );
            history(&project, &saved);
            assert_eq!(fs::read_to_string(&file).unwrap(), source);
        }
    }

    #[test]
    fn refuse_private_guarded_dynamic_or_ambiguous_uses_and_comments() {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().canonicalize().unwrap().join("app.py");
        let call = r#"intro(label='A"\\\n🐨')"#;
        for source in [
            SOURCE.replace("def home():", "def home():\n    hug = unknown()"),
            SOURCE.replace(call, "intro(  # inside call\n                label='Local')"),
            SOURCE.replace(call, "intro(label=unknown())"),
            SOURCE.replace(call, "hug.text('Not a call')"),
            SOURCE.replace("hug.text(\"After\")", "unknown()"),
            SOURCE.replace("def home():", "def home():\n    intro = unknown()"),
            SOURCE.replace("hug.text(label)),", "hug.text(label), key='slot'),"),
            SOURCE.replace("@hug.page(\"/\")", "intro = other\n@hug.page(\"/\")"),
            SOURCE.replace("@hug.page(\"/\")\ndef home():",
                "def identify(request) -> str: raise PermissionError\n@hug.page('/', provide={'_actor': identify})\ndef home(*, _actor):"),
            SOURCE.replace("hug.row(hug.text(\"Open today\"), hug.text(label)),", "hug.form(add, key='input'),")
                .replace("import hug", "import hug\ndef add(title: str): pass"),
        ] {
            fs::write(&file, &source).unwrap();
            let project = Project::file(&file).unwrap();
            let id = project.targets.lock().unwrap().iter().position(|item| item.name == "home").unwrap();
            let snapshot = crate::storage::Snapshot::read(&file).unwrap();
            let revision = crate::pages::revision(&file, &snapshot).unwrap();
            assert!(project.manage(id, &revision, op(), Mode::Review, None, false).is_err(), "{source}");
            assert_eq!(fs::read_to_string(&file).unwrap(), source);
        }
        fs::write(&file, SOURCE).unwrap();
        let project = Project::one(&file, "home").unwrap();
        let opened = project.open_target(0).unwrap();
        assert!(project
            .manage(
                0,
                opened["revision"].as_str().unwrap(),
                op(),
                Mode::Review,
                None,
                false
            )
            .is_err());
    }
}
