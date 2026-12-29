//! Read through hug, edit sparse TOML, then ask hug to validate the exact candidate.
use crate::{layout, pages, repair, storage::Snapshot};
use hug_render::{describe_presentation, load_presentation, preview, Presentation};
use hug_source::Symbol;
use serde::Deserialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use similar::TextDiff;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
mod adaptive;
mod creation;
mod examples;
mod filters;
#[cfg(unix)]
mod image;
mod management;
mod page_styles;
pub(crate) use management::{check_imports, preview_page, provider, workspace_inputs};
mod rescan;
mod reversal;
mod signature;
mod site;
mod sketch_functions;
pub(crate) use hug_author::existing_site;
pub(crate) use site::site_routes;
mod stub_save;
mod website;

const INVALID: &str = "Saved settings do not match this form. Check the sibling .hug.toml file for stale field names, unsupported properties and syntax errors.";
const STALE: &str = "The source or settings changed. Compare with disk before saving.";
const MISSING: &str =
    "Function unavailable. Check for a rename or a change to __all__, then reopen the project.";

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "lowercase", deny_unknown_fields)]
pub enum Action {
    #[serde(rename = "project_tree")]
    ProjectTree {
        module: String,
    },
    #[serde(rename = "project_search")]
    ProjectSearch {
        query: String,
    },
    #[serde(rename = "project_browser_review")]
    ProjectBrowserReview {
        package: String,
        surface: crate::run::Surface,
    },
    #[serde(rename = "project_browser_start")]
    ProjectBrowserStart {
        package: String,
        approval: String,
        trust: bool,
    },
    #[serde(rename = "adaptive_run_review")]
    AdaptiveRunReview {
        focus: Option<crate::run::Focus>,
        scope: String,
        visual_revision: Option<String>,
        surface: crate::run::Surface,
    },
    #[serde(rename = "adaptive_run")]
    AdaptiveRun {
        scope: String,
        approval: String,
        trust: bool,
    },
    #[serde(rename = "adaptive_scope")]
    AdaptiveScope {
        scope: String,
        scope_revision: Option<String>,
    },
    #[serde(rename = "adaptive_layout")]
    AdaptiveLayout(Box<adaptive::Edit>),
    #[serde(rename = "adaptive_refresh")]
    AdaptiveRefresh(adaptive::RefreshEdit),
    #[serde(rename = "reference_label")]
    ReferenceLabel(adaptive::LabelEdit),
    #[serde(rename = "reference_link")]
    ReferenceLink(adaptive::LinkEdit),
    Sketch(Box<adaptive::Sketch>),
    #[serde(rename = "adaptive_undo")]
    AdaptiveUndo {
        digest: Option<String>,
        #[serde(default)]
        acknowledged: bool,
    },
    Library {
        module: Option<String>,
    },
    LibraryInspectReview {
        module: String,
        name: String,
        revision: String,
    },
    LibraryInspect {
        approval: String,
        trust: bool,
    },
    LibraryPages {},
    LibraryForm(Box<crate::library::Form>),
    LibraryUndo(crate::library::Undo),
    LibraryReview {
        module: String,
        name: String,
        revision: String,
        surface: crate::run::Surface,
        types: std::collections::BTreeMap<String, String>,
    },
    LibraryRun {
        approval: String,
        trust: bool,
    },
    #[serde(rename = "page_style")]
    PageStyle(page_styles::Edit),
    #[serde(rename = "page_style_undo")]
    PageStyleUndo(page_styles::Undo),
    Website(website::Edit),
    WebsiteUndo(website::Reverse),
    Project,
    Rescan {},
    #[serde(rename = "sketch_signature")]
    SketchSignature {
        signature: signature::Signature,
    },
    #[serde(rename = "sketch_functions")]
    SketchFunctions {
        signatures: Vec<signature::Signature>,
        mode: pages::Mode,
        digest: Option<String>,
        #[serde(default)]
        acknowledged: bool,
    },
    #[serde(rename = "sketch_functions_undo")]
    SketchFunctionsUndo {
        signatures: Vec<signature::Signature>,
        digest: Option<String>,
        #[serde(default)]
        acknowledged: bool,
    },
    Stub {
        signature: signature::Signature,
        page: Option<stub_save::Page>,
        mode: pages::Mode,
        digest: Option<String>,
        #[serde(default)]
        acknowledged: bool,
    },
    Actors,
    Suggest {
        path: String,
        name: String,
        route: String,
        targets: Vec<usize>,
    },
    Create {
        intent: hug_author::Intent,
        promotion: Option<Box<creation::Promotion>>,
        #[serde(default)]
        siblings: Vec<hug_author::Intent>,
        #[serde(default)]
        navigation: Vec<(String, String)>,
        #[serde(default)]
        include_controls: bool,
        #[serde(default)]
        filters: Vec<filters::Selection>,
        actor: Option<hug_author::Target>,
        mode: pages::Mode,
        digest: Option<String>,
        #[serde(default)]
        acknowledged: bool,
        #[serde(default)]
        remember: bool,
    },
    Reverse {
        token: String,
        digest: Option<String>,
        #[serde(default)]
        acknowledged: bool,
    },
    #[cfg(unix)]
    #[serde(rename = "image_preview")]
    ImagePreview {
        target: usize,
        revision: String,
        path: Vec<usize>,
    },
    Manage {
        target: usize,
        revision: String,
        operation: management::Operation,
        mode: pages::Mode,
        digest: Option<String>,
        #[serde(default)]
        acknowledged: bool,
    },
    Location {
        target: usize,
        revision: String,
        section: Option<String>,
    },
    Jump {
        target: usize,
        revision: String,
        section: Option<String>,
    },
    HistoryInfo,
    ForgetHistory,
    History {
        target: usize,
        digest: Option<String>,
    },
    ExampleChange {
        target: usize,
        revision: String,
        example_revision: Option<String>,
        edit: examples::Edit,
        digest: Option<String>,
        #[serde(default)]
        acknowledged: bool,
    },
    ExampleUndo {
        target: usize,
        token: String,
        digest: Option<String>,
        #[serde(default)]
        acknowledged: bool,
    },
    InterfaceTest {
        target: usize,
        revision: String,
        approval: Option<String>,
        case: Option<usize>,
        adapter: Option<String>,
        #[serde(default)]
        trust: bool,
    },
    ExampleTest {
        target: usize,
        revision: String,
        id: String,
        approval: Option<String>,
        #[serde(default)]
        trust: bool,
        #[serde(default)]
        show_result: bool,
    },
    StubExample {
        target: usize,
        revision: String,
        id: String,
        signature: signature::Signature,
    },
    ExamplePreview {
        target: usize,
        revision: String,
        id: String,
    },
    RunReview {
        page_param: Option<String>,
        focus_node: Option<String>,
        surface: Option<crate::run::Surface>,
        target: usize,
        revision: String,
    },
    Run {
        target: usize,
        revision: String,
        approval: String,
        trust: bool,
    },
    ExtensionPanels {},
    RunStatus,
    Stop {
        id: String,
    },
    Layout {
        target: usize,
        revision: String,
        edits: Vec<layout::Edit>,
        actor: Option<hug_author::Target>,
        mode: pages::Mode,
        digest: Option<String>,
    },
    Repair {
        target: usize,
        revision: String,
        plan: repair::Plan,
        mode: repair::Mode,
        digest: Option<String>,
    },
    Open {
        target: usize,
    },
    Status {
        target: usize,
    },
    Preview {
        target: usize,
        revision: String,
        overrides: Value,
    },
    Review {
        target: usize,
        revision: String,
        overrides: Value,
    },
    Save {
        target: usize,
        revision: String,
        overrides: Value,
        digest: String,
    },
}

