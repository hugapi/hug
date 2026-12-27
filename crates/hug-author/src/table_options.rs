//! Edit an existing literal table without changing its public projection.
use crate::{connect::set_keyword, form_success::edit_options, Proposal, Target, Workspace};
use hug_source::LayoutProperty;
use ruff_python_ast::Expr;
use ruff_text_size::Ranged;
use std::collections::{BTreeMap, BTreeSet};

/// Reorder the same columns, set rows per page and opt in or out of polling.
/// The path uses zero-based child indices. None disables periodic reads only.
#[allow(clippy::too_many_arguments)]
pub fn set_table_options(
    files: &Workspace,
    path: &str,
    page: &str,
    node: &[usize],
    columns: &[String],
    page_size: u8,
    refresh_every: Option<u32>,
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    edit_options(files, path, page, node, actor, "table", |table, source| {
        if refresh_every.is_some() && table.properties.contains_key("notify_peers") {
            return Err("Choose either shared notices or polling in Python.".into());
        }
        if !(1..=100).contains(&page_size) || refresh_every == Some(0) {
            return Err("Choose 1–100 rows and a positive polling interval or no polling.".into());
        }
        let original = table.fields.iter().collect::<BTreeSet<_>>();
        if original.is_empty()
            || original.iter().any(|field| field.trim().is_empty())
            || original.len() != table.fields.len()
            || original.len() != columns.len()
            || original != columns.iter().collect()
        {
            return Err("Reorder the existing explicit columns exactly once each. Review changes to visible fields in Python.".into());
        }
        let mut review = Vec::new();
        let mut updated = if columns == table.fields {
            source.to_owned()
        } else {
            let code = reorder(source, &table.fields, columns)?;
            review.push(format!("Reorder columns at {page}{node:?} from {:?} to {columns:?}. Check any comments beside the columns.", table.fields));
            table.fields = columns.to_vec();
            code
        };

        for (name, desired, default) in [
            ("page_size", Some(page_size.to_string()), "20"),
            ("refresh_every", refresh_every.map(|s| s.to_string()), "off"),
        ] {
            let old = table
                .properties
                .get(name)
                .map_or(default, |p| p.value.as_str());
            let new = desired.as_deref().unwrap_or(default);
            if old == new {
                continue;
            }
            updated = set_keyword(&updated, name, desired.as_deref())?;
            review.push(if name == "page_size" {
                format!("Change rows per page at {page}{node:?} from {old} to {new}.")
            } else {
                format!("Change periodic reads at {page}{node:?} from {old} to {new} (seconds or off). Review reader cost and access for each refresh.")
            });
            if let Some(value) = desired {
                table.properties.insert(
                    name.into(),
                    LayoutProperty {
                        span: table.span,
                        value,
                    },
                );
            } else {
                table.properties.remove(name);
            }
        }
        Ok((updated, review))
    })
}

// Move each original string token, preserving quote style and escapes. Keep
// delimiters, inline comments and line endings in their original slots.
fn reorder(source: &str, old: &[String], columns: &[String]) -> Result<String, String> {
    const ERROR: &str = "Use a literal list or tuple of columns.";
    let parsed = ruff_python_parser::parse_expression(source).map_err(|_| ERROR)?;
    let Expr::Call(call) = parsed.syntax().body.as_ref() else {
        return Err(ERROR.into());
    };
    let keyword = call.arguments.find_keyword("columns").ok_or(ERROR)?;
    let items = match &keyword.value {
        Expr::List(items) => &items.elts,
        Expr::Tuple(items) => &items.elts,
        _ => return Err(ERROR.into()),
    };
    if items.len() != old.len() {
        return Err(ERROR.into());
    }
    let literals: BTreeMap<_, _> = old
        .iter()
        .zip(items)
        .map(|(name, item)| {
            (
                name,
                &source[item.start().to_usize()..item.end().to_usize()],
            )
        })
        .collect();
    let mut from = 0;
    let mut edited = String::with_capacity(source.len());
    for (item, name) in items.iter().zip(columns) {
        edited.push_str(&source[from..item.start().to_usize()]);
        edited.push_str(literals.get(name).ok_or(ERROR)?);
        from = item.end().to_usize();
    }
    edited.push_str(&source[from..]);
    Ok(edited)
}
