//! A page factory consumes typed path and query arguments. Reader choices and cursors stay in the
//! renderer and form values stay in the POST body.
use super::Fields;
use axum::http::StatusCode;
use hug_core::{Inputs, Plan, Source};
use serde_json::Value;

pub(super) struct Query {
    pub args: Inputs,
    pub filters: String,
    pub table_state: Fields,
}

impl Query {
    /// Bind both sources once, retaining only explicit query values in generated links.
    pub(super) fn bind(plan: &Plan, captures: Inputs, input: Inputs) -> Result<Self, StatusCode> {
        let mut table_state = Fields::new();
        let mut values = Inputs::new();
        let mut explicit = form_urlencoded::Serializer::new(String::new());
        for (name, value) in input {
            // Only the page factory's own arguments define write scope.
            // Table filters can never be passed into a page factory or form.
            if name.starts_with("filter.") {
                let Value::String(choice) = value else {
                    return Err(StatusCode::BAD_REQUEST);
                };
                table_state.insert(name, choice);
                continue;
            }
            if let Some(key) = name.strip_prefix("cursor.") {
                let Value::String(cursor) = value else {
                    return Err(StatusCode::BAD_REQUEST);
                };
                if key.is_empty() || cursor.len() > 1024 {
                    return Err(StatusCode::BAD_REQUEST);
                }
                table_state.insert(name, cursor);
                continue;
            }
            // Stable key order, original list order. Never add Python defaults
            // or injected arguments to URLs or session state.
            let items = match &value {
                Value::Array(items) => items.as_slice(),
                single => std::slice::from_ref(single),
            };
            for item in items {
                explicit.append_pair(&name, item.as_str().ok_or(StatusCode::BAD_REQUEST)?);
            }
            values.insert(name, value);
        }
        let args = plan
            .bind_http(values, Source::Query, captures)
            .map_err(|_| StatusCode::BAD_REQUEST)?;
        Ok(Self {
            args,
            filters: explicit.finish(),
            table_state,
        })
    }
}

pub(super) fn url(path: &str, filters: &str, table_state: &Fields) -> String {
    if table_state.is_empty() && filters.is_empty() {
        return path.to_owned();
    }
    let query = form_urlencoded::Serializer::new(filters.to_owned())
        .extend_pairs(table_state)
        .finish();
    format!("{path}?{query}")
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::web::fields;
    use hug_core::{Field, Kind};
    use serde_json::json;

    fn bind(raw: &str) -> Result<Query, StatusCode> {
        bind_with_path(Inputs::new(), raw)
    }

    fn bind_with_path(path: Inputs, raw: &str) -> Result<Query, StatusCode> {
        let plan = Plan {
            name: "board".into(),
            doc: String::new(),
            fields: [
                ("id", Kind::Integer, None),
                ("tag", Kind::Strings, Some(json!(["default"]))),
            ]
            .into_iter()
            .map(|(name, kind, default)| Field {
                name: name.into(),
                kind,
                default,
                nullable: false,
                omit_if_missing: false,
                keyword_only: false,
            })
            .collect(),
        };
        let mut input = fields::decode(raw)?;
        fields::normalize(&plan, &mut input, false)?;
        Query::bind(&plan, path, input)
    }

    #[test]
    fn path_fields_bind_once_and_never_become_filters() {
        let path = Inputs::from([("id".into(), json!("3"))]);
        let request = bind_with_path(path.clone(), "tag=a+b").unwrap();
        assert_eq!(request.args["id"], 3);
        assert_eq!(request.filters, "tag=a+b");
        assert_eq!(
            bind_with_path(path, "id=3").err(),
            Some(StatusCode::BAD_REQUEST)
        );
    }

    #[test]
    fn typed_defaults_and_cursor_state_never_cross_into_each_other() {
        let request = bind("cursor.notes=next%2B1&id=3").unwrap();
        assert_eq!(request.args["id"], 3);
        // Omitted parameters keep Python defaults and stay out of kwargs.
        assert_eq!(request.args.len(), 1);
        assert_eq!(request.filters, "id=3");
        assert_eq!(
            url("/board", &request.filters, &request.table_state),
            "/board?id=3&cursor.notes=next%2B1"
        );
        assert_eq!(
            url("/board", &request.filters, &Fields::new()),
            "/board?id=3"
        );
    }

    #[test]
    fn filters_preserve_list_order_and_escape_query_delimiters() {
        let first = bind("tag=a%20b&id=3&tag=%26%23%2B%C3%A9&cursor.notes=before").unwrap();
        let next = bind("id=3&tag=a+b&tag=%26%23%2B%C3%A9&cursor.notes=after").unwrap();
        assert_eq!(first.args["tag"], json!(["a b", "&#+é"]));
        assert_eq!(first.filters, "id=3&tag=a+b&tag=%26%23%2B%C3%A9");
        assert_eq!(first.filters, next.filters);
        let reversed = bind("id=3&tag=%26%23%2B%C3%A9&tag=a+b").unwrap();
        assert_ne!(first.filters, reversed.filters);
    }

    #[test]
    fn reject_invalid_query_fields_and_ambiguous_table_state() {
        for raw in [
            "",
            "id=bad",
            "id=3&id=4",
            "id=3&_actor=other",
            "id=3&extra=bad",
            "id=3&cursor.notes=1&cursor.notes=2",
            "id=3&cursor.=1",
        ] {
            assert_eq!(bind(raw).err(), Some(StatusCode::BAD_REQUEST), "{raw}");
        }
        assert!(bind(&format!("id=3&cursor.notes={}", "a".repeat(1025))).is_err());
    }
}
