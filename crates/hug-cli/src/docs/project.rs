//! Collect only approved guides, references and configuration.
use super::{escape, Page};
use hug_source::{discover_file, Symbol};
use serde::Deserialize;
use std::{
    fmt::Write,
    fs,
    path::{Path, PathBuf},
};

#[derive(Default, Deserialize)]
#[serde(default, deny_unknown_fields)]
pub(super) struct Config {
    #[serde(skip)]
    pub filters: crate::project::Filters,
    pub title: Option<String>,
    pub guides: Option<String>,
    pub modules: Option<Vec<String>>,
}

pub(super) fn safe_path(path: &str) -> bool {
    path.split('/').all(|part| {
        !part.is_empty()
            && !part.starts_with('.')
            && !part.ends_with([' ', '.'])
            && part
                .chars()
                .all(|c| c.is_alphanumeric() || " ._-".contains(c))
    })
}

// Never follow symlinks, including an intermediate directory in a configured path.
pub(super) fn present(root: &Path, relative: &str) -> Result<bool, String> {
    if !safe_path(relative) {
        return Err(format!("Invalid project path {relative:?}"));
    }
    let mut path = root.to_owned();
    for part in relative.split('/') {
        path.push(part);
        match path.symlink_metadata() {
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(false),
            Err(e) => return Err(format!("{relative}: {e}")),
            Ok(m) if m.is_symlink() => return Ok(false),
            Ok(_) => {}
        }
    }
    Ok(true)
}

fn read(root: &Path, file: &str) -> Result<String, String> {
    fs::read_to_string(root.join(file)).map_err(|e| format!("{file}: {e}"))
}

pub(super) fn config(root: &Path) -> Result<Config, String> {
    if !present(root, "pyproject.toml")? {
        return Ok(Config::default());
    }
    let table: toml::Table = toml::from_str(&read(root, "pyproject.toml")?)
        .map_err(|_| "Invalid TOML in pyproject.toml")?;
    let settings = table
        .get("tool")
        .and_then(|v| v.get("hug"))
        .and_then(|v| v.get("docs"));
    match settings {
        None => Ok(Config::default()),
        Some(v) => v.clone().try_into().map_err(|_| {
            "Invalid [tool.hug.docs]. Use title and guides strings and a modules array of dotted names.".into()
        }),
    }
}

fn numbered(name: &str) -> (u64, &str) {
    let suffix = name.trim_start_matches(|c: char| c.is_ascii_digit());
    if suffix.starts_with(['.', '-', '_', ' ']) {
        if let Ok(n) = name[..name.len() - suffix.len()].parse() {
            return (n, suffix.trim_start_matches(['.', '-', '_', ' ']));
        }
    }
    (u64::MAX, name)
}
pub(super) fn label(name: &str) -> String {
    let clean = numbered(name).1.replace(['-', '_'], " ");
    let mut chars = clean.chars();
    chars.next().map_or_else(
        || name.to_owned(),
        |first| format!("{}{}", first.to_uppercase(), chars.as_str()),
    )
}

pub(super) fn guide(path: &str, markdown: String, groups: Vec<String>) -> Page {
    let base = path.strip_suffix(".md").unwrap();
    Page {
        title: label(base.rsplit('/').next().unwrap()),
        output: format!("{base}/index.html"),
        markdown,
        source: path.into(),
        groups,
        reference: String::new(),
        keywords: String::new(),
    }
}

fn guides(
    root: &Path,
    dir: &str,
    groups: &mut Vec<String>,
    pages: &mut Vec<Page>,
) -> Result<(), String> {
    let mut names = fs::read_dir(root.join(dir))
        .and_then(|entries| {
            entries
                .map(|e| e.map(|e| e.file_name()))
                .collect::<Result<Vec<_>, _>>()
        })
        .map_err(|e| format!("{dir}: {e}"))?;
    names.sort_by_cached_key(|n| (numbered(&n.to_string_lossy()).0, n.clone()));
    for entry in names {
        let name = entry.to_str().ok_or("Guide path must be UTF-8")?;
        if name.starts_with('.')
            || matches!(
                name,
                "dist" | "build" | "node_modules" | "__pycache__" | "_hug"
            )
        {
            continue;
        }
        let path = format!("{dir}/{name}");
        let metadata = root
            .join(&path)
            .symlink_metadata()
            .map_err(|e| format!("{path}: {e}"))?;
        if metadata.is_dir() {
            if root.join(&path).join("pyvenv.cfg").exists() {
                continue;
            }
            groups.push(label(name));
            guides(root, &path, groups, pages)?;
            groups.pop();
        } else if metadata.is_file() && name.ends_with(".md") {
            if !safe_path(&path) {
                return Err(format!("Unsupported guide name {path:?}"));
            }
            pages.push(guide(&path, read(root, &path)?, groups.clone()));
        }
    }
    Ok(())
}

