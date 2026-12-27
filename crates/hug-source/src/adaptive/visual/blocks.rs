//! A visual placement names a previously eligible tool or contains other
//! placements. Never grant a new call or an additional copy of a writer.
use super::Block;
use std::collections::BTreeSet;

const CONTAINERS: &[&str] = &["row", "column", "stack", "grid", "card", "group", "tabs"];
const ICONS: &[&str] = &[
    "home", "info", "star", "check", "event", "schedule", "person", "add", "list", "edit",
    "search", "settings", "favorite", "place", "warning", "help", "mail", "phone", "image",
    "arrow",
];
fn text(value: &str, limit: usize) -> bool {
    !value.trim().is_empty() && value.len() <= limit && value.lines().all(crate::printable)
}
fn bounds(min: Option<u16>, max: Option<u16>) -> bool {
    let hi = max.unwrap_or(4096);
    (1..=4096).contains(&hi) && min.unwrap_or(0) <= hi
}

pub(super) fn check(
    blocks: &[Block],
    eligible: &BTreeSet<String>,
    scope: &str,
) -> Result<(), String> {
    let mut ids = BTreeSet::new();
    let mut tools = BTreeSet::new();
    let mut queue: Vec<_> = blocks.iter().rev().map(|b| (b, 1, false)).collect();
    while let Some((b, depth, layered)) = queue.pop() {
        if depth > 12 || ids.len() >= 512 {
            return Err("Use at most 12 nested levels and 512 placements per module.".into());
        }
        if b.id.is_empty()
            || b.id.len() > 80
            || !b
                .id
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'_' | b'-'))
            || !ids.insert(&b.id)
        {
            return Err(format!("Use a unique, short placement ID in {scope}."));
        }
        super::super::appearance::validate(&b.style)?;
        let kind = b.kind.as_str();
        let container = CONTAINERS.contains(&kind);
        let invalid = |reason: &str| format!("{scope} placement {} — {reason}", b.id);
        if !container && !b.children.is_empty() {
            return Err(invalid("Only containers can have children."));
        }
        if b.gap.is_some_and(|v| !container || v > 128)
            || b.padding.is_some_and(|v| v > 128)
            || b.flex.is_some_and(|v| !(1..=24).contains(&v))
            || b.align
                .as_deref()
                .is_some_and(|a| !container || !matches!(a, "start" | "center" | "end" | "stretch"))
            || (b.wrap.is_some() && kind != "row")
            || !bounds(b.min_width, b.max_width)
            || !bounds(b.min_height, b.max_height)
        {
            return Err(invalid(
                "Check sizing, alignment, gap and wrapping for this block.",
            ));
        }
        if b.label
            .as_deref()
            .is_some_and(|s| !text(s, 256) || s.contains(['\r', '\n']))
        {
            return Err(invalid(
                "Use a readable single-line label of up to 256 bytes.",
            ));
        }
        if (kind == "icon") != b.icon.is_some()
            || b.icon.as_deref().is_some_and(|i| !ICONS.contains(&i))
        {
            return Err(invalid("Choose a built-in icon."));
        }
        match (kind, b.text.as_deref(), b.target.as_ref()) {
            ("heading" | "text" | "label" | "help", Some(value), None) if text(value, 4096) => {}
            ("spacer" | "divider" | "icon", None, None) => {}
            ("tool", None, Some(_)) if layered => {
                return Err(invalid(
                    "Keep interactive controls outside a layered stack.",
                ))
            }
            ("tool", None, Some(target)) if eligible.contains(target) && tools.insert(target) => {}
            (_, None, None) if container => {
                queue.extend(
                    b.children
                        .iter()
                        .rev()
                        .map(|child| (child, depth + 1, layered || kind == "stack")),
                );
            }
            _ => {
                return Err(invalid(
                    "Choose supported content or a distinct eligible tool.",
                ))
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::adaptive::visual::{describe, plan, Design};
    use serde_json::json;
    #[test]
    fn nesting_round_trip() {
        let mut design:Design=serde_json::from_value(json!({"blocks":[{"kind":"tabs","id":"panel","children":[{"kind":"card","id":"c","label":"Overview","padding":12,"children":[{"kind":"text","id":"hi","text":"Example #1"}]}]}]})).unwrap();
        let symbols = crate::symbols_from_text(
            std::path::Path::new("file.py"),
            "def total(n: int): return n",
        )
        .unwrap();
        let base = "[project]\r\nlayout = 'auto' # preserve\r\n";
        let saved = plan(&symbols, base, "file.py", &design).unwrap();
        assert!(saved.starts_with(base));
        assert!(!saved.replace("\r\n", "").contains('\n'));
        assert_eq!(
            describe(&symbols, &saved, "file.py").unwrap().design,
            design
        );
        design.blocks[0].gap = Some(8);
        assert!(plan(&symbols, &saved, "file.py", &design).is_ok());
        assert!(plan(
            &symbols,
            &saved.replace("children = [", "children = [ # keep"),
            "file.py",
            &design
        )
        .is_err());
    }
    #[test]
    fn containment() {
        let allowed = BTreeSet::from(["a.py:f".into()]);
        let mut b: Block = serde_json::from_value(
            json!({"kind":"row","id":"r","children":[{"kind":"tool","id":"a","target":"a.py:f"}]}),
        )
        .unwrap();
        let valid = |b: &Block| check(std::slice::from_ref(b), &allowed, "a.py").is_ok();
        assert!(valid(&b));
        for k in ["stack", "label", "unknown"] {
            b.kind = k.into();
            assert!(!valid(&b));
        }
        b.kind = "row".into();
        b.flex = Some(0);
        assert!(!valid(&b));
        b.flex = None;
        b.max_height = Some(0);
        assert!(!valid(&b));
        b.max_height = None;
        let mut second = b.children[0].clone();
        second.id = "b".into();
        b.children.push(second);
        assert!(!valid(&b));
        b.children.remove(0);
        b.children[0].target = Some("a.py:other".into());
        assert!(!valid(&b));
    }
}
