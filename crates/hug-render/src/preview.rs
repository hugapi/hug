//! Source-only preview shared by the Hug CLI and optional hug studio.
//! No filesystem reads, application imports, handlers or live defaults.
use crate::Presentation;
use hug_core::{Field, Inputs, Kind, Plan};
use hug_source::{StaticField, Symbol};
use serde_json::{json, Value};

/// Validate a full sibling TOML draft for the selected function. Empty
/// text restores inferred defaults. Other targets keep their own field
/// validation until selected, exactly as with a saved companion file.
pub fn candidate(symbol: &Symbol, toml: &str) -> Result<Presentation, String> {
    if !symbol.public {
        return Err("Choose a public function to preview.".into());
    }
    let names = symbol
        .fields
        .iter()
        .map(|field| field.name.clone())
        .collect::<Vec<_>>();
    let settings = crate::settings::candidate(toml, &symbol.name, &names)?;
    let presentation: Presentation =
        serde_json::from_value(settings).map_err(|_| "Invalid presentation settings.")?;
    presentation.validate_controls(symbol)?;
    Ok(presentation)
}

impl Presentation {
    /// Recheck saved or unsaved overrides against the current source revision.
    pub fn validate_controls(&self, symbol: &Symbol) -> Result<(), String> {
        for (name, caption) in &self.fields {
            if caption.rows.is_some()
                && !symbol.fields.iter().any(|field| {
                    field.name == *name && matches!(field.control, Some("text" | "nullable_text"))
                })
            {
                return Err(format!(
                    "[{}.fields.{name}] rows: use a plain str text field.",
                    symbol.name
                ));
            }
        }
        Ok(())
    }
}

fn sample(field: &StaticField) -> Result<(Field, Value), String> {
    if field.has_file_hint() && field.control.is_none() {
        return Err(format!("{}: {}", field.name, field.reason));
    }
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
            json!(field
                .default_choice
                .and_then(|i| field.choices.get(i))
                .unwrap_or(&field.choices[0])),
        ),
        "select" | "checkbox" => (Kind::Boolean, json!("false")),
        "date" => (Kind::Date, json!("2026-01-15")),
        "time" => (Kind::Time, json!("10:30")),
        "datetime-local" => (Kind::DateTime, json!("2026-01-15T10:30")),
        "text" => (Kind::Text, json!("Example")),
        "file" => {
            let file = field.file.as_ref().ok_or("Missing file input limits.")?;
            (
                Kind::File {
                    max_bytes: file.max_bytes,
                    accept: file.accept.clone(),
                },
                Value::Null,
            )
        }
        "email" => (Kind::Email, json!("sample@example.org")),
        "textarea" => (Kind::TextArea(field.rows.unwrap_or(4)), json!("Example")),
        "repeatable_record" => {
            let fields = field
                .item_fields
                .iter()
                .map(|f| sample(f).map(|(child, _)| child))
                .collect::<Result<Vec<_>, _>>()?;
            (
                Kind::Records(Box::new(Plan {
                    name: field.name.clone(),
                    doc: String::new(),
                    fields,
                })),
                json!("[]"),
            )
        }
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
            kind: field
                .bounds
                .clone()
                .map_or(kind, |rule| Kind::Bounded(Box::new(rule))),
            omit_if_missing: false,
            keyword_only: field.binding == "keyword_only",
            nullable: control.starts_with("nullable_"),
            default,
        },
        sample,
    ))
}

/// Render an inert form with synthetic inputs. Pass a presentation from
/// `candidate` for this symbol, or the default to display inferred settings.
pub fn render(symbol: &Symbol, presentation: &Presentation) -> Result<String, String> {
    if !symbol.public {
        return Err("Choose a public function to preview.".into());
    }
    presentation.validate_controls(symbol)?;
    let mut presentation = presentation.clone();
    if presentation.result_hint.is_none() {
        presentation
            .result_hint
            .clone_from(&symbol.return_description);
    }
    let mut values = Inputs::new();
    let mut fields = Vec::new();
    for input in &symbol.fields {
        if let Some(text) = &input.description {
            presentation
                .fields
                .entry(input.name.clone())
                .or_default()
                .hint
                .get_or_insert_with(|| text.clone());
        }
        let (field, value) = sample(input)?;
        values.insert(field.name.clone(), value);
        fields.push(field);
    }
    let plan = Plan {
        name: symbol.name.clone(),
        doc: symbol.docstring.clone(),
        fields,
    };
    crate::validate_web_form(&plan)?;
    let review = symbol
        .composition
        .as_ref()
        .map(|c| c.describe(&symbol.name, &symbol.signature));
    Ok(crate::reviewed_preview(
        &plan,
        &values,
        &presentation,
        review.as_deref(),
    ))
}

