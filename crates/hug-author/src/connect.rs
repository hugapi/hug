//! Explicit form success events on an existing literal table. No source is executed.
use crate::{form_success::edit_options, identifier, Proposal, Target, Workspace};
use hug_source::LayoutNode;
use ruff_python_ast::{token::TokenKind, Expr};
use ruff_text_size::Ranged;
use std::collections::{BTreeMap, BTreeSet};

/// Return a draft for review. The table path uses zero-based child indices
/// from the selected page root. None removes an existing refresh event.
pub fn connect(
    files: &Workspace,
    path: &str,
    page: &str,
    table: &[usize],
    event: Option<&str>,
) -> Result<Proposal, Vec<String>> {
    propose(files, path, page, table, Events::Single(event), None)
}

/// Rewire a literal guarded page only if the reviewed provider still matches.
pub fn connect_with_actor(
    files: &Workspace,
    path: &str,
    page: &str,
    table: &[usize],
    event: Option<&str>,
    actor: &Target,
) -> Result<Proposal, Vec<String>> {
    propose(files, path, page, table, Events::Single(event), Some(actor))
}

/// Replace the complete set of success links, using visible form binding names.
/// A stale notice takes a single writer and excludes automatic refresh. Empty
/// refresh and no invalidation disconnect the table without changing polling.
pub fn set_table_events(
    files: &Workspace,
    path: &str,
    page: &str,
    table: &[usize],
    refresh: &[String],
    invalidate: Option<&str>,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    let events = match invalidate {
        Some(_) if !refresh.is_empty() => {
            return Err(vec!["Choose either refresh or a stale notice.".into()])
        }
        Some(name) => Events::Stale(name),
        None => Events::Refresh(refresh),
    };
    propose(files, path, page, table, events, actor)
}