pub struct Project {
    root: PathBuf,
    scope: rescan::Scope,
    overview: Mutex<Option<adaptive::Overview>>,
    arrangement: Mutex<adaptive::State>,
    targets: Mutex<Vec<Arc<Target>>>,
    history: Mutex<Option<creation::History>>,
    reversal: Mutex<Option<reversal::Reversal>>,
    example_undo: Mutex<Option<examples::Undo>>,
    page_styles: Mutex<page_styles::State>,
    website: Mutex<website::State>,
    stub_reversal: Mutex<Option<stub_save::Reversal>>,
    functions: Mutex<sketch_functions::State>,
    page_baseline: Mutex<Option<management::Baseline>>,
    watch: Mutex<pages::Watch>,
}

struct Target {
    source: PathBuf,
    name: String,
    line: usize,
    removed: std::sync::atomic::AtomicBool,
    retired_by_scan: bool,
    fields: Vec<String>,
    filters: Vec<String>,
    table_columns: Vec<String>,
    standalone_only: bool,
    has_private_input: bool,
    success_inputs: Vec<String>,
    surfaces: Vec<&'static str>,
    baseline: Arc<Mutex<Option<repair::Baseline>>>,
}

impl From<Symbol> for Target {
    fn from(s: Symbol) -> Self {
        // The source projection also describes single record results.
        // Only offer names from declared rows, never from example values.
        let table_columns = s
            .output_fields
            .filter(|_| {
                s.authored_surfaces.is_empty()
                    && s.warnings.is_empty()
                    && s.return_type
                        .as_deref()
                        .is_some_and(|t| t.starts_with("list[") || t.starts_with("hug.Page["))
            })
            .into_iter()
            .flatten()
            // hug-author accepts only ASCII identifiers for new table columns.
            .filter(|field| field.name.is_ascii())
            .map(|field| field.name)
            .collect();
        Self {
            table_columns,
            source: s.path,
            name: s.name,
            line: s.line,
            removed: std::sync::atomic::AtomicBool::new(false),
            retired_by_scan: false,
            has_private_input: s.has_private_input,
            standalone_only: s.fields.iter().any(|f| f.has_file_hint()),
            success_inputs: s
                .fields
                .iter()
                .filter(|f| f.control.is_some())
                .map(|f| f.name.clone())
                .collect(),
            filters: s
                .fields
                .iter()
                .filter(|f| f.table_filter())
                .map(|f| f.name.clone())
                .collect(),
            fields: s.fields.into_iter().map(|f| f.name).collect(),
            surfaces: s.authored_surfaces,
            baseline: Arc::default(),
        }
    }
}

