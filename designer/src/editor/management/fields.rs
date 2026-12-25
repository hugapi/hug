//! One session-local baseline. The browser chooses names from verified rows,
//! never sibling paths or source ranges.
use super::*;
use hug_author::{FieldRepair, ImpactKind, Report};
use serde::Serialize;
use std::collections::BTreeMap;

const MAX_BYTES: usize = 16 * 1024 * 1024;
const MAX_ROWS: usize = 256;
const AGAIN: &str = "Open the whole project and review all affected form bindings again.";

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Selection {
    id: usize,
    new: String,
}

pub(crate) struct Baseline {
    pub(super) target: Arc<Target>,
    pub(super) revision: String,
    files: Workspace,
    issued: Option<Issued>,
    pub(super) review: Option<String>,
}

struct Issued {
    revision: String,
    current: String,
    restricted: bool,
    key: String,
    items: Vec<Item>,
}

#[derive(Serialize)]
struct Item {
    id: usize,
    file: String,
    page: String,
    #[serde(flatten)]
    repair: Repair,
}

#[derive(Serialize)]
struct Repair {
    baseline: String,
    binding: String,
    function: String,
    old: String,
    choices: BTreeSet<String>,
    clear: bool,
    focus: bool,
}

impl Item {
    fn select(&self, new: &str) -> Result<FieldRepair, String> {
        if !self.repair.choices.contains(new) {
            return Err(AGAIN.into());
        }
        Ok(FieldRepair {
            path: self.file.clone(),
            page: self.page.clone(),
            form: self.repair.binding.clone(),
            old: self.repair.old.clone(),
            new: new.into(),
        })
    }
}

type Pages = BTreeMap<String, BTreeSet<String>>;

fn scope(project: &Project, selected: &Target) -> Result<Pages, String> {
    let mut result = Pages::new();
    for target in project.targets.lock().map_err(|_| STALE)?.iter() {
        if target.source.parent() == selected.source.parent()
            && target.surfaces.contains(&"page")
            && !target.removed.load(Ordering::Relaxed)
        {
            let path = name(&target.source)?;
            if path.ends_with(".py") && !path.starts_with('.') {
                result
                    .entry(path.to_owned())
                    .or_default()
                    .insert(target.name.clone());
            }
        }
    }
    Ok(result)
}

fn revision(files: &Workspace) -> String {
    let mut hash = Sha256::new();
    for (path, source) in files {
        for value in [path, source] {
            hash.update((value.len() as u64).to_le_bytes());
            hash.update(value.as_bytes());
        }
    }
    format!("{:x}", hash.finalize())
}

// Only pages that already contain success options need to retain sibling
// consumers. Read visible page modules in the same directory once. Skip
// unrelated modules and never retain companion content.
fn collect(project: &Project, selected: &Target, files: &mut Workspace) -> Result<Pages, String> {
    let visible = scope(project, selected)?;
    if visible.len() > MAX_ROWS || files.len() > MAX_ROWS {
        return Err(AGAIN.into());
    }
    let root = selected.source.parent().ok_or(MODULE)?;
    let direct = files.keys().cloned().collect::<BTreeSet<_>>();
    let mut remaining = MAX_BYTES
        .checked_sub(files.values().map(String::len).sum())
        .ok_or(AGAIN)?;
    for path in visible.keys().filter(|p| !direct.contains(*p)) {
        let source = root.join(path);
        let size = std::fs::symlink_metadata(&source).map_err(|_| AGAIN)?.len();
        if size > remaining as u64 {
            return Err(AGAIN.into());
        }
        let bytes = Snapshot::read(&source)?.source_bytes()?;
        remaining = remaining.checked_sub(bytes.len()).ok_or(AGAIN)?;
        let text = String::from_utf8(bytes).map_err(|_| AGAIN)?;
        if (text.contains("clear_on_success") || text.contains("focus_on_success"))
            && hug_source::local_imports(&text, Path::new(path))?
                .iter()
                .any(|p| p.to_str().is_some_and(|s| direct.contains(s)))
        {
            files.insert(path.clone(), text);
        }
    }
    check_imports(root, files)?;
    Ok(visible)
}

