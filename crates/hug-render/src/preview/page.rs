//! Static page previews. Only render known display properties, never a live
//! form, action URL, event binding, default, or snippet of arbitrary source.
use crate::{components, humanize, Escape};
use hug_source::{LayoutNode, PageLayout, Section};
use std::collections::BTreeMap;
use std::fmt::Write;

const STYLE: &str = r#"
.composed .sketch { display: grid; gap: 1rem; }
.outline { padding: clamp(.875rem, 3vw, 1.5rem); border: 1px solid #c6d8e9; border-radius: .875rem; }
.outline .kind { color: var(--hug-accent); font-size: .8rem; font-weight: 700;
  letter-spacing: .09em; text-transform: uppercase; margin-bottom: .35rem; }
.outline ul { display: grid; gap: .875rem; list-style: none; padding: 0; margin-top: 1rem; }
.outline li { font-weight: 600; }
.outline .inputs li::after { content: ""; display: block; margin-top: .35rem; height: 2.25rem;
  border: 1px dashed #91adc9; border-radius: .5rem; background: #f6faff; }
.outline .columns { grid-template-columns: repeat(auto-fit, minmax(min(100%, 8rem), 1fr));
  background: #eff6fd; padding: .875rem; border-radius: .5rem; }
.outline .detail { margin-top: .75rem; font-size: .9375rem; color: var(--hug-muted); }
.outline.unknown { border-style: dashed; background: #f6faff; }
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

type Sections<'a> = BTreeMap<usize, &'a Section>;

fn render<'a>(
    node: &'a LayoutNode,
    path: &str,
    title: &mut Option<&'a str>,
    sections: &Sections<'a>,
    remaining: &mut usize,
) -> Result<String, String> {
    let section = if path.is_empty() {
        None
    } else {
        sections.get(&node.span.start)
    };
    let node = section.map_or(node, |s| &s.root);
    let mut html = match node.kind.as_str() {
        "row" | "column" => {
            let mut body=String::new();
            for (i, child) in node.children.iter().enumerate() {
                // Section descendants belong to the helper definition, never
                // to editable child paths in the referencing page.
                let next = if section.is_some() || path.is_empty() {
                    String::new()
                } else {
                    format!("{path}.{i}")
                };
                body.push_str(&render(child, &next, title, sections, remaining)?);
            }
            components::group(&node.kind, &body)
        }
        "text" => components::text(property(node, "text").unwrap_or_default()),
        "heading" => {
            let level = property(node, "level").and_then(|s| s.parse().ok()).unwrap_or(1);
            if level == 1 && title.is_none() {
                *title = property(node, "text").filter(|s| !s.trim().is_empty());
            }
            components::section_heading(property(node, "text").unwrap_or_default(), level)
        }
        "form" | "table" => placeholder(node),
        _ => r#"<div class="outline unknown"><strong>Read-only section</strong><p class="detail">This part cannot be previewed from source.</p></div>"#.into(),
    };
    // Each helper emits one element with a fixed opening tag. Attach the
    // structural address directly so rows retain their native flex children.
    if path.is_empty() {
        return Ok(html);
    }
    if let Some(end) = html.find('>') {
        if let Some(section) = section {
            html.insert_str(
                end,
                &format!(r#" data-hug-section="{}""#, Escape(&section.name)),
            );
        }
        html.insert_str(end, &format!(r#" data-hug-node="{path}""#));
    }
    if section.is_some() {
        *remaining = remaining
            .checked_sub(html.len())
            .ok_or("The expanded sections exceed 16 MiB. Preview a smaller page.")?;
    }
    Ok(html)
}

/// A standalone document that works from disk with all network access disabled.
pub fn page(layout: &PageLayout) -> String {
    page_with_site(layout, &crate::Site::default()).expect("valid empty site")
}

pub fn page_with_site(layout: &PageLayout, site: &crate::Site) -> Result<String, String> {
    page_with_sections(layout, site, &[])
}

/// Select the page and all its section definitions from one catalog.
/// A guarded preview requires an explicit match to the projected provider.
pub fn page_from_catalog(
    catalog: &hug_source::SectionCatalog,
    site: &crate::Site,
    page: &str,
    actor: Option<&hug_source::ActorReference>,
) -> Result<String, String> {
    let guarded = catalog.guarded.iter().find(|item| item.layout.name == page);
    let layout = match (guarded, actor) {
        (Some(item), Some(provider))
            if item.actor.name == provider.name && item.actor.path == provider.path =>
        {
            &item.layout
        }
        (None, None) => catalog
            .pages
            .iter()
            .find(|layout| layout.name == page)
            .ok_or("Choose a page in this catalog.")?,
        _ => return Err("Match the current page provider before previewing this layout.".into()),
    };
    page_with_sections(layout, site, &catalog.sections)
}

/// Preview only verified call sites from the same workspace snapshot.
pub fn page_with_sections(
    layout: &PageLayout,
    site: &crate::Site,
    sections: &[Section],
) -> Result<String, String> {
    site.validate()?;
    let mut uses = Sections::new();
    let mut remaining = 16usize * 1024 * 1024;
    for section in sections {
        for usage in section.uses.iter().filter(|u| u.page == layout.name) {
            let stale = "Reinspect the page and its shared sections together.";
            let mut node = &layout.root;
            for &index in &usage.path {
                node = node.children.get(index).ok_or(stale)?;
            }
            if node.kind != "section"
                || usage.call != node.span
                || property(node, "section") != Some(section.name.as_str())
                || uses.insert(node.span.start, section).is_some()
            {
                return Err(stale.into());
            }
            let bytes = section
                .definition
                .end
                .checked_sub(section.definition.start)
                .ok_or(stale)?;
            remaining = remaining
                .checked_sub(bytes)
                .ok_or("Choose a smaller set of sections for preview.")?;
        }
    }
    let links = site.links(layout.route.as_deref().unwrap_or_default(), true);
    let theme = site.styles();
    let name = humanize(&layout.name);
    let mut heading = None;
    let mut expansion = 16 * 1024 * 1024;
    let body = render(&layout.root, "0", &mut heading, &uses, &mut expansion)?;
    let fallback = if heading.is_some() {
        String::new()
    } else {
        components::heading(&name)
    };
    let forms = include_str!("../form.css");
    let components = include_str!("../components.css");
    Ok(format!(
        r#"<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Preview · {}</title>
<style>{forms}{components}{STYLE}{theme}</style></head>
<body class="hug composed"><main>{links}<div class="sketch">{fallback}{body}</div></main>
<footer class="preview-notice"><strong>Preview only.</strong> No live data. No application code runs.</footer></body></html>"#,
        Escape(layout.title.as_deref().or(heading).unwrap_or(&name))
    ))
}
