//! Static page previews. Only render known display properties, never a live
//! form, action URL, event binding, private default, or arbitrary source.
use crate::{components, humanize, Escape};
use hug_source::{LayoutNode, PageLayout, Section, SectionUse};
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
.outline .submit-caption { display: block; width: fit-content; max-width: 100%;
  min-width: min(100%, 10rem); margin-top: 1rem; padding: .875rem 1.5rem;
  border-radius: .75rem; background: var(--hug-accent); color: white;
  text-align: center; font-weight: 650; overflow-wrap: anywhere; }
@media (max-width: 32rem) { .outline .submit-caption { width: 100%; } }
.outline .filter-sketch { grid-template-columns: repeat(auto-fit, minmax(min(100%, 12rem), 1fr)); }
.outline .filter-sketch span { display: block; margin-top: .35rem; padding: .5rem;
  border: 1px dashed #91adc9; border-radius: .5rem; font-weight: 400; overflow-wrap: anywhere; }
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
    let mut html = format!(r#"<section class="outline"><p class="kind">{kind}"#);
    if form {
        // Live forms have a named submit action, no heading of their own.
        write!(html, " · {}</p>", Escape(&target)).unwrap();
    } else {
        write!(html, "</p><h2>{}</h2>", Escape(&target)).unwrap();
        let mut filters = node.selected_filters().peekable();
        if filters.peek().is_some() {
            html.push_str(r#"<ul class="filter-sketch" aria-label="Filters">"#);
            for field in filters {
                if let Some(value) = field.default_choice.and_then(|i| field.choices.get(i)) {
                    write!(
                        html,
                        "<li>{}<span>{}</span></li>",
                        Escape(&humanize(&field.name)),
                        Escape(value)
                    )
                    .unwrap();
                }
            }
            html.push_str("</ul>");
        }
    }
    if let Some(library) = &node.library_target {
        write!(
            html,
            r#"<p class="detail">Declared inputs for <code>{}</code>. Check the installed signature before running.</p>"#,
            Escape(library)
        )
        .unwrap();
    }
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
    if form {
        if property(node, "destructive") == Some("true") {
            html.push_str(r#"<p class="detail">Destructive action</p>"#);
        }
        let caption = property(node, "button").unwrap_or(&target);
        write!(
            html,
            r#"<span class="submit-caption">{}</span>"#,
            Escape(caption)
        )
        .unwrap();
    } else {
        html.push_str(r#"<p class="detail">No live rows."#);
        if let Some(size) = property(node, "page_size") {
            write!(html, " Page size {}", Escape(size)).unwrap();
        }
        html.push_str("</p>");
    }
    html.push_str("</section>");
    html
}

type Sections<'a> = BTreeMap<usize, (&'a Section, &'a SectionUse)>;

const STALE: &str = "Reinspect the page and its shared sections together.";
const TOO_LARGE: &str = "The expanded sections exceed 16 MiB. Preview a smaller page.";

fn arguments_match(node: &LayoutNode, section: &Section, usage: &SectionUse) -> bool {
    section.parameters.len() == usage.arguments.len()
        && node.properties.len() == usage.arguments.len() + 1
        && section.parameters.iter().all(|name| {
            let Some(argument) = usage.arguments.get(name) else {
                return false;
            };
            node.properties
                .get(&format!("arg.{name}"))
                .is_some_and(|literal| {
                    literal.span == argument.span
                        && literal.value == argument.value
                        && node.span.start < literal.span.start
                        && literal.span.start < literal.span.end
                        && literal.span.end < node.span.end
                })
        })
}

fn render<'a>(
    node: &'a LayoutNode,
    path: &str,
    title: &mut Option<&'a str>,
    sections: &Sections<'a>,
    usage: Option<&'a SectionUse>,
    remaining: &mut usize,
) -> Result<String, String> {
    let section = sections.get(&node.span.start).filter(|_| usage.is_none());
    let (node, usage) = match section {
        Some((definition, call)) => (&definition.root, Some(*call)),
        None => (node, usage),
    };
    let content = || match property(node, "parameter") {
        Some(name) => usage
            .and_then(|call| call.arguments.get(name))
            .map(|arg| arg.value.as_str())
            .ok_or(STALE),
        None => Ok(property(node, "text").unwrap_or_default()),
    };
    let mut children_bytes = 0;
    let mut html = match node.kind.as_str() {
        "row" | "column" => {
            let mut body = String::new();
            for (i, child) in node.children.iter().enumerate() {
                // Section descendants belong to the helper definition, never
                // to editable child paths in the referencing page.
                let next = if usage.is_some() {
                    String::new()
                } else {
                    format!("{path}.{i}")
                };
                body.push_str(&render(child, &next, title, sections, usage, remaining)?);
            }
            children_bytes = body.len();
            components::group(&node.kind, &body)
        }
        "text" => components::text(content()?),
        "image" => {
            let alt = property(node, "alt").unwrap_or_default();
            let description = if alt.is_empty() { "Decorative image" } else { alt };
            format!(r#"<div class="outline"><p class="kind">Image placeholder</p><p>{}</p></div>"#, Escape(description))
        }
        "link" => format!(r#"<span class="page-link">{}</span>"#, Escape(property(node, "label").unwrap_or_default())),
        "heading" => {
            let value = content()?;
            let level = property(node, "level").and_then(|s| s.parse().ok()).unwrap_or(1);
            if level == 1 && title.is_none() {
                *title = (!value.trim().is_empty()).then_some(value);
            }
            components::section_heading(value, level)
        }
        "form" | "table" => placeholder(node),
        _ => r#"<div class="outline unknown"><strong>Read-only section</strong><p class="detail">This part cannot be previewed from source.</p></div>"#.into(),
    };
    // Each helper emits one element with a fixed opening tag. Attach the
    // structural address directly so rows retain their native flex children.
    if let Some(end) = html.find('>').filter(|_| !path.is_empty()) {
        if let Some((section, _)) = section {
            html.insert_str(
                end,
                &format!(r#" data-hug-section="{}""#, Escape(&section.name)),
            );
        }
        html.insert_str(end, &format!(r#" data-hug-node="{path}""#));
    }
    // Charge each escaped leaf before appending it to a group. A single
    // call can repeat a long argument many times within one definition.
    if usage.is_some() {
        *remaining = remaining
            .checked_sub(html.len() - children_bytes)
            .ok_or(TOO_LARGE)?;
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
    let layout = select(&catalog.pages, &catalog.guarded, page, actor)?;
    page_with_sections(layout, site, &catalog.sections)
}

/// Expand verified readers and forms as inert sketches. No handler, live
/// rows, action URLs or controls from the helper are included.
pub fn page_from_table_catalog(
    catalog: &hug_source::TableSectionCatalog,
    site: &crate::Site,
    page: &str,
    actor: Option<&hug_source::ActorReference>,
) -> Result<String, String> {
    page_from_table_catalog_with_website(catalog, site, page, actor, "")
}

/// Apply the website companion to the same provider-checked inert snapshot.
pub fn page_from_table_catalog_with_website(
    catalog: &hug_source::TableSectionCatalog,
    site: &crate::Site,
    page: &str,
    actor: Option<&hug_source::ActorReference>,
    text: &str,
) -> Result<String, String> {
    let layout = select(&catalog.pages, &catalog.guarded, page, actor)?;
    let sections = catalog
        .sections
        .iter()
        .map(|s| ("section", s))
        .chain(catalog.tables.iter().map(|t| ("table_section", &t.section)))
        .chain(catalog.forms.iter().map(|f| ("form_section", &f.section)));
    expand(layout, site, sections, &crate::website::stylesheet(text)?)
}

fn select<'a>(
    pages: &'a [PageLayout],
    protected: &'a [hug_source::ActorPageLayout],
    page: &str,
    actor: Option<&hug_source::ActorReference>,
) -> Result<&'a PageLayout, String> {
    let guarded = protected.iter().find(|item| item.layout.name == page);
    match (guarded, actor) {
        (Some(item), Some(provider))
            if item.actor.name == provider.name && item.actor.path == provider.path =>
        {
            Ok(&item.layout)
        }
        (None, None) => pages
            .iter()
            .find(|layout| layout.name == page)
            .ok_or_else(|| "Choose a page in this catalog.".into()),
        _ => Err("Match the current page provider before previewing this layout.".into()),
    }
}

/// Preview only verified call sites from the same workspace snapshot.
pub fn page_with_sections(
    layout: &PageLayout,
    site: &crate::Site,
    sections: &[Section],
) -> Result<String, String> {
    page_with_website(layout, site, sections, "")
}

/// Preview a complete website companion without loading any application or asset.
pub fn page_with_website(
    layout: &PageLayout,
    site: &crate::Site,
    sections: &[Section],
    text: &str,
) -> Result<String, String> {
    expand(
        layout,
        site,
        sections.iter().map(|section| ("section", section)),
        &crate::website::stylesheet(text)?,
    )
}

fn expand<'a>(
    layout: &PageLayout,
    site: &crate::Site,
    sections: impl Iterator<Item = (&'static str, &'a Section)>,
    website: &str,
) -> Result<String, String> {
    site.validate()?;
    let mut uses = Sections::new();
    let mut remaining = 16usize * 1024 * 1024;
    for (kind, section) in sections {
        for usage in section.uses.iter().filter(|u| u.page == layout.name) {
            let mut node = &layout.root;
            for &index in &usage.path {
                node = node.children.get(index).ok_or(STALE)?;
            }
            if node.kind != kind
                || usage.call != node.span
                || property(node, "section") != Some(section.name.as_str())
                || !arguments_match(node, section, usage)
                || uses.insert(node.span.start, (section, usage)).is_some()
            {
                return Err(STALE.into());
            }
            let bytes = section
                .definition
                .end
                .checked_sub(section.definition.start)
                .ok_or(STALE)?;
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
    let body = render(&layout.root, "0", &mut heading, &uses, None, &mut expansion)?;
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
<style>{forms}{components}{STYLE}{theme}{website}</style></head>
<body class="hug composed"><main>{links}<div class="sketch">{fallback}{body}</div></main>
<footer class="preview-notice"><strong>Preview only.</strong> No live data. No application code runs.</footer></body></html>"#,
        Escape(layout.title.as_deref().or(heading).unwrap_or(&name))
    ))
}