mod page;
pub use page::{
    page, page_from_catalog, page_from_table_catalog, page_from_table_catalog_with_website,
    page_with_sections, page_with_site, page_with_website,
};

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    #[test]
    fn file_picker_discloses_constraints_without_receiving_data() {
        let source = "import hug\nfrom typing import Annotated\nraise RuntimeError('no import')\ndef upload(png: Annotated[bytes, hug.File(max_bytes=24_000, accept='image/png')], /): pass";
        let symbol = hug_source::symbols_from_text(std::path::Path::new("app.py"), source)
            .unwrap()
            .remove(0);
        let html = render(&symbol, &Presentation::default()).unwrap();
        let input = html
            .split("<input ")
            .skip(1)
            .filter_map(|tag| tag.split_once('>'))
            .map(|(attrs, _)| attrs)
            .find(|attrs| attrs.contains(r#"type="file""#))
            .unwrap();
        assert!(
            input.contains("disabled") && !input.contains("name=") && !input.contains("value="),
            "{input}"
        );
        assert!(html.contains("24000 bytes") && html.contains("image/png"));
        assert!(!html.contains("<form") && !html.contains("<script"));
        for (changed, message) in [
            (format!("{source}\nhug.ui('/')(upload)"), "unregistered"),
            (
                source.replace(", /", ", /, tags: list[str]"),
                "without list",
            ),
            (
                source.replace(", /", " = b'private-canary', /"),
                "without a default",
            ),
        ] {
            let symbol = hug_source::symbols_from_text(std::path::Path::new("app.py"), &changed)
                .unwrap()
                .remove(0);
            let error = render(&symbol, &Presentation::default()).unwrap_err();
            assert!(
                error.contains(message) && !error.contains("private-canary"),
                "{error}"
            );
        }
    }

    #[test]
    fn unsaved_and_reopened_forms_match_without_reading_live_values() {
        let project = tempfile::tempdir().unwrap();
        let root = project.path().canonicalize().unwrap();
        let source = root.join("shipping.py");
        fs::write(&source, "raise RuntimeError('import')\ndef calculate_shipping(weight: float, international: bool = False):\n    raise RuntimeError('write')\n").unwrap();
        let symbol = hug_source::resolve(&root, "calculate_shipping").unwrap();
        let original = render(&symbol, &Presentation::default()).unwrap();
        let draft = r#"[calculate_shipping]
button = "Get quote"
order = ["international","weight"]
[calculate_shipping.fields.weight]
label = "Weight <kg>"
"#;
        let settings = candidate(&symbol, draft).unwrap();
        let preview = render(&symbol, &settings).unwrap();
        assert!(preview.contains("Get quote"));
        assert!(preview.contains("Weight &lt;kg&gt;"));
        assert!(!source.with_extension("hug.toml").exists());
        fs::write(source.with_extension("hug.toml"), draft).unwrap();
        let names = vec!["weight".to_owned(), "international".to_owned()];
        let saved = crate::load_presentation(&source, &symbol.name, &names).unwrap();
        let reopened = serde_json::from_value(saved).unwrap();
        assert_eq!(render(&symbol, &reopened).unwrap(), preview);
        assert_eq!(
            render(&symbol, &candidate(&symbol, "").unwrap()).unwrap(),
            original
        );
        assert_ne!(preview, original);
    }

    #[test]
    fn public_choice_and_display_text_survive_preview_without_imports() {
        let source = r#"from typing import Literal
raise RuntimeError("must stay inert")
def convert(target: Literal["comma","tab"]="tab"): pass
"#;
        let symbol = hug_source::symbols_from_text(std::path::Path::new("file.py"), source)
            .unwrap()
            .remove(0);
        let settings = candidate(
            &symbol,
            r#"[convert]
title = "CSV & TSV"
result_label = "Rows <output>"
result_hint = "Keep <tabs>."
"#,
        )
        .unwrap();
        let html = render(&symbol, &settings).unwrap();
        assert!(html.contains("<title>Preview · CSV &amp; TSV</title>"));
        assert!(html.contains("<h1>CSV &amp; TSV</h1>"));
        assert!(html.contains(">Rows &lt;output&gt;</h2><p>Keep &lt;tabs&gt;.</p>"));
        assert!(html.contains(r#"<option value="tab" selected>"#));
        assert!(!html.contains("must stay inert"));
        for key in ["title", "result_label", "result_hint"] {
            let draft = format!("[convert]\n{key} = 100");
            assert!(candidate(&symbol, &draft).is_err());
        }
    }

    #[test]
    fn multiline_overrides_follow_the_current_text_control_only() {
        let symbol = |annotation: &str| {
            let source = format!("from typing import Annotated, Literal\nimport hug\nraise RuntimeError('no import')\ndef convert(text: {annotation}): pass");
            hug_source::symbols_from_text(std::path::Path::new("file.py"), &source)
                .unwrap()
                .remove(0)
        };
        let draft = "[convert]\nwrap_result=false\n[convert.fields.text]\nrows=8";
        let original = symbol("str");
        let settings = candidate(&original, draft).unwrap();
        for annotation in ["str", "str | None", "Annotated[str, hug.NonEmpty()]"] {
            let source = symbol(annotation);
            let preview = render(&source, &candidate(&source, draft).unwrap()).unwrap();
            assert!(preview.contains(r#"<textarea rows="8""#), "{annotation}");
            assert!(!render(&source, &Presentation::default())
                .unwrap()
                .contains("<textarea"));
        }
        for annotation in [
            "int",
            "bool",
            "list[str]",
            "Unknown",
            "Literal['one', 'two']",
            "Annotated[str, hug.Email()]",
            "Annotated[str, hug.TextArea(rows=3)]",
        ] {
            let changed = symbol(annotation);
            let error = candidate(&changed, draft).err().unwrap();
            assert!(error.contains("[convert.fields.text] rows"), "{annotation}");
            assert_eq!(render(&changed, &settings).unwrap_err(), error);
        }
    }

    #[test]
    fn reject_stale_private_or_behavioral_drafts() {
        let project = tempfile::tempdir().unwrap();
        let root = project.path().canonicalize().unwrap();
        fs::write(root.join("ship.py"), "def ship(weight: float): pass").unwrap();
        let mut symbol = hug_source::resolve(&root, "ship").unwrap();
        for entry in [
            "fields.mass.label='old'",
            "fields._owner.label='private'",
            "order=[]",
            "handler='untrusted'",
            "button='a'\nbutton='b'",
        ] {
            assert!(candidate(&symbol, &format!("[ship]\n{entry}")).is_err());
        }
        assert!(candidate(&symbol, &" ".repeat(65537)).is_err());
        symbol.public = false;
        assert!(candidate(&symbol, "").is_err());
        assert!(render(&symbol, &Presentation::default()).is_err());
    }
}

#[cfg(test)]
#[test]
fn public_hints_are_escaped_and_local_captions_win() {
    let source = "from typing import Annotated\nraise AssertionError\ndef quote(weight: Annotated[float, 'Weight <kg>']) -> Annotated[float, 'Price & tax']: pass";
    let symbol = hug_source::symbols_from_text(std::path::Path::new("app.py"), source)
        .unwrap()
        .remove(0);
    let html = render(&symbol, &Presentation::default()).unwrap();
    assert!(html.contains("Weight &lt;kg&gt;") && html.contains("Price &amp; tax"));
    let settings = candidate(
        &symbol,
        "[quote]\nresult_hint = 'Local price'\n[quote.fields.weight]\nhint = 'Local weight'",
    )
    .unwrap();
    let html = render(&symbol, &settings).unwrap();
    assert!(html.contains("Local price") && html.contains("Local weight"));
    assert!(!html.contains("Price &amp; tax") && !html.contains("Weight &lt;kg&gt;"));
}