pub(super) fn symbols(root: &Path, config: &Config) -> Result<Vec<Symbol>, String> {
    let filters = &config.filters;
    let plan = hug_source::project::discover(root, &filters.exclude, filters.depth)?;
    let mut result = vec![];
    let files = if let Some(modules) = &config.modules {
        let mut files = vec![];
        for module in modules {
            if module.contains('/') {
                return Err("Use dotted module names in pyproject.toml.".into());
            }
            if !safe_path(&module.replace('.', "/")) {
                return Err(
                    "Invalid local module. Check the module names in pyproject.toml.".into(),
                );
            }
            let mut found = false;
            for (file, parts) in &plan.modules {
                if parts.join(".") == *module
                    || file
                        .with_extension("")
                        .to_string_lossy()
                        .replace(std::path::MAIN_SEPARATOR, ".")
                        == *module
                {
                    files.push(file.clone());
                    found = true;
                }
            }
            // Discovery passes over private folders. A project can still name a
            // module in one, because its public name may come from elsewhere.
            let private = PathBuf::from(format!("{}.py", module.replace('.', "/")));
            if !found
                && module.split('.').any(|part| part.starts_with('_'))
                && root
                    .join(&private)
                    .symlink_metadata()
                    .is_ok_and(|info| info.is_file())
            {
                files.push(private);
                found = true;
            }
            if !found {
                return Err(format!(
                    "pyproject.toml: cannot find local module {module:?}"
                ));
            }
        }
        files
    } else {
        plan.modules.keys().cloned().collect()
    };
    for file in files {
        let symbols = discover_file(root, &file)?;
        result.extend(
            symbols
                .into_iter()
                .filter(|s| !filters.explicit || !s.authored_surfaces.is_empty()),
        );
    }
    Ok(result)
}

// Dedent Python's conventional docstring indentation, preserving code blocks.
fn docstring(raw: &str) -> String {
    let mut lines = raw.lines();
    let first = lines.next().unwrap_or("").trim();
    let margin = lines
        .clone()
        .filter(|s| !s.trim().is_empty())
        .map(|s| s.len() - s.trim_start_matches([' ', '\t']).len())
        .min()
        .unwrap_or(0);
    let mut text = first.to_owned();
    for line in lines {
        text.push('\n');
        text.push_str(line.get(margin..).unwrap_or(""));
    }
    text
}

pub(super) fn relative(root: &Path, s: &Symbol) -> Result<String, String> {
    let path = s
        .path
        .strip_prefix(root)
        .map_err(|_| "Function outside project")?
        .to_str()
        .ok_or("Reference paths must be UTF-8")?
        .replace(std::path::MAIN_SEPARATOR, "/");
    if !safe_path(&path) {
        return Err(
            "Unsupported module path. Use letters, numbers, spaces, dots, dashes or underscores."
                .into(),
        );
    }
    Ok(path)
}

pub(super) fn target(path: &str, name: &str) -> String {
    let target = format!("{path}:{name}");
    if target.contains(' ') {
        format!("\"{target}\"")
    } else {
        target
    }
}

