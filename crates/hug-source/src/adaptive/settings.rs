//! Layout and order never grant access. Scope identities are project-relative,
//! including when editing preferences for a nested package or module.
use super::{automatic_layout, project, Model, Symbol};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
use toml::Spanned;

mod edit;
pub use edit::{plan, plan_scope};

#[derive(Deserialize)]
struct Document {
    project: Option<Spanned<Settings>>,
    #[serde(default)]
    modules: BTreeMap<String, Spanned<Settings>>,
    #[serde(default)]
    packages: BTreeMap<String, Spanned<Settings>>,
}

#[derive(Default, Deserialize)]
#[serde(deny_unknown_fields)]
struct Settings {
    layout: Option<Spanned<String>>,
    order: Option<Spanned<Vec<String>>>,
}

fn parse(text: &str) -> Result<Document, String> {
    if text.len() > 65_536 {
        return Err("Keep hug.layout.toml at most 64 KiB.".into());
    }
    toml::from_str(text).map_err(|_| {
        "Check hug.layout.toml. Use a layout string and an order array of strings.".into()
    })
}

/// Return the settings ID for a project-relative package path with `/` separators.
/// Only directories named like the root scope (`project`) or a module (`*.py`)
/// need a trailing colon. TOML keys and function identities keep the original path.
pub fn package_scope(path: &str) -> String {
    if path == "project" || path.ends_with(".py") {
        format!("{path}:")
    } else {
        path.to_owned()
    }
}

fn package_path(scope: &str) -> &str {
    scope.strip_suffix(':').unwrap_or(scope)
}

fn check_scope(scope: &str) -> Result<(), String> {
    let path = package_path(scope);
    if path != scope && package_scope(path) != scope {
        return Err("Choose a valid package scope.".into());
    }
    check_path(path)
}

fn check_path(scope: &str) -> Result<(), String> {
    if scope.contains(['\\', ':'])
        || !crate::printable(scope)
        || scope.split('/').any(|part| matches!(part, "" | "." | ".."))
    {
        return Err("Choose project or a project-relative path with / separators.".into());
    }
    Ok(())
}

fn includes(scope: &str, path: &str) -> bool {
    scope == "project"
        || if scope.ends_with(".py") {
            scope == path
        } else {
            path.strip_prefix(package_path(scope))
                .is_some_and(|rest| rest.starts_with('/'))
        }
}

impl Document {
    fn section(&self, scope: &str) -> Option<&Spanned<Settings>> {
        match scope {
            "project" => self.project.as_ref(),
            path if path.ends_with(".py") => self.modules.get(path),
            path => self.packages.get(package_path(path)),
        }
    }
}

fn invalid(position: usize) -> String {
    format!(
        "Check layout order item {}. Use each eligible file.py:name once or reset the order.",
        position + 1
    )
}

fn public_id(scope: &str, id: &str) -> bool {
    use icu_properties::{
        props::{XidContinue, XidStart},
        CodePointSetData,
    };
    let Some((path, name)) = id.split_once(':') else {
        return false;
    };
    path.ends_with(".py")
        && check_path(path).is_ok()
        && includes(scope, path)
        && name.starts_with(|c| CodePointSetData::new::<XidStart>().contains(c))
        && name
            .chars()
            .all(|c| CodePointSetData::new::<XidContinue>().contains(c))
}

impl Settings {
    fn layout(&self) -> Option<&str> {
        self.layout.as_ref().map(|item| item.get_ref().as_str())
    }

    fn order(&self) -> &[String] {
        self.order
            .as_ref()
            .map_or(&[], |item| item.get_ref().as_slice())
    }

    fn check(&self, scope: &str) -> Result<(), String> {
        if !matches!(
            self.layout(),
            None | Some("auto" | "stack" | "grid" | "sidebar")
        ) {
            return Err("Choose auto, grid, stack or sidebar for layout.".into());
        }
        let mut seen = BTreeSet::new();
        for (position, id) in self.order().iter().enumerate() {
            if !public_id(scope, id) || !seen.insert(id) {
                return Err(invalid(position));
            }
        }
        Ok(())
    }
}

pub fn preferences(text: &str) -> Result<(Option<String>, Vec<String>), String> {
    scope_preferences(text, "project")
}

