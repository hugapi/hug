//! Scope CSS to the HTML output of an explicit, fully visible hug.site.
//! Styling a website never authorizes a Python edit or a live page request.
use super::{management, pages, reversal::nonce, Project, Snapshot, STALE};
use crate::transaction::{begin_inverse, Transaction};
use hug_render::{preview, website};
use serde::Deserialize;
use serde_json::{json, Value};
use std::path::Path;

pub(super) const SCOPE: &str =
    "Open the complete file with hug.site to review CSS for all its HTML pages.";
const REVIEW: &str = "Review the exact HTML settings and confirm the affected pages before saving.";

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Edit {
    target: usize,
    revision: String,
    #[serde(deserialize_with = "Option::deserialize")]
    css: Option<String>,
    pub(super) mode: pages::Mode,
    digest: Option<String>,
    #[serde(default)]
    acknowledged: bool,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Reverse {
    target: usize,
    token: String,
    pub(super) digest: Option<String>,
    #[serde(default)]
    acknowledged: bool,
}

#[derive(Default)]
pub(super) struct State {
    proposal: Option<(usize, String, String)>,
    history: Option<History>,
}

struct History {
    target: usize,
    token: String,
    inverse: Transaction,
    reviewed: Option<String>,
    redo: bool,
    routes: Vec<hug_author::SiteRoute>,
}

pub(super) fn attach(page: &mut Value, text: &str) {
    if page["site"].is_null() || !page["site_error"].is_null() || !page["site_routes"].is_array() {
        return;
    }
    match website::describe(text) {
        Ok(style) => page["website"] = json!(style),
        Err(reason) => page["website_error"] = json!(reason),
    }
}

fn review(
    tx: &Transaction,
    digest: &str,
    routes: &[hug_author::SiteRoute],
) -> Result<Value, String> {
    let [change] = tx.changes() else {
        return Err(STALE.into());
    };
    let text = |bytes: &Option<Vec<u8>>| -> Result<String, String> {
        String::from_utf8(bytes.clone().unwrap_or_default()).map_err(|_| STALE.into())
    };
    let before = text(&change.before)?;
    let after = text(&change.after)?;
    let settings = change.path.to_str().ok_or(STALE)?;
    let diff = similar::TextDiff::from_lines(&before, &after)
        .unified_diff()
        .context_radius(0)
        .header(settings, settings)
        .to_string();
    let style = website::describe(&after)?;
    Ok(json!({
        "settings": settings, "digest": digest, "diff": diff,
        "website": style, "site_routes": routes, "delete": change.after.is_none(),
        "review": [
            "This change affects every semantic HTML page in this file. Flutter applications keep their own styles.",
            "The website rules load no assets or external resources. Python, navigation and access checks stay unchanged."
        ]
    }))
}

impl Project {
    pub(super) fn edit_website(&self, request: Edit) -> Result<Value, String> {
        use pages::Mode;
        let Edit {
            target,
            revision,
            css,
            mode,
            digest,
            acknowledged,
        } = request;
        let mut state = self.website.lock().map_err(|_| STALE)?;
        let prior = state.proposal.take();
        let expected = if matches!(mode, Mode::Save) {
            let Some((id, approval, seal)) = prior else {
                return Err(REVIEW.into());
            };
            if !acknowledged || id != target || digest.as_ref() != Some(&approval) {
                return Err(REVIEW.into());
            }
            Some(seal)
        } else {
            if digest.is_some() || acknowledged {
                return Err(REVIEW.into());
            }
            None
        };

        let selected = self.target(target)?;
        let module = Path::new(selected.source.file_name().ok_or(SCOPE)?);
        let path = module.to_str().ok_or(SCOPE)?;
        let snapshot = Snapshot::read(&selected.source)?;
        if pages::revision(&selected.source, &snapshot)? != revision {
            return Err(STALE.into());
        }
        let (files, dependencies) = management::inputs(&selected.source, &snapshot)?;
        let site = hug_author::inspect_site(&files, path)
            .map_err(|_| SCOPE)?
            .ok_or(SCOPE)?;
        let routes = super::site_routes(&files, path)?;
        let visible = self.visible_pages(&selected)?;
        if !routes.iter().any(|r| r.name == selected.name)
            || routes.iter().any(|r| !visible.contains(&r.name))
        {
            return Err(SCOPE.into());
        }
        // Reject an invalid starting point. In particular, never capture
        // malformed or unreviewable values in an inverse.
        website::describe(snapshot.toml())?;
        let text = website::plan(snapshot.toml(), css.as_deref())?;
        if matches!(mode, Mode::Preview) {
            let catalog = hug_source::control_section_catalog(module, &files[path], &files)?;
            let actor = catalog
                .guarded
                .iter()
                .find(|p| p.layout.name == selected.name)
                .map(|p| &p.actor);
            let html = preview::page_from_table_catalog_with_website(
                &catalog,
                &site,
                &selected.name,
                actor,
                &text,
            )?;
            if html.len() > 16 * 1024 * 1024 {
                return Err("Use a smaller page for the HTML preview.".into());
            }
            // Ordinary application HTML is omitted on native pipes. This
            // explicit website export is consumed only by the private
            // preview server. Flutter receives a link, never a DOM.
            return Ok(json!({"website_document":html,"website":website::describe(&text)?}));
        }

        if text == snapshot.toml() {
            return Err("No website CSS changed. Edit a rule or use Reset.".into());
        }
        let tx = Transaction::website(
            selected.source.parent().ok_or(SCOPE)?,
            module,
            snapshot.source_bytes()?,
            if text.is_empty() {
                None
            } else {
                Some(text.into_bytes())
            },
            dependencies,
        )?;

        let token = nonce()?;
        if let Some(seal) = expected {
            if seal != tx.digest() {
                return Err(STALE.into());
            }
            state.history = Some(History {
                target,
                token: token.clone(),
                inverse: tx.commit()?,
                reviewed: None,
                redo: false,
                routes,
            });
            return Ok(json!({"target":target,"reverse":token,"redo":false}));
        }
        let response = review(&tx, &token, &routes)?;
        state.proposal = Some((target, token, tx.digest().into()));
        Ok(response)
    }

    pub(super) fn reverse_website(&self, request: Reverse) -> Result<Value, String> {
        let Reverse {
            target,
            token,
            digest,
            acknowledged,
        } = request;
        let mut state = self.website.lock().map_err(|_| STALE)?;
        state.proposal = None;
        let selected = self.target(target)?;
        let entry = state
            .history
            .as_mut()
            .filter(|e| e.target == target && e.token == token)
            .ok_or(STALE)?;
        begin_inverse(&mut entry.reviewed, digest.as_deref(), acknowledged)?;
        let visible = self.visible_pages(&selected)?;
        if entry.routes.iter().any(|r| !visible.contains(&r.name)) {
            return Err(SCOPE.into());
        }
        let next = nonce()?;
        if digest.is_none() {
            entry.inverse.verify_current()?;
            let response = review(&entry.inverse, &next, &entry.routes)?;
            entry.reviewed = Some(next);
            return Ok(response);
        }
        entry.inverse.commit_in_place()?;
        entry.token = next;
        entry.redo = !entry.redo;
        Ok(json!({"target":target,"reverse":entry.token,"redo":entry.redo}))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{fs, path::PathBuf};

    const PAGES: &str = r#"import hug
hug.site(navigation=[("Home", "/"), ("Packing", "/packing")])

@hug.page("/")
def home():
    return hug.column(hug.heading("Delivery"), hug.text("Compare rates."))

@hug.page("/packing")
def packing():
    return hug.text("Allow room for packing.")
"#;
    const CSS: &str = "h1 { color: #225e98; }\np { font-size: 1.2rem; }";

    fn fixture() -> (tempfile::TempDir, PathBuf, Project) {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().canonicalize().unwrap().join("app.py");
        fs::write(&file, PAGES).unwrap();
        let project = Project::file(&file).unwrap();
        (dir, file, project)
    }

    fn edit(
        project: &Project,
        css: Option<&str>,
        mode: &str,
        digest: Option<&str>,
    ) -> Result<Value, String> {
        project.edit_website(
            serde_json::from_value(json!({
                "target":0,"revision":project.open_target(0)?["revision"],"css":css,"mode":mode,
                "digest":digest,"acknowledged":digest.is_some(),
            }))
            .unwrap(),
        )
    }

    fn reverse(project: &Project, saved: &Value, digest: Option<&str>) -> Result<Value, String> {
        project.reverse_website(Reverse {
            target: 0,
            token: saved["reverse"].as_str().unwrap().into(),
            digest: digest.map(str::to_owned),
            acknowledged: digest.is_some(),
        })
    }

    #[test]
    fn website_preview_commit_undo_and_redo_preserve_the_source() {
        let (_dir, file, project) = fixture();
        let settings = file.with_extension("hug.toml");
        assert_eq!(
            project.open_target(0).unwrap().get("website"),
            Some(&Value::Null)
        );
        let preview = edit(&project, Some(CSS), "preview", None).unwrap();
        assert!(preview["website_document"]
            .as_str()
            .unwrap()
            .contains(".hug.composed main h1{color:#225e98;}"));
        assert_eq!(preview["website"]["resources"], json!([]));
        let review = edit(&project, Some(CSS), "review", None).unwrap();
        assert_eq!(review["website"]["selectors"], json!(["h1", "p"]));
        assert_eq!(review["site_routes"].as_array().unwrap().len(), 2);
        assert!(!settings.exists());
        let saved = edit(&project, Some(CSS), "save", review["digest"].as_str()).unwrap();
        let first = fs::read(&settings).unwrap();
        assert_eq!(project.open_target(1).unwrap()["website"]["css"], CSS);
        let undo = reverse(&project, &saved, None).unwrap();
        assert_eq!(undo["delete"], true);
        let undone = reverse(&project, &saved, undo["digest"].as_str()).unwrap();
        assert!(!settings.exists());
        assert!(reverse(&project, &saved, None).is_err());
        let redo = reverse(&project, &undone, None).unwrap();
        reverse(&project, &undone, redo["digest"].as_str()).unwrap();
        assert_eq!(fs::read(settings).unwrap(), first);
        assert_eq!(fs::read_to_string(file).unwrap(), PAGES);
    }

    #[test]
    fn website_reset_keeps_unrelated_settings_out_of_review_and_byte_exact() {
        let (_dir, file, project) = fixture();
        let settings = file.with_extension("hug.toml");
        let original = "# retain this note\r\n[quote]\r\nbutton = 'other-value'\r\n";
        fs::write(&settings, original).unwrap();
        for css in [Some(CSS), None] {
            let review = edit(&project, css, "review", None).unwrap();
            assert!(!review.to_string().contains("other-value"));
            edit(&project, css, "save", review["digest"].as_str()).unwrap();
        }
        assert_eq!(fs::read_to_string(settings).unwrap(), original);
    }

    #[test]
    fn website_approval_requires_current_sources_and_the_same_validated_edit() {
        let (_dir, file, project) = fixture();
        let review = edit(&project, Some(CSS), "review", None).unwrap();
        let changed = Some("p { font-size: 2rem; }");
        assert!(edit(&project, changed, "save", review["digest"].as_str()).is_err());
        assert!(edit(&project, Some(CSS), "save", review["digest"].as_str()).is_err());
        let review = edit(&project, Some(CSS), "review", None).unwrap();
        fs::write(file.with_file_name("other.py"), "# new sibling").unwrap();
        assert!(edit(&project, Some(CSS), "save", review["digest"].as_str()).is_err());
        assert!(!file.with_extension("hug.toml").exists());
        let review = edit(&project, Some(CSS), "review", None).unwrap();
        let saved = edit(&project, Some(CSS), "save", review["digest"].as_str()).unwrap();
        let undo = reverse(&project, &saved, None).unwrap();
        let external = "# new local change";
        fs::write(file.with_extension("hug.toml"), external).unwrap();
        assert!(reverse(&project, &saved, undo["digest"].as_str()).is_err());
        assert_eq!(
            fs::read_to_string(file.with_extension("hug.toml")).unwrap(),
            external
        );
    }

    #[test]
    fn website_refuses_hidden_pages_missing_site_and_resource_loads() {
        let (_dir, file, project) = fixture();
        let single = Project::one(&file, "home").unwrap();
        assert!(single.open_target(0).unwrap().get("website").is_none());
        assert!(edit(&single, Some(CSS), "review", None).is_err());
        assert!(edit(
            &project,
            Some("p { color: url(https://example.invalid/); }"),
            "preview",
            None
        )
        .is_err());
        fs::write(
            &file,
            PAGES.replace(
                "hug.site(navigation=[(\"Home\", \"/\"), (\"Packing\", \"/packing\")])",
                "",
            ),
        )
        .unwrap();
        assert!(edit(&project, Some(CSS), "review", None).is_err());
        assert!(!file.with_extension("hug.toml").exists());
    }
}