impl Project {
    pub fn discover(path: &Path) -> Result<Self, String> {
        let root = path
            .canonicalize()
            .map_err(|_| "Select a readable project directory.")?;
        let (mut symbols, page) = adaptive::scan(&root)?;
        symbols.retain(|s| s.public && s.path.starts_with(&root));
        let overview = adaptive::Overview::build(&root, &mut symbols, true, page);
        let targets = symbols
            .into_iter()
            .map(|s| Arc::new(Target::from(s)))
            .collect();
        Ok(Self {
            scope: rescan::Scope::Directory,
            overview: Mutex::new(overview),
            root,
            targets: Mutex::new(targets),
            arrangement: Mutex::default(),
            history: Mutex::default(),
            reversal: Mutex::default(),
            example_undo: Mutex::default(),
            page_styles: Mutex::default(),
            website: Mutex::default(),
            stub_reversal: Mutex::default(),
            functions: Mutex::default(),
            page_baseline: Mutex::default(),
            watch: Mutex::default(),
        })
    }

    pub fn file(path: &Path) -> Result<Self, String> {
        let root = path
            .parent()
            .filter(|_| path.is_absolute())
            .ok_or(MISSING)?
            .to_owned();
        if path.canonicalize().as_deref().ok() != Some(path) {
            return Err(MISSING.into());
        }
        if !path.is_file() || !path.extension().is_some_and(|ext| ext == "py") {
            return Err(MISSING.into());
        }
        let (mut symbols, page) = hug_source::adaptive::module(path)?;
        symbols.retain(|s| s.public && s.path == path);
        let overview = adaptive::Overview::build(&root, &mut symbols, false, page);
        let targets = symbols
            .into_iter()
            .map(|s| Arc::new(Target::from(s)))
            .collect();
        Ok(Self {
            scope: rescan::Scope::File(path.into()),
            overview: Mutex::new(overview),
            root,
            targets: Mutex::new(targets),
            arrangement: Mutex::default(),
            history: Mutex::default(),
            reversal: Mutex::default(),
            example_undo: Mutex::default(),
            page_styles: Mutex::default(),
            website: Mutex::default(),
            stub_reversal: Mutex::default(),
            functions: Mutex::default(),
            page_baseline: Mutex::default(),
            watch: Mutex::default(),
        })
    }

    pub fn one(path: &Path, name: &str) -> Result<Self, String> {
        let root = path
            .parent()
            .filter(|_| path.is_absolute())
            .ok_or(MISSING)?
            .to_owned();
        let symbol = find(path, name)?;
        Ok(Self {
            scope: rescan::Scope::Function(path.into(), name.into()),
            overview: Mutex::default(),
            root,
            targets: Mutex::new(vec![Arc::new(symbol.into())]),
            arrangement: Mutex::default(),
            history: Mutex::default(),
            reversal: Mutex::default(),
            example_undo: Mutex::default(),
            page_styles: Mutex::default(),
            website: Mutex::default(),
            stub_reversal: Mutex::default(),
            functions: Mutex::default(),
            page_baseline: Mutex::default(),
            watch: Mutex::default(),
        })
    }

    fn target(&self, id: usize) -> Result<Arc<Target>, String> {
        self.targets
            .lock()
            .map_err(|_| STALE)?
            .get(id)
            .filter(|target| !target.removed.load(std::sync::atomic::Ordering::Relaxed))
            .cloned()
            .ok_or_else(|| MISSING.into())
    }

    fn source_target(&self, id: usize, section: Option<&str>) -> Result<Arc<Target>, String> {
        let target = self.target(id)?;
        if let Some(name) = section {
            if !self.visible_sections(&target)?.contains(name) {
                return Err("Open the whole file to choose this section.".into());
            }
        }
        Ok(target)
    }