impl Baseline {
    pub(super) fn capture(
        project: &Project,
        target: Arc<Target>,
        revision: String,
        mut files: Workspace,
    ) -> Option<Self> {
        let body = files.get(name(&target.source).ok()?)?;
        if !(body.contains("clear_on_success") || body.contains("focus_on_success")) {
            return None;
        }
        collect(project, &target, &mut files).ok()?;
        Some(Self {
            target,
            revision,
            files,
            issued: None,
            review: None,
        })
    }

    pub(super) fn present(
        &mut self,
        project: &Project,
        current: &mut Workspace,
        version: &str,
        document: &mut Value,
    ) -> Result<bool, String> {
        let visible = collect(project, &self.target, current)?;
        if !current.keys().eq(self.files.keys()) {
            return Ok(false);
        }
        let report = hug_author::reconcile(&self.files, current);
        let mut items = vec![];
        for (path, pages) in &visible {
            if !self.files.contains_key(path) {
                continue;
            }
            if !report.impacts.iter().any(|i| {
                i.path == *path && matches!(i.kind, ImpactKind::StaleClear | ImpactKind::StaleFocus)
            }) {
                continue;
            }
            for page in
                hug_source::pages_in_workspace(Path::new(path), &self.files[path], &self.files)?
            {
                if !pages.contains(&page.name) {
                    continue;
                }
                self.rows(&report, path, &page, &mut items)?;
            }
        }
        let selected = name(&self.target.source)?;
        let local: Vec<_> = items
            .iter()
            .filter(|c| c.file == selected && c.page == self.target.name)
            .map(|c| &c.repair)
            .collect();
        if local.is_empty() {
            return Ok(false);
        }
        let restricted = report.impacts.iter().any(|impact| {
            impact.page.as_ref().is_none_or(|p| {
                !visible
                    .get(&impact.path)
                    .is_some_and(|pages| pages.contains(p))
            })
        });
        let key = super::super::reversal::nonce()?;
        document["field_repairs"] = json!(local);
        if items.len() > 1 {
            document["field_batch"] = json!({"baseline":key,"items":items});
        }
        self.issued = Some(Issued {
            revision: version.into(),
            current: revision(current),
            restricted,
            key,
            items,
        });
        self.review = None;
        Ok(true)
    }

    fn rows(
        &self,
        report: &Report,
        path: &str,
        page: &hug_source::PageLayout,
        result: &mut Vec<Item>,
    ) -> Result<(), String> {
        use ImpactKind::*;
        let relevant = report
            .impacts
            .iter()
            .filter(|i| i.path == path && i.page.as_ref() == Some(&page.name));
        if relevant.clone().any(|i| i.kind == Review)
            || !relevant
                .clone()
                .any(|i| matches!(i.kind, StaleFocus | StaleClear))
        {
            return Ok(());
        }
        let mut nodes = vec![&page.root];
        while let Some(node) = nodes.pop() {
            nodes.extend(node.children.iter().rev());
            let (Some(binding), Some(function)) = (&node.binding, &node.target) else {
                continue;
            };
            if node.kind != "form" {
                continue;
            }
            let action = relevant
                .clone()
                .filter(|i| i.function.as_ref() == Some(function));
            let fields = |added: bool| {
                action
                    .clone()
                    .filter(|i| {
                        if added {
                            matches!(i.kind, Added { .. })
                        } else {
                            i.kind == Removed
                        }
                    })
                    .filter_map(|i| i.input.clone())
                    .collect::<BTreeSet<_>>()
            };
            let choices = fields(true);
            if choices.is_empty() {
                continue;
            }
            for old in fields(false) {
                let uses = |property| {
                    node.properties
                        .get(property)
                        .is_some_and(|p| p.value.split(", ").any(|field| field == old))
                };
                let clear = uses("clear_on_success");
                let focus = uses("focus_on_success");
                if clear || focus {
                    if result.len() >= MAX_ROWS
                        || choices.len() > MAX_ROWS
                        || choices.iter().map(String::len).sum::<usize>() > 64 * 1024
                    {
                        return Err(AGAIN.into());
                    }
                    result.push(Item {
                        id: result.len(),
                        file: path.into(),
                        page: page.name.clone(),
                        repair: Repair {
                            baseline: self.revision.clone(),
                            binding: binding.clone(),
                            function: function.clone(),
                            old,
                            choices: choices.clone(),
                            clear,
                            focus,
                        },
                    });
                }
            }
        }
        Ok(())
    }

