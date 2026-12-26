//! Keep filter selections attached to placements. The hug authoring planner
//! verifies each selected reader against the proposed file, without imports.
use hug_author::{Intent, Proposal, Target, Workspace};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Selection {
    pub path: Vec<usize>,
    pub names: Vec<String>,
}

pub fn apply(
    inputs: &Workspace,
    intent: &Intent,
    actor: Option<&Target>,
    mut proposal: Proposal,
    filters: &[Selection],
) -> Result<Proposal, Vec<String>> {
    if filters.is_empty() {
        return Ok(proposal);
    }
    let Intent::CreatePage { path, name, .. } = intent;
    let mut seen = BTreeSet::new();
    let mut workspace = inputs.clone();
    workspace.extend(proposal.files.clone());
    for item in filters {
        if item.names.is_empty() || !seen.insert(&item.path) {
            return Err(vec!["Choose filters for each new table only once.".into()]);
        }
        let next =
            hug_author::set_table_filters(&workspace, path, name, &item.path, &item.names, actor)?;
        if next.files.len() != 1 || !next.files.contains_key(path) {
            return Err(vec!["Review the proposed table's module.".into()]);
        }
        workspace.extend(next.files.clone());
        proposal.review.extend(next.review);
        proposal.files = next.files;
        proposal.pages = next.pages;
    }
    Ok(proposal)
}
