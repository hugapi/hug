//! Direct and shared incoming placements in the same snapshot. The editor further
//! restricts both these facts and site routes to the current launch scope.
use hug_author::SiteRoute;
use hug_source::{LayoutNode, PageLayout, TableSectionCatalog};
use serde_json::{json, Value};
use std::collections::BTreeMap;

pub(super) fn navigation(
    path: &str,
    source: &str,
    selected: &PageLayout,
    catalog: &TableSectionCatalog,
    routes: &[SiteRoute],
) -> Value {
    let Some(destination) = selected.route.as_deref() else {
        return json!([]);
    };
    // site_routes checks literal ownership and providers. Also exclude a
    // fixed address if another registration could capture it as a parameter.
    let Ok(claims) = hug_author::routes::inspect(path, source) else {
        return json!([]);
    };
    let patterns: Vec<_> = claims.iter().filter(|c| c.path.contains('{')).collect();
    let mut public = BTreeMap::new();
    for route in routes {
        if !route.guarded
            && hug_source::literal_route(&route.route)
            && !patterns
                .iter()
                .any(|p| hug_core::route::overlaps(&route.route, &p.path))
        {
            public.insert(route.name.as_str(), route.route.as_str());
        }
    }
    // Neither a duplicate definition nor an alias can identify a page by
    // the same-file name used by the editor's target picker.
    let mut names = std::collections::BTreeSet::new();
    for page in &catalog.pages {
        if !names.insert(&page.name) {
            public.remove(page.name.as_str());
        }
    }
    if public.get(selected.name.as_str()).copied() != Some(destination) {
        return json!([]);
    }
    let mut links = Vec::new();
    for page in &catalog.pages {
        if let Some(&route) = public.get(page.name.as_str()) {
            visit(&mut links, &page.root, "0", &page.name, route, destination);
        }
    }
    // Repeated links within one call share one jump to that placement.
    for helper in &catalog.sections {
        if !links_to(&helper.root, destination) {
            continue;
        }
        for placement in &helper.uses {
            let name = placement.page.as_str();
            if let Some(&route) = public.get(name) {
                let mut address = String::from("0");
                for index in &placement.path {
                    address.push_str(&format!(".{index}"));
                }
                links.push(json!({"name":name,"route":route,"kind":"section_link","node":address,"section":helper.name}));
            }
        }
    }
    Value::Array(links)
}

fn links_to(node: &LayoutNode, destination: &str) -> bool {
    (node.kind == "link"
        && node
            .properties
            .get("path")
            .is_some_and(|p| p.value == destination))
        || node
            .children
            .iter()
            .any(|child| links_to(child, destination))
}

fn visit(
    links: &mut Vec<Value>,
    node: &LayoutNode,
    address: &str,
    name: &str,
    route: &str,
    destination: &str,
) {
    let (key, kind) = match node.kind.as_str() {
        "link" => ("path", "link"),
        "form" if route != destination => ("navigate_on_success", "success"),
        "column" | "row" => {
            for (index, child) in node.children.iter().enumerate() {
                visit(
                    links,
                    child,
                    &format!("{address}.{index}"),
                    name,
                    route,
                    destination,
                );
            }
            return;
        }
        _ => return,
    };
    if node
        .properties
        .get(key)
        .is_some_and(|p| p.value == destination)
    {
        links.push(json!({"name":name, "route":route, "node":address, "kind":kind}));
    }
}