pub(super) fn reference(root: &Path, s: Symbol) -> Result<Page, String> {
    let path = relative(root, &s)?;
    let module = path
        .strip_suffix("/__init__.py")
        .or_else(|| path.strip_suffix(".py"))
        .unwrap();
    let output = format!("reference/{module}/{}/index.html", s.name);
    let mut html = String::new();
    let mut keywords = format!("{}{}", s.name, s.signature);
    write!(
        html,
        "<h2>Source signature</h2><pre><code>{}</code></pre>",
        escape(&keywords)
    )
    .unwrap();
    if let Some(c) = &s.composition {
        write!(
            html,
            "<h2>Hug signature</h2><pre>{}{} (local: {})\n{}\n{}</pre>",
            escape(&s.name),
            escape(&c.hug_signature),
            c.local,
            escape(&c.dependencies.join("\n")),
            escape(c.unresolved.as_deref().unwrap_or("Source only"))
        )
        .unwrap();
    }

    // Both names identify the same public reference in CLI help and search.
    write!(
        keywords,
        " {}.{} {path}:{}",
        module.replace('/', "."),
        s.name,
        s.name
    )
    .unwrap();
    let target = target(&path, &s.name);
    html.push_str(
        "<h2>Inferred usage</h2><p>Based on source only. Runtime bindings are unverified.</p>",
    );
    let file = s.fields.iter().any(|field| field.has_file_hint());
    let authored = !s.authored_surfaces.is_empty();
    let unresolved = s.fields.iter().find(|field| field.control.is_none());
    let inspect = authored || unresolved.is_some() || s.requires_private_input;
    if file && !s.requires_private_input {
        if let Some(field) = unresolved {
            write!(html, "<p>{}</p>", escape(&field.reason)).unwrap();
        } else if !authored {
            write!(
                html,
                "<p>{}</p><p>Preview from the project source directory without importing application code or selecting a file.</p>\
                 <pre><code>hug web --preview {target}</code></pre>\
                 <p>Run the live form only with trusted code.</p>\
                 <p>Desktop (requires <code>hug[app]</code>)</p>\
                 <pre><code>hug ui {target}</code></pre>\
                 <p>Browser</p>\
                 <pre><code>hug web {target}</code></pre>",
                super::FILE_GUIDANCE,
                target = escape(&target),
            )
            .unwrap();
            keywords.push_str(" hug ui file picker desktop browser upload hug web");
        }
    } else if inspect {
        // A known registration disallows a temporary CLI. Unresolved fields
        // also cannot establish that a command will accept these inputs.
        write!(
            html,
            "<p>Inspect from the project source directory without importing application code.</p>\
             <pre><code>hug inspect {}</code></pre>",
            escape(&target)
        )
        .unwrap();
        if authored {
            html.push_str("<p>For trusted code, use <code>hug inspect --runtime</code> with the module file to list registered interfaces.</p>");
        } else if !s.requires_private_input {
            html.push_str("<p>Some inputs could not be resolved from source. Check their annotations before using a generated command.</p>");
        }
    } else {
        write!(
            html,
            "<p>Run from the project source directory only with trusted code. Help imports the module.</p>\
             <pre><code>hug run {} --help</code></pre>",
            escape(&target)
        )
        .unwrap();
    }
    if s.requires_private_input {
        write!(html, "<p>{}</p>", hug_source::PRIVATE_INPUT_GUIDANCE).unwrap();
    }
    if !s.fields.is_empty() {
        let heading = if file {
            "Form control"
        } else if inspect {
            "Python binding"
        } else {
            "CLI"
        };
        write!(html, r#"<div class="parameters" role="region" aria-label="Parameters" tabindex="0"><table><thead><tr><th>Parameter</th><th>Type</th><th>Required or default</th><th>{heading}</th></tr></thead><tbody>"#).unwrap();
        for f in &s.fields {
            let default = if f.required {
                "Required"
            } else {
                f.default.as_deref().unwrap_or("Unknown or hidden")
            };
            let usage = if file {
                f.control.unwrap_or("unresolved").to_string()
            } else if inspect {
                f.binding.replace('_', " ")
            } else if !f.named() {
                f.name.clone()
            } else {
                crate::completion::named_flags(f).join(" / ")
            };
            let description = f.description.as_deref().unwrap_or_default();
            write!(keywords, " {usage} {description}").unwrap();
            write!(
                html,
                r#"<tr><th scope="row"><code>{}</code> {}</th><td>{}</td><td>{}</td><td><code>{}</code></td></tr>"#,
                escape(&f.name),
                escape(description),
                escape(f.annotation.as_deref().unwrap_or("Unknown")),
                escape(default),
                escape(&usage)
            ).unwrap();
        }
        html.push_str("</tbody></table></div>");
    }
    if let Some(text) = &s.return_description {
        write!(html, "<h2>Returns</h2><p>{}</p>", escape(text)).unwrap();
        write!(keywords, " {text}").unwrap();
    }
    Ok(Page {
        source: output.clone(),
        output,
        title: s.name,
        groups: vec!["Reference".into(), module.replace('/', ".")],
        markdown: docstring(&s.docstring),
        reference: html,
        keywords,
    })
}

pub(super) fn pages(root: &Path, config: &Config, examples: bool) -> Result<Vec<Page>, String> {
    let markdown = if present(root, "README.md")? {
        read(root, "README.md")?
    } else {
        String::new()
    };
    let mut pages = vec![home(markdown)];
    let dir = config.guides.as_deref().unwrap_or("docs");
    if present(root, dir)? {
        guides(root, dir, &mut vec!["Guides".into()], &mut pages)?;
    } else if config.guides.is_some() {
        return Err(format!(
            "pyproject.toml: missing or unsupported guides directory {dir:?}"
        ));
    }
    for symbol in symbols(root, config)? {
        let cases = examples
            .then(|| super::examples::render(root, &symbol))
            .transpose()?;
        let mut page = reference(root, symbol)?;
        if let Some(cases) = cases {
            page.reference.push_str(&cases);
        }
        pages.push(page);
    }
    Ok(pages)
}

pub(super) fn home(markdown: String) -> Page {
    Page {
        source: "README.md".into(),
        output: "index.html".into(),
        title: "Home".into(),
        groups: vec![],
        markdown,
        reference: String::new(),
        keywords: String::new(),
    }
}
