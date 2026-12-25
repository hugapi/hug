//! Assemble one explicit selection into a reviewable, unexecuted page intent.
use crate::{
    identifier, plan,
    suggest::{suggest, Suggestions},
    Component, Intent, Target, Workspace,
};
use hug_source::symbols_from_text;
use serde::Serialize;
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

#[derive(Debug, Serialize)]
pub struct Batch {
    /// Absent when all selections need manual decisions.
    pub intent: Option<Intent>,
    pub suggestions: Suggestions,
    pub deferred: Vec<Target>,
    pub review: Vec<String>,
}

/// The caller selects the new entry, page, route and ordered functions.
/// No default selection, publication, refresh links or data projections.
pub fn propose(
    files: &Workspace,
    path: &str,
    name: &str,
    route: &str,
    targets: &[Target],
) -> Result<Batch, Vec<String>> {
    if !identifier(name) || name == "hug" {
        return Err(vec![
            "Choose a public Python name for the proposed page.".into()
        ]);
    }
    if targets.is_empty() || targets.len() > 512 {
        return Err(vec![
            "Choose 1–512 public functions for this proposal.".into()
        ]);
    }
    let mut names = BTreeSet::from([name.to_owned(), "hug".into()]);
    let mut selected = BTreeMap::<&str, BTreeSet<&str>>::new();
    for target in targets {
        if !target
            .path
            .strip_suffix(".py")
            .is_some_and(|m| identifier(m) && !m.eq_ignore_ascii_case("hug"))
            || !identifier(&target.name)
            || !names.insert(target.name.clone())
        {
            return Err(vec![
                "Choose public functions in sibling Python files with distinct names.".into(),
            ]);
        }
        selected
            .entry(&target.path)
            .or_default()
            .insert(&target.name);
    }
    let mut symbols = Vec::new();
    let mut budget = 16 * 1024 * 1024usize;
    for (file, wanted) in selected {
        let source = files
            .get(file)
            .ok_or_else(|| vec![format!("Supply the selected file {file}.")])?;
        budget = budget
            .checked_sub(source.len())
            .ok_or_else(|| vec!["Narrow the selected source files.".into()])?;
        let found = symbols_from_text(Path::new(file), source)
            .map_err(|_| vec![format!("Check syntax and public declarations in {file}.")])?;
        symbols.extend(
            found
                .into_iter()
                .filter(|s| wanted.contains(s.name.as_str())),
        );
    }
    if symbols.len() != targets.len() {
        return Err(vec![
            "Select functions declared and exported by their source modules.".into(),
        ]);
    }
    let suggestions = suggest(&symbols);
    let forms: BTreeSet<_> = suggestions
        .candidates
        .iter()
        .filter(|c| c.kind == "form")
        .map(|c| c.name.as_str())
        .collect();
    let mut deferred = Vec::new();
    let mut children = Vec::new();
    let mut review = Vec::new();
    for target in targets {
        if !forms.contains(target.name.as_str()) {
            deferred.push(target.clone());
            continue;
        }
        let base = format!("{}_form", target.name);
        let mut binding = base.clone();
        let mut suffix = 2;
        while !names.insert(binding.clone()) {
            binding = format!("{base}_{suffix}");
            suffix += 1;
        }
        children.push(Component::Heading {
            text: label(&target.name),
            level: if forms.len() == 1 { 1 } else { 2 },
        });
        children.push(Component::Form {
            target: target.clone(),
            binding,
            button: None,
            clear_on_success: vec![],
            focus_on_success: None,
        });
    }
    if !deferred.is_empty() {
        review.push("Review deferred functions individually. A table needs an explicit reader and public column selection.".into());
    }
    let intent = if children.is_empty() {
        None
    } else {
        if forms.len() > 1 {
            children.insert(
                0,
                Component::Heading {
                    text: label(name),
                    level: 1,
                },
            );
            review.push("Independent forms follow selection order. Each keeps its own inputs and submission.".into());
        }
        let intent = Intent::CreatePage {
            path: path.into(),
            name: name.into(),
            route: route.into(),
            root: Component::Column { children },
        };
        review.extend(plan(files, &intent)?.review);
        Some(intent)
    };
    Ok(Batch {
        intent,
        suggestions,
        deferred,
        review,
    })
}

fn label(name: &str) -> String {
    let mut label = name.replace('_', " ");
    label[..1].make_ascii_uppercase();
    label
}