/// Explicit selections only. Check the workspace with scoped_with_settings
/// before displaying saved identities. In children auto overrides inheritance.
pub fn scope_preferences(text: &str, scope: &str) -> Result<(Option<String>, Vec<String>), String> {
    check_scope(scope)?;
    let document = parse(text)?;
    let Some(section) = document.section(scope) else {
        return Ok((None, vec![]));
    };
    let settings = section.get_ref();
    settings.check(scope)?;
    let layout = settings
        .layout()
        .filter(|l| scope != "project" || *l != "auto");
    Ok((layout.map(str::to_owned), settings.order().to_vec()))
}

#[derive(Clone, Debug, Default, Serialize)]
pub struct Origins {
    pub layout: Option<String>,
    pub order: Vec<String>,
}

pub fn project_with_settings(symbols: &[Symbol], text: &str) -> Result<Model, String> {
    scoped_with_settings(symbols, text, "project")
}

pub fn scoped_with_settings(symbols: &[Symbol], text: &str, scope: &str) -> Result<Model, String> {
    resolve_model(project(symbols), text, scope, false).map(|(model, _)| model)
}

/// Explicit-file launch sees only this module. Ignore sibling order entries
/// rather than loading other files just to recheck their names.
pub fn module_with_settings(symbols: &[Symbol], text: &str, path: &str) -> Result<Model, String> {
    resolve_model(project(symbols), text, path, true).map(|(model, _)| model)
}

pub fn explain(symbols: &[Symbol], text: &str, scope: &str) -> Result<Origins, String> {
    resolve_model(project(symbols), text, scope, false).map(|(_, origins)| origins)
}

/// Apply preferences to a supplied source projection in discovery order.
/// Only set module_only for one explicitly selected file without its siblings.
pub fn resolve_model(
    mut model: Model,
    text: &str,
    scope: &str,
    module_only: bool,
) -> Result<(Model, Origins), String> {
    check_scope(scope)?;
    if module_only && !scope.ends_with(".py") {
        return Err("Select a Python module.".into());
    }
    let document = parse(text)?;
    let mut eligible = BTreeMap::new();
    for (index, entry) in model.entries.iter().enumerate().filter(|(_, e)| e.eligible) {
        let Some(path) = entry.path.to_str() else {
            continue;
        };
        let id = format!(
            "{}:{}",
            path.replace(std::path::MAIN_SEPARATOR, "/"),
            entry.name
        );
        if eligible.insert(id, index).is_some() {
            return Err("The project has duplicate function identities.".into());
        }
    }
    let mut origins = Origins::default();
    let mut layout = "auto";
    let mut entries: Vec<_> = model
        .entries
        .into_iter()
        .enumerate()
        .filter(|(_, entry)| {
            scope == "project"
                || entry.path.to_str().is_some_and(|path| {
                    includes(scope, &path.replace(std::path::MAIN_SEPARATOR, "/"))
                })
        })
        .collect();
    let parents = scope
        .match_indices('/')
        .map(|(i, _)| package_scope(&scope[..i]));
    let scopes = std::iter::once("project".to_owned())
        .chain(parents)
        .chain((scope != "project").then(|| scope.to_owned()));
    for current in scopes {
        let Some(section) = document.section(&current) else {
            continue;
        };
        let settings = section.get_ref();
        settings.check(&current)?;
        if let Some(value) = settings.layout() {
            origins.layout = Some(current.clone());
            layout = value;
        }
        if settings.order().is_empty() {
            continue;
        }
        let mut rank = BTreeMap::new();
        for (position, id) in settings.order().iter().enumerate() {
            let (path, _) = id.split_once(':').expect("checked identity");
            if module_only && scope != path {
                continue;
            }
            let index = eligible.get(id).ok_or_else(|| invalid(position))?;
            if includes(scope, path) {
                rank.insert(*index, position);
            }
        }
        if !rank.is_empty() {
            // Stable sort pins this scope's prefix and retains inherited order.
            entries.sort_by_cached_key(|(i, _)| rank.get(i).copied().unwrap_or(usize::MAX));
            origins.order.push(current);
        }
    }
    model.entries = entries.into_iter().map(|(_, entry)| entry).collect();
    if scope != "project" && model.entries.is_empty() {
        return Err("Select a scope with public functions.".into());
    }
    model.layout = if layout == "auto" {
        automatic_layout(&model.entries).into()
    } else {
        layout.into()
    };
    Ok((model, origins))
}
