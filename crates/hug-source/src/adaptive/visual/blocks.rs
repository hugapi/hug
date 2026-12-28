//! A visual placement names a previously eligible tool or contains other
//! placements. Never grant a new call or an additional copy of a writer.
use super::super::appearance::{self, Rules, Style};
use super::{AxisSize, Block};
use std::collections::BTreeSet;

const CONTAINERS: &[&str] = &["row", "column", "stack", "grid", "card", "group", "tabs"];
const LAYOUTS: &[&str] = &["row", "column", "grid"];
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

fn valid_size(size: &AxisSize) -> bool {
    match size {
        AxisSize::Keyword(word) => word == "auto",
        AxisSize::Fixed(value) => (1..=4096).contains(value),
        AxisSize::Range { min, max } => (min.is_some() || max.is_some()) && bounds(*min, *max),
    }
}

// A placement overrides individual properties at the same selector. Keep
// this union transient so resetting a property follows future source edits.
fn linked_style(original: &Rules, local: &Rules) -> Rules {
    let mut rules = original.clone();
    for (target, style) in local {
        let inherited = rules.entry(target.clone()).or_default();
        *inherited = Style {
            accent: style.accent.clone().or_else(|| inherited.accent.take()),
            font: style.font.clone().or_else(|| inherited.font.take()),
            scale: style.scale.or(inherited.scale),
            spacing: style.spacing.or(inherited.spacing),
            radius: style.radius.or(inherited.radius),
            density: style.density.clone().or_else(|| inherited.density.take()),
            emphasis: style.emphasis.clone().or_else(|| inherited.emphasis.take()),
            interaction: style
                .interaction
                .clone()
                .or_else(|| inherited.interaction.take()),
        };
    }
    rules
}