    pub(super) fn propose(
        &self,
        project: &Project,
        version: &str,
        files: &Workspace,
        op: &Operation,
        affected: &mut Vec<(String, String)>,
    ) -> Result<hug_author::Proposal, String> {
        let issued = self.issued.as_ref().ok_or(STALE)?;
        if issued.revision != version {
            return Err(STALE.into());
        }
        let current: Workspace = self
            .files
            .keys()
            .map(|p| Ok((p.clone(), files.get(p).ok_or(STALE)?.clone())))
            .collect::<Result<_, &str>>()?;
        if revision(&current) != issued.current {
            return Err(STALE.into());
        }
        let path = name(&self.target.source)?;
        let page = &self.target.name;
        let mut chosen = vec![];
        match op {
            Operation::RepairField {
                baseline,
                binding,
                old,
                new,
            } if *baseline == self.revision => {
                let item = issued
                    .items
                    .iter()
                    .find(|i| {
                        i.file == path
                            && &i.page == page
                            && i.repair.binding == *binding
                            && i.repair.old == *old
                    })
                    .ok_or(AGAIN)?;
                chosen.push(item.select(new)?);
            }
            Operation::RepairFields { baseline, choices }
                if *baseline == issued.key
                    && choices.len() == issued.items.len()
                    && choices.len() > 1 =>
            {
                let mut ids = BTreeSet::new();
                for choice in choices {
                    if !ids.insert(choice.id) {
                        return Err(AGAIN.into());
                    }
                    chosen.push(
                        issued
                            .items
                            .get(choice.id)
                            .ok_or(AGAIN)?
                            .select(&choice.new)?,
                    );
                }
            }
            _ => return Err(STALE.into()),
        }
        let visible = scope(project, &self.target)?;
        let mut destinations = BTreeSet::new();
        for c in &chosen {
            if !visible.get(&c.path).is_some_and(|p| p.contains(&c.page)) {
                return Err(AGAIN.into());
            }
            if c.path != path || &c.page != page {
                destinations.insert((c.path.clone(), c.page.clone()));
            }
        }
        affected.extend(destinations);
        // An unselected binding can appear in diagnostics. Keep its name
        // out of a restricted launch, including error messages.
        let mut plan = hug_author::repair_fields(&self.files, &current, &chosen)
            .map_err(|_| AGAIN.to_owned())?;
        if issued.restricted {
            // The framework may also mention other pages in this module.
            // Never project out-of-scope diagnostics into a restricted view.
            plan.review = chosen
                .iter()
                .map(|c| {
                    format!(
                        "Check the success settings for {}.{} in {} when replacing {} with {}.",
                        c.page, c.form, c.path, c.old, c.new
                    )
                })
                .collect();
            plan.review.push(
                "Review unresolved pages and separate signature changes in Python before running."
                    .into(),
            );
        }
        Ok(plan)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    const PAGE: &str = r#"import hug
from posts import send

@hug.page("/")
def home():
    editor = hug.form(send, clear_on_success=["text"], focus_on_success='text')  # text stays
    return hug.column(hug.heading("Compose"), editor)
"#;
    const ACTION: &str = "def send(text: str): raise RuntimeError('private-canary')\n";
    const NEW: &str = "def send(message: str, title: str): raise RuntimeError('private-canary')\n";

    fn workspace(sibling: bool) -> (tempfile::TempDir, Project) {
        let dir = tempfile::tempdir().unwrap();
        let second = PAGE
            .replace("home()", "reply()")
            .replace("page(\"/\")", "page(\"/reply\")")
            .replace("Compose", "Reply");
        if sibling {
            fs::write(dir.path().join("reply.py"), second.replace('\n', "\r\n")).unwrap();
            fs::write(dir.path().join("app.py"), PAGE).unwrap();
        } else {
            fs::write(
                dir.path().join("app.py"),
                format!("{PAGE}\n{}", second.split_once("\n\n").unwrap().1),
            )
            .unwrap();
        }
        fs::write(dir.path().join("posts.py"), ACTION).unwrap();
        let project = Project::discover(dir.path()).unwrap();
        (dir, project)
    }

    fn start(project: &Project) -> (String, Value) {
        let original = project.open_target(0).unwrap();
        assert!(original["field_batch"].is_null());
        fs::write(project.root.join("posts.py"), NEW).unwrap();
        let stale = project.open_target(0).unwrap();
        assert!(!stale.to_string().contains("private-canary"));
        let batch = &stale["field_batch"];
        assert_eq!(batch["items"].as_array().unwrap().len(), 2);
        assert_eq!(batch["items"][0]["page"], "home");
        assert_eq!(batch["items"][1]["page"], "reply");
        for i in 0..2 {
            let item = &batch["items"][i];
            assert_eq!(item["id"], i);
            assert_eq!(item["old"], "text");
            assert_eq!(item["choices"], json!(["message", "title"]));
        }
        let op = json!({"kind":"repair_fields","baseline":batch["baseline"],
            "choices":[{"id":0,"new":"message"},{"id":1,"new":"title"}]});
        (stale["revision"].as_str().unwrap().to_owned(), op)
    }

    fn review(project: &Project, rev: &str, op: &Value) -> Result<Value, String> {
        project.manage(
            0,
            rev,
            serde_json::from_value(op.clone()).unwrap(),
            Mode::Review,
            None,
            false,
        )
    }

    fn save(project: &Project, rev: &str, op: &Value, review: &Value) -> Result<Value, String> {
        project.manage(
            0,
            rev,
            serde_json::from_value(op.clone()).unwrap(),
            Mode::Save,
            Some(review["digest"].as_str().unwrap().into()),
            true,
        )
    }

    fn reverse(project: &Project, saved: &Value, paired: bool) -> Value {
        let key = saved["reverse"].as_str().unwrap();
        let plan = project.reverse(key, None, false).unwrap();
        assert_eq!(plan["name"], "home");
        assert_eq!(plan["settings"], "app.py");
        assert_eq!(plan["affected"][0]["name"], "reply");
        if paired {
            assert_eq!(plan["affected"][0]["file"], "reply.py");
            assert_eq!(plan["files"].as_array().unwrap().len(), 2);
        }
        project
            .reverse(key, Some(plan["digest"].as_str().unwrap().into()), true)
            .unwrap()
    }

    #[test]
    fn explicit_assignments_over_multiple_pages_keep_the_implementation_and_undo_as_one() {
        for sibling in [false, true] {
            let (_dir, project) = workspace(sibling);
            let (rev, op) = start(&project);
            let snapshot =
                || ["app.py", "reply.py", "posts.py"].map(|f| fs::read(project.root.join(f)).ok());
            let original = snapshot();
            let plan = review(&project, &rev, &op).unwrap();
            assert_eq!(plan["affected"].as_array().unwrap().len(), 1);
            assert_eq!(plan["affected"][0]["name"], "reply");
            assert!(plan["affected"][0]["html"]
                .as_str()
                .unwrap()
                .contains("Reply"));
            assert_eq!(plan["settings"], "app.py");
            assert_eq!(plan["name"], "home");
            assert!(!plan.to_string().contains("private-canary"));
            if sibling {
                assert_eq!(plan["files"][0]["path"], "app.py");
                assert_eq!(plan["files"][1]["path"], "reply.py");
                assert!(
                    plan["files"][1]["diff"]
                        .as_str()
                        .unwrap()
                        .contains("['title']")
                        || plan["files"][1]["diff"]
                            .as_str()
                            .unwrap()
                            .contains("[\"title\"]")
                );
            }
            assert_eq!(snapshot(), original);
            let saved = save(&project, &rev, &op, &plan).unwrap();
            let applied = snapshot();
            let first = fs::read_to_string(project.root.join("app.py")).unwrap();
            assert!(first.contains("focus_on_success='message')  # text stays"));
            let second =
                fs::read_to_string(
                    project
                        .root
                        .join(if sibling { "reply.py" } else { "app.py" }),
                )
                .unwrap();
            assert!(second.contains("focus_on_success='title')  # text stays"));
            assert_eq!(
                fs::read_to_string(project.root.join("posts.py")).unwrap(),
                NEW
            );
            let redo = reverse(&project, &saved, sibling);
            assert_eq!(snapshot(), original);
            reverse(&project, &redo, sibling);
            assert_eq!(snapshot(), applied);
        }
    }

    #[test]
    fn omitted_duplicate_forged_and_retired_choices_cannot_authorize_a_group() {
        let (_dir, project) = workspace(true);
        let (rev, op) = start(&project);
        for invalid in [
            json!([{"id":0,"new":"message"}]),
            json!([{"id":0,"new":"message"},{"id":0,"new":"title"}]),
            json!([{"id":0,"new":"message"},{"id":1,"new":"_private"}]),
            json!([{"id":0,"new":"message"},{"id":2,"new":"title"}]),
        ] {
            let mut bad = op.clone();
            bad["choices"] = invalid;
            assert!(review(&project, &rev, &bad).is_err());
        }
        let mut bad = op.clone();
        bad["choices"][0]["file"] = json!("outside.py");
        assert!(serde_json::from_value::<Operation>(bad).is_err());
        let pending = review(&project, &rev, &op).unwrap();
        let recent = review(&project, &rev, &op).unwrap();
        assert!(save(&project, &rev, &op, &pending).is_err());
        project.open_target(0).unwrap();
        assert!(save(&project, &rev, &op, &recent).is_err());
        assert!(review(&project, &rev, &op).is_err());
        assert_eq!(
            fs::read_to_string(project.root.join("app.py")).unwrap(),
            PAGE
        );
    }

    #[test]
    fn changed_second_module_or_companion_blocks_confirmation_and_grouped_undo() {
        for file in [
            "reply.py",
            "reply.hug.toml",
            "posts.py",
            "posts.hug.toml",
            "new_page.py",
        ] {
            for undo in [false, true] {
                let (_dir, project) = workspace(true);
                let (rev, op) = start(&project);
                let plan = review(&project, &rev, &op).unwrap();
                let token = undo.then(|| {
                    let saved = save(&project, &rev, &op, &plan).unwrap();
                    saved["reverse"].as_str().unwrap().to_owned()
                });
                let first = fs::read(project.root.join("app.py")).unwrap();
                let changed = project.root.join(file);
                fs::write(&changed, "# external edit\n").unwrap();
                if let Some(key) = token {
                    assert!(project.reverse(&key, None, false).is_err());
                } else {
                    assert!(save(&project, &rev, &op, &plan).is_err(), "{file}");
                }
                assert_eq!(fs::read(project.root.join("app.py")).unwrap(), first);
                assert_eq!(fs::read_to_string(changed).unwrap(), "# external edit\n");
            }
        }
    }
}
