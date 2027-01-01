//! Read-only presentation preview. No interpreter, handlers or live defaults.
use crate::preview;
use axum::{
    http::{header, HeaderMap, StatusCode},
    response::Html,
    routing::get,
    Router,
};
use hug_render::{load_presentation, Presentation};
use hug_source::Symbol;
use serde_json::Value;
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
    let presentation: Presentation =
        serde_json::from_value(data).map_err(|_| "Invalid presentation settings.")?;
    presentation.validate_controls(symbol)?;
    Ok((names, presentation))
}

pub fn explain(symbol: &Symbol) -> Result<Value, String> {
    let (names, presentation) = settings(symbol)?;
    let path = symbol.path.with_extension("hug.toml");
    let source = path.file_name().unwrap_or_default().to_string_lossy();
    let mut report =
        hug_render::describe_presentation(&names, &symbol.name, &presentation, &source);
    for field in &symbol.fields {
        if let Some(text) = &field.description {
            let hint = &mut report["fields"][&field.name]["hint"];
            if hint["value"].is_null() {
                *hint = serde_json::json!({"value":text,"source":"signature"});
            }
        }
    }
    if let Some(text) = &symbol.return_description {
        if report["result_hint"].is_null() {
            report["result_hint"] = serde_json::json!({"value":text,"source":"signature"});
        }
    }
    Ok(report)
}

fn render(symbol: &Symbol, named: bool) -> Result<String, String> {
    let projected;
    let symbol = if named {
        projected = hug_source::selected_text(symbol);
        &projected
    } else {
        symbol
    };
    let (_, presentation) = settings(symbol)?;
    hug_render::preview::render(symbol, &presentation)
}

fn refresh(original: &Symbol, named: bool) -> Result<String, String> {
    let path = &original.path;
    if !path.is_file() || path.canonicalize().as_ref().ok() != Some(path) {
        return Err("Restore the original Python file and refresh.".into());
    }
    let next = hug_source::discover_file(path.parent().ok_or("Missing directory")?, path)?
        .into_iter()
        .find(|s| s.name == original.name)
        .ok_or("Restore the selected public function and refresh.")?;
    render(&next, named)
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
    show("Title", &info["title"]);
    show("Result label", &info["result_label"]);
    show("Result hint", &info["result_hint"]);
    show("Button", &info["button"]);
    show("Order", &info["order"]);
    show("Wrap result", &info["wrap_result"]);
    for field in &symbol.fields {
        for prop in ["label", "hint", "rows"] {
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
    named: bool,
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
    let rendered = tokio::task::spawn_blocking(move || refresh(&symbol, named))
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

pub fn preview(symbol: Symbol, open: bool, named: bool) -> Result<u8, String> {
    render(&symbol, named)?;
    let original = Arc::new(symbol);
    preview::serve(open, |host| {
        Router::new().route(
            "/",
            get(move |headers| page(host, original, named, headers)),
        )
    })?;
    Ok(0)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    #[test]
    fn inspect_and_preview_check_the_same_saved_control_after_a_signature_change() {
        let root = tempfile::tempdir().unwrap();
        let file = root.path().join("file.py");
        fs::write(
            file.with_extension("hug.toml"),
            "[convert]\nwrap_result=false\n[convert.fields.text]\nrows=8",
        )
        .unwrap();
        let resolve = |annotation: &str| {
            fs::write(
                &file,
                format!(
                    "raise RuntimeError('never import')\ndef convert(text: {annotation}): pass"
                ),
            )
            .unwrap();
            hug_source::resolve(root.path(), "convert").unwrap()
        };
        let original = resolve("str");
        let report = explain(&original).unwrap();
        assert_eq!(report["wrap_result"]["value"], false);
        assert_eq!(report["fields"]["text"]["rows"]["value"], 8);
        assert_eq!(report["fields"]["text"]["rows"]["source"], "file.hug.toml");
        let preview = render(&original, true).unwrap();
        assert!(preview.contains(r#"<textarea rows="8""#));
        assert!(preview.contains(r#"<pre id="hug-result" class="unwrapped""#));
        let changed = resolve("float");
        let error = explain(&changed).unwrap_err();
        assert!(error.contains("[convert.fields.text] rows"));
        assert_eq!(render(&changed, true).unwrap_err(), error);
    }
}
