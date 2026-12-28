//! Propose a local layout from source facts only. Eligibility is a suggestion,
//! never permission to import, run or publish a function. Callers must still
//! check the live signature, registrations and access before binding any form.
mod review;
pub use review::{review, ReviewedModule};
mod roots;
pub use roots::{roots, Roots};
mod search;
pub use search::{filter_picker, search, search_filtered, search_in, SearchMatch, SearchResults};
pub mod appearance;
pub mod settings;
pub mod visual;
pub use crate::parse::{
    adjacent_example_forms, declarations, has_registration, module_from_text, Registration,
};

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
    /// Estimated height of the inputs and additional summary text. Exclusions never affect layout.
    pub cost: usize,
}

/// Assess the signature independently of how a public name was exported.
/// The caller must separately verify the selected export and module registration.
pub fn exclusion(symbol: &Symbol) -> Option<&'static str> {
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
    if symbol.library_bindable
        && !symbol.has_private_input
        && symbol
            .display_rows()
            .is_some_and(|row| row.page_size.is_some() && !row.after.is_empty())
        && symbol
            .adaptive_fields()
            .all(crate::StaticField::table_filter)
    {
        return None;
    }
    // Dotted dataclass leaves cannot be loaded from scalar examples. Their
    // declaration must independently rule out omitted private parameters,
    // variadics and decorators before accepting the complete public shape.
    let record_form = symbol.public
        && symbol.library_bindable
        && symbol
            .fields
            .iter()
            .any(|f| f.name.contains('.') || f.reference || !f.item_fields.is_empty())
        && symbol.fields.iter().all(|f| f.control.is_some());
    if (!symbol.example_eligible && !record_form) || symbol.has_private_input {
        return Some("Use a function with supported public inputs.");
    }
    if symbol
        .fields
        .iter()
        .any(|f| !f.required && f.literal_default.is_none() && f.default_choice.is_none())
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
            // A compact card has room for roughly two 40-character lines.
            // Count three more lines as one label-and-control row. This is
            // a sizing hint. Both renderers reflow at the actual window width.
            cost = symbol.doc.chars().count().saturating_sub(80).div_ceil(120);
            for field in symbol.adaptive_fields() {
                cost += field.item_fields.len()
                    + usize::from(field.rows.unwrap_or(1))
                    + usize::from(field.nullable());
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
        layout: automatic_layout(entries.iter()).0.into(),
        entries,
    }
}

/// Count only eligible forms. The caller can exclude hidden ones without
/// cloning their descriptions or removing them from the editor's model.
fn automatic_layout<'a>(entries: impl Iterator<Item = &'a Entry>) -> (&'static str, usize) {
    let mut count = 0;
    let mut compact = true;
    for entry in entries.filter(|entry| entry.eligible) {
        count += 1;
        compact &= entry.cost <= 4;
    }
    let layout = match count {
        1 => "single",
        2..=4 if compact => "grid",
        5.. => "sidebar",
        _ => "stack",
    };
    (layout, count)
}

/// Visible tools for one module, in the order used by both local renderers.
/// The full model stays intact for review, undo and restoring hidden tools.
#[derive(Debug, PartialEq, Eq, Serialize)]
pub struct Section {
    pub label: Option<String>,
    pub names: Vec<String>,
}

/// Use the first visible member to place each section. Keep automatic additions
/// together, even when they appear between two members of an authored group.
pub fn sections(model: &Model, organization: &settings::Organization) -> Vec<Section> {
    use std::collections::{BTreeMap, BTreeSet};
    let hidden: BTreeSet<_> = organization.hidden.iter().collect();
    let mut sections: Vec<Section> = Vec::new();
    let mut indexes = BTreeMap::new();
    for entry in model.entries.iter().filter(|entry| entry.eligible) {
        let id = format!(
            "{}:{}",
            entry
                .path
                .to_string_lossy()
                .replace(std::path::MAIN_SEPARATOR, "/"),
            entry.name
        );
        if hidden.contains(&id) {
            continue;
        }
        let label = organization.groups.get(&id).map(String::as_str);
        let index = *indexes.entry(label).or_insert_with(|| {
            sections.push(Section {
                label: label.map(str::to_owned),
                names: Vec::new(),
            });
            sections.len() - 1
        });
        sections[index].names.push(entry.name.clone());
    }
    if sections.len() > 1 {
        for section in &mut sections {
            if section.label.is_none() {
                let mut label = "Other tools".to_owned();
                while indexes.contains_key(&Some(label.as_str())) {
                    label.push_str(" +");
                }
                section.label = Some(label);
            }
        }
    }
    sections
}

/// Browse one project level, applying directory exclusions to re-exports too.
pub fn browse(root: &std::path::Path, module: &str) -> Result<crate::library::Catalog, String> {
    crate::library::browse_in(&roots::directory(root)?, module, true)
}

/// Registration groups for a module browser. A name exported elsewhere
/// does not acquire the defining module's interfaces. No decorator arguments,
/// routes, provider names or authority are projected here.
pub fn surfaces(call: &crate::library::Callable) -> &[&'static str] {
    if call.evidence != "source" {
        return &[];
    }
    call.symbol
        .as_deref()
        .map_or(&[], |symbol| symbol.authored_surfaces.as_slice())
}

/// Stop as soon as the ordinary discovery inventory would exceed the limit.
/// No source parsing or imports are needed for this decision.
pub fn has_many(root: &std::path::Path, limit: usize) -> Result<bool, String> {
    use std::ops::ControlFlow::{Break, Continue};
    let mut count = 0;
    crate::visit_files(&roots::directory(root)?, |_| {
        count += 1;
        if count > limit {
            Break(())
        } else {
            Continue(())
        }
    })?;
    Ok(count > limit)
}
