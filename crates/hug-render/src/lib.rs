//! Standalone HTML forms. See HOPE 305, 307 and 311.
#![forbid(unsafe_code)]

pub mod components;
#[cfg(feature = "preview")]
pub mod preview;
mod settings;
mod site;
pub mod website;
pub use settings::{load_presentation, presentation_source, public_identifier};
pub use site::{PreparedSite, Site};

use hug_core::{Field, Kind, Plan};
use serde_json::Value;
use std::borrow::Cow;
use std::collections::BTreeMap;
use std::fmt::{self, Display, Write};

/// Browsers normalize line breaks when parsing and submitting option values.
/// Distinct Python choices could silently select the same application action.
pub fn validate_web_form(plan: &Plan) -> Result<(), String> {
    for field in &plan.fields {
        let Kind::Choices(choices) = &field.kind else {
            continue;
        };
        if choices.iter().any(|value| value.contains(['\r', '\n'])) {
            return Err(format!(
                "{}: web form choices cannot contain CR or LF. Use names such as \
                 'lf' and 'crlf' and map them to line endings in Python.",
                field.name
            ));
        }
    }
    Ok(())
}

/// Presentation changes never mutate the binding plan or Python signature.
#[derive(Clone, Default, serde::Deserialize)]
#[serde(default, deny_unknown_fields)]
pub struct Presentation {
    #[serde(skip)]
    pub site: Option<std::sync::Arc<PreparedSite>>,
    title: Option<String>,
    result_label: Option<String>,
    result_hint: Option<String>,
    button: Option<String>,
    order: Option<Vec<String>>,
    wrap_result: Option<bool>,
    fields: BTreeMap<String, Caption>,
    examples: Vec<ExampleDraft>,
}

#[derive(Clone, serde::Deserialize)]
#[serde(deny_unknown_fields)]
struct ExampleDraft {
    name: Option<String>,
    inputs: hug_core::Inputs,
}

#[derive(Clone, Default, serde::Deserialize)]
#[serde(default, deny_unknown_fields)]
struct Caption {
    label: Option<String>,
    hint: Option<String>,
    rows: Option<u16>,
}

impl Presentation {
    /// Keep example data out of URLs. GET only fills fields on the new page.
    pub fn example_inputs(&self, number: usize) -> Option<hug_core::Inputs> {
        let example = self.examples.get(number.checked_sub(1)?)?;
        let mut values = hug_core::Inputs::new();
        for (key, value) in &example.inputs {
            let text = match value {
                Value::Null => {
                    values.insert(format!("_hug_null.{key}"), Value::String("true".into()));
                    String::new()
                }
                Value::String(s) => s.clone(),
                Value::Bool(_) | Value::Number(_) => value.to_string(),
                _ => return None,
            };
            values.insert(key.clone(), Value::String(text));
        }
        Some(values)
    }

    pub fn title(&self) -> Option<&str> {
        self.title.as_deref()
    }

    pub fn registered(title: Option<String>, button: Option<String>) -> Self {
        Self {
            title,
            button,
            ..Default::default()
        }
    }

    /// Check the actual binding plan before serving a temporary form.
    pub fn validate_plan(&self, plan: &Plan) -> Result<(), String> {
        for field in &plan.fields {
            if self
                .fields
                .get(&field.name)
                .is_some_and(|c| c.rows.is_some())
                && !matches!(field.kind.base(), Kind::Text | Kind::NonEmpty)
            {
                return Err(format!(
                    "[{}.fields.{}] rows: use a plain str text field.",
                    plan.name, field.name
                ));
            }
        }
        Ok(())
    }

    fn label(&self, name: &str) -> String {
        self.fields
            .get(name)
            .and_then(|c| c.label.clone())
            .unwrap_or_else(|| humanize(name.rsplit_once('.').map_or(name, |(_, leaf)| leaf)))
    }

    fn summary_label(&self, name: &str) -> String {
        let mut label = String::new();
        if let Some((path, _)) = name.rsplit_once('.') {
            for group in path.split('.') {
                label.push_str(&humanize(group));
                label.push_str(" / ");
            }
        }
        label.push_str(&self.label(name));
        label
    }
}

