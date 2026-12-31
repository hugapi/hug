//! Build the complete offline site before previewing it or touching a destination.
mod examples;
pub(super) mod manual;
mod markdown;
mod project;
mod theme;

use serde_json::json;
use std::{
    collections::{BTreeMap, BTreeSet},
    fmt::Write,
    fs,
    path::Path,
};

/// Export only after the complete application has been read without imports.
pub(super) fn commands(file: &Path, mut args: impl Iterator<Item = String>) -> Result<u8, String> {
    use std::io::Write;

    let (mut name, mut title, mut output) = (None, None, None);
    while let Some(flag) = args.next() {
        let slot = match flag.as_str() {
            "--name" if name.is_none() => &mut name,
            "--title" if title.is_none() => &mut title,
            "--output" if output.is_none() => &mut output,
            _ => return Err(super::help::command("docs").to_owned()),
        };
        *slot = Some(
            args.next()
                .filter(|value| {
                    !value.starts_with('-')
                        && !value.trim().is_empty()
                        && !value.contains(char::is_control)
                })
                .ok_or_else(|| format!("Supply a value after {flag}."))?,
        );
    }

    let root = std::env::current_dir().map_err(|err| err.to_string())?;
    let report = hug_source::command_docs(&root, file)?;
    let default_name = if report["standalone"] == true {
        report["commands"][0]["name"].as_str()
    } else {
        file.file_stem().and_then(|stem| stem.to_str())
    };
    let name = name
        .as_deref()
        .or(default_name)
        .ok_or("Choose a command name with --name.")?;
    // Command paths are printed verbatim in console examples.
    let safe_word = |word: &str| {
        word.starts_with(|c: char| c.is_alphanumeric() || c == '_')
            && word
                .chars()
                .all(|c| c.is_alphanumeric() || "-_.".contains(c))
    };
    if !safe_word(name) {
        return Err("Choose a simple command name with --name, such as my-tool.".into());
    }
    let groups: BTreeSet<_> = report["groups"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|group| group["name"].as_str())
        .collect();
    for key in ["commands", "groups"] {
        for entry in report[key].as_array().unwrap() {
            let path = entry["name"].as_str().unwrap();
            if key == "groups" && path.is_empty() {
                continue;
            }
            let (parent, leaf) = path.rsplit_once(' ').unwrap_or(("", path));
            if !groups.contains(parent) || !safe_word(leaf) {
                return Err("Use simple command and group names in console examples.".into());
            }
        }
    }
    let markdown = super::command_docs::render(&report, name, title.as_deref());
    if markdown.trim().is_empty() {
        return Err("No visible CLI documentation found.".into());
    }
    if let Some(path) = output {
        let file = Path::new(&path);
        if file.extension().is_none_or(|ext| ext != "md") {
            return Err("Choose a new Markdown file ending in .md.".into());
        }
        let mut staged = tempfile::NamedTempFile::new_in(root.join(file).parent().unwrap())
            .map_err(|err| format!("Cannot create Markdown file: {err}"))?;
        staged
            .write_all(markdown.as_bytes())
            .map_err(|err| err.to_string())?;
        staged
            .persist_noclobber(file)
            .map_err(|err| format!("Choose a new Markdown file: {}", err.error))?;
        println!("Docs saved to: {path}");
    } else {
        std::io::stdout()
            .write_all(markdown.as_bytes())
            .map_err(|err| err.to_string())?;
    }
    Ok(0)
}

type Files = BTreeMap<String, Vec<u8>>;

pub(super) const FILE_GUIDANCE: &str = "File selection requires a standalone hug ui or hug web form. \
    The desktop picker reads a size-limited local copy when you choose a file. \
    With hug web, the browser uploads the file and its filename only on submit. \
    Hug ignores the filename. In both modes, submitting passes the file bytes, including embedded metadata, \
    to your function. Check the contents in Python even when the picker suggests a file type.";

struct Page {
    source: String,
    output: String,
    title: String,
    groups: Vec<String>,
    markdown: String,
    reference: String,
    keywords: String,
}

pub(super) fn escape(value: &str) -> String {
    value
        .replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
        .replace('\'', "&#39;")
}

fn url(path: &str) -> String {
    path.replace(' ', "%20")
}

fn link(page: &Page, active: &str, prefix: &str) -> String {
    let current = if page.output == active {
        " aria-current=\"page\""
    } else {
        ""
    };
    format!(
        "<a href=\"{prefix}{}\"{current}>{}</a>",
        escape(&url(&page.output)),
        escape(&page.title)
    )
}

fn navigation(pages: &[Page], active: &str, prefix: &str) -> String {
    let mut nav = link(&pages[0], active, prefix);
    let mut previous: &[String] = &[];
    for page in &pages[1..] {
        let common = previous
            .iter()
            .zip(&page.groups)
            .take_while(|(a, b)| a == b)
            .count();
        for level in (common..previous.len()).rev() {
            nav.push_str(if level == 0 { "</ul>" } else { "</ul></li>" });
        }
        for (level, group) in page.groups.iter().enumerate().skip(common) {
            let title = escape(group);
            if level == 0 {
                write!(nav, "<h2>{title}</h2><ul>").unwrap();
            } else {
                write!(nav, "<li><span>{title}</span><ul>").unwrap();
            }
        }
        write!(nav, "<li>{}</li>", link(page, active, prefix)).unwrap();
        previous = &page.groups;
    }
    for level in (0..previous.len()).rev() {
        nav.push_str(if level == 0 { "</ul>" } else { "</ul></li>" });
    }
    nav
}