enum Events<'a> {
    // A caller that reviewed only a single refresh link must never replace
    // an existing group or change the effect of an invalidation.
    Single(Option<&'a str>),
    Refresh(&'a [String]),
    Stale(&'a str),
}

fn propose(
    files: &Workspace,
    path: &str,
    page: &str,
    table: &[usize],
    events: Events<'_>,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    let single_only = matches!(events, Events::Single(_));
    let (key, names) = match events {
        Events::Single(name) => ("refresh_on", name.into_iter().collect()),
        Events::Refresh(names) => ("refresh_on", names.iter().map(String::as_str).collect()),
        Events::Stale(name) => ("invalidate_on", vec![name]),
    };
    let mut unique = BTreeSet::new();
    if names
        .iter()
        .any(|name| !identifier(name) || !unique.insert(name))
    {
        return Err(vec![
            "Choose each named form on this page at most once.".into()
        ]);
    }
    let links = names
        .iter()
        .map(|name| format!("{name}.success"))
        .collect::<Vec<_>>()
        .join(", ");
    let wanted = (!links.is_empty()).then_some(links.as_str());
    let mut previous = Vec::new();
    let proposal = edit_options(files, path, page, table, actor, "table", |node, source| {
        if node.properties.contains_key("notify_peers") {
            return Err("Review the audience before changing shared notices in Python.".into());
        }
        let old_key = if node.properties.contains_key("invalidate_on") {
            if single_only || node.properties.contains_key("refresh_on") {
                return Err("Choose a literal table without conflicting invalidate_on.".into());
            }
            "invalidate_on"
        } else if node.properties.contains_key("refresh_on") {
            "refresh_on"
        } else {
            key
        };
        let old = node.properties.remove(old_key);
        let current = old.as_ref().map(|p| p.value.as_str());
        if single_only && current.is_some_and(|s| s.contains(',')) {
            return Err(
                "Keep every existing refresh source. Edit this group of links together.".into(),
            );
        }
        if current == wanted && key == old_key {
            return Err("Choose a different success event. This edit would change nothing.".into());
        }
        if let Some(events) = current {
            for event in events.split(", ") {
                previous.push(
                    event
                        .strip_suffix(".success")
                        .ok_or("Unknown success link.")?
                        .to_owned(),
                );
            }
        }
        if let Some(value) = wanted {
            node.properties.insert(
                key.into(),
                hug_source::LayoutProperty {
                    span: node.span,
                    value: value.into(),
                },
            );
        }
        let tuple = (names.len() > 1).then(|| format!("({links})"));
        let literal = tuple.as_deref().or(wanted);
        let updated = replace_keyword(source, old_key, key, literal)?;
        let effect = match (key, wanted) {
            (_, None) => "Disconnect success events.",
            ("invalidate_on", _) => "Mark the table stale without an immediate read.",
            _ => "Read the table after each linked form succeeds. Review reader authorization and side effects.",
        };
        let change = wanted.map_or_else(|| "none".into(), |new| format!("{key}={new}"));
        Ok((
            updated,
            vec![
                format!(
                    "Change {old_key} for {} at {page}{table:?} from {} to {change}.",
                    node.target.as_deref().unwrap_or("table"),
                    current.unwrap_or("none")
                ),
                format!("{effect} Polling, columns and access settings remain unchanged."),
            ],
        ))
    })?;
    // edit_options already verified that placements and bindings did not change.
    let after = proposal
        .pages
        .iter()
        .find(|p| p.name == page && p.route_span.is_some())
        .ok_or_else(|| vec![String::from("Cannot verify the updated page.")])?;
    let forms = check_controls(&after.root).map_err(|message| vec![message])?;
    if previous
        .iter()
        .map(String::as_str)
        .chain(names)
        .any(|name| !forms.contains(name))
    {
        return Err(vec!["Choose a named form placed on this page.".into()]);
    }
    Ok(proposal)
}

pub(crate) fn check_controls(root: &LayoutNode) -> Result<BTreeSet<&str>, String> {
    let mut handlers = BTreeMap::new();
    let mut forms = BTreeSet::new();
    let mut identities = BTreeSet::new();
    let mut nodes = vec![(root, Vec::new())];
    while let Some((node, mut scope)) = nodes.pop() {
        if node.kind == "opaque" {
            return Err("Use a literal page without opaque components.".into());
        }
        // Keyed layouts introduce a namespace. Unkeyed groups are transparent.
        let explicit = node.properties.get("key").map(|p| p.value.as_str());
        // Match Python flatten(): repeated handlers within the same parent
        // need an explicit key on every placement, including the first.
        if let Some(target) = node.target.as_deref() {
            let keyed = explicit.is_some();
            if let Some(previous) = handlers.insert((scope.clone(), target), keyed) {
                if !(previous && keyed) {
                    return Err("Give every repeated component a distinct explicit key.".into());
                }
            }
        }
        if let Some(key) = explicit.or(node.target.as_deref()) {
            scope.push(key);
            if !hug_source::valid_component_key(key) || !identities.insert(scope.clone()) {
                return Err(
                    "Use valid, distinct component keys before editing connections.".into(),
                );
            }
        }
        if node.kind == "form" {
            if let Some(binding) = &node.binding {
                forms.insert(binding.as_str());
            }
        }
        nodes.extend(node.children.iter().map(|child| (child, scope.clone())));
    }
    Ok(forms)
}

// Reparse one component call. Callers supply generated literals or success
// links. None removes the keyword. Refuse edits that would erase comments.
pub(crate) fn set_keyword(source: &str, name: &str, value: Option<&str>) -> Result<String, String> {
    replace_keyword(source, name, name, value)
}

fn replace_keyword(
    source: &str,
    name: &str,
    new_name: &str,
    value: Option<&str>,
) -> Result<String, String> {
    const UNKNOWN: &str = "Cannot identify a single literal component argument.";
    let parsed = ruff_python_parser::parse_expression(source).map_err(|_| UNKNOWN)?;
    let Expr::Call(call) = parsed.syntax().body.as_ref() else {
        return Err(UNKNOWN.into());
    };
    let mut updated = source.to_owned();
    let check_comments = |range: std::ops::Range<usize>| {
        if parsed
            .tokens()
            .iter()
            .any(|t| t.kind() == TokenKind::Comment && range.contains(&t.start().to_usize()))
        {
            return Err(format!(
                "Move comments within {name} above the argument before editing it."
            ));
        }
        Ok(())
    };
    let mut tokens = parsed
        .tokens()
        .iter()
        .filter(|t| !t.kind().is_trivia() && t.end().to_usize() < source.len());
    if let Some(keyword) = call.arguments.find_keyword(name) {
        if name == "invalidate_on" && !matches!(&keyword.value, Expr::Attribute(_)) {
            return Err("Use one success event for a stale notice.".into());
        }
        if let Some(replacement) = value {
            let (expr, text) = if matches!(name, "refresh_on" | "invalidate_on")
                && !replacement.starts_with('(')
                && !matches!(&keyword.value, Expr::Tuple(_))
            {
                // Keep comments and spacing around the dot in the success link.
                let Expr::Attribute(attr) = &keyword.value else {
                    return Err(UNKNOWN.into());
                };
                (
                    attr.value.as_ref(),
                    replacement.strip_suffix(".success").ok_or(UNKNOWN)?,
                )
            } else {
                (&keyword.value, replacement)
            };
            let range = expr.start().to_usize()..expr.end().to_usize();
            check_comments(range.clone())?;
            updated.replace_range(range, text);
            if name != new_name {
                let arg = keyword.arg.as_ref().ok_or(UNKNOWN)?;
                updated.replace_range(arg.start().to_usize()..arg.end().to_usize(), new_name);
            }
        } else {
            let start = keyword.start().to_usize();
            let end = keyword.end().to_usize();
            check_comments(start..end)?;
            let previous = tokens
                .clone()
                .rfind(|t| t.end().to_usize() <= start && t.kind() == TokenKind::Comma)
                .ok_or(UNKNOWN)?;
            let before = previous.start().to_usize();
            let next = tokens.find(|t| t.start().to_usize() >= end);
            if let Some(comma) = next {
                if comma.kind() != TokenKind::Comma
                    || !source[end..comma.start().to_usize()].trim().is_empty()
                {
                    return Err(UNKNOWN.into());
                }
                let until = comma.end().to_usize();
                let line = line_start(source, start);
                let rest = &source[until..];
                let tail = rest.trim_start_matches([' ', '\t']);
                if source[line..start].trim().is_empty() && tail.starts_with(['\n', '\r']) {
                    let newline = if tail.starts_with("\r\n") { 2 } else { 1 };
                    updated.replace_range(line..source.len() - tail.len() + newline, "");
                } else if source[before + 1..start]
                    .chars()
                    .all(|c| c == ' ' || c == '\t')
                {
                    updated.replace_range(before..end, "");
                } else {
                    updated.replace_range(start..until, "");
                }
            } else if source[before + 1..start].trim().is_empty() {
                updated.replace_range(before..end, "");
            } else {
                // The preceding separator becomes a legal trailing comma.
                updated.replace_range(start..end, "");
            }
        }
    } else if let Some(text) = value {
        return append_keyword(source, parsed.tokens(), &format!("{name}={text}"));
    }
    Ok(updated)
}

// Append after the last meaningful token, keeping multiline trailing commas,
// comments and the surrounding line ending convention.
pub(super) fn append_keyword(
    source: &str,
    tokens: &[ruff_python_ast::token::Token],
    keyword: &str,
) -> Result<String, String> {
    let last = tokens
        .iter()
        .rfind(|t| !t.kind().is_trivia() && t.end().to_usize() < source.len())
        .ok_or("Cannot locate the last component argument.")?;
    let mut updated = source.to_owned();
    if last.kind() == TokenKind::Lpar {
        updated.insert_str(last.end().to_usize(), keyword);
        return Ok(updated);
    }
    let trailing = last.kind() == TokenKind::Comma;
    let at = if trailing { last.start() } else { last.end() }.to_usize();
    let close = line_start(source, source.len() - 1);
    if trailing && close > at && source[close..source.len() - 1].trim().is_empty() {
        let line = line_start(source, at);
        let prefix = &source[line..at];
        let existing = &prefix[..prefix.len() - prefix.trim_start_matches([' ', '\t']).len()];
        let closing = &source[close..source.len() - 1];
        let indent = if existing.len() > closing.len() {
            existing.to_owned()
        } else if closing.ends_with('\t') {
            format!("{closing}\t")
        } else {
            format!("{closing}    ")
        };
        let nl = if source[..close].ends_with("\r\n") {
            "\r\n"
        } else if source[..close].ends_with('\r') {
            "\r"
        } else {
            "\n"
        };
        updated.insert_str(close, &format!("{indent}{keyword},{nl}"));
    } else {
        updated.insert_str(at, &format!(", {keyword}"));
    }
    Ok(updated)
}

fn line_start(source: &str, at: usize) -> usize {
    source[..at].rfind(['\n', '\r']).map_or(0, |i| i + 1)
}
