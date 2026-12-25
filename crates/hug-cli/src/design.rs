//! Read-only presentation preview. No interpreter, handlers or live defaults.
use crate::preview;
use axum::{
    http::{header, HeaderMap, StatusCode},
    response::Html,
    routing::get,
    Router,
};
use hug_core::{Field, Inputs, Kind, Plan};
use hug_render::{load_presentation, Presentation};
use hug_source::{StaticField, Symbol};
use serde_json::{json, Value};
use std::sync::Arc;

fn settings(symbol: &Symbol) -> Result<(Vec<String>, Presentation), String> {
    if !symbol.public {
        return Err("Choose a public function to preview.".into());
    }
    let names = symbol
        .fields
        .iter()
        .map(|field| field.name.clone())
        .collect::<Vec<_>>();
    let data = load_presentation(&symbol.path, &symbol.name, &names)?;
    Ok((
        names,
        serde_json::from_value(data).map_err(|_| "Invalid presentation settings.")?,
    ))
}

pub fn explain(symbol: &Symbol) -> Result<Value, String> {
    let (names, presentation) = settings(symbol)?;
    let path = symbol.path.with_extension("hug.toml");
    let source = path.file_name().unwrap_or_default().to_string_lossy();
    Ok(hug_render::describe_presentation(
        &names,
        &symbol.name,
        &presentation,
        &source,
    ))
}

fn sample(field: &StaticField) -> Result<(Field, Value), String> {
    let control = field.control.unwrap_or_default();
    let (kind, sample) = match control.strip_prefix("nullable_").unwrap_or(control) {
        "number" => (
            if field
                .annotation
                .as_deref()
                .is_some_and(|t| t.starts_with("int"))
            {
                Kind::Integer
            } else {
                Kind::Float
            },
            json!("10"),
        ),
        "select" if !field.choices.is_empty() => (
            Kind::Choices(field.choices.clone()),
            json!(field.choices[0]),
        ),
        "select" | "checkbox" => (Kind::Boolean, json!("false")),
        "date" => (Kind::Date, json!("2026-01-15")),
        "time" => (Kind::Time, json!("10:30")),
        "datetime-local" => (Kind::DateTime, json!("2026-01-15T10:30")),
        "text" => (Kind::Text, json!("Example")),
        "email" => (Kind::Email, json!("sample@example.org")),
        "textarea" => (Kind::TextArea(field.rows.unwrap_or(4)), json!("Example")),
        "repeatable_text" => (Kind::Strings, json!(["Example"])),
        _ => {
            return Err(format!(
            "{}: control unresolved from source. Use a supported public annotation for preview.",
            field.name
        ))
        }
    };
    let default = (!field.required).then_some(Value::Null);
    Ok((
        Field {
            name: field.name.clone(),
            kind,
            keyword_only: field.binding == "keyword_only",
            nullable: control.starts_with("nullable_"),
            default,
        },
        sample,
    ))
}

fn render(symbol: &Symbol) -> Result<String, String> {
    let (_, presentation) = settings(symbol)?;
    let mut values = Inputs::new();
    let mut fields = Vec::new();
    for input in &symbol.fields {
        let (field, value) = sample(input)?;
        values.insert(field.name.clone(), value);
        fields.push(field);
    }
    let plan = Plan {
        name: symbol.name.clone(),
        doc: symbol.docstring.clone(),
        fields,
    };
    Ok(hug_render::preview_form(&plan, &values, &presentation))
}

fn refresh(original: &Symbol) -> Result<String, String> {
    let path = &original.path;
    if !path.is_file() || path.canonicalize().as_ref().ok() != Some(path) {
        return Err("Restore the original Python file and refresh.".into());
    }
    let next = hug_source::discover_file(path.parent().ok_or("Missing directory")?, path)?
        .into_iter()
        .find(|s| s.name == original.name)
        .ok_or("Restore the selected public function and refresh.")?;
    render(&next)
}

pub fn print_settings(symbol: &Symbol) -> Result<(), String> {
    let info = explain(symbol)?;
    let show = |label: &str, entry: &Value| {
        if !entry["value"].is_null() {
            println!(
                "  {label}  {}  ({})",
                entry["value"],
                entry["source"].as_str().unwrap_or("unknown")
            );
        }
    };
    println!("Presentation");
    show("Button", &info["button"]);
    show("Order", &info["order"]);
    for field in &symbol.fields {
        for prop in ["label", "hint"] {
            show(
                &format!("{} {prop}", field.name),
                &info["fields"][&field.name][prop],
            );
        }
    }
    Ok(())
}

const POLICY: &str = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'";

// A refresh can follow a partial save, a rename or a visibility change.
// Don't keep serving the previous fields or copy parser input into HTML.
const UNAVAILABLE: &str = r#"<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Preview unavailable · Hug</title>
<style>body{font:1.1rem/1.55 system-ui,sans-serif;max-width:36em;padding:1em;margin:6vh auto}h1{font-size:1.5em}</style>
<main><h1>Preview unavailable</h1>
<p>Check the terminal for the file or setting to fix. If a field was renamed,
update its entry in <code>order</code> and its field table in the sibling
<code>.hug.toml</code> file, or remove the outdated settings.</p>
<p>Save your changes, then <a href="/">refresh the preview</a>.</p>
</main></html>"#;

async fn page(
    host: String,
    symbol: Arc<Symbol>,
    headers: HeaderMap,
) -> Result<impl axum::response::IntoResponse, StatusCode> {
    if !headers.get_all(header::HOST).iter().eq([host.as_str()])
        || (headers.contains_key(header::ORIGIN)
            && !headers
                .get_all(header::ORIGIN)
                .iter()
                .eq([format!("http://{host}").as_str()]))
    {
        return Err(StatusCode::FORBIDDEN);
    }
    let rendered = tokio::task::spawn_blocking(move || refresh(&symbol))
        .await
        .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;
    let (status, html) = match rendered {
        Ok(html) => (StatusCode::OK, html),
        Err(error) => {
            eprintln!("Preview unavailable: {error}");
            (StatusCode::BAD_REQUEST, UNAVAILABLE.to_owned())
        }
    };
    Ok((
        status,
        [
            (header::CACHE_CONTROL, "no-store"),
            (header::CONTENT_SECURITY_POLICY, POLICY),
        ],
        Html(html),
    ))
}

pub fn preview(symbol: Symbol, open: bool) -> Result<u8, String> {
    render(&symbol)?;
    let original = Arc::new(symbol);
    preview::serve(open, |host| {
        Router::new().route("/", get(move |headers| page(host, original, headers)))
    })?;
    Ok(0)
}