    pub fn handle(
        &self,
        action: Action,
        runner: &Mutex<crate::run::Runner>,
    ) -> Result<Value, String> {
        // Serialize a run start with grouped commits. No child should
        // observe half of a staged change through this editor.
        let control = || {
            runner.try_lock().map_err(|_| {
                "Another application operation is in progress. Try again shortly.".to_owned()
            })
        };
        let require_clear = || {
            if !crate::transaction::pending(&self.root, self.scope.recursive())?.is_empty() {
                return Err(crate::transaction::RECOVERY.to_owned());
            }
            Ok(())
        };
        let grouped = || {
            require_clear()?;
            let mut guard = control()?;
            if guard.status()?["running"] == true {
                return Err(
                    "Stop the running application before changing its Python files.".to_owned(),
                );
            }
            Ok(guard)
        };
        let (id, revision, overrides, digest) = match action {
            Action::RunReview {
                page_param,
                focus_node,
                target,
                revision,
                surface,
            } => {
                let mut runner = control()?;
                let t = self.target(target)?;
                return runner.review_local(
                    target,
                    &t.source,
                    &t.name,
                    &revision,
                    surface,
                    crate::run::Local {
                        sections: focus_node
                            .as_ref()
                            .map(|_| self.visible_sections(&t))
                            .transpose()?
                            .unwrap_or_default(),
                        page_param,
                        focus_node,
                        root: self.scope.recursive().then_some(self.root.as_path()),
                    },
                );
            }
            Action::Run {
                target,
                revision,
                approval,
                trust,
            } => {
                let mut runner = control()?;
                require_clear()?;
                // A refresh can retire a target without changing its bytes.
                self.target(target)?;
                return runner.start(target, &revision, &approval, trust);
            }
            Action::ExtensionPanels {} => {
                return Err("Use the Studio host to view extension panels.".into())
            }
            Action::RunStatus => return control()?.status(),
            Action::Stop { id } => return control()?.stop(&id),
            Action::SketchSignature { signature } => {
                // No path reservation or save receipt until an explicit stub review.
                let stub = signature::generate(&signature)?;
                signature::symbol(&signature, &stub)?;
                return Ok(serde_json::json!({"valid":true}));
            }
            Action::SketchFunctions {
                signatures,
                mode,
                digest,
                acknowledged,
            } => {
                let _guard = if matches!(mode, pages::Mode::Save) {
                    Some(grouped()?)
                } else {
                    None
                };
                return self.sketch_functions(&signatures, mode, digest.as_deref(), acknowledged);
            }
            Action::SketchFunctionsUndo {
                signatures,
                digest,
                acknowledged,
            } => {
                let _guard = if digest.is_some() {
                    Some(grouped()?)
                } else {
                    None
                };
                return self.reverse_functions(&signatures, digest.as_deref(), acknowledged);
            }
            Action::Stub {
                signature,
                page,
                mode,
                digest,
                acknowledged,
            } => {
                let _guard = if matches!(mode, pages::Mode::Save) {
                    Some(grouped()?)
                } else {
                    None
                };
                return self.stub(signature, page, mode, digest, acknowledged);
            }
            Action::Suggest {
                path,
                name,
                route,
                targets,
            } => return self.suggest_page(&path, &name, &route, &targets),
            Action::Create {
                intent,
                promotion,
                siblings,
                navigation,
                include_controls,
                filters,
                actor,
                mode,
                digest,
                acknowledged,
                remember,
            } => {
                let _guard = if matches!(mode, pages::Mode::Save) {
                    Some(grouped()?)
                } else {
                    None
                };
                let linked = include_controls || !siblings.is_empty() || !navigation.is_empty();
                let draft = if let Some(promotion) = promotion {
                    if linked || actor.is_some() || !filters.is_empty() {
                        return Err("Copy the saved tools to one public page without filters or a provider.".into());
                    }
                    creation::Draft::Promoted {
                        intent,
                        promotion: *promotion,
                    }
                } else if linked {
                    if actor.is_some() || !filters.is_empty() {
                        return Err("Connected pages cannot include a provider or filters.".into());
                    }
                    creation::Draft::Connected {
                        intent,
                        siblings,
                        navigation,
                        include_controls,
                    }
                } else if actor.is_some() || !filters.is_empty() {
                    creation::Draft::Configured {
                        intent,
                        actor,
                        filters,
                    }
                } else {
                    creation::Draft::Public(intent)
                };
                return self.create(draft, mode, digest, acknowledged, remember);
            }
            Action::Reverse {
                token,
                digest,
                acknowledged,
            } => {
                let _guard = if digest.is_some() {
                    Some(grouped()?)
                } else {
                    None
                };
                if token.starts_with("stub-") {
                    return self.reverse_stub(&token, digest, acknowledged);
                }
                return self.reverse(&token, digest, acknowledged);
            }
            Action::PageStyle(edit) => {
                let _guard = grouped()?;
                return self.page_style(edit);
            }
            Action::PageStyleUndo(edit) => {
                let _guard = grouped()?;
                return self.page_style_undo(edit);
            }
            Action::Website(edit) => {
                let _guard = if matches!(edit.mode, pages::Mode::Save) {
                    Some(grouped()?)
                } else {
                    None
                };
                return self.edit_website(edit);
            }
            Action::WebsiteUndo(edit) => {
                let _guard = if edit.digest.is_some() {
                    Some(grouped()?)
                } else {
                    None
                };
                return self.reverse_website(edit);
            }
            #[cfg(unix)]
            Action::ImagePreview {
                target,
                revision,
                path,
            } => {
                require_clear()?;
                let thumbnail = self.image_preview(target, &revision, &path)?;
                require_clear()?;
                return Ok(thumbnail);
            }
            Action::Manage {
                target,
                revision,
                operation,
                mode,
                digest,
                acknowledged,
            } => {
                let _guard = if matches!(mode, pages::Mode::Save) {
                    Some(grouped()?)
                } else {
                    None
                };
                return self.manage(target, &revision, operation, mode, digest, acknowledged);
            }
            Action::Location {
                target,
                revision,
                section,
            } => {
                let t = self.source_target(target, section.as_deref())?;
                return crate::jump::location(
                    &self.root,
                    &t.source,
                    &t.name,
                    &revision,
                    section.as_deref(),
                    self.unfinished_line(target, &revision),
                );
            }
            Action::Jump {
                target,
                revision,
                section,
            } => {
                let t = self.source_target(target, section.as_deref())?;
                return crate::jump::open(
                    &self.root,
                    &t.source,
                    &t.name,
                    &revision,
                    section.as_deref(),
                    self.unfinished_line(target, &revision),
                );
            }
            Action::HistoryInfo => return self.history_info(),
            Action::ForgetHistory => return self.forget_history(),
            Action::History { target, digest } => {
                let _guard = if digest.is_some() {
                    Some(grouped()?)
                } else {
                    None
                };
                return self.history(target, digest);
            }
            Action::LibraryPages {}
            | Action::LibraryInspectReview { .. }
            | Action::LibraryInspect { .. }
            | Action::LibraryForm(_)
            | Action::LibraryUndo(_)
            | Action::Library { .. }
            | Action::LibraryReview { .. }
            | Action::LibraryRun { .. } => {
                return Err("Start hug design with a library name.".into())
            }
            Action::ProjectBrowserReview { .. } | Action::ProjectBrowserStart { .. } => {
                if !self.scope.recursive() {
                    return Err("Open a project directory to browse packages.".into());
                }
                return crate::folder::picker(&self.root, action, runner);
            }
            Action::AdaptiveRunReview {
                focus,
                scope,
                surface,
                visual_revision,
            } => {
                require_clear()?;
                let mut runner = control()?;
                let functions = self.module_functions(&scope)?;
                return runner.module_review(
                    &self.root,
                    &scope,
                    surface,
                    &functions,
                    self.scope.recursive(),
                    (visual_revision.as_deref(), focus),
                );
            }
            Action::AdaptiveRun {
                scope,
                approval,
                trust,
            } => {
                require_clear()?;
                return control()?.module_start(&scope, &approval, trust);
            }
            Action::AdaptiveScope {
                scope,
                scope_revision,
            } => {
                require_clear()?;
                return self.adaptive_scope(&scope, scope_revision.as_deref());
            }
            Action::Sketch(draft) => {
                let _guard = grouped()?;
                return self.sketch(*draft);
            }
            Action::AdaptiveRefresh(edit) => {
                let _guard = grouped()?;
                return self.edit_declaration(adaptive::SourceEdit::Refresh(edit));
            }
            Action::ReferenceLink(edit) => {
                let _guard = grouped()?;
                return self.edit_declaration(adaptive::SourceEdit::Link(edit));
            }
            Action::ReferenceLabel(edit) => {
                let _guard = grouped()?;
                return self.edit_declaration(adaptive::SourceEdit::Label(edit));
            }
            Action::AdaptiveLayout(edit) => {
                let _guard = grouped()?;
                return self.arrange(edit);
            }
            Action::AdaptiveUndo {
                digest,
                acknowledged,
            } => {
                let _guard = grouped()?;
                return self.reverse_arrangement(digest, acknowledged);
            }
            Action::ProjectTree { module } if module.is_empty() => {
                return Ok(json!({"deferred":false}))
            }
            Action::ProjectTree { .. } | Action::ProjectSearch { .. } => {
                return Err("Browse the current project in the editor.".into())
            }
            Action::Project => return self.catalog(false),
            Action::Rescan {} | Action::Actors => {
                // New page needs current inputs and providers together. Reuse
                // the picker's stable IDs, launch scope and grouped save lock.
                let mut runner = control()?;
                let mut catalog = self.catalog(true)?;
                runner.retain_review(|id, helper| {
                    self.target(id).is_ok_and(|target| {
                        helper.is_none_or(|name| {
                            self.visible_sections(&target)
                                .is_ok_and(|sections| sections.contains(name))
                        })
                    })
                });
                if matches!(action, Action::Actors) {
                    catalog["actors"] = self.actors()?;
                }
                return Ok(catalog);
            }
            Action::Layout {
                target,
                revision,
                edits,
                actor,
                mode,
                digest,
            } => {
                let saving = matches!(mode, pages::Mode::Save);
                let _guard = if saving { Some(grouped()?) } else { None };
                let t = self.target(target)?;
                let result = pages::change(
                    &t.source,
                    &t.name,
                    &revision,
                    &edits,
                    actor.as_ref(),
                    mode,
                    digest,
                )?;
                return if saving {
                    self.present_target(t, result)
                } else {
                    Ok(result)
                };
            }
            Action::Repair {
                target,
                revision,
                plan,
                mode,
                digest,
            } => {
                if matches!(mode, repair::Mode::Save) {
                    require_clear()?;
                }
                return self.target(target)?.repair(&revision, &plan, mode, digest);
            }
            Action::ExampleChange {
                target,
                revision,
                example_revision,
                edit,
                digest,
                acknowledged,
            } => {
                let _guard = grouped()?;
                return self.edit_examples(
                    target,
                    &revision,
                    example_revision,
                    edit,
                    digest,
                    acknowledged,
                );
            }
            Action::ExampleUndo {
                target,
                token,
                digest,
                acknowledged,
            } => {
                let _guard = grouped()?;
                return self.undo_examples(target, &token, digest, acknowledged);
            }
            Action::InterfaceTest {
                target,
                revision,
                approval,
                case,
                adapter,
                trust,
            } => {
                let mut runner = grouped()?;
                let t = self.target(target)?;
                return match (approval, case, adapter, trust) {
                    (None, None, None, false) => {
                        runner.plan_interfaces(target, &t.source, &t.name, &revision)
                    }
                    (Some(token), case, adapter, trust) => runner.test_interface(
                        target,
                        &revision,
                        &token,
                        case,
                        adapter.as_deref(),
                        trust,
                    ),
                    _ => Err(
                        "Review the saved interface cases and choose one declared check.".into(),
                    ),
                };
            }
            Action::ExampleTest {
                target,
                revision,
                id,
                approval,
                trust,
                show_result,
            } => {
                let mut runner = grouped()?;
                let t = self.target(target)?;
                let check = || examples::selected(&t, &revision, &id);
                return match (approval, trust) {
                    (None, false) if !show_result => {
                        runner.review_example(target, &t.source, &t.name, &revision, &id, check()?)
                    }
                    (Some(token), trust) => runner.test_example(
                        target,
                        &revision,
                        &id,
                        &token,
                        trust,
                        show_result,
                        check,
                    ),
                    _ => Err("Review one example before running it.".into()),
                };
            }
            Action::StubExample {
                target,
                revision,
                id,
                signature,
            } => {
                let t = self.target(target)?;
                return examples::draft(&t, &revision, &id, &signature);
            }
            Action::ExamplePreview {
                target,
                revision,
                id,
            } => {
                let selected = self.target(target)?;
                return examples::load(&selected, &revision, &id);
            }
            Action::Status { target } => {
                let t = self.target(target)?;
                let snapshot = Snapshot::read(&t.source)?;
                if t.surfaces.contains(&"page") {
                    let revision = self
                        .watch
                        .lock()
                        .map_err(|_| STALE)?
                        .revision(&t.source, &snapshot)?;
                    return Ok(json!({"revision": revision}));
                }
                let baseline = t.baseline.lock().map_err(|_| STALE)?;
                let revision = baseline
                    .as_ref()
                    .and_then(|b| b.issued_revision(&snapshot))
                    .unwrap_or(snapshot.revision());
                let mut status = json!({"revision":revision});
                examples::observe(&mut status, &snapshot.examples(&t.name));
                return Ok(status);
            }
            Action::Open { target } => return self.open_target(target),
            Action::Preview {
                target,
                revision,
                overrides,
            } => {
                let change = self.target(target)?.change(&revision, overrides)?;
                return Ok(json!({"html":change.html}));
            }
            Action::Review {
                target,
                revision,
                overrides,
            } => (target, revision, overrides, None),
            Action::Save {
                target,
                revision,
                overrides,
                digest,
            } => {
                require_clear()?;
                (target, revision, overrides, Some(digest))
            }
        };
        let target = self.target(id)?;
        let change = target.change(&revision, overrides)?;
        match change.finish(&target.name, &revision, digest)? {
            Some(review) => Ok(review),
            None => self.open_target(id),
        }
    }
}

