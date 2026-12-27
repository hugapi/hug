//! One-hop sharing of a complete result presentation within a module.
//! Neither row data nor the authority to read it follows a reference.
use super::{describe_design, edit, plan, settings, Design, ResultShape, Symbol};
use std::collections::{BTreeMap, BTreeSet};

pub(super) fn check(
    design: &Design,
    results: &BTreeMap<String, ResultShape>,
    hidden: &[String],
    destination: &String,
    source: &String,
) -> Result<(), String> {
    if design.result_sources.contains_key(source) {
        return Err(
            "Choose an original result view. Shared views cannot form chains or cycles.".into(),
        );
    }
    if design.results.contains_key(destination) || !design.results.contains_key(source) {
        return Err(
            "Configure the source view and remove the destination’s own mapping before sharing."
                .into(),
        );
    }
    for id in [destination, source] {
        if !results.contains_key(id)
            || hidden.contains(id)
            || design.members.as_ref().is_some_and(|ids| !ids.contains(id))
        {
            return Err("Shared views require two visible public record results in the same module. Restore the results or remove the link.".into());
        }
        if design.prefills.contains_key(id)
            || design.prefills.values().any(|link| link.target == *id)
        {
            return Err("Disconnect prefills before sharing either result view.".into());
        }
    }
    if results[destination] != results[source] {
        return Err("Shared views need the same public field names, order and types. Restore the fields or remove the link.".into());
    }
    Ok(())
}

/// A proposed, still unapproved removal. Review the destination's return to
/// automatic presentation, which may display more of its public columns.
pub struct ResultUnlink {
    pub proposal: String,
    pub links: BTreeMap<String, String>,
}

/// Never guess which definition to keep in a chain, disclose unverified names,
/// or remove any of the user's own mappings to repair a reference.
pub fn propose_result_unlinks(symbols: &[Symbol], text: &str, scope: &str) -> Option<ResultUnlink> {
    let mut design = edit::read(text, scope).ok()?;
    let original = std::mem::take(&mut design.result_sources);
    if original.is_empty() || original.values().any(|id| original.contains_key(id)) {
        return None;
    }
    let public: BTreeSet<_> = symbols
        .iter()
        .filter(|s| {
            s.public
                && !s.name.starts_with('_')
                && s.path
                    .to_str()
                    .is_some_and(|p| p.replace(std::path::MAIN_SEPARATOR, "/") == scope)
        })
        .map(|s| format!("{scope}:{}", s.name))
        .collect();
    let mut draft = describe_design(symbols, text, scope, design).ok()?;
    let hidden = settings::organization(text, scope).ok()?.hidden;
    let mut links = BTreeMap::new();
    for (destination, source) in original {
        if !public.contains(&destination) || !public.contains(&source) {
            return None;
        }
        if check(
            &draft.design,
            &draft.results,
            &hidden,
            &destination,
            &source,
        )
        .is_ok()
        {
            draft.design.result_sources.insert(destination, source);
        } else {
            links.insert(destination, source);
        }
    }
    if links.is_empty() {
        return None;
    }
    let proposal = plan(symbols, text, scope, &draft.design).ok()?;
    Some(ResultUnlink { proposal, links })
}