pub fn explain(root: &Path, examples: bool) -> Result<String, String> {
    let config = project::config(root)?;
    let modules = match &config.modules {
        Some(names) => format!("{} (pyproject.toml)", names.join(", ")),
        None => "public functions from discovery (default)".into(),
    };
    let origin = |set| if set { "pyproject.toml" } else { "default" };
    let mut report = format!(
        "Root: {} (command)\nTitle: {} ({})\nGuides: {} ({})\nModules: {modules}\n\
         Excluded: symlinks, hidden entries, build output, private functions, source bodies \
         and unreferenced files. No application code runs.",
        root.display(),
        config.title.as_deref().unwrap_or("Project documentation"),
        origin(config.title.is_some()),
        config.guides.as_deref().unwrap_or("docs"),
        origin(config.guides.is_some())
    );
    if examples {
        examples::explain(root, &config, &mut report)?;
    }
    Ok(report)
}

pub fn build(
    root: &Path,
    examples: bool,
    filters: &crate::project::Filters,
) -> Result<Files, String> {
    let root = root.canonicalize().map_err(|e| e.to_string())?;
    let mut config = project::config(&root)?;
    config.filters = filters.clone();
    let project = config.title.as_deref().unwrap_or("Project documentation");
    let pages = project::pages(&root, &config, examples)?;
    render(Some(&root), project, pages)
}

fn render(root: Option<&Path>, project: &str, pages: Vec<Page>) -> Result<Files, String> {
    let mut routes = BTreeMap::new();
    let mut seen = BTreeSet::new();
    for page in &pages {
        if !seen.insert(page.output.to_lowercase()) {
            return Err(format!(
                "{}: colliding documentation path {}",
                page.source, page.output
            ));
        }
        let path = page
            .output
            .strip_suffix("index.html")
            .unwrap()
            .trim_end_matches('/');
        for alias in [page.source.as_str(), &page.output, path] {
            if routes
                .insert(alias, page.output.as_str())
                .is_some_and(|existing| existing != page.output)
            {
                return Err(format!(
                    "{}: colliding documentation link {alias}",
                    page.source
                ));
            }
        }
    }
    let mut files = Files::new();
    let mut index = vec![];
    let mut links = markdown::Links::new(root, routes);
    for page in &pages {
        let prefix = "../".repeat(page.output.matches('/').count());
        let nav = navigation(&pages, &page.output, &prefix);
        let (mut content, text) = links.render(page, &prefix, &mut files)?;
        if page.markdown.is_empty() && page.output == "index.html" {
            content = format!("<h1>{}</h1>{}", escape(project), navigation(&pages, "", ""));
        }
        content.push_str(&page.reference);
        index.push(json!({
            "title": page.title,
            "url": url(&page.output),
            "group": page.groups.join(" / "),
            "excerpt": text,
            "text": format!("{} {} {text}",page.groups.join(" "), page.keywords)
        }));
        let html = theme::page(project, &page.title, &prefix, &nav, &content);
        files.insert(page.output.clone(), html.into_bytes());
    }
    links.validate()?;
    let index = serde_json::to_string(&index).map_err(|e| e.to_string())?;
    files.insert(
        "_hug/index.js".into(),
        format!("window.hugIndex = {index};\n").into_bytes(),
    );
    files.insert("_hug/index.json".into(), index.into_bytes());
    files.insert("_hug/theme.css".into(), theme::CSS.as_bytes().to_vec());
    files.insert("_hug/search.js".into(), theme::JS.as_bytes().to_vec());
    Ok(files)
}

pub fn export(files: &Files, destination: &Path) -> Result<(), String> {
    let parent = destination
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let ensure_new = || match destination.symlink_metadata() {
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(e) => Err(e.to_string()),
        Ok(_) => Err(format!(
            "{} already exists. Choose a new output directory.",
            destination.display()
        )),
    };
    ensure_new()?;
    fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    let stage = tempfile::Builder::new()
        .prefix(".hug-docs-")
        .tempdir_in(parent)
        .map_err(|e| e.to_string())?;
    for (name, bytes) in files {
        if !project::safe_path(name) {
            return Err(format!("Invalid output path {name:?}"));
        }
        let path = stage.path().join(name);
        fs::create_dir_all(path.parent().unwrap())
            .and_then(|_| fs::write(&path, bytes))
            .map_err(|e| format!("Cannot write {name}: {e}"))?;
    }
    ensure_new()?;
    fs::rename(stage.path(), destination)
        .map_err(|e| format!("Cannot export to {}: {e}", destination.display()))
}