/// Resolve the source of each visible choice without reading any field values.
pub fn describe_presentation(
    names: &[String],
    function: &str,
    presentation: &Presentation,
    filename: &str,
) -> Value {
    use serde_json::json;

    let source = |saved| if saved { filename } else { "inferred" };
    let mut fields = serde_json::Map::new();
    for name in names {
        let caption = presentation.fields.get(name);
        let hint = caption.and_then(|c| c.hint.as_deref());
        fields.insert(
            name.clone(),
            json!({
                "label": {
                    "value": presentation.label(name),
                    "source": source(caption.is_some_and(|c| c.label.is_some())),
                },
                "hint": {"value": hint, "source": source(hint.is_some())},
            }),
        );
        if let Some(rows) = caption.and_then(|c| c.rows) {
            fields.get_mut(name).unwrap()["rows"] = json!({"value": rows, "source": filename});
        }
    }
    let heading = humanize(function);
    let mut report = json!({
        "button": {
            "value": presentation.button.as_deref().unwrap_or(&heading),
            "source": source(presentation.button.is_some()),
        },
        "order": {
            "value": presentation.order.as_deref().unwrap_or(names),
            "source": source(presentation.order.is_some()),
        },
        "fields": fields,
    });
    for (key, value) in [
        ("title", &presentation.title),
        ("result_label", &presentation.result_label),
        ("result_hint", &presentation.result_hint),
    ] {
        if let Some(value) = value {
            report[key] = json!({"value": value, "source": filename});
        }
    }
    if let Some(wrap) = presentation.wrap_result {
        report["wrap_result"] = json!({"value": wrap, "source": filename});
    }
    report
}

// HTML strips one initial line feed in a pre element after normalizing CRLF.
fn preamble(value: &str) -> &'static str {
    if value.starts_with(['\r', '\n']) {
        "\n"
    } else {
        ""
    }
}

// Standalone navigation and enhanced submissions own different live regions.
// Share the visible result, with IDs scoped to the placement on a multi-tool page.
fn result_content(html: &mut String, presentation: &Presentation, prefix: &str, value: &str) {
    let label = presentation.result_label.as_deref().unwrap_or("Result");
    write!(
        html,
        r#"<h2 id="{prefix}-result-title">{}</h2>"#,
        Escape(label)
    )
    .unwrap();
    if let Some(hint) = &presentation.result_hint {
        write!(html, "<p>{}</p>", Escape(hint)).unwrap();
    }
    write!(html, r#"<pre id="{prefix}-result""#).unwrap();
    if presentation.wrap_result == Some(false) {
        write!(html, r#" class="unwrapped" tabindex="0" role="group" aria-labelledby="{prefix}-result-title""#).unwrap();
    }
    write!(html, ">{}{}</pre>", preamble(value), Escape(value)).unwrap();
}

/// Per-request content. The caller supplies public values only, and formats
/// structured results as pretty JSON before handing them to the renderer.
pub struct FormState<'a> {
    pub token: &'a str,
    pub values: &'a hug_core::Inputs,
    pub edit: Option<&'a (String, usize)>,
    pub errors: &'a BTreeMap<String, String>,
    pub codes: &'a BTreeMap<String, &'static str>,
    pub result: Option<&'a str>,
}

/// Escape text and quoted HTML attributes in one pass, including borrowed
/// values. This is not a sanitizer for CSS, URLs, script or raw markup.
struct Escape<'a>(&'a str);

impl Display for Escape<'_> {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        let mut start = 0;
        for (i, byte) in self.0.bytes().enumerate() {
            let entity = match byte {
                b'&' => "&amp;",
                b'<' => "&lt;",
                b'>' => "&gt;",
                b'"' => "&quot;",
                b'\'' => "&#39;",
                _ => continue,
            };
            out.write_str(&self.0[start..i])?;
            out.write_str(entity)?;
            start = i + 1;
        }
        out.write_str(&self.0[start..])
    }
}

fn humanize(name: &str) -> String {
    name.split('_')
        .filter_map(|word| {
            let mut chars = word.chars();
            let first = chars.next()?;
            Some(format!("{}{}", first.to_uppercase(), chars.as_str()))
        })
        .collect::<Vec<_>>()
        .join(" ")
}

