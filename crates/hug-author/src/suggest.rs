//! Source-only design notes. No paths, values, application strings or callable bindings.
use crate::identifier;
use hug_source::{StaticField, Symbol};
use serde::Serialize;
use std::{collections::BTreeMap, path::Path};

#[derive(Debug, Serialize)]
pub struct Suggestions {
    pub candidates: Vec<Candidate>,
    pub relationships: Vec<Relationship>,
    pub unknowns: Vec<&'static str>,
}

#[derive(Debug, Serialize)]
pub struct Candidate {
    pub name: String,
    pub line: usize,
    pub kind: &'static str,
    pub authored_surfaces: Vec<&'static str>,
    pub controls: Vec<Control>,
    pub layout: Option<&'static str>,
    pub reasons: Vec<&'static str>,
    pub unknowns: Vec<&'static str>,
}

#[derive(Debug, Serialize)]
pub struct Control {
    pub name: String,
    pub control: &'static str,
    pub required: bool,
    pub reason: &'static str,
}

/// An unordered pair for visual review. It has no direction or event semantics.
#[derive(Debug, Serialize)]
pub struct Relationship {
    pub members: [String; 2],
    pub reason: &'static str,
}

fn control(field: &StaticField) -> Option<Control> {
    if !identifier(&field.name) {
        return None;
    }
    let control = field.control?;
    // Even a source reason can contain a complete Literal declaration.
    let reason = match control.strip_prefix("nullable_").unwrap_or(control) {
        "number" => "Numeric input",
        "checkbox" => "Boolean with a default",
        "select" if field.choices.is_empty() => "Required boolean needs an explicit choice",
        "select" => "Fixed string choices",
        "email" => "Email validation hint",
        "textarea" => "Multiline text hint",
        "repeatable_text" => "Repeated scalar values",
        "text" => "String input",
        "date" | "time" | "datetime-local" => "Date or time input",
        _ => return None,
    };
    Some(Control {
        name: field.name.clone(),
        control,
        required: field.required,
        reason,
    })
}

fn paginated(symbol: &Symbol) -> bool {
    let [cursor, limit] = symbol.fields.as_slice() else {
        return false;
    };
    cursor.name == "cursor"
        && cursor.annotation.as_deref() == Some("str | None")
        && limit.name == "limit"
        && limit.annotation.as_deref() == Some("int")
        && cursor.default.as_deref() == Some("None")
        && limit
            .default
            .as_deref()
            .and_then(|s| s.parse::<usize>().ok())
            .is_some_and(|n| (1..=100).contains(&n))
        && symbol
            .return_type
            .as_deref()
            .is_none_or(|ty| matches!(ty, "?" | "Page") || ty.starts_with("hug.Page["))
        && matches!(symbol.name.split_once('_'), Some(("recent" | "list", _)))
}

fn candidate(symbol: &Symbol) -> Candidate {
    let controls: Vec<_> = symbol.fields.iter().filter_map(control).collect();
    let mut unknowns = Vec::new();
    if symbol.fields.iter().any(|field| field.has_file_hint()) {
        unknowns.push("Use a standalone UI for file inputs.");
    } else if controls.len() != symbol.fields.len() {
        unknowns.push("Some inputs need manual review. Do not omit them from a generated form.");
    }
    if !symbol.warnings.is_empty() {
        unknowns.push("Source warnings may affect the callable signature.");
    }
    let (kind, layout, reason) = if !symbol.authored_surfaces.is_empty() {
        (
            "authored",
            None,
            "Review the existing interface before adding another.",
        )
    } else if !unknowns.is_empty() {
        (
            "review",
            None,
            "The public signature is incomplete or uncertain.",
        )
    } else if paginated(symbol) {
        unknowns.push("Verify read-only behavior, page results and visible columns.");
        (
            "read",
            Some("paged_list"),
            "The reader name and optional cursor and limit suggest pagination.",
        )
    } else if !controls.is_empty() {
        (
            "form",
            Some("column"),
            "Stack known inputs in declaration order to preserve the keyboard sequence.",
        )
    } else {
        (
            "review",
            None,
            "No visible inputs. A zero-argument call could still change data.",
        )
    };
    Candidate {
        name: symbol.name.clone(),
        line: symbol.line,
        kind,
        authored_surfaces: symbol.authored_surfaces.clone(),
        controls,
        layout,
        reasons: vec![reason],
        unknowns,
    }
}

/// Propose visual groupings only for a conventional same-module pair.
/// Match names by lookup so large projects do not require all-pairs comparison.
fn relationships(unique: &BTreeMap<&str, (&Path, Candidate)>) -> Vec<Relationship> {
    let mut pairs = Vec::new();
    for (path, reader) in unique.values().filter(|(_, c)| c.kind == "read") {
        let Some((_, noun)) = reader.name.split_once('_') else {
            continue;
        };
        let Some(singular) = noun.strip_suffix('s').filter(|s| !s.is_empty()) else {
            continue;
        };
        let form = format!("create_{singular}");
        let Some((other_path, candidate)) = unique.get(form.as_str()) else {
            continue;
        };
        if candidate.kind == "form" && path == other_path {
            pairs.push(Relationship {
                members: [form, reader.name.clone()],
                reason: "The names share a noun in one file. Consider grouping the form and paginated view visually. Their data relationship is unverified.",
            });
        }
    }
    pairs
}

/// Use one discovery revision. Narrow ambiguous names to a file before trying again.
pub fn suggest(symbols: &[Symbol]) -> Suggestions {
    let mut unknowns = vec![
        "Confirm who may use each interface and which data may leave the application.",
        "Check effects, providers and runtime validation before connecting any controls.",
    ];
    let mut names = BTreeMap::new();
    for symbol in symbols.iter().filter(|s| s.public) {
        if symbol.evidence != "source" || !identifier(&symbol.name) {
            unknowns.push("A target needs manual review of its name or source evidence.");
            continue;
        }
        names
            .entry(symbol.name.as_str())
            .and_modify(|v| *v = None)
            .or_insert(Some(symbol));
    }
    if names.values().any(Option::is_none) {
        unknowns.push("Duplicate names were skipped. Choose one source file.");
    }
    unknowns.dedup();
    let unique = names
        .into_iter()
        .filter_map(|(name, symbol)| {
            let s = symbol?;
            Some((name, (s.path.as_path(), candidate(s))))
        })
        .collect::<BTreeMap<_, _>>();
    let relationships = relationships(&unique);
    let candidates = unique.into_values().map(|(_, c)| c).collect();
    Suggestions {
        candidates,
        relationships,
        unknowns,
    }
}