struct Change {
    snapshot: Snapshot,
    html: String,
    text: String,
}

impl Change {
    // A successful commit returns None so the caller can release any repair
    // guard before reopening.
    fn finish(
        &self,
        name: &str,
        revision: &str,
        digest: Option<String>,
    ) -> Result<Option<Value>, String> {
        let expected = format!(
            "{:x}",
            Sha256::new()
                .chain_update(revision)
                .chain_update(name.as_bytes())
                .chain_update([0])
                .chain_update(&self.text)
                .finalize()
        );
        if let Some(digest) = digest {
            if digest != expected {
                return Err("Draft changed. Review the latest changes before saving.".into());
            }
            self.snapshot.save(&self.text)?;
            return Ok(None);
        }
        // No unchanged lines from other functions or nearby comments.
        let diff = TextDiff::from_lines(self.snapshot.toml(), &self.text)
            .unified_diff()
            .context_radius(0)
            .to_string();
        Ok(Some(json!({"diff":diff,"digest":expected})))
    }
}

fn find(path: &Path, name: &str) -> Result<Symbol, String> {
    if path.canonicalize().as_deref().ok() != Some(path) {
        return Err(MISSING.into());
    }
    let mut symbols = hug_source::discover_file(path.parent().ok_or(MISSING)?, path)?
        .into_iter()
        .filter(|s| s.public && s.path == path && s.name == name);
    let symbol = symbols.next().ok_or(MISSING)?;
    if symbols.next().is_some() {
        return Err(MISSING.into());
    }
    Ok(symbol)
}