pub(super) fn check(
    blocks: &[Block],
    eligible: &BTreeSet<String>,
    scope: &str,
    manual: &BTreeSet<String>,
) -> Result<(), String> {
    let mut ids = std::collections::BTreeMap::new();
    let mut links = Vec::new();
    let mut tools = BTreeSet::new();
    let mut queue: Vec<_> = blocks
        .iter()
        .rev()
        .map(|b| (b, 1, false, false, false))
        .collect();
    while let Some((b, depth, layered, tab, inside_tabs)) = queue.pop() {
        if depth > 12 || ids.len() >= 512 {
            return Err("Use at most 12 nested levels and 512 placements per module.".into());
        }
        if b.id.is_empty()
            || b.id.len() > 80
            || !b
                .id
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'_' | b'-'))
            || ids.insert(&b.id, b).is_some()
        {
            return Err(format!("Use a unique, short placement ID in {scope}."));
        }
        appearance::validate(&b.style)?;
        let kind = b.kind.as_str();
        let container = CONTAINERS.contains(&kind);
        let invalid = |reason: &str| format!("{scope} placement {} — {reason}", b.id);
        if kind != "snapshot" && b.view.is_some() {
            return Err(invalid("Set view only on a read-only snapshot."));
        }
        if !b.variants.is_empty() {
            if b.variants.len() > 96 || b.variants.contains_key("shared") || kind == "reuse" {
                return Err(invalid("Set shared values directly and use up to 96 targets on the original placement."));
            }
            appearance::check_targets(&b.variants)?;
            for (target, variant) in &b.variants {
                for (axis, size) in [("width", &variant.width), ("height", &variant.height)] {
                    if size.as_ref().is_some_and(|s| !valid_size(s)) {
                        return Err(invalid(&format!(
                            "For {target} {axis}, use auto, a size from 1 to 4096, or min and/or max bounds with 0 ≤ min ≤ max and 1 ≤ max ≤ 4096."
                        )));
                    }
                }
                if let Some(layout) = variant.layout.as_deref() {
                    if !LAYOUTS.contains(&kind) || !LAYOUTS.contains(&layout) {
                        return Err(invalid(&format!(
                            "For {target}, change layout only between row, column and grid."
                        )));
                    }
                }
                if let Some(order) = &variant.order {
                    let mut remaining: BTreeSet<_> =
                        b.children.iter().map(|child| &child.id).collect();
                    if !LAYOUTS.contains(&kind)
                        || order.is_empty()
                        || !order.iter().all(|id| remaining.remove(id))
                    {
                        return Err(invalid(&format!(
                            "For {target}, order one or more direct children of a row, column or grid. Use each child ID only once."
                        )));
                    }
                }
                if variant.visible.is_some() {
                    if tab || container {
                        return Err(invalid("Change visibility on a leaf inside a column so its container or tab stays available."));
                    }
                    if kind == "tool"
                        && (inside_tabs || !b.target.as_ref().is_some_and(|id| manual.contains(id)))
                    {
                        return Err(invalid("Reset target visibility. Hide only independent manual forms with scalar inputs outside tabs and sidebar. Review linked readers, lookups, prefill and success behavior."));
                    }
                }
                if variant == &super::Variant::default()
                    || variant.padding.is_some_and(|n| n > 128)
                    || variant.gap.is_some_and(|n| !container || n > 128)
                    || variant.flex.is_some_and(|n| !(1..=24).contains(&n))
                    || variant.wrap.is_some() && kind != "row"
                    || variant.align.as_deref().is_some_and(|x| {
                        !container || !matches!(x, "start" | "center" | "end" | "stretch")
                    })
                    || variant
                        .text
                        .as_deref()
                        .is_some_and(|x| b.text.is_none() || !text(x, 4096))
                    || variant
                        .icon
                        .as_deref()
                        .is_some_and(|x| kind != "icon" || !ICONS.contains(&x))
                    || variant
                        .label
                        .as_deref()
                        .is_some_and(|x| !text(x, 256) || x.contains(['\n', '\r']))
                {
                    return Err(invalid(
                        "Check the content, spacing or alignment for this target.",
                    ));
                }
            }
        }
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
            ("snapshot", None, Some(_)) if !layered => {
                if !matches!(b.view.as_deref(), Some("table" | "cards" | "list" | "grid")) {
                    return Err(invalid(
                        "Choose table, cards, list or grid for the snapshot.",
                    ));
                }
            }
            ("snapshot", _, _) => {
                return Err(invalid(
                    "Place a snapshot outside stacks with a reader target and no text.",
                ))
            }
            ("reuse", None, Some(source)) => links.push((b, source, depth)),
            ("tool", None, Some(_)) if layered => {
                return Err(invalid(
                    "Keep interactive controls outside a layered stack.",
                ))
            }
            ("tool", None, Some(target)) if eligible.contains(target) && tools.insert(target) => {}
            (_, None, None) if container => {
                queue.extend(b.children.iter().rev().map(|child| {
                    (
                        child,
                        depth + 1,
                        layered || kind == "stack",
                        kind == "tabs",
                        inside_tabs || kind == "tabs",
                    )
                }));
            }
            _ => {
                return Err(invalid(
                    "Choose supported content or a distinct eligible tool.",
                ))
            }
        }
    }
    // Validate definitions after collection so the placement may come first.
    // A link never copies another link or an executable control.
    let mut size = ids.len();
    for (usage, source, depth) in links {
        let Some(def) = ids
            .get(source)
            .filter(|b| CONTAINERS.contains(&b.kind.as_str()))
        else {
            return Err(format!("{scope} placement {} needs an existing display group. Restore it or detach the placement first.",usage.id));
        };
        if !usage.style.is_empty() && !def.style.is_empty() {
            appearance::validate(&linked_style(&def.style, &usage.style)).map_err(|reason| {
                format!(
                    "{scope} placement {} linked to {source} — {reason}",
                    usage.id
                )
            })?;
        }
        if !bounds(
            usage.min_width.or(def.min_width),
            usage.max_width.or(def.max_width),
        ) || !bounds(
            usage.min_height.or(def.min_height),
            usage.max_height.or(def.max_height),
        ) {
            return Err(format!(
                "Check the size on {} against the limits on its source group.",
                usage.id
            ));
        }
        let mut pending = vec![(*def, depth)];
        while let Some((item, level)) = pending.pop() {
            if matches!(item.kind.as_str(), "tool" | "snapshot" | "reuse") {
                return Err(format!("Keep tools, snapshots and links to other groups outside shared group {source}. Detach {} before adding them.",usage.id));
            }
            size += item.children.len();
            if size > 512 || level > 12 {
                return Err(
                    "Including linked groups, use up to 512 placements and 12 levels.".into(),
                );
            }
            pending.extend(item.children.iter().map(|child| (child, level + 1)));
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
    fn references_are_finite_display_only_and_respect_inherited_bounds() {
        let mut b: Vec<Block> = serde_json::from_value(json!([
            {"kind":"reuse","id":"again","target":"address","padding":8},
            {"kind":"card","id":"address","max_width":420,"children":[{"id":"street","kind":"label","text":"Studio"}]}
        ])).unwrap();
        let valid = |items: &[Block]| {
            check(
                items,
                &BTreeSet::from(["a.py:f".to_string()]),
                "a.py",
                &BTreeSet::new(),
            )
            .is_ok()
        };
        assert!(valid(&b));
        assert!(!valid(&b[..1]));
        b[0].min_width = Some(480);
        assert!(!valid(&b));
        b[0].min_width = None;
        b[1].children =
            vec![
                serde_json::from_value(json!({"kind":"tool","target":"a.py:f","id":"x"})).unwrap(),
            ];
        assert!(!valid(&b));
        let usage = b.remove(0);
        b[0].children = vec![usage];
        assert!(!valid(&b));
    }

    #[test]
    fn linked_style_stays_sparse_and_rechecks_inherited_rules() {
        let mut design: Design = serde_json::from_value(json!({"blocks":[
            {"id":"copy","kind":"reuse","target":"source","style":{
                "shared":{"accent":"#abcdef"},"web":{"spacing":8}
            }},
            {"id":"source","kind":"group","style":{
                "shared":{"accent":"#123456","scale":115,"spacing":20},
                "narrow":{"scale":90}
            }}
        ]}))
        .unwrap();
        let symbols = crate::symbols_from_text(
            std::path::Path::new("file.py"),
            "def total(n: int): return n",
        )
        .unwrap();
        let save = |design: &Design| plan(&symbols, "", "file.py", design);
        let saved = save(&design).unwrap();
        assert_eq!(
            describe(&symbols, &saved, "file.py").unwrap().design,
            design
        );
        let effective =
            |design: &Design| linked_style(&design.blocks[1].style, &design.blocks[0].style);
        assert_eq!(
            serde_json::to_value(effective(&design)).unwrap(),
            json!({
                "shared":{"accent":"#abcdef","scale":115,"spacing":20},
                "narrow":{"scale":90},"web":{"spacing":8}
            })
        );
        design.blocks[0].style.remove("shared");
        let reset = plan(&symbols, &saved, "file.py", &design).unwrap();
        assert_eq!(
            describe(&symbols, &reset, "file.py").unwrap().design,
            design
        );
        assert_eq!(
            effective(&design)["shared"],
            design.blocks[1].style["shared"]
        );

        // Changing only the original can introduce a tie in a linked copy.
        design.blocks[1].style.get_mut("narrow").unwrap().spacing = Some(12);
        let error = save(&design).unwrap_err();
        assert!(
            error.contains("copy linked to source") && error.contains("narrow and web tie"),
            "{error}"
        );
    }

    #[test]
    fn linked_style_counts_distinct_targets_after_merging() {
        let mut blocks: Vec<Block> = serde_json::from_value(json!([
            {"id":"source","kind":"group"},
            {"id":"copy","kind":"reuse","target":"source"}
        ]))
        .unwrap();
        // The three equal-specificity selector families set disjoint properties.
        for host in ["web", "native"] {
            for width in ["wide", "narrow"] {
                for mode in ["dark", "light"] {
                    for os in ["linux", "windows", "macos", "ios", "android"] {
                        let original = &mut blocks[0].style;
                        original.insert(
                            format!("{host}+{width}+{mode}+{os}"),
                            Style {
                                scale: Some(110),
                                ..Style::default()
                            },
                        );
                        original.insert(
                            format!("{host}+{width}+{os}"),
                            Style {
                                spacing: Some(10),
                                ..Style::default()
                            },
                        );
                        let local = &mut blocks[1].style;
                        local.insert(
                            format!("{width}+{mode}+{os}"),
                            Style {
                                scale: Some(120),
                                ..Style::default()
                            },
                        );
                        local.insert(
                            format!("{host}+{mode}+{os}"),
                            Style {
                                radius: Some(4),
                                ..Style::default()
                            },
                        );
                    }
                }
            }
        }
        let validate =
            |blocks: &[Block]| check(blocks, &BTreeSet::new(), "file.py", &BTreeSet::new());
        assert!(validate(&blocks)
            .unwrap_err()
            .contains("96 appearance targets"));
        for _ in 0..4 {
            blocks[1].style.pop_first();
        }
        let (target, style) = blocks[0].style.first_key_value().unwrap();
        let duplicate = (target.clone(), style.clone());
        blocks[1].style.insert(duplicate.0, duplicate.1);
        validate(&blocks).unwrap();
    }

    #[test]
    fn target_differences_must_be_unambiguous_and_presentation_only() {
        let parse = |rules| {
            serde_json::from_value::<Block>(
                json!({"id":"intro","kind":"heading","text":"Welcome","variants":rules}),
            )
        };
        let valid = |rules| {
            check(
                &[parse(rules).unwrap()],
                &BTreeSet::new(),
                "file.py",
                &BTreeSet::new(),
            )
            .is_ok()
        };
        assert!(valid(
            json!({"web":{"text":"Web"},"native":{"text":"App"},"narrow":{"padding":4},"web+narrow":{"text":"Short"}})
        ));
        assert!(parse(json!({"web":{"target":"file.py:other"}})).is_err());
        for rules in [
            json!({"native":{"text":"A"},"wide":{"text":"B"}}),
            json!({"shared":{"padding":10}}),
            json!({"web":{"gap":4}}),
            json!({"ios":{"text":""}}),
        ] {
            assert!(!valid(rules));
        }
    }
    #[test]
    fn target_layout_round_trip_preserves_shared_row_and_ordered_children() {
        let symbols = crate::symbols_from_text(
            std::path::Path::new("file.py"),
            "def total(n: int): return n",
        )
        .unwrap();
        let base = "[project]\r\nlayout = 'auto' # preserve\r\n";
        let mut design: Design = serde_json::from_value(json!({"blocks":[{
            "id":"panel","kind":"row","wrap":false,
            "children":[
                {"id":"intro","kind":"text","text":"First"},
                {"id":"action","kind":"tool","target":"file.py:total"}
            ],
            "variants":{"narrow":{"gap":12,"wrap":true},"web+narrow":{"layout":"grid"}}
        }]}))
        .unwrap();
        let original = plan(&symbols, base, "file.py", &design).unwrap();
        design.blocks[0].variants.get_mut("narrow").unwrap().layout = Some("column".into());
        let saved = plan(&symbols, &original, "file.py", &design).unwrap();
        assert_ne!(saved, original);
        let mut reopened = describe(&symbols, &saved, "file.py").unwrap().design;
        assert_eq!(reopened, design);
        reopened.blocks[0]
            .variants
            .get_mut("narrow")
            .unwrap()
            .layout = None;
        assert_eq!(
            plan(&symbols, &saved, "file.py", &reopened).unwrap(),
            original
        );
    }

    #[test]
    fn target_layout_is_sparse_unambiguous_and_limited_to_flow_containers() {
        let validate = |kind: &str, variants| {
            let block: Block = serde_json::from_value(json!({
                "id":"panel","kind":kind,"variants":variants
            }))
            .unwrap();
            check(&[block], &BTreeSet::new(), "file.py", &BTreeSet::new())
        };
        for kind in LAYOUTS {
            for layout in LAYOUTS {
                validate(kind, json!({"narrow":{"layout":layout}})).unwrap();
            }
        }
        for invalid in ["stack", "tabs", "group", "card", "spacer", "auto", ""] {
            assert!(validate(invalid, json!({"web":{"layout":"row"}})).is_err());
            assert!(validate("row", json!({"web":{"layout":invalid}})).is_err());
        }
        for invalid in [json!(null), json!(1), json!(false), json!({})] {
            assert!(
                serde_json::from_value::<super::super::Variant>(json!({"layout":invalid})).is_err()
            );
        }
        assert!(validate("column", json!({"native":{"layout":"row","wrap":true}})).is_err());
        assert!(validate(
            "grid",
            json!({"native":{"layout":"row"},"wide":{"layout":"column"}})
        )
        .unwrap_err()
        .contains("tie"));
    }

    #[test]
    fn target_order_preserves_partial_lists_and_resets_exactly() {
        let symbols = crate::symbols_from_text(
            std::path::Path::new("file.py"),
            "def total(n: int): return n",
        )
        .unwrap();
        let base = "[project]\r\nlayout = 'auto' # preserve\r\n";
        let mut design: Design = serde_json::from_value(json!({"blocks":[{
            "id":"panel","kind":"column",
            "children":[
                {"id":"intro","kind":"text","text":"First"},
                {"id":"action","kind":"tool","target":"file.py:total"},
                {"id":"details","kind":"text","text":"Details"}
            ],
            "variants":{"narrow":{"layout":"grid"},"web":{"gap":8}}
        }]}))
        .unwrap();
        let original = plan(&symbols, base, "file.py", &design).unwrap();
        design.blocks[0].variants.get_mut("web").unwrap().order =
            Some(vec!["details".into(), "action".into()]);
        let saved = plan(&symbols, &original, "file.py", &design).unwrap();
        let mut reopened = describe(&symbols, &saved, "file.py").unwrap().design;
        assert_eq!(reopened, design);
        assert_eq!(plan(&symbols, &saved, "file.py", &reopened).unwrap(), saved);
        reopened.blocks[0].variants.get_mut("web").unwrap().order = None;
        assert_eq!(
            plan(&symbols, &saved, "file.py", &reopened).unwrap(),
            original
        );
    }

    #[test]
    fn target_order_requires_distinct_direct_children_and_unambiguous_selectors() {
        let validate = |kind: &str, variants| {
            let block: Block = serde_json::from_value(json!({
                "id":"panel","kind":kind,"variants":variants,
                "children":[
                    {"id":"one","kind":"column","children":[{"id":"nested","kind":"spacer"}]},
                    {"id":"two","kind":"spacer"}
                ]
            }))
            .unwrap();
            check(&[block], &BTreeSet::new(), "file.py", &BTreeSet::new())
        };
        for kind in LAYOUTS {
            validate(
                kind,
                json!({"web":{"order":["two"]},"web+narrow":{"order":["one","two"]}}),
            )
            .unwrap();
        }
        for kind in ["stack", "tabs", "group", "card"] {
            assert!(validate(kind, json!({"web":{"order":["two"]}}))
                .unwrap_err()
                .contains("direct children"));
        }
        for invalid in [
            json!([]),
            json!(["one", "one"]),
            json!(["missing"]),
            json!(["nested"]),
            json!(["panel"]),
        ] {
            assert!(validate("column", json!({"web":{"order":invalid}})).is_err());
        }
        for invalid in [json!(null), json!("one"), json!([1])] {
            assert!(
                serde_json::from_value::<super::super::Variant>(json!({"order":invalid})).is_err()
            );
        }
        assert!(validate(
            "grid",
            json!({"web":{"order":["one"]},"wide":{"order":["two"]}})
        )
        .unwrap_err()
        .contains("tie"));
    }

    #[test]
    fn target_sizes_round_trip_as_independent_complete_axes() {
        let symbols = crate::symbols_from_text(
            std::path::Path::new("file.py"),
            "def total(n: int): return n",
        )
        .unwrap();
        let rules = json!({
            "web":{"width":{"max":320}},
            "narrow":{"height":1},
            "web+narrow":{"width":{"min":360}, "height":"auto"},
            "web+wide":{"width":"auto"},
            "native":{"width":4096},
            "native+wide":{"height":{"min":0, "max":4096}}
        });
        let mut design: Design = serde_json::from_value(json!({"blocks":[{
            "id":"intro","kind":"heading","text":"Welcome","min_width":600,"max_height":120,
            "variants":rules
        }]}))
        .unwrap();
        let saved = plan(&symbols, "", "file.py", &design).unwrap();
        let reopened = describe(&symbols, &saved, "file.py").unwrap().design;
        assert_eq!(
            serde_json::to_value(&reopened.blocks[0].variants).unwrap(),
            rules
        );
        assert_eq!(reopened, design);

        // A reset removes just this axis and restores the less specific rule.
        design.blocks[0]
            .variants
            .get_mut("web+narrow")
            .unwrap()
            .width = None;
        let reset = plan(&symbols, &saved, "file.py", &design).unwrap();
        assert_eq!(
            describe(&symbols, &reset, "file.py").unwrap().design,
            design
        );
        assert!(!reset.contains("360"));
    }

    #[test]
    fn target_sizes_reject_ambiguous_axes_and_invalid_bounds() {
        let valid = |rules| {
            serde_json::from_value::<Block>(json!({
                "id":"intro","kind":"heading","text":"Welcome","variants":rules
            }))
            .is_ok_and(|b| check(&[b], &BTreeSet::new(), "file.py", &BTreeSet::new()).is_ok())
        };
        for axis in ["width", "height"] {
            assert!(!valid(
                json!({"native":{(axis):{"min":100}}, "wide":{(axis):{"max":200}}})
            ));
            for bad in [
                json!(null),
                json!(true),
                json!("inherit"),
                json!("23"),
                json!(0),
                json!(-1),
                json!(4097),
                json!(1.5),
                json!([]),
                json!([4, 5]),
                json!({}),
                json!({"min":null, "max":5}),
                json!({"min":4097}),
                json!({"max":4097}),
                json!({"max":0}),
                json!({"min":2, "max":1}),
                json!({"min":0, "extra":1}),
            ] {
                assert!(
                    !valid(json!({"wide":{"padding":1,(axis):bad}})),
                    "{axis} accepted {bad}"
                );
            }
        }
    }

    #[test]
    fn display_visibility_cannot_change_membership_or_switch_tabs() {
        let allowed = BTreeSet::from(["a.py:f".into()]);
        let visible = json!({"narrow":{"visible":false},"web+narrow":{"visible":true}});
        let heading = json!({"id":"help","kind":"heading","text":"Help","variants":visible});
        let tool = json!({"id":"write","kind":"tool","target":"a.py:f"});
        let validate = |item| {
            check(
                &[serde_json::from_value(item).unwrap()],
                &allowed,
                "a.py",
                &BTreeSet::new(),
            )
        };
        assert!(validate(heading.clone()).is_ok());
        let mut action = tool.clone();
        action["variants"] = visible.clone();
        assert!(validate(action).is_err());
        assert!(
            validate(json!({"id":"row","kind":"row","children":[tool],"variants":visible}))
                .is_err()
        );
        assert!(validate(json!({"id":"switch","kind":"tabs","children":[heading,tool]})).is_err());
    }
    #[test]
    fn containment() {
        let allowed = BTreeSet::from(["a.py:f".into()]);
        let mut b: Block = serde_json::from_value(
            json!({"kind":"row","id":"r","children":[{"kind":"tool","id":"a","target":"a.py:f"}]}),
        )
        .unwrap();
        let valid =
            |b: &Block| check(std::slice::from_ref(b), &allowed, "a.py", &BTreeSet::new()).is_ok();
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
