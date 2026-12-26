//! Navigation selects existing, visible entry pages. The browser cannot
//! turn an arbitrary URL or an inferred page name into a trusted link.
use super::{Project, Target, STALE};
pub(crate) use hug_author::site_routes;
use hug_author::Workspace;
use hug_render::Site;
use std::{collections::BTreeSet, sync::atomic::Ordering};

const LINK: &str = "Choose visible pages in this module. Reopen the full file and check conflicting routes or unresolved providers.";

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
        let prior = hug_author::site_for_repair(files, path).map_err(|e| vec![e])?;
        let visible = self.visible_pages(selected).map_err(|e| vec![e])?;
        let routes = site_routes(files, path).map_err(|e| vec![e])?;
        // The framework distinguishes genuinely missing destinations from
        // ambiguous or computed links. Never drop a valid, out-of-scope link.
        for (_, target) in prior.iter().flat_map(|s| &s.navigation) {
            if let Some(route) = routes.iter().find(|r| r.route == *target) {
                if !visible.contains(&route.name) {
                    return Err(vec![LINK.into()]);
                }
            }
        }
        for (_, target) in site.into_iter().flat_map(|s| &s.navigation) {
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
        let source = r#"VERSION = 3
import hug

@hug.page("/")
def home():
    return hug.text("Our website")"#;
        let files = Workspace::from([("app.py".into(), source.into())]);
        let changed = hug_author::change_route(&files, "app.py", "home", "/info").unwrap();
        assert!(hug_author::existing_site(&changed.files, "app.py")
            .unwrap()
            .is_none());
    }
}