// Shared binding errors may already name their parameter. Show its
// human-readable label once, including when the original uses underscores.
fn message(name: &str, label: &str, error: &str, summary: bool) -> String {
    if let Some(tail) = error.strip_prefix(name).and_then(|s| s.strip_prefix(' ')) {
        format!("{label} {tail}")
    } else if summary {
        format!("{label}: {error}")
    } else {
        error.to_owned()
    }
}

fn page_start(heading: &str, status: &str) -> String {
    let css = include_str!("form.css");
    let title = Escape(heading);
    format!(
        r#"<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{status}{title}</title><style>{css}</style></head>
<body class="hug"><main><header><h1>{title}</h1>"#
    )
}

// Escaping an HTML attribute doesn't constrain the destination of a URL.
// Never post data or offer recovery through an off-site action.
fn local_path(action: &str) -> bool {
    action.starts_with('/')
        && !action.starts_with("//")
        && !action.contains('\\')
        && !action.chars().any(char::is_control)
}

/// Render a safe way to start over after session validation fails.
pub fn expired(action: &str) -> String {
    recovery(action, "Form expired or invalid", "Nothing was submitted.")
}

/// Never reveal a protected title, field, draft or account to a denied visitor.
pub fn access_required(action: &str) -> String {
    recovery(
        action,
        "Access required",
        "Check that you’re signed in to the right account or ask the site owner for access.",
    )
}

/// A GET may follow a successful write. Do not invite another submission
/// or reveal anything about the requested page or active sessions.
pub fn page_unavailable() -> String {
    recovery(
        "",
        "Temporarily unavailable",
        "Try opening this page later. If you submitted a change, check the outcome before submitting again.",
    )
}

fn recovery(action: &str, heading: &str, message: &str) -> String {
    let mut html = page_start(heading, "");
    write!(html, "<p>{}</p></header>", Escape(message)).unwrap();
    if local_path(action) {
        write!(
            html,
            r#"<a class="recover" href="{}">Open a fresh form</a>"#,
            Escape(action)
        )
        .unwrap();
    }
    html.push_str("</main></body></html>");
    html
}

/// A page may deny access before an action or while reading after a write.
/// Keep the outcome unknown and never include the protected page's URL or data.
pub fn page_access_required() -> String {
    let mut html = page_start("Access required", "");
    html.push_str(
        r#"<p>Check that you’re signed in to the right account or ask the site owner for access.</p>
<p>If you submitted a change, check the outcome before submitting again.</p></header>
<a class="recover" href="">Open this page again</a></main></body></html>"#,
    );
    html
}

/// The submitted placement no longer matches. A link requests a fresh
/// document without echoing the old account, request path, fields or values.
pub fn page_changed() -> String {
    let mut html = page_start("Form out of date", "");
    html.push_str(
        r#"<p>This form no longer matches the current page or account. Check the details on the new page before submitting.</p></header>
<a class="recover" href="">Open this page again</a></main></body></html>"#,
    );
    html
}

/// A same-document GET keeps the page query without reflecting any
/// untrusted inputs into the response or replaying the rejected POST.
pub fn form_too_large(limit: usize) -> String {
    let mut html = page_start("Form too large", "");
    write!(
        html,
        r#"<p>The encoded form exceeds {limit} bytes. The action did not run.</p>
<p>Try again with less text, a smaller image, or a smaller file.</p></header>
<a class="recover" href="">Open a fresh form</a></main></body></html>"#
    )
    .unwrap();
    html
}

/// Render a standalone UI served at the root.
pub fn form(plan: &Plan, state: &FormState<'_>) -> String {
    form_at(plan, state, "/")
}

/// Render a form for a registered root-relative UI route.
pub fn form_at(plan: &Plan, state: &FormState<'_>, action: &str) -> String {
    presented_form(plan, state, action, &Presentation::default(), None)
}

pub fn presented_form(
    plan: &Plan,
    state: &FormState<'_>,
    action: &str,
    presentation: &Presentation,
    focus_nonce: Option<&str>,
) -> String {
    if !local_path(action) {
        return expired(action);
    }
    standalone(plan, state, Some(action), presentation, focus_nonce, None)
}