// Use the same static route facts for projection and for a reviewed dev link.
// An unresolved registration has no reliable destination.
pub(crate) fn form_routes(
    symbol: &Symbol,
    snapshot: &Snapshot,
) -> Result<Vec<hug_author::routes::Route>, String> {
    let bytes = snapshot.source_bytes()?;
    let text = std::str::from_utf8(&bytes).map_err(|_| STALE)?;
    let mut routes = hug_author::routes::inspect("form", text).unwrap_or_default();
    routes.retain(|r| {
        r.name == symbol.name
            && r.methods.iter().any(|m| m == "GET")
            && r.methods.iter().any(|m| m == "POST")
    });
    Ok(routes)
}

// A provider can change which inputs come from the application. Never
// project that form as if every visible parameter came from the visitor.
fn form_boundary(symbol: &Symbol, snapshot: &Snapshot) -> Result<Option<&'static str>, String> {
    if symbol
        .authored_surfaces
        .iter()
        .any(|kind| matches!(*kind, "get" | "post" | "stream"))
    {
        let bytes = snapshot.source_bytes()?;
        let text = std::str::from_utf8(&bytes).map_err(|_| STALE)?;
        let routes = hug_author::routes::inspect("function", text);
        if !routes.is_ok_and(|claims| {
            let mut matching = claims.iter().filter(|r| r.name == symbol.name).peekable();
            matching.peek().is_some() && matching.all(|r| hug_source::literal_route(&r.path))
        }) {
            return Ok(Some("This route is parameterized or unresolved. Check the path and its inputs in Python."));
        }
    }
    if !symbol.authored_surfaces.contains(&"ui") {
        return Ok(None);
    }
    let routes = form_routes(symbol, snapshot)?;
    if routes.iter().any(|r| r.provider_declared == Some(true)) {
        return Ok(Some("This form declares a provider. Check which values it supplies and who can use the form in Python."));
    }
    if routes.is_empty() || routes.iter().any(|r| r.provider_declared.is_none()) {
        return Ok(Some("The form registration could not be resolved. Review its route and providers in Python."));
    }
    Ok(None)
}

