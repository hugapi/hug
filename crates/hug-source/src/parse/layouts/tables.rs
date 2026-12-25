//! Opt-in projection of a single keyed read in a reusable page section.
use super::{actor, sections, ActorControl, ActorPageLayout, LayoutNode, PageLayout, Section};
use serde::Serialize;
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

#[derive(Clone, Debug, Serialize)]
pub struct TableSection {
    pub section: Section,
    /// The node path is relative to the helper's returned layout.
    pub reader: ActorControl,
}

#[derive(Clone, Debug, Serialize)]
pub struct TableSectionCatalog {
    /// Display-only helpers stay distinct from sections that read data.
    pub sections: Vec<Section>,
    pub tables: Vec<TableSection>,
    pub pages: Vec<PageLayout>,
    pub guarded: Vec<ActorPageLayout>,
}

/// Inspect literal uses without importing modules or executing readers. The
/// existing display catalog deliberately leaves these calls opaque.
pub fn table_section_catalog(
    path: &Path,
    text: &str,
    files: &BTreeMap<String, String>,
) -> Result<TableSectionCatalog, String> {
    let catalog = sections::catalog(path, text, files, true)?;
    let mut tables = Vec::new();
    let mut sections = Vec::new();
    for mut section in catalog.sections {
        if let Some(reader) = section.reader.take() {
            tables.push(TableSection { section, reader });
        } else {
            sections.push(section);
        }
    }
    Ok(TableSectionCatalog {
        sections,
        tables,
        pages: catalog.pages,
        guarded: catalog.guarded,
    })
}

pub(super) fn reader(
    actors: &actor::Catalog,
    name: &str,
    parameters: &[String],
    root: &LayoutNode,
) -> Option<ActorControl> {
    let [title, table] = root.children.as_slice() else {
        return None;
    };
    let target = table.target.as_deref()?;
    if root.kind != "column"
        || !root.properties.is_empty()
        || title.kind != "heading"
        || !sections::display(title)
        || (!parameters.is_empty() && parameters != ["title"])
        || table.kind != "table"
        || target == name
        || parameters.iter().any(|s| s == target)
        || !table
            .properties
            .get("key")
            .is_some_and(|p| crate::valid_component_key(&p.value))
        || table
            .properties
            .keys()
            .any(|k| !matches!(k.as_str(), "key" | "page_size" | "filters"))
        || table
            .properties
            .get("page_size")
            .is_some_and(|p| !matches!(p.value.parse::<u8>(), Ok(1..=100)))
        || table.fields.is_empty()
        || table.fields.iter().any(|s| s.trim().is_empty())
        || table.fields.iter().collect::<BTreeSet<_>>().len() != table.fields.len()
    {
        return None;
    }
    let mut controls = Vec::new();
    actors.controls(root, "", &mut Vec::new(), &mut controls)?;
    controls.pop()
}

type Index = BTreeMap<String, Section>;

fn contains_read(root: &LayoutNode) -> bool {
    root.kind == "table_section" || root.children.iter().any(contains_read)
}

// Each keyed group introduces a namespace. Its call start is unique within
// this page. The section's own column is transparent, just as at runtime.
#[derive(Default)]
struct Page<'a> {
    used: BTreeSet<&'a str>,
    keys: BTreeSet<(Option<usize>, &'a str)>,
    handlers: BTreeMap<(Option<usize>, &'a str), bool>,
    reads: Vec<(&'a ActorControl, Vec<usize>)>,
}

impl<'a> Page<'a> {
    fn walk(
        &mut self,
        index: &'a Index,
        node: &'a LayoutNode,
        mut scope: Option<usize>,
        path: &mut Vec<usize>,
    ) -> Option<()> {
        if node.kind == "opaque" {
            return None;
        }
        let control = if node.kind == "table_section" {
            let name = node.properties.get("section")?.value.as_str();
            if !self.used.insert(name) {
                return None;
            }
            let helper = index.get(name)?;
            self.reads.push((helper.reader.as_ref()?, path.clone()));
            helper.root.children.get(1)?
        } else {
            node
        };
        let explicit = control.properties.get("key").map(|p| p.value.as_str());
        if let Some(target) = control.target.as_deref() {
            let keyed = explicit.is_some();
            if self
                .handlers
                .insert((scope, target), keyed)
                .is_some_and(|prior| !prior || !keyed)
            {
                return None;
            }
        }
        if let Some(key) = explicit.or(control.target.as_deref()) {
            if !crate::valid_component_key(key) || !self.keys.insert((scope, key)) {
                return None;
            }
            scope = Some(node.span.start);
        }
        for (i, child) in node.children.iter().enumerate() {
            path.push(i);
            self.walk(index, child, scope, path)?;
            path.pop();
        }
        Some(())
    }
}

pub(super) fn check_pages(
    index: &Index,
    pages: &mut [PageLayout],
    actors: &mut actor::Catalog,
) -> Result<(), String> {
    for page in pages.iter_mut().filter(|p| contains_read(&p.root)) {
        let mut projection = Page::default();
        let mut controls = Vec::new();
        if projection
            .walk(index, &page.root, None, &mut Vec::new())
            .is_none()
            || projection.reads.iter().any(|(r, _)| r.receives_actor)
            || actors
                .controls(&page.root, "", &mut Vec::new(), &mut controls)
                .is_none()
            || controls.iter().any(|c| c.receives_actor)
        {
            page.root = LayoutNode::opaque_span(page.root.span);
        }
    }
    let mut remaining = 4 * 1024 * 1024usize;
    let mut verified = Vec::new();
    for mut page in std::mem::take(&mut actors.pages) {
        if contains_read(&page.layout.root) {
            let mut projection = Page::default();
            if projection
                .walk(index, &page.layout.root, None, &mut Vec::new())
                .is_none()
                || projection
                    .reads
                    .iter()
                    .any(|(r, _)| r.target == page.actor.name)
            {
                continue;
            }
            for (reader, mut path) in projection.reads {
                path.extend_from_slice(&reader.node);
                remaining = remaining
                    .checked_sub(64 + 8 * path.len() + reader.target.len() + reader.path.len())
                    .ok_or("Table section controls exceed 4 MiB. Split this application module.")?;
                page.controls.push(ActorControl {
                    node: path,
                    ..reader.clone()
                });
            }
            page.controls.sort_by(|a, b| a.node.cmp(&b.node));
        }
        verified.push(page);
    }
    actors.pages = verified;
    Ok(())
}
