//! Choose which verified inputs a single table exposes in its query.
use crate::{
    connect::set_keyword, form_success::edit_options, page::names, Proposal, Target, Workspace,
};
use hug_source::LayoutProperty;
use std::collections::BTreeSet;

/// Set an ordered list of public filters on an existing table. An empty
/// list removes filtering. The reader and its Python defaults stay intact.
pub fn set_table_filters(
    files: &Workspace,
    path: &str,
    page: &str,
    node: &[usize],
    filters: &[String],
    actor: Option<&Target>,
) -> Result<Proposal, Vec<String>> {
    edit_options(files, path, page, node, actor, "table", |table, call| {
        let mut seen = BTreeSet::new();
        if filters.iter().any(|name| {
            !seen.insert(name)
                || !table
                    .available_filters()
                    .iter()
                    .any(|field| field.name == *name)
        }) {
            return Err("Select each filter once. Use a public keyword-only string Literal with a default from its choices.".into());
        }
        let previous = table
            .properties
            .remove("filters")
            .map(|p| p.value)
            .unwrap_or_default();
        let selected = filters.join(", ");
        if previous == selected {
            return Err("The table already uses these filters.".into());
        }
        let literal = (!filters.is_empty()).then(|| names(filters));
        let updated = set_keyword(call, "filters", literal.as_deref())?;
        let review = if filters.is_empty() {
            format!("Remove filters [{previous}] at {page}{node:?}. The reader uses its defaults again. Check saved links to this table.")
        } else {
            format!("Change filters at {page}{node:?} from [{previous}] to [{selected}]. Visitors can see these choices and defaults and change the selection in the URL. Check access for every choice in the reader.")
        };
        if literal.is_some() {
            table.properties.insert(
                "filters".into(),
                LayoutProperty {
                    value: selected,
                    span: table.span,
                },
            );
        }
        Ok((updated, vec![review]))
    })
}