fn form_model(symbol: &Symbol, names: &[String], overrides: Value) -> Value {
    let fields = &symbol.fields;
    let defaults = describe_presentation(names, &symbol.name, &Presentation::default(), "inferred");
    let mut result = json!({
        "name":symbol.name,"fields":fields,"defaults":defaults,"description":symbol.doc,
        "preview_choices":fields.iter().filter_map(|f| f.default_choice.map(|index| (&f.name,index))).collect::<std::collections::BTreeMap<_,_>>(),
        "preview_rows":fields.iter().filter_map(|f| f.rows.map(|rows| (&f.name,rows))).collect::<std::collections::BTreeMap<_,_>>(),
    });
    if let Some(items) = result["fields"].as_array_mut() {
        for (field, item) in fields.iter().zip(items) {
            if !field.item_fields.is_empty() {
                crate::pages::input_hints(field, item);
            }
        }
    }
    result["overrides"] = overrides;
    result
}

impl Target {
    // An individual form may take raw text for an unannotated input.
    // Keep that choice out of project discovery, examples and page planning.
    fn selected_form(&self) -> Result<Symbol, String> {
        let symbol = find(&self.source, &self.name)?;
        Ok(hug_source::selected_text(&hug_source::inspect_adjacent(
            symbol,
        )))
    }

