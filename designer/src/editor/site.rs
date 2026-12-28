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
    const INCOMING: &str = r#"import hug
from pathlib import Path

Path(__file__).with_suffix('.ran').touch()

def record(title: str): raise RuntimeError("do not call")

@hug.page("/")
def home():
    submit = hug.form(record, navigate_on_success="/archive")
    return hug.column(hug.link("Private label", "/archive"), hug.row(submit))

@hug.page("/archive")
def archive(): return hug.text("History")

@hug.page("/more")
def more(): return hug.link("Other label", "/archive")
"#;

    fn incoming(project: &Project) -> serde_json::Value {
        let id = project
            .targets
            .lock()
            .unwrap()
            .iter()
            .position(|t| t.name == "archive")
            .unwrap();
        project.open_target(id).unwrap()["incoming_navigation"].clone()
    }

    #[test]
    fn appearance_is_scoped_to_the_selected_page_and_ancestors() {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().canonicalize().unwrap().join("site_app.py");
        let layout = file.with_file_name("hug.layout.toml");
        std::fs::write(&file, INCOMING).unwrap();
        std::fs::write(
            &layout,
            r##"[appearance.project]
version=1
rules={shared={scale=110}}
[appearance."site_app.py:archive"]
version=1
rules={narrow={scale=120}}
[appearance."site_app.py:other_private_page"]
version=1
rules={wide={accent="#123456"}}
"##,
        )
        .unwrap();
        let project = Project::one(&file, "archive").unwrap();
        let doc = project.open_target(0).unwrap();
        assert_eq!(doc["appearance"][0]["rules"]["shared"]["scale"], 110);
        assert_eq!(doc["appearance"][2]["rules"]["narrow"]["scale"], 120);
        assert!(!doc.to_string().contains("other_private_page"));
        std::fs::write(&layout, "[appearance.other_private_page]\nbad=0").unwrap();
        let doc = project.open_target(0).unwrap();
        assert!(doc["appearance_error"].is_string() && doc.get("appearance").is_none());
        assert!(!doc.to_string().contains("other_private_page"));
        assert!(!file.with_extension("ran").exists());
    }

    #[test]
    fn incoming_navigation_only_shares_visible_same_module_addresses() {
        use serde_json::json;
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().canonicalize().unwrap().join("site_app.py");
        std::fs::write(&file, INCOMING).unwrap();
        std::fs::write(file.with_file_name("other.py"), INCOMING).unwrap();
        let expected = json!([
            {"name":"home","route":"/","node":"0.0","kind":"link"},
            {"name":"home","route":"/","node":"0.1.0","kind":"success"},
            {"name":"more","route":"/more","node":"0","kind":"link"}
        ]);
        assert_eq!(incoming(&Project::file(&file).unwrap()), expected);
        assert_eq!(
            incoming(&Project::discover(file.parent().unwrap()).unwrap()),
            expected
        );
        assert_eq!(
            incoming(&Project::one(&file, "archive").unwrap()),
            json!([])
        );
        assert!(!file.with_extension("ran").exists());
        assert!(!file.with_file_name("other.ran").exists());
    }

    #[test]
    fn incoming_links_in_shared_groups_point_to_the_exact_caller() {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().canonicalize().unwrap().join("site_app.py");
        let source = r#"import hug
def menu():
    return hug.column(hug.link("One", "/archive"), hug.link("Two", "/archive"))

@hug.page("/")
def home(): return hug.row(menu(), hug.column(menu()))

@hug.page("/archive")
def archive(): return hug.text("History")
"#;
        std::fs::write(&file, source).unwrap();
        assert_eq!(
            incoming(&Project::file(&file).unwrap()),
            serde_json::json!([
                {"name":"home","route":"/","node":"0.0","kind":"section_link","section":"menu"},
                {"name":"home","route":"/","node":"0.1.0","kind":"section_link","section":"menu"}
            ])
        );
        assert_eq!(
            incoming(&Project::one(&file, "archive").unwrap()),
            serde_json::json!([])
        );
    }

    #[test]
    fn incoming_navigation_excludes_opaque_guarded_and_overlapping_routes() {
        use serde_json::json;
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().canonicalize().unwrap().join("site_app.py");
        let inspect = |text: &str| {
            std::fs::write(&file, text).unwrap();
            incoming(&Project::file(&file).unwrap())
        };
        for claim in ["@hug.get('/archive')", "@hug.get('/{slug}')"] {
            assert_eq!(
                inspect(&format!(
                    "{INCOMING}\n{claim}\ndef competing(): return {{}}\n"
                )),
                json!([])
            );
        }
        let guarded = INCOMING.replace("from pathlib", "from policy import member\nfrom pathlib");
        std::fs::write(
            file.with_file_name("policy.py"),
            "def member(request) -> str: return account(request)\n",
        )
        .unwrap();
        assert_eq!(
            inspect(&guarded.replace(
                r#"@hug.page("/archive")
def archive():"#,
                r#"@hug.page("/archive", provide={"_actor": member})
def archive(*, _actor):"#,
            )),
            json!([])
        );
        for source in [
            guarded.replace(
                r#"@hug.page("/more")
def more():"#,
                r#"@hug.page("/more", provide={"_actor": member})
def more(*, _actor):"#,
            ),
            INCOMING.replace(
                "def more(): return hug.link",
                "def more(): return unknown() or hug.link",
            ),
            format!("{INCOMING}\n@hug.get('/more')\ndef duplicate(): return 1\n"),
        ] {
            assert_eq!(
                inspect(&source),
                json!([
                    {"name":"home","route":"/","node":"0.0","kind":"link"},
                    {"name":"home","route":"/","node":"0.1.0","kind":"success"}
                ])
            );
        }
    }
}
