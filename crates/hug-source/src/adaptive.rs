//! Propose a local layout from source facts only. Eligibility is a suggestion,
//! never permission to import, run or publish a function. Callers must still
//! check the live signature, registrations and access before binding any form.
mod review;
pub use review::{review, ReviewedModule};
mod roots;
pub use roots::{roots, Roots};
mod search;
pub use search::{search, SearchMatch, SearchResults};
pub mod settings;
pub use crate::parse::module_from_text;

/// Sorted absolute source paths, with the same exclusions as project discovery.
pub fn files(root: &std::path::Path) -> Result<Vec<PathBuf>, String> {
    crate::files(root)
}

/// Read one explicitly selected Python file using the same encoding rules as discovery.
pub fn module(path: &std::path::Path) -> Result<(Vec<Symbol>, bool), String> {
    module_from_text(path, &crate::source::read(path)?)
}

use crate::Symbol;
use serde::Serialize;
use std::path::{Component, PathBuf};

#[derive(Clone, Debug, Serialize)]
pub struct Model {
    pub layout: String,
    pub entries: Vec<Entry>,
}

#[derive(Clone, Debug, Serialize)]
pub struct Entry {
    pub path: PathBuf,
    pub name: String,
    pub eligible: bool,
    pub reason: Option<String>,
    /// Estimated vertical rows of inputs. Exclusions never affect layout.
    pub cost: usize,
}

fn exclusion(symbol: &Symbol) -> Option<&'static str> {
    if !symbol.authored_surfaces.is_empty() {
        return Some("Already registered. Use the authored interface.");
    }
    if !symbol.warnings.is_empty() {
        return Some("Review decorators or unresolved source declarations.");
    }
    if symbol.placeholder_line.is_some() {
        return Some("Implement the function before adding a form.");
    }
    if symbol.fields.iter().any(|field| field.has_file_hint()) {
        return Some("File inputs require a standalone form.");
    }
    // This source fact also checks omitted private parameters, which cannot
    // be recovered by inspecting the public fields alone.
    if !symbol.example_eligible || symbol.requires_private_input {
        return Some("Use a function with supported public inputs.");
    }
    if symbol
        .fields
        .iter()
        .any(|f| !f.required && f.literal_default.is_none())
    {
        return Some("Use literal defaults or author an explicit form.");
    }
    None
}

/// Supply project-relative paths in discovery order. Keep exclusions visible
/// for review, without copying documentation, values or private diagnostics.
pub fn project(symbols: &[Symbol]) -> Model {
    let mut entries = Vec::new();
    for symbol in symbols {
        if !symbol.public
            || symbol.name.starts_with('_')
            || symbol.path.as_os_str().is_empty()
            || symbol
                .path
                .components()
                .any(|part| !matches!(part, Component::Normal(_)))
        {
            continue;
        }
        let reason = exclusion(symbol).map(str::to_owned);
        let mut cost = 0;
        if reason.is_none() {
            for field in &symbol.fields {
                cost += usize::from(field.rows.unwrap_or(1)) + usize::from(field.nullable());
            }
        }
        entries.push(Entry {
            path: symbol.path.clone(),
            name: symbol.name.clone(),
            eligible: reason.is_none(),
            reason,
            cost,
        });
    }
    Model {
        layout: automatic_layout(&entries).into(),
        entries,
    }
}

fn automatic_layout(entries: &[Entry]) -> &'static str {
    let forms = entries.iter().filter(|entry| entry.eligible);
    // Keep one task focused, show short tools together, and give longer
    // forms the full width. More than two pairs deserve navigation.
    match forms.clone().count() {
        1 => "single",
        2..=4 if forms.clone().all(|entry| entry.cost <= 4) => "grid",
        5.. => "sidebar",
        _ => "stack",
    }
}