    fn open(&self) -> Result<Value, String> {
        let mut baseline = self.baseline.lock().map_err(|_| STALE)?;
        let before = Snapshot::read(&self.source)?;
        let symbol = self.selected_form()?;
        if let Some(mut page) = pages::describe(&self.source, &self.name, &before)? {
            website::attach(&mut page, before.toml());
            *baseline = None;
            return Ok(page);
        }
        if let Some(reason) = form_boundary(&symbol, &before)? {
            *baseline = None;
            let mut response = json!({
                "revision":before.revision(), "name":self.name, "line":symbol.line,
                "surfaces":symbol.authored_surfaces, "source_only":reason, "overrides":{}
            });
            examples::observe(&mut response, &before.examples(&self.name));
            return Ok(response);
        }
        let settings = self.source.with_extension("hug.toml");
        let settings = settings.file_name().unwrap_or_default().to_string_lossy();
        // No fallback parser and no rendering of an invalid companion.
        // Only an earlier successful open can establish public provenance.
        let Ok(saved) = preview::candidate(&symbol, before.toml()) else {
            if Snapshot::read(&self.source)?.revision() != before.revision() {
                return Err(STALE.into());
            }
            let Some(notice) = baseline.as_ref().and_then(|b| b.notice(&symbol, &before)) else {
                *baseline = None;
                return Err(format!("{settings} — {INVALID}"));
            };
            let revision = baseline.as_mut().ok_or(INVALID)?.issue(&before)?;
            let mut response = json!({
                "revision":revision, "name":self.name, "line":symbol.line,
                "settings":settings, "repair":notice,
            });
            examples::observe(&mut response, &before.examples(&self.name));
            return Ok(response);
        };
        let fields = &symbol.fields;
        let names: Vec<_> = fields.iter().map(|f| f.name.clone()).collect();
        let overrides = load_presentation(&self.source, &self.name, &names).map_err(|_| INVALID)?;
        let html = preview::render(&symbol, &saved)?;
        if Snapshot::read(&self.source)?.revision() != before.revision() {
            return Err(STALE.into());
        }
        *baseline = repair::Baseline::remember(&symbol, &before, &overrides);
        let mut result = form_model(&symbol, &names, overrides);
        result["revision"] = json!(before.revision());
        result["settings"] = json!(settings);
        result["surfaces"] = json!(symbol.authored_surfaces);
        result["line"] = json!(symbol.line);
        result["warnings"] = json!(symbol.warnings);
        examples::describe(&mut result, &symbol, &before);
        result["html"] = Value::String(html);
        Ok(result)
    }

    fn repair(
        &self,
        revision: &str,
        plan: &repair::Plan,
        mode: repair::Mode,
        digest: Option<String>,
    ) -> Result<Value, String> {
        match (&mode, &digest) {
            (repair::Mode::Review, None) | (repair::Mode::Save, Some(_)) => {}
            _ => return Err("Review the repair before saving it.".into()),
        }
        let guard = self.baseline.lock().map_err(|_| STALE)?;
        let snapshot = Snapshot::read(&self.source)?;
        let baseline = guard.as_ref().ok_or(STALE)?;
        if baseline.issued_revision(&snapshot) != Some(revision) {
            return Err(STALE.into());
        }
        let symbol = self.selected_form()?;
        if pages::describe(&self.source, &self.name, &snapshot)?.is_some() {
            return Err(STALE.into());
        }
        if let Some(reason) = form_boundary(&symbol, &snapshot)? {
            return Err(reason.into());
        }
        let (text, html, overrides) = baseline.apply(&symbol, &snapshot, plan)?;
        if Snapshot::read(&self.source)?.revision() != snapshot.revision() {
            return Err(STALE.into());
        }
        let change = Change {
            snapshot,
            text,
            html,
        };
        let reply = change.finish(&self.name, revision, digest)?;
        drop(guard);
        if let Some(mut review) = reply {
            let names = symbol
                .fields
                .iter()
                .map(|f| f.name.clone())
                .collect::<Vec<_>>();
            review["form"] = form_model(&symbol, &names, overrides);
            review["html"] = Value::String(change.html);
            return Ok(review);
        }
        self.open()
    }

    fn change(&self, revision: &str, overrides: Value) -> Result<Change, String> {
        let snapshot = Snapshot::read(&self.source)?;
        if snapshot.revision() != revision {
            return Err(STALE.into());
        }
        let symbol = self.selected_form()?;
        if pages::describe(&self.source, &self.name, &snapshot)?.is_some() {
            return Err("Use the page layout inspector for this function.".into());
        }
        if let Some(reason) = form_boundary(&symbol, &snapshot)? {
            return Err(reason.into());
        }
        // Never turn a malformed or stale file into an implicit reset.
        preview::candidate(&symbol, snapshot.toml()).map_err(|_| INVALID)?;
        serde_json::from_value::<Presentation>(overrides.clone())
            .map_err(|_| "Use only hug presentation properties supported by this form.")?;
        let text = snapshot.edit(&self.name, &overrides)?;
        let presentation = preview::candidate(&symbol, &text)?;
        let html = preview::render(&symbol, &presentation)?;
        if Snapshot::read(&self.source)?.revision() != revision {
            return Err(STALE.into());
        }
        Ok(Change {
            snapshot,
            text,
            html,
        })
    }
}
