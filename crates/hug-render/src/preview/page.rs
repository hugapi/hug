//! Static page previews. Only render known display properties, never a live
//! form, action URL, event binding, default, or snippet of arbitrary source.
use crate::{components, humanize, Escape};
use hug_source::{LayoutNode, PageLayout};
use std::fmt::Write;

const STYLE: &str = r#"
.composed .sketch { display: grid; gap: 1rem; margin-top: 1.5rem; }
.sketch h1 { margin-top: 0; }
.outline { padding: clamp(.875rem, 3vw, 1.5rem); border: 1px solid #c6dcd4; border-radius: .875rem; }
.outline .kind { color: var(--hug-accent); font-size: .8rem; font-weight: 700;
  letter-spacing: .09em; text-transform: uppercase; margin-bottom: .35rem; }
.outline ul { display: grid; gap: .875rem; list-style: none; padding: 0; margin-top: 1rem; }
.outline li { font-weight: 600; }
.outline .inputs li::after { content: ""; display: block; margin-top: .35rem; height: 2.25rem;
  border: 1px dashed #96b2a9; border-radius: .5rem; background: #f7faf9; }
.outline .columns { grid-template-columns: repeat(auto-fit, minmax(min(100%, 8rem), 1fr));
  background: #eef6f2; padding: .875rem; border-radius: .5rem; }
.outline .detail { margin-top: .75rem; font-size: .9375rem; color: var(--hug-muted); }
.outline.unknown { border-style: dashed; background: #f7faf9; }
"#;

fn property<'a>(node: &'a LayoutNode, key: &str) -> Option<&'a str> {
    node.properties.get(key).map(|p| p.value.as_str())
}

fn placeholder(node: &LayoutNode) -> String {
    let form = node.kind == "form";
    let (kind, class) = if form {
        ("Form", "inputs")
    } else {
        ("Table", "columns")
    };
    let target = humanize(node.target.as_deref().unwrap_or(kind));
    let title = if form {
        property(node, "button").unwrap_or(&target)
    } else {
        &target
    };
    let mut html = format!(
        r#"<section class="outline"><p class="kind">{kind}</p><h2>{}</h2>"#,
        Escape(title)
    );
    let mut labels = String::new();
    for name in &node.fields {
        if name
            .split('.')
            .any(|part| part.trim().is_empty() || part.starts_with('_'))
        {
            continue;
        }
        write!(labels, "<li>{}</li>", Escape(&humanize(name))).unwrap();
    }
    if !labels.is_empty() {
        write!(html, r#"<ul class="{class}">{labels}</ul>"#).unwrap();
    } else if form {
        html.push_str(r#"<p class="detail">No public inputs shown.</p>"#);
    }
    if !form {
        html.push_str(r#"<p class="detail">No live rows."#);
        if let Some(size) = property(node, "page_size") {
            write!(html, " Page size {}", Escape(size)).unwrap();
        }
        html.push_str("</p>");
    }
    html.push_str("</section>");
    html
}

fn render(node: &LayoutNode, path: &str, has_title: &mut bool) -> String {
    let mut html = match node.kind.as_str() {
        "row" | "column" => {
            let body: String = node.children.iter().enumerate().map(|(i, child)| render(child, &format!("{path}.{i}"), has_title)).collect();
            components::group(&node.kind, &body)
        }
        "text" => components::text(property(node, "text").unwrap_or_default()),
        "heading" => {
            let level = property(node, "level").and_then(|s| s.parse().ok()).unwrap_or(1);
            *has_title |= level == 1;
            components::section_heading(property(node, "text").unwrap_or_default(), level)
        }
        "form" | "table" => placeholder(node),
        _ => r#"<div class="outline unknown"><strong>Read-only section</strong><p class="detail">This part cannot be previewed from source.</p></div>"#.into(),
    };
    // Each helper emits one element with a fixed opening tag. Attach the
    // structural address directly so rows retain their native flex children.
    if let Some(end) = html.find('>') {
        html.insert_str(end, &format!(r#" data-hug-node="{path}""#));
    }
    html
}

/// A standalone document that works from disk with all network access disabled.
pub fn page(layout: &PageLayout) -> String {
    let name = humanize(&layout.name);
    let mut has_title = false;
    let body = render(&layout.root, "0", &mut has_title);
    let fallback = if has_title {
        String::new()
    } else {
        components::heading(&name)
    };
    let forms = include_str!("../form.css");
    let components = include_str!("../components.css");
    let illustration = include_str!("../masthead.svg");
    format!(
        r#"<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Preview · {} · hug</title>
<style>{forms}{components}{STYLE}</style></head>
<body class="hug composed"><main><header>{illustration}
<p class="preview-notice"><strong>Preview only.</strong> Read-only layout. No application code runs.</p>
</header><div class="sketch">{fallback}{body}</div></main></body></html>"#,
        Escape(&name)
    )
}