/// Local, synthetic inspection. Inputs have no form owner, so even pressing
/// Enter cannot submit values or navigate to a handler.
pub fn preview_form(plan: &Plan, values: &hug_core::Inputs, presentation: &Presentation) -> String {
    reviewed_preview(plan, values, presentation, None)
}

fn reviewed_preview(
    plan: &Plan,
    values: &hug_core::Inputs,
    presentation: &Presentation,
    review: Option<&str>,
) -> String {
    let state = FormState {
        token: "",
        values,
        edit: None,
        errors: &BTreeMap::new(),
        codes: &BTreeMap::new(),
        result: None,
    };
    standalone(plan, &state, None, presentation, None, review)
}

fn has_file(plan: &Plan) -> bool {
    plan.fields
        .iter()
        .any(|f| matches!(f.kind, Kind::File { .. }))
}

fn standalone(
    plan: &Plan,
    state: &FormState<'_>,
    action: Option<&str>,
    presentation: &Presentation,
    focus_nonce: Option<&str>,
    review: Option<&str>,
) -> String {
    let heading = humanize(&plan.name);
    let title = Escape(presentation.button.as_deref().unwrap_or(&heading));
    let (status, result) = match action {
        None => ("Preview · ", Some("Example result")),
        Some(_) if state.errors.is_empty() && state.result.is_some() => ("Result · ", state.result),
        Some(_) => ("", None),
    };
    let mut html = page_start(presentation.title.as_deref().unwrap_or(&heading), status);
    let description = plan
        .doc
        .trim()
        .lines()
        .take_while(|line| !line.trim().is_empty() && !line.trim_start().starts_with(">>>"))
        .map(str::trim)
        .collect::<Vec<_>>()
        .join(" ");
    if !description.is_empty() {
        write!(html, "<p>{}</p>", Escape(&description)).unwrap();
    }
    if let Some(text) = review {
        write!(
            html,
            "<details><summary>Python and Hug signatures</summary><pre>{}</pre></details>",
            Escape(text)
        )
        .unwrap();
    }
    html.push_str("</header>");
    if let Some(value) = result {
        // Keep the answer above long forms without changing keyboard focus.
        // A full navigation can announce its title before any live region.
        html.push_str(
            r#"<section class="result" aria-labelledby="hug-result-title" aria-live="polite">"#,
        );
        result_content(&mut html, presentation, "hug", value);
        html.push_str("</section>");
    }
    if let Some(action) = action {
        let encoding = if has_file(plan) {
            r#" enctype="multipart/form-data""#
        } else {
            ""
        };
        write!(
            html,
            r#"<form method="post" action="{}"{encoding} novalidate>
<input type="hidden" name="_hug_csrf" value="{}">"#,
            Escape(action),
            Escape(state.token)
        )
        .unwrap();
        fields(&mut html, plan, state, "hug", None, presentation);
        write!(html, r#"<button type="submit">{title}</button></form>"#).unwrap();
        // Preserve first Tab for the primary field or a scrollable result.
        if !presentation.examples.is_empty() {
            html.push_str("<details><summary>Examples</summary><p>Open a filled form in a new tab. Nothing runs until you submit.</p><ul>");
            for (index, example) in presentation.examples.iter().enumerate() {
                let number = index + 1;
                let fallback = format!("Example {number}");
                write!(html,r#"<li><a href="?example={number}" target="_blank" rel="noopener noreferrer">{}</a></li>"#, Escape(example.name.as_deref().unwrap_or(&fallback))).unwrap();
            }
            html.push_str("</ul></details>");
        }
    } else {
        html.push_str(r#"<div class="preview-fields">"#);
        render_fields(&mut html, plan, state, "hug", None, presentation, true);
        write!(
            html,
            r#"<button type="button" disabled>{title}</button></div>"#
        )
        .unwrap();
    }
    html.push_str("</main>");
    if action.is_none() {
        html.push_str(r#"<footer class="preview-notice"><strong>Preview only.</strong> No application code runs. Inputs stay on this page.</footer>"#);
    } else if let Some(nonce) = focus_nonce {
        write!(
            html,
            r#"<script nonce="{}">{}</script>"#,
            Escape(nonce),
            include_str!("error-focus.js")
        )
        .unwrap();
    }
    html.push_str("</body></html>");
    html
}

// Consecutive leaves share every fieldset up to their common parent.
// Compare whole segments so "parcel.to" never contains "parcel.total".
fn change_groups(html: &mut String, previous: &str, next: &str) {
    if previous == next {
        return;
    }
    let old = previous.split_terminator('.');
    let new = next.split_terminator('.');
    let shared = old
        .clone()
        .zip(new.clone())
        .take_while(|(a, b)| a == b)
        .count();
    for _ in old.skip(shared) {
        html.push_str("</fieldset>");
    }
    for group in new.skip(shared) {
        write!(
            html,
            r#"<fieldset class="record"><legend>{}</legend>"#,
            Escape(&humanize(group))
        )
        .unwrap();
    }
}

fn fields(
    html: &mut String,
    plan: &Plan,
    state: &FormState<'_>,
    prefix: &str,
    focus: Option<&str>,
    presentation: &Presentation,
) {
    render_fields(html, plan, state, prefix, focus, presentation, false);
}

fn render_fields<'a>(
    html: &mut String,
    plan: &'a Plan,
    state: &FormState<'_>,
    prefix: &str,
    focus: Option<&str>,
    presentation: &Presentation,
    preview: bool,
) {
    if !preview && plan.fields.iter().any(|f| f.kind.repeated()) {
        html.push_str(r#"<button type="submit" hidden>Submit</button>"#);
    }
    if !state.errors.is_empty() {
        let heading = if state.codes.get("") == Some(&"busy") {
            "Temporarily unavailable"
        } else {
            "Check your submission"
        };
        write!(html, r#"<section id="{prefix}-errors" class="errors" aria-labelledby="{prefix}-error-title" tabindex="-1" autofocus><h2 id="{prefix}-error-title">{heading}</h2><ul>"#).unwrap();
        for (name, error) in state.errors {
            if plan.fields.iter().any(|field| field.name == *name) {
                write!(
                    html,
                    r##"<li><a href="#{prefix}-field-{}">{}</a></li>"##,
                    Escape(name),
                    Escape(&message(
                        name,
                        &presentation.summary_label(name),
                        error,
                        true
                    ))
                )
                .unwrap();
            } else if let Some((root, _)) = name.split_once('[').filter(|(root, _)| {
                plan.fields
                    .iter()
                    .any(|f| f.name == *root && matches!(f.kind, Kind::Records(_)))
            }) {
                write!(
                    html,
                    r##"<li><a href="#{prefix}-field-{}">{} — {}</a></li>"##,
                    Escape(root),
                    Escape(name),
                    Escape(error)
                )
                .unwrap();
            } else {
                write!(html, "<li>{}</li>", Escape(error)).unwrap();
            }
        }
        html.push_str("</ul>");
        if has_file(plan) {
            html.push_str("<p>Select the file again before submitting.</p>");
        }
        html.push_str("</section>");
    }
    let mut previous = "";
    let mut draw = |html: &mut String, field: &'a Field| {
        let parent = field.name.rsplit_once('.').map_or("", |(path, _)| path);
        change_groups(html, previous, parent);
        previous = parent;
        control(
            html,
            field,
            state,
            prefix,
            focus == Some(&field.name),
            presentation,
            preview,
        )
    };
    if let Some(order) = &presentation.order {
        // A malformed order must never remove a required input.
        let mut ordered: Vec<_> = plan.fields.iter().collect();
        ordered.sort_by_key(|field| order.iter().position(|name| name == &field.name));
        for field in ordered {
            draw(html, field);
        }
    } else {
        for field in &plan.fields {
            draw(html, field);
        }
    }
    change_groups(html, previous, "");
}

fn field_value<'a>(field: &'a Field, state: &'a FormState<'_>) -> Cow<'a, str> {
    if let Some(value) = state.values.get(&field.name).and_then(Value::as_str) {
        return Cow::Borrowed(value);
    }
    // Unchecked boxes are absent from POST, even when the default was true.
    // Never replace a missing submitted value with its initial default.
    if !state.errors.is_empty() || state.result.is_some() || state.edit.is_some() {
        return Cow::Borrowed("");
    }
    match &field.default {
        Some(Value::String(s)) => Cow::Borrowed(s),
        None | Some(Value::Null) => Cow::Borrowed(""),
        Some(value) => Cow::Owned(value.to_string()),
    }
}

fn control(
    html: &mut String,
    field: &Field,
    state: &FormState<'_>,
    prefix: &str,
    focus: bool,
    presentation: &Presentation,
    preview: bool,
) {
    let name = Escape(&field.name);
    let id = format!("{prefix}-field-{name}");
    let label = presentation.label(&field.name);
    let hint = presentation
        .fields
        .get(&field.name)
        .and_then(|c| c.hint.as_deref())
        .or_else(|| {
            (state.codes.get(&field.name) == Some(&"invalid_float"))
                .then_some("Use a decimal point, for example 1.25.")
        });
    let with_rule;
    let hint = if let Kind::Records(item) = &field.kind {
        let keys = item
            .fields
            .iter()
            .map(|f| {
                if f.default.is_none() {
                    format!("{} (required)", f.name)
                } else {
                    f.name.clone()
                }
            })
            .collect::<Vec<_>>()
            .join(", ");
        with_rule = format!(
            "{}Enter a JSON array with up to {} objects. Use [] for no rows. Fields: {keys}.",
            hint.map(|h| format!("{h} ")).unwrap_or_default(),
            hug_core::MAX_ROWS
        );
        Some(with_rule.as_str())
    } else if let Kind::Bounded(rule) = &field.kind {
        with_rule = format!(
            "{}Must be {}.",
            hint.map(|h| format!("{h} ")).unwrap_or_default(),
            rule.requirement()
        );
        Some(with_rule.as_str())
    } else {
        hint
    };
    let file = matches!(field.kind, Kind::File { .. });
    let value = if file {
        Cow::Borrowed("")
    } else {
        field_value(field, state)
    };
    let row_error = if matches!(field.kind, Kind::Records(_)) {
        let prefix = format!("{}[", field.name);
        state
            .errors
            .iter()
            .find(|(k, _)| k.starts_with(&prefix))
            .map(|(k, v)| format!("{k} — {v}"))
    } else {
        None
    };
    let error = state.errors.get(&field.name).or(row_error.as_ref());
    let mut feedback = String::new();
    if error.is_some() {
        if let Some(code) = state.codes.get(&field.name) {
            write!(feedback, r#" data-code="{}""#, Escape(code)).unwrap();
        }
        feedback.push_str(r#" aria-invalid="true""#);
    }
    if error.is_some() || hint.is_some() || file {
        let mut ids = Vec::new();
        if error.is_some() {
            ids.push(format!("{id}-error"));
        }
        if file {
            ids.push(format!("{id}-file-info"));
        }
        if hint.is_some() {
            ids.push(format!("{id}-hint"));
        }
        write!(feedback, r#" aria-describedby="{}""#, ids.join(" ")).unwrap();
    }

    let mut attrs = if file && preview {
        format!(r#"id="{id}" disabled"#)
    } else {
        format!(r#"id="{id}" name="{name}""#)
    };
    if focus && state.errors.is_empty() {
        attrs.push_str(" autofocus");
    }
    attrs.push_str(&feedback);
    html.push_str("<div>");
    if field.kind.repeated() {
        let initial = [Value::String(String::new())];
        let items = state
            .values
            .get(&field.name)
            .and_then(Value::as_array)
            .map(Vec::as_slice)
            .unwrap_or(&initial);
        write!(
            html,
            r#"<fieldset class="items"><legend>{}</legend>"#,
            Escape(&label)
        )
        .unwrap();
        if !preview {
            write!(
                html,
                r#"<input type="hidden" name="_hug_list.{name}" value="true">"#
            )
            .unwrap();
        }
        let edit_button = if preview {
            r#"type="button" disabled"#
        } else {
            r#"type="submit" name="_hug_edit" formnovalidate"#
        };
        let edited = state
            .edit
            .filter(|(key, _)| key == &field.name)
            .map(|(_, i)| *i);
        for (i, item) in items.iter().enumerate() {
            let item_id = if i == 0 {
                id.clone()
            } else {
                format!("{id}-{i}")
            };
            let autofocus = if edited == Some(i) || (focus && i == 0 && state.errors.is_empty()) {
                " autofocus"
            } else {
                ""
            };
            write!(html,r#"<label for="{item_id}">{} {}</label><div class="item"><input id="{item_id}" name="{name}" type="text" value="{}"{autofocus}{feedback}><button {edit_button} value="remove:{name}:{i}" aria-label="Remove {} {}">Remove</button></div>"#,Escape(&label),i+1,Escape(item.as_str().unwrap_or_default()),Escape(&label),i+1).unwrap();
        }
        if items.len() < hug_core::MAX_ITEMS {
            // An empty collection has no text box. Make Add the target of the
            // summary link, including when the list is a nested record field.
            let target = if items.is_empty() {
                format!(r#" id="{id}"{feedback}"#)
            } else {
                String::new()
            };
            let autofocus =
                if items.is_empty() && (edited.is_some() || focus && state.errors.is_empty()) {
                    " autofocus"
                } else {
                    ""
                };
            write!(
                html,
                r#"<button {edit_button} value="add:{name}"{target}{autofocus}>Add {}</button>"#,
                Escape(&label)
            )
            .unwrap();
        }
        write!(
            html,
            "<small>Up to {} items</small></fieldset>",
            hug_core::MAX_ITEMS
        )
        .unwrap();
    } else if field.kind == Kind::Boolean && field.default.is_some() {
        let checked = if value == "true" { " checked" } else { "" };
        write!(html, r#"<label class="check" for="{id}"><input type="checkbox" {attrs} value="true"{checked}>{}</label>"#, Escape(&label)).unwrap();
    } else {
        write!(html, r#"<label for="{id}">{}"#, Escape(&label)).unwrap();
        if field.default.is_none() {
            // Forms use novalidate and report field errors explicitly. Native
            // required marks blank controls invalid in Firefox's accessibility
            // tree even before editing and immediately after a successful reset.
            attrs.push_str(r#" aria-required="true""#);
            html.push_str(r#" <small aria-hidden="true">(required)</small>"#);
        }
        html.push_str("</label>");
        let rows = presentation.fields.get(&field.name).and_then(|c| c.rows);
        let control = match (field.kind.base(), rows) {
            (Kind::Records(_), _) => &Kind::TextArea(6),
            (Kind::Text, Some(n)) => &Kind::TextArea(n),
            (Kind::NonEmpty, Some(n)) => &Kind::NonEmptyTextArea(n),
            (kind, _) => kind,
        };
        match control {
            Kind::File { max_bytes, accept } => {
                if let Some(mime) = accept {
                    write!(attrs, r#" accept="{}""#, Escape(mime)).unwrap();
                }
                write!(html, r#"<input type="file" {attrs}><small id="{id}-file-info">Up to {max_bytes} bytes."#).unwrap();
                if let Some(mime) = accept {
                    write!(html, " The picker suggests {}.", Escape(mime)).unwrap();
                }
                if preview {
                    html.push_str(" File selection is disabled in this preview.");
                } else {
                    html.push_str(" Submitting sends the entire file, including embedded metadata, and its filename. The server ignores the filename.");
                }
                html.push_str("</small> ");
            }
            Kind::TextArea(rows) | Kind::NonEmptyTextArea(rows) => {
                if matches!(control, Kind::NonEmptyTextArea(_)) {
                    attrs.push_str(r#" data-check="nonempty""#);
                }
                // HTML discards the first newline immediately inside a textarea.
                write!(
                    html,
                    r#"<textarea rows="{rows}" {attrs}>
{}</textarea>"#,
                    Escape(&value)
                )
                .unwrap();
            }
            Kind::Boolean | Kind::Choices(_) => {
                write!(html, "<select {attrs}>").unwrap();
                // Browsers select the first enabled option by default. A
                // required field needs an explicit choice, especially Yes/No.
                let choices = match control {
                    Kind::Choices(choices) => choices.as_slice(),
                    _ => &[],
                };
                let current = (!value.is_empty()
                    || state.values.contains_key(&field.name)
                    || field.default.as_ref().is_some_and(|d| !d.is_null()))
                .then_some(value.as_ref());
                if current.is_none() || field.default.is_none() || error.is_some() {
                    let selected = if current.is_none() || error.is_some() {
                        " selected"
                    } else {
                        ""
                    };
                    let prompt = choice_caption("Choose an option", choices);
                    write!(
                        html,
                        r#"<option value="" disabled{selected}>{prompt}</option>"#
                    )
                    .unwrap();
                }
                if let Kind::Choices(choices) = &field.kind {
                    for choice in choices {
                        option(html, choice, &choice_label(choice, choices), current);
                    }
                } else {
                    option(html, "true", "Yes", current);
                    option(html, "false", "No", current);
                }
                html.push_str("</select>");
            }
            kind => {
                // A number input can silently turn "1,25" into "125" before
                // the first submit. Hint the keyboard and bind the actual text.
                let input = match (kind, error) {
                    (Kind::Date, None) => r#"type="date""#,
                    (Kind::Time, None) => r#"type="time" step="0.001""#,
                    (Kind::DateTime, None) => r#"type="datetime-local" step="0.001""#,
                    (Kind::Email, _) => r#"type="email" autocomplete="email" data-check="email""#,
                    (Kind::NonEmpty, _) => r#"type="text" data-check="nonempty""#,
                    (Kind::Integer, _) => r#"type="text" inputmode="numeric""#,
                    (Kind::Float, _) => r#"type="text" inputmode="decimal""#,
                    _ => r#"type="text""#,
                };
                write!(
                    html,
                    r#"<input {input} {attrs} value="{}">"#,
                    Escape(&value)
                )
                .unwrap();
            }
        }
    }
    if field.nullable {
        let marker = format!("_hug_null.{}", field.name);
        let initial = state.errors.is_empty()
            && state.result.is_none()
            && state.edit.is_none()
            && !state.values.contains_key(&field.name);
        let null = state.values.get(&marker).is_some_and(|v| v == "true")
            || (initial && field.default == Some(Value::Null));
        let checked = if null { " checked" } else { "" };
        write!(html,r#"<label class="check" for="{id}-null"><input type="checkbox" id="{id}-null" name="{}" value="true"{checked}>Use null for {}</label>"#,Escape(&marker),Escape(&label)).unwrap();
    }
    if let Some(hint) = hint {
        write!(html, r#"<small id="{id}-hint">{}</small>"#, Escape(hint)).unwrap();
    }
    if let Some(error) = error {
        write!(
            html,
            r#"<p class="issue" id="{id}-error">{}</p>"#,
            Escape(&message(&field.name, &label, error, false))
        )
        .unwrap();
    }
    html.push_str("</div>");
}

// Match the desktop captions, including collisions after HTML collapses spaces.
fn choice_label<'a>(value: &'a str, choices: &[String]) -> Cow<'a, str> {
    if !value.trim().is_empty() {
        return Cow::Borrowed(value);
    }
    let base = match value {
        "" => "(empty)".to_owned(),
        " " => "(space)".to_owned(),
        _ if value.bytes().all(|b| b == b' ') => format!("({} spaces)", value.len()),
        _ => {
            let mut label = String::from("(");
            for ch in value.chars() {
                match ch {
                    '\t' => label.push_str("\\t"),
                    '\n' => label.push_str("\\n"),
                    '\r' => label.push_str("\\r"),
                    _ => write!(label, "\\u{:04x}", ch as u32).unwrap(),
                }
            }
            label.push(')');
            label
        }
    };
    Cow::Owned(choice_caption(&base, choices))
}

fn choice_caption(base: &str, choices: &[String]) -> String {
    let mut caption = base.to_owned();
    let mut number = 1;
    while choices
        .iter()
        .any(|choice| choice.split_whitespace().eq(caption.split_whitespace()))
    {
        number += 1;
        caption = format!("{base} {number}");
    }
    caption
}

fn option(html: &mut String, value: &str, text: &str, current: Option<&str>) {
    let selected = if Some(value) == current {
        " selected"
    } else {
        ""
    };
    write!(
        html,
        r#"<option value="{}"{selected}>{}</option>"#,
        Escape(value),
        Escape(text)
    )
    .unwrap();
}
