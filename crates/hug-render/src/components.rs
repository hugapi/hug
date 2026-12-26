//! Server-rendered components (HOPE 309–311). Only `body` arguments
//! accept previously rendered, trusted markup. All application data is text.

use super::{fields, humanize, local_path, Escape, FormState};
use hug_core::Plan;
use serde_json::Value;
use std::fmt::Write;

pub fn page(title: &str, action: &str, _token: &str, body: &str, nonce: &str) -> String {
    page_with_site(title, action, body, nonce, None)
}

pub fn page_with_site(
    title: &str,
    action: &str,
    body: &str,
    nonce: &str,
    site: Option<&super::PreparedSite>,
) -> String {
    document(title, action, body, nonce, site, true)
}

pub fn document(
    title: &str,
    action: &str,
    body: &str,
    nonce: &str,
    site: Option<&super::PreparedSite>,
    interactive: bool,
) -> String {
    if !local_path(action) {
        return super::expired(action);
    }
    let (theme, links) = site
        .map(|prepared| {
            let path = action.split('?').next().unwrap_or_default();
            (prepared.css.as_str(), prepared.site.links(path, false))
        })
        .unwrap_or_default();
    let title = Escape(title);
    let nonce = Escape(nonce);
    let forms = include_str!("form.css");
    let layout = include_str!("components.css");
    let adaptive = if body.starts_with(r#"<div class="hug-adaptive""#) {
        include_str!("adaptive.css")
    } else {
        ""
    };
    let sidebar = if body.starts_with(r#"<div class="hug-adaptive" data-layout="sidebar""#) {
        include_str!("adaptive.js")
    } else {
        ""
    };
    let enhance = concat!(
        include_str!("error-focus.js"),
        include_str!("components.js")
    );
    let mut html = format!(
        r#"<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style nonce="{nonce}">{forms}{layout}{adaptive}{theme}</style></head>
<body class="hug composed"><main>{links}
"#
    );
    if interactive {
        html.push_str(r#"<p class="announce" role="status"></p>"#);
    }
    html.push_str(body);
    html.push_str("</main>\n");
    if interactive {
        write!(
            html,
            r#"<script nonce="{nonce}">{enhance}{sidebar}</script>"#
        )
        .unwrap();
    }
    html.push_str("</body></html>");
    html
}

pub fn heading(text: &str) -> String {
    section_heading(text, 1)
}

pub fn section_heading(text: &str, level: u8) -> String {
    let level = level.clamp(1, 6);
    format!("<h{level}>{}</h{level}>", Escape(text))
}

pub fn text(value: &str) -> String {
    format!("<p>{}</p>", Escape(value))
}

pub fn image(path: &str, alt: &str) -> Option<String> {
    hug_core::route::image_path(path).then(|| {
        format!(
            r#"<img class="page-image" src="{}" alt="{}">"#,
            Escape(path),
            Escape(alt)
        )
    })
}

pub fn link(label: &str, path: &str) -> String {
    if !hug_core::route::parameters(path).is_ok_and(|names| names.is_empty()) {
        return text(label);
    }
    resolved_link(label, path)
}

/// A concrete address after route matching and path segment validation.
pub fn resolved_link(label: &str, path: &str) -> String {
    if !local_path(path) || path.contains(['?', '#', '{', '}']) {
        return text(label);
    }
    format!(
        r#"<a class="page-link" href="{}">{}</a>"#,
        Escape(path),
        Escape(label)
    )
}

pub fn group(kind: &str, body: &str) -> String {
    if matches!(kind, "grid" | "stack" | "sidebar") {
        return format!(
            r#"<div class="hug-adaptive" data-layout="{kind}"><h1 class="announce">Tools</h1><div class="column">{body}</div></div>"#
        );
    }
    let layout = if kind == "row" { "row" } else { "column" };
    format!(r#"<div class="{layout}">{body}</div>"#)
}

pub struct FormOptions<'a> {
    pub plan: &'a Plan,
    pub key: &'a str,
    pub button: Option<&'a str>,
    pub action: &'a str,
    pub focus: Option<&'a str>,
    pub success: bool,
    pub destructive: bool,
}

pub fn form(options: FormOptions<'_>, state: &FormState<'_>) -> String {
    form_with_settings(None, options, state)
}

pub fn form_with_settings(
    settings: Option<&super::Presentation>,
    options: FormOptions<'_>,
    state: &FormState<'_>,
) -> String {
    let defaults = super::Presentation::default();
    let presentation = settings.unwrap_or(&defaults);
    if !local_path(options.action) {
        return text("This form is unavailable.");
    }
    let label = humanize(&options.plan.name);
    let button = Escape(
        options
            .button
            .or(presentation.button.as_deref())
            .unwrap_or(&label),
    );
    let action = Escape(options.action);
    let key = Escape(options.key);
    let token = Escape(state.token);
    let success = options.success && state.errors.is_empty();
    let mut html = format!(
        r#"<form data-hug-form="{key}" method="post" action="{action}" aria-label="{button}" novalidate>
<input type="hidden" name="_hug_csrf" value="{token}">
<input type="hidden" name="_hug_form" value="{key}">"#
    );
    if settings.is_some() {
        html.push_str(&section_heading(
            presentation.title.as_deref().unwrap_or(&label),
            2,
        ));
        if let Some(summary) = options.plan.doc.lines().next() {
            html.push_str(&text(summary));
        }
    }
    // A key may contain separators. Encode it once to preserve uniqueness in
    // every label, error link and aria-describedby target.
    let mut prefix = String::from("hug");
    for byte in options.key.as_bytes() {
        write!(prefix, "{byte:02x}").unwrap();
    }
    if success {
        html.push_str(r#"<div class="result" data-success role="status">"#);
        if let Some(result) = state.result {
            if settings.is_some() {
                super::result_content(&mut html, presentation, &prefix, result);
            } else {
                write!(
                    html,
                    "<h2>Result</h2><pre>{}{}</pre>",
                    super::preamble(result),
                    Escape(result)
                )
                .unwrap();
            }
        } else {
            html.push_str("Saved.");
        }
        html.push_str("</div>");
    }
    let focus = if success { options.focus } else { None };
    let submitted = FormState {
        result: if success { Some("") } else { state.result },
        ..*state
    };
    fields(
        &mut html,
        options.plan,
        &submitted,
        &prefix,
        focus,
        presentation,
    );
    html.push_str(r#"<p class="feedback" role="status"></p>"#);
    if options.destructive {
        // Keep the warning separate from the button name for voice control.
        write!(
            html,
            r#"<div class="destructive">
<p id="{prefix}-warning">Destructive action</p>
<button type="submit" aria-describedby="{prefix}-warning">{button}</button></div>"#
        )
        .unwrap();
    } else {
        write!(html, r#"<button type="submit">{button}</button>"#).unwrap();
    }
    html.push_str("</form>");
    html
}

pub struct TableOptions<'a> {
    pub key: &'a str,
    pub columns: &'a [String],
    pub rows: &'a [Value],
    pub next_url: Option<&'a str>,
    pub newest_url: &'a str,
    pub refresh_url: &'a str,
    pub refresh_every: Option<u32>,
    pub failed: bool,
    pub refresh_on: Option<&'a str>,
    pub invalidate_on: Option<&'a str>,
}

fn navigation(html: &mut String, which: &str, url: &str, label: &str) {
    if local_path(url) {
        write!(
            html,
            r#"<a data-page="{which}" href="{}">{label}</a>"#,
            Escape(url)
        )
        .unwrap();
    }
}

pub struct TableFilter {
    pub name: String,
    pub choices: Vec<String>,
    pub value: String,
}

pub fn table(options: TableOptions<'_>) -> String {
    table_with_filters(options, &[], &[])
}

pub fn table_with_filters(
    options: TableOptions<'_>,
    filters: &[TableFilter],
    query: &[(String, String)],
) -> String {
    let title = humanize(options.key);
    let name = Escape(&title);
    let mut html = format!(
        r#"<section class="reader" data-hug-table="{}" aria-label="{name}""#,
        Escape(options.key)
    );
    let failed = options.failed
        || options.columns.iter().any(|col| {
            col.starts_with('_') || options.rows.iter().any(|row| row.get(col).is_none())
        });
    if !failed {
        write!(
            html,
            r#" data-hug-columns="{}""#,
            Escape(&options.columns.join(" "))
        )
        .unwrap();
    }
    if let Some(seconds) = options.refresh_every.filter(|s| *s > 0) {
        write!(html, r#" data-seconds="{seconds}""#).unwrap();
    }
    for (attr, key) in [
        ("refresh-on", options.refresh_on),
        ("invalidate-on", options.invalidate_on),
    ] {
        if let Some(key) = key {
            write!(html, r#" data-{attr}="{}""#, Escape(key)).unwrap();
        }
    }
    write!(
        html,
        r#"><h2>{name}</h2><p class="feedback" role="status"></p>"#
    )
    .unwrap();
    if !filters.is_empty() && local_path(options.refresh_url) {
        render_filters(&mut html, &options, &title, filters, query);
    }
    if failed {
        html.push_str(r#"<p class="issue" data-failed>Could not load this table.</p>"#);
    } else if options.rows.is_empty() {
        html.push_str("<p>No entries yet.</p>");
    } else {
        write!(html,r#"<div class="scroll" tabindex="0" role="region" aria-label="{name} rows"><table><thead><tr>"#).unwrap();
        for column in options.columns {
            write!(
                html,
                r#"<th scope="col">{}</th>"#,
                Escape(&humanize(column))
            )
            .unwrap();
        }
        html.push_str("</tr></thead><tbody>");
        for row in options.rows {
            html.push_str("<tr>");
            for column in options.columns {
                let value = &row[column];
                let cell = match value {
                    Value::String(s) => s.as_str(),
                    Value::Null => "",
                    _ => &value.to_string(),
                };
                write!(html, "<td>{}</td>", Escape(cell)).unwrap();
            }
            html.push_str("</tr>");
        }
        html.push_str("</tbody></table></div>");
    }
    write!(html, r#"<nav aria-label="{name} pages">"#).unwrap();
    navigation(
        &mut html,
        "refresh",
        options.refresh_url,
        if failed { "Retry" } else { "Refresh" },
    );
    if options.refresh_url != options.newest_url {
        navigation(&mut html, "newest", options.newest_url, "Newest");
    }
    if let Some(next) = options.next_url {
        navigation(&mut html, "older", next, "Older");
    }
    if options.refresh_every.is_some_and(|seconds| seconds > 0) && local_path(options.refresh_url) {
        // A full navigation discards unsent form values. Offer a GET in a
        // separate tab without sending a draft to the server or local storage.
        write!(html, r#"<noscript><a href="{}" target="_blank" rel="noopener noreferrer">Check updates in a new tab</a></noscript>"#, Escape(options.refresh_url)).unwrap();
    }
    html.push_str("</nav></section>");
    html
}

fn render_filters(
    html: &mut String,
    options: &TableOptions<'_>,
    title: &str,
    filters: &[TableFilter],
    query: &[(String, String)],
) {
    let path = options.refresh_url.split('?').next().unwrap_or_default();
    write!(
        html,
        r#"<form class="filters" method="get" action="{}" aria-label="Filter {}">"#,
        Escape(path),
        Escape(title)
    )
    .unwrap();

    // A native GET replaces the query. Carry only explicit page arguments
    // and sibling state, including repeated values, in the original order.
    let cursor = format!("cursor.{}", options.key);
    let prefix = format!("filter.{}.", options.key);
    for (key, value) in query {
        if key == &cursor
            || key
                .strip_prefix(&prefix)
                .is_some_and(|name| filters.iter().any(|field| field.name == name))
        {
            continue;
        }
        write!(
            html,
            r#"<input type="hidden" name="{}" value="{}">"#,
            Escape(key),
            Escape(value)
        )
        .unwrap();
    }
    for field in filters {
        write!(
            html,
            r#"<label>{}<select name="{}{}">"#,
            Escape(&humanize(&field.name)),
            Escape(&prefix),
            Escape(&field.name)
        )
        .unwrap();
        for choice in &field.choices {
            let selected = if choice == &field.value {
                " selected"
            } else {
                ""
            };
            let text = Escape(choice);
            write!(html, r#"<option value="{text}"{selected}>{text}</option>"#).unwrap();
        }
        html.push_str("</select></label>");
    }
    html.push_str(r#"<button type="submit">Apply</button></form>"#);
}
