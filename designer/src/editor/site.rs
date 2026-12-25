//! Navigation selects existing, visible entry pages. The browser cannot
//! turn an arbitrary URL or an inferred page name into a trusted link.
use super::{Project, Target, STALE};
use hug_author::Workspace;
use hug_render::Site;
use serde::Serialize;
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
    sync::atomic::Ordering,
};

const LINK: &str = "Choose visible pages in this module. Reopen the full file and check conflicting routes or unresolved providers.";

#[derive(Serialize)]
pub(crate) struct SiteRoute {
    pub name: String,
    pub route: String,
    pub guarded: bool,
}

/// Return in source order. A literal path alone does not prove either
/// registration ownership or the identity of a request provider.
pub(crate) fn site_routes(files: &Workspace, path: &str) -> Result<Vec<SiteRoute>, String> {
    let text = files.get(path).ok_or(LINK)?;
    let claims = hug_author::routes::inspect(path, text)?;
    let mut destinations = BTreeMap::new();
    let mut assets = Vec::new();
    for claim in &claims {
        if claim.asset_prefix {
            assets.push(claim.clone());
        }
        destinations
            .entry(claim.path.as_str())
            .and_modify(|entry| *entry = None)
            .or_insert(Some(claim));
    }
    let layouts = hug_source::pages_in_workspace(Path::new(path), text, files)?;
    let mut protected = BTreeSet::new();
    if claims
        .iter()
        .any(|route| route.provider_declared == Some(true))
    {
        for page in hug_source::pages_with_actor_in_workspace(Path::new(path), text, files)? {
            protected.insert(page.layout.name);
        }
    }
    let mut result = Vec::new();
    for page in layouts {
        let (Some(route), Some(_)) = (page.route, page.route_span) else {
            continue;
        };
        let Some(Some(claim)) = destinations.get(route.as_str()) else {
            continue;
        };
        if claim.name != page.name || hug_author::routes::check_page(&route, &assets).is_err() {
            continue;
        }
        let Some(guarded) = claim.provider_declared else {
            continue;
        };
        if guarded {
            if !protected.contains(&page.name) {
                continue;
            }
        } else if !literal(&page.root) {
            continue;
        }
        result.push(SiteRoute {
            name: page.name,
            route,
            guarded,
        });
    }
    Ok(result)
}

fn literal(root: &hug_source::LayoutNode) -> bool {
    root.kind != "opaque" && root.children.iter().all(literal)
}

impl Project {
    pub(super) fn visible_pages(&self, selected: &Target) -> Result<BTreeSet<String>, String> {
        let targets = self.targets.lock().map_err(|_| STALE)?;
        Ok(targets
            .iter()
            .filter(|item| {
                item.source == selected.source
                    && !item.removed.load(Ordering::Relaxed)
                    && item.surfaces.contains(&"page")
            })
            .map(|item| item.name.clone())
            .collect())
    }

    /// A restricted launch cannot silently drop or retitle links to pages
    /// outside its selection, even when resetting the whole site.
    pub(super) fn edit_site(
        &self,
        selected: &Target,
        files: &Workspace,
        path: &str,
        site: Option<&Site>,
    ) -> Result<hug_author::Proposal, Vec<String>> {
        let prior = hug_author::inspect_site(files, path)?;
        let visible = self.visible_pages(selected).map_err(|e| vec![e])?;
        let routes = site_routes(files, path).map_err(|e| vec![e])?;
        for (_, target) in prior.iter().chain(site).flat_map(|s| &s.navigation) {
            if !routes
                .iter()
                .any(|r| r.route == *target && visible.contains(&r.name))
            {
                return Err(vec![LINK.into()]);
            }
        }
        hug_author::set_site(files, path, site)
    }
}

pub(crate) fn inspect(files: &Workspace, path: &str) -> Result<Option<Site>, String> {
    // Ordinary edits do not require the leading import needed to insert a
    // new site declaration. Site authoring itself always takes the strict path.
    if !files.get(path).ok_or(LINK)?.contains("site") {
        return Ok(None);
    }
    hug_author::inspect_site(files, path).map_err(|errors| errors.join(" "))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_unambiguous_composed_pages_can_be_offered() {
        let source = r#"import hug

@hug.page("/")
def home(): return hug.heading("Home")

@hug.page("/help", template="faq.html")
def help_page(): return {}

@hug.page("/staff", provide={"_actor": unknown})
def staff(*, _actor): return hug.text("Restricted")

@hug.page("/duplicate")
def duplicate(): return hug.heading("Duplicate")

@hug.get("/duplicate")
def same_path(): return {}

@hug.page("/custom")
def custom(): return hug.column(hug.heading("X"), render())
"#;
        let files = Workspace::from([("app.py".into(), source.into())]);
        let pages = site_routes(&files, "app.py").unwrap();
        assert_eq!(pages.len(), 1);
        assert_eq!(pages[0].name, "home");
        assert!(!pages[0].guarded);
    }

    #[test]
    fn ordinary_app_without_a_site_declaration_can_move_after_setup() {
        let source = r#"from pathlib import Path
log = Path("report")
import hug

@hug.page("/")
def home():
    return hug.text("Hello")"#;
        let files = Workspace::from([("app.py".into(), source.into())]);
        let changed = hug_author::change_route(&files, "app.py", "home", "/info").unwrap();
        assert!(inspect(&changed.files, "app.py").unwrap().is_none());
    }
}
