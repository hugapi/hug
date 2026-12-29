//! Import-free selection. Only a reviewed function may enter a trusted worker.
mod builtins;
pub(super) mod inspect;
pub(crate) mod worker;
use crate::{help, interpreter};
use hug_source::library::{self, Catalog, Root};
use serde_json::{json, Value};
use std::{
    env,
    path::{Path, PathBuf},
};

pub struct Selection {
    pub root: Root,
    pub target: String,
    pub function: Option<String>,
    pub catalog: Catalog,
}

pub(super) const NOT_FOUND: &str = "No matching public module or callable on disk. Check the interpreter or use hug library MODULE --root DIRECTORY. For built-in modules, see --builtins in hug library --help.";

const MAX_BROWSE_REVIEWS: usize = 128;

// A source refusal also applies to reviewed launches through other clients.
// Passing this check says nothing about the live callable or its registrations.
fn requires_own_interface(call: &library::Callable) -> bool {
    call.symbol
        .as_ref()
        .is_some_and(|s| s.requires_private_input || !s.authored_surfaces.is_empty())
}

impl Selection {
    pub fn kind(&self) -> &'static str {
        self.root.kind()
    }

    pub fn verify(&self, expected: &str) -> Result<(), String> {
        let call = self
            .catalog
            .callables
            .iter()
            .find(|c| Some(&c.name) == self.function.as_ref())
            .ok_or("Choose one qualified function for review.")?;
        if library::review(
            &self.root.path,
            self.kind(),
            &self.target,
            call,
            &self.catalog,
        )? != expected
        {
            return Err(
                "The library changed. Review the selected function again before importing.".into(),
            );
        }
        Ok(())
    }

    fn describe(&self, only: bool) -> Result<Value, String> {
        let mut value = serde_json::to_value(&self.catalog).map_err(|e| e.to_string())?;
        value["version"] = json!(1);
        value["target"] = json!(self.target);
        value["kind"] = json!(self.kind());
        value["function"] = json!(self.function);
        for (entry, call) in value["callables"]
            .as_array_mut()
            .unwrap()
            .iter_mut()
            .zip(&self.catalog.callables)
        {
            if self.function.as_ref() == Some(&call.name) {
                entry["requires_own_interface"] = json!(requires_own_interface(call));
            }
            if !only
                && (self.catalog.callables.len() <= MAX_BROWSE_REVIEWS
                    || self.function.as_ref() == Some(&call.name))
            {
                let target = format!("{}.{}", self.catalog.module, call.name);
                if let Ok(id) =
                    library::review(&self.root.path, self.kind(), &target, call, &self.catalog)
                {
                    entry["review"] = json!(id);
                }
            }
            if let Some(symbol) = call.symbol.as_deref() {
                entry["fields"] = json!(symbol.fields);
                for (item, field) in entry["fields"]
                    .as_array_mut()
                    .unwrap()
                    .iter_mut()
                    .zip(&symbol.fields)
                {
                    item["inferred_from_default"] = json!(field.inferred_from_default);
                }
                entry["suggestions"] = json!(call.suggestions);
            } else {
                entry["fields"] = json!([]);
                entry["suggestions"] = json!([]);
            }
        }
        Ok(value)
    }
}

/// A module and an alias can be launched independently. Neither is permission
/// to import a project or to bypass the worker's live registration checks.
#[derive(Default)]
pub(super) struct ModuleOptions {
    root_requires_context: bool,
    numeric_pages: Vec<Value>,
    pub launch: Option<(&'static str, hug_source::adaptive::ReviewedModule)>,
    pub sections: Vec<hug_source::adaptive::Section>,
    pub layout: Option<String>,
    pub layout_reason: Option<String>,
    independent: Vec<String>,
    paged: std::collections::BTreeMap<String, u8>,
    visual: Option<hug_source::adaptive::visual::Description>,
    appearance: Option<hug_source::adaptive::appearance::Launch>,
    aliases: bool,
    selected_text: Option<(String, Vec<String>)>,
    selected_files: Vec<String>,
    selected_stub_forms: Vec<String>,
}

// Python's trusted library resolver requires a concrete initializer for
// each parent. Ordinary module launches also support namespace packages.
fn concrete_parents(catalog: &Catalog) -> bool {
    catalog.module.match_indices('.').all(|(end, _)| {
        catalog
            .revisions
            .iter()
            .any(|r| r.kind == "source" && r.module == catalog.module[..end])
    })
}

impl ModuleOptions {
    fn allows_alias(&self, call: &library::Callable) -> bool {
        self.aliases
            && call.evidence == "alias"
            && call.symbol.as_deref().is_some_and(|s| {
                hug_source::adaptive::exclusion(s).is_none()
                    && s.fields.iter().all(|f| {
                        matches!(
                            f.annotation.as_deref(),
                            Some("int" | "float" | "str" | "bool")
                        ) && f.control.is_some()
                            && !f.inferred_from_default
                            && !hug_source::hide_default(&f.name)
                    })
            })
    }
}

// Preserve child indices without serializing expressions, captions or defaults.
// Only direct public forms with complete control evidence support subtargets.
fn numeric_focus(node: &hug_source::LayoutNode, symbols: &[hug_source::Symbol]) -> Value {
    let key = node.properties.get("key").map(|p| p.value.as_str());
    match node.kind.as_str() {
        "row" | "column" => {
            let children: Vec<_> = node
                .children
                .iter()
                .map(|child| numeric_focus(child, symbols))
                .collect();
            json!({"kind":node.kind, "key":key, "children":children})
        }
        "heading" | "text" => json!({"kind":node.kind}),
        "form" if node.library_target.is_none() => {
            let Some(target) = node.target.as_deref() else {
                return Value::Null;
            };
            if !symbols
                .iter()
                .any(|s| s.name == target && !s.has_private_input && s.placeholder_line.is_none())
                || node.form_fields().iter().any(|f| f.control.is_none())
            {
                return Value::Null;
            }
            json!({"kind":"form", "key":key.unwrap_or(target), "fields":node.fields})
        }
        _ => Value::Null,
    }
}

pub(super) fn module_options(root: &Path, module: &str) -> ModuleOptions {
    use hug_source::adaptive;
    let mut options = ModuleOptions::default();
    let Ok(review) = adaptive::review(root, module) else {
        return options;
    };
    let Ok((mut symbols, registration)) = adaptive::declarations(&review.path) else {
        return options;
    };
    let Ok(layout) = crate::adaptive::layout_text(root) else {
        return options;
    };
    if !layout.is_empty() {
        let file = format!("{}.py", module.replace('.', "/"));
        let Ok(appearance) = adaptive::appearance::launch(&layout, &file, &symbols) else {
            return options;
        };
        options.appearance = appearance;
    }
    match registration {
        adaptive::Registration::Page => {
            // This is only a reason to decline a picker launch. The live
            // page must always check its provider and the requested route.
            if symbols.iter().any(|s| s.has_private_input) {
                options.root_requires_context =
                    hug_source::pages(&review.path).is_ok_and(|pages| {
                        pages.iter().any(|p| {
                            p.route.as_deref() == Some("/")
                                && symbols
                                    .iter()
                                    .any(|s| s.name == p.name && s.has_private_input)
                        })
                    });
            }
            if let Ok(text) = std::fs::read_to_string(&review.path) {
                for page in
                    hug_source::numeric_pages_from_text(&review.path, &text).unwrap_or_default()
                {
                    options.numeric_pages.push(json!({
                        "route":page.layout.route, "name":page.layout.name,
                        "parameter":page.parameter,
                        "focus":numeric_focus(&page.layout.root, &symbols),
                    }));
                }
            }
            options.launch = Some(("page", review));
        }
        adaptive::Registration::Other => (),
        adaptive::Registration::Undeclared => {
            options.aliases = true;
            if symbols.is_empty() {
                return options;
            }
            // A picker requires a deliberate standalone launch. Never place
            // it in an automatic project, even if all other inputs are simple.
            options.selected_files = symbols
                .iter()
                .filter(|s| {
                    s.public
                        && (s.library_bindable || s.composition.is_some() && !s.has_private_input)
                        && s.warnings.is_empty()
                        && s.placeholder_line.is_none()
                        && s.fields.iter().any(|f| f.control == Some("file"))
                        && s.fields.iter().all(|f| {
                            f.control.is_some() && (f.required || f.literal_default.is_some())
                        })
                })
                .map(|s| s.name.clone())
                .collect();
            let Ok(tools) = crate::adaptive::tools(root, &review.path, &mut symbols, Some(&layout))
            else {
                return options;
            };
            // Named Flutter launches also need the undeclared-module
            // check. Never add provisional fields to automatic sections.
            let names: Vec<_> = symbols
                .iter()
                .filter(|s| {
                    let selected = hug_source::selected_text(s);
                    selected.fields.iter().any(|f| f.is_selected_text())
                        && selected.fields.iter().all(|f| f.control.is_some())
                })
                .map(|s| s.name.clone())
                .collect();
            if !names.is_empty() {
                options.selected_text = Some((review.revision.clone(), names));
            }
            options.selected_stub_forms =
                adaptive::adjacent_example_forms(&review.path, &symbols).unwrap_or_default();
            if !tools.sections.is_empty() || tools.visual.is_some() {
                for symbol in &symbols {
                    if let Some(size) = symbol.display_rows().and_then(|r| r.page_size) {
                        if tools
                            .sections
                            .iter()
                            .any(|s| s.names.contains(&symbol.name))
                        {
                            options.paged.insert(symbol.name.clone(), size);
                        }
                    }
                }
                if tools.visual.is_some() {
                    options.independent = symbols
                        .iter()
                        .filter(|s| {
                            s.public && !s.name.starts_with('_') && adaptive::exclusion(s).is_none()
                        })
                        .map(|s| s.name.clone())
                        .collect();
                }
                options.launch = Some(("forms", review));
                options.sections = tools.sections;
                options.layout = Some(tools.layout);
                options.layout_reason = Some(tools.reason);
                options.visual = tools.visual;
            }
        }
    }
    options
}

pub(super) fn project_module(root: Root, target: &str) -> Result<Selection, String> {
    let catalog = hug_source::adaptive::browse(&root.path, target)?;
    Ok(Selection {
        root,
        target: target.to_owned(),
        catalog,
        function: None,
    })
}

/// Recreate the same scoped selection that supplied the desktop review.
/// Ordinary library lookup can follow unrelated exports into excluded trees.
pub fn project_alias(project: &Path, root: &Path, target: &str) -> Result<Selection, String> {
    let unavailable = "Refresh the project and select a reviewed local alias.";
    let (module, name) = target.rsplit_once('.').ok_or(unavailable)?;
    let mut selected = select_using(project, module, Some(root), project_module)?;
    if selected.kind() != "project"
        || !concrete_parents(&selected.catalog)
        || selected.catalog.callables.len() > MAX_BROWSE_REVIEWS
        || project.canonicalize().map_err(|_| unavailable)? != selected.root.path
        || !selected
            .catalog
            .selected
            .as_ref()
            .is_some_and(|m| m.kind == "source")
    {
        return Err(unavailable.into());
    }
    let options = module_options(project, module);
    if !selected
        .catalog
        .callables
        .iter()
        .any(|call| call.name == name && options.allows_alias(call))
    {
        return Err(unavailable.into());
    }
    selected.function = Some(name.to_owned());
    selected.target = target.to_owned();
    Ok(selected)
}

pub(super) fn locate(root: Root, target: &str) -> Result<Selection, String> {
    let (catalog, function) = match library::browse(&root.path, target) {
        Ok(catalog) => (catalog, None),
        Err(reason) => {
            let Some((_, name)) = target.rsplit_once('.') else {
                return Err(reason);
            };
            let catalog = library::browse_for(&root.path, target)?;
            (catalog, Some(name.to_owned()))
        }
    };
    Ok(Selection {
        root,
        target: target.to_owned(),
        catalog,
        function,
    })
}

pub fn select(project: &Path, target: &str, explicit: Option<&Path>) -> Result<Selection, String> {
    select_using(project, target, explicit, locate)
}

fn focused(root: Root, target: &str) -> Result<Selection, String> {
    let catalog = library::focused(&root.path, target)?;
    let function = Some(catalog.callables[0].name.clone());
    Ok(Selection {
        root,
        target: target.to_owned(),
        function,
        catalog,
    })
}

fn select_using(
    project: &Path,
    target: &str,
    explicit: Option<&Path>,
    lookup: fn(Root, &str) -> Result<Selection, String>,
) -> Result<Selection, String> {
    if let Some(path) = explicit {
        let path = path
            .canonicalize()
            .map_err(|_| "Select an existing library directory.")?;
        if !path.is_dir() {
            return Err("Select a directory containing the module.".into());
        }
        let mut selected = Root {
            path,
            kind: "project",
        };
        if let Some(known) = interpreter()
            .ok()
            .and_then(|py| library::roots(&py).ok())
            .and_then(|roots| roots.into_iter().find(|r| r.path == selected.path))
        {
            selected = known;
        }
        return lookup(selected, target);
    }
    let mut roots = vec![Root {
        path: project.to_owned(),
        kind: "project",
    }];
    if let Ok(extra) = interpreter().and_then(|py| library::roots(&py)) {
        roots.extend(extra.into_iter().filter(|r| r.path != project));
    }
    let mut matches = roots.into_iter().filter_map(|r| lookup(r, target).ok());
    let first = matches.next().ok_or(NOT_FOUND)?;
    if let Some(other) = matches.next() {
        return Err(format!(
            "Ambiguous library origin in {} and {}. Choose --library-root DIRECTORY for forms or --root DIRECTORY for hug library.",
            first.root.path.display(),
            other.root.path.display()
        ));
    }
    Ok(first)
}

pub fn run(mut args: impl Iterator<Item = String>) -> Result<u8, String> {
    let usage = help::command("library");
    let target = args.next().ok_or(usage)?;
    if matches!(target.as_str(), "--help" | "-h") {
        return write_output(&mut std::io::stdout().lock(), format_args!("{usage}"));
    }
    if target == "--builtins" {
        return builtins::run(args);
    }
    if target == "--installed" {
        let mut query = None;
        let mut json = false;
        for arg in args {
            match arg.as_str() {
                "--json" if !json => json = true,
                value if query.is_none() && !value.starts_with('-') => query = Some(arg),
                _ => return Err("Use hug library --installed [QUERY] [--json].".into()),
            }
        }
        let mut command = super::catalog(&interpreter()?, "hug._library_cli");
        command.args(["installed", query.as_deref().unwrap_or_default()]);
        if json {
            command.arg("--json");
        }
        return super::launch(command, std::iter::empty());
    }
    let query = if target == "--search" {
        Some(args.next().ok_or(usage)?)
    } else {
        None
    };
    let mut root = None;
    let mut json = false;
    let mut picker = false;
    let mut scoped = false;
    let mut package = None;
    let mut only = false;
    let mut forms = false;
    let mut source_only = false;
    let mut review = None;
    let (mut inspect, mut trust, mut builtin) = (false, false, false);
    while let Some(flag) = args.next() {
        match flag.as_str() {
            "--inspect" if !inspect => inspect = true,
            "--trust-library" if !trust => trust = true,
            "--builtin" if !builtin => builtin = true,
            "--library-review" if review.is_none() => review = Some(args.next().ok_or(usage)?),
            "--package" if query.is_some() && package.is_none() => {
                package = Some(args.next().filter(|s| !s.is_empty()).ok_or(usage)?);
            }
            "--picker" if !picker => picker = true,
            "--project" if !scoped => scoped = true,
            "--only" if !only => only = true,
            "--forms" if !forms => forms = true,
            "--source-only" if !source_only => source_only = true,
            "--json" if !json => json = true,
            "--root" if root.is_none() => root = Some(PathBuf::from(args.next().ok_or(usage)?)),
            _ => return Err(usage.into()),
        }
    }
    let project = env::current_dir().map_err(|e| e.to_string())?;
    if source_only && (forms || inspect || trust || builtin || review.is_some() || query.is_some())
    {
        return Err(
            "Use --source-only for a file catalog without interpreter forms or live inspection."
                .into(),
        );
    }
    let plain_lookup = query.is_none()
        && !inspect
        && !trust
        && !builtin
        && review.is_none()
        && root.is_none()
        && !picker
        && !scoped;
    if forms && !plain_lookup {
        return Err(
            "Use hug library MODULE --forms [--only] [--json] for interpreter forms.".into(),
        );
    }
    if forms
        || (plain_lookup
            && !source_only
            && super::library_candidate(&project, &target)
            && interpreter().is_ok_and(|python| python.is_file()))
    {
        let mut command = super::catalog(&interpreter()?, "hug._library_cli");
        command.args([if only { "only" } else { "forms" }, &target]);
        if json {
            command.arg("--json");
        }
        return super::launch(command, std::iter::empty());
    }
    if picker && (!json || root.is_none() || (!scoped && query.is_none())) {
        return Err("Use --picker with --project or --search, --root and --json.".into());
    }
    if scoped
        && (query.is_some()
            || builtin
            || inspect
            || trust
            || only
            || review.is_some()
            || root.is_none())
    {
        return Err(
            "Use hug library MODULE --project --root DIRECTORY [--json] to browse local source."
                .into(),
        );
    }
    if let Some(query) = query {
        if builtin || inspect || trust || only || review.is_some() {
            return Err(
                "Project search reads source only. Use --root DIRECTORY and optionally --json."
                    .into(),
            );
        }
        return search(
            root.as_deref().unwrap_or(&project),
            package.as_deref().unwrap_or_default(),
            &query,
            json,
            picker,
        );
    }
    if builtin && (!inspect || !trust || only || root.is_some() || review.is_some()) {
        return Err("Use hug library MODULE.FUNCTION --builtin --inspect --trust-library [--json] only after trusting the interpreter and module. This imports code. Omit --only, --root and --library-review.".into());
    }
    if review.is_some() && (root.is_none() || !inspect || !trust) {
        return Err("Use --library-review with --root DIRECTORY --inspect --trust-library.".into());
    }
    if inspect || trust {
        if !inspect || !trust || only {
            return Err("Use hug library MODULE.FUNCTION --inspect --trust-library [--json]. This imports the library.".into());
        }
        return inspect_live(
            &project,
            &target,
            root.as_deref(),
            builtin,
            json,
            review.as_deref(),
        );
    }
    if only && !target.contains('.') {
        return Err("Use --only with a qualified function such as calendar.isleap.".into());
    }
    let mut selection = select_using(
        &project,
        &target,
        root.as_deref(),
        if scoped {
            project_module
        } else if only {
            focused
        } else {
            locate
        },
    )?;
    let mut output = String::new();
    if json {
        let mut curated = false;
        if picker {
            let rules = picker_rules(&selection.root.path)?;
            curated = rules.active();
            hug_source::adaptive::filter_picker(
                &selection.root.path,
                &mut selection.catalog,
                &rules,
            )?;
        }
        let mut data = selection.describe(only)?;
        if scoped {
            if target.is_empty() {
                use hug_source::adaptive::{roots, Roots};
                let roots = roots(&selection.root.path)?;
                if curated
                    && !(matches!(roots, Roots::Single(_))
                        && selection
                            .catalog
                            .modules
                            .iter()
                            .any(|item| item.kind == "source"))
                {
                    data["picker_required"] = json!(true);
                }
                data["project_root"] = json!(match roots {
                    Roots::Single(_) => "single",
                    Roots::Multiple => "multiple",
                    Roots::Empty => "empty",
                });
            }
            for (index, call) in selection.catalog.callables.iter().enumerate() {
                let surfaces = hug_source::adaptive::surfaces(call);
                if !surfaces.is_empty() {
                    data["callables"][index]["authored_surfaces"] = json!(surfaces);
                }
            }
        }
        if root.is_some()
            && selection.function.is_none()
            && project
                .canonicalize()
                .is_ok_and(|p| p == selection.root.path)
            && selection
                .catalog
                .selected
                .as_ref()
                .is_some_and(|m| m.kind == "source")
        {
            let options = module_options(&project, &selection.catalog.module);
            if scoped && selection.kind() == "project" {
                if let Some(appearance) = &options.appearance {
                    data["appearance"] = json!(appearance);
                }
                let alias_key = if concrete_parents(&selection.catalog) {
                    "alias_form"
                } else {
                    "alias_requires_package"
                };
                for (index, call) in selection.catalog.callables.iter().enumerate() {
                    let item = &mut data["callables"][index];
                    if item["review"].is_string() && options.allows_alias(call) {
                        item[alias_key] = json!(true);
                    }
                }
                if let Some((revision, names)) = options.selected_text {
                    data["selected_text_review"] = json!(revision);
                    data["selected_text_functions"] = json!(names);
                }
                if !options.selected_stub_forms.is_empty() {
                    data["selected_stub_functions"] = json!(options.selected_stub_forms);
                }
                if !options.selected_files.is_empty() {
                    data["selected_file_functions"] = json!(options.selected_files);
                }
                if !options.sections.is_empty() || options.visual.is_some() {
                    data["module_sections"] = json!(options.sections);
                    if !options.paged.is_empty() {
                        data["paged_readers"] = json!(options.paged);
                    }
                    data["module_layout"] = json!(options.layout);
                    data["layout_reason"] = json!(options.layout_reason);
                    if let Some(visual) = options.visual {
                        data["visual"] = json!(visual);
                        data["independent"] = json!(options.independent);
                    }
                }
            }
            if !options.numeric_pages.is_empty() {
                data["numeric_pages"] = json!(options.numeric_pages);
            }
            if options.root_requires_context {
                data["root_requires_context"] = json!(true);
            }
            if let Some((kind, review)) = options.launch {
                data["module_capability"] = json!(kind);
                data["module_review"] = json!(review.revision);
            } else {
                data["module_capability"] = json!("unavailable");
            }
        }
        return write_output(&mut std::io::stdout().lock(), format_args!("{data}"));
    }
    {
        use std::fmt::Write;
        writeln!(
            output,
            "{}  ({}, {})",
            selection.catalog.module,
            selection.kind(),
            selection.root.path.display()
        )
        .unwrap();
        for m in &selection.catalog.modules {
            writeln!(output, "  {}  {}", m.name, m.kind).unwrap();
        }
        for f in &selection.catalog.callables {
            if selection
                .function
                .as_ref()
                .is_some_and(|name| name != &f.name)
            {
                continue;
            }
            writeln!(
                output,
                "  {}{}  [{} · {}]",
                f.name,
                f.signature.as_deref().unwrap_or("(unknown)"),
                f.evidence,
                f.origin
            )
            .unwrap();
            if !f.doc.is_empty() {
                writeln!(output, "    {}", f.doc.escape_debug()).unwrap();
            }
        }
    }
    for warning in selection.catalog.warnings {
        eprintln!("{warning}");
    }
    write_output(
        &mut std::io::stdout().lock(),
        format_args!("{}", output.trim_end()),
    )
}

fn picker_rules(root: &Path) -> Result<hug_source::adaptive::settings::Membership, String> {
    hug_source::adaptive::settings::membership(&crate::adaptive::layout_text(root)?)
}

fn search(root: &Path, package: &str, query: &str, json: bool, picker: bool) -> Result<u8, String> {
    use std::fmt::Write;
    let rules = picker.then(|| picker_rules(root)).transpose()?;
    let results = hug_source::adaptive::search_filtered(root, package, query, rules.as_ref())?;
    let output = if json {
        let mut value = serde_json::to_value(&results).map_err(|e| e.to_string())?;
        value["version"] = json!(1);
        value.to_string()
    } else {
        let mut text = String::new();
        for item in &results.matches {
            writeln!(
                text,
                "{}.{}{}",
                item.module,
                item.name,
                item.signature.escape_debug()
            )
            .unwrap();
            if !item.doc.is_empty() {
                writeln!(text, "    {}", item.doc.escape_debug()).unwrap();
            }
        }
        if results.matches.is_empty() {
            text.push_str("No matching public functions. Try another name or --root DIRECTORY.\n");
        }
        if results.truncated {
            text.push_str("Partial results. Narrow the search or choose a smaller root.\n");
        }
        if results.skipped != 0 {
            writeln!(text, "Skipped {} source files.", results.skipped).unwrap();
        }
        text
    };
    write_output(
        &mut std::io::stdout().lock(),
        format_args!("{}", output.trim_end()),
    )
}

fn write_output(
    out: &mut impl std::io::Write,
    args: std::fmt::Arguments<'_>,
) -> Result<u8, String> {
    match writeln!(out, "{args}") {
        Ok(()) => Ok(0),
        Err(e) if e.kind() == std::io::ErrorKind::BrokenPipe => Ok(0),
        Err(e) => Err(e.to_string()),
    }
}

pub fn launch(
    selected: Selection,
    desktop: bool,
    no_open: bool,
    trust: bool,
    types: &std::collections::BTreeMap<String, String>,
) -> Result<u8, String> {
    if !trust && !desktop {
        return crate::library_web::show(selected, !no_open);
    }
    let command = worker(&selected, desktop, no_open, trust, types)?;
    crate::launch(command, std::iter::empty())
}

pub(super) fn worker(
    selected: &Selection,
    desktop: bool,
    no_open: bool,
    trust: bool,
    types: &std::collections::BTreeMap<String, String>,
) -> Result<std::process::Command, String> {
    let mode = if !trust {
        "library-browser"
    } else if desktop {
        "library-desktop"
    } else {
        "library-web"
    };
    let mut command = crate::command(
        &interpreter()?,
        mode,
        &selected.root.path,
        &selected.target,
        None,
    )?;
    if !trust {
        command.env(
            "HUG_INTERNAL_CLI",
            env::current_exe().map_err(|e| e.to_string())?,
        );
        command.arg(selected.kind());
    } else {
        let member = selected
            .function
            .as_ref()
            .ok_or("Choose one qualified function before using --trust-library.")?;
        let call = selected
            .catalog
            .callables
            .iter()
            .find(|c| &c.name == member)
            .ok_or("The selected function is no longer available.")?;
        if requires_own_interface(call) {
            return Err(
                "Use the application's own registered interfaces for this function.".into(),
            );
        }
        let config = json!({"types":types,"origin":call.origin,"kind":selected.kind()});
        command.env("HUG_INTERNAL_LIBRARY", config.to_string());
        if no_open {
            command.arg("--no-open");
        }
    }
    Ok(command)
}
fn builtin_name(target: &str) -> Result<(), String> {
    if target.len() > 1024
        || !target
            .strip_prefix("math.")
            .is_some_and(library::public_identifier)
    {
        return Err("Choose a public function in embedded math, such as math.sqrt. Use file-backed discovery for other modules.".into());
    }
    Ok(())
}

pub fn builtin(
    target: &str,
    desktop: bool,
    no_open: bool,
    types: &std::collections::BTreeMap<String, String>,
) -> Result<u8, String> {
    builtin_name(target)?;
    let mode = if desktop {
        "library-desktop"
    } else {
        "library-web"
    };
    let mut command = crate::command(&interpreter()?, mode, Path::new("."), target, None)?;
    command.env(
        "HUG_INTERNAL_LIBRARY",
        json!({"kind":"builtin","origin":target,"types":types}).to_string(),
    );
    if no_open {
        command.arg("--no-open");
    }
    crate::launch(command, std::iter::empty())
}

fn inspect_live(
    project: &Path,
    target: &str,
    root: Option<&Path>,
    builtin: bool,
    json: bool,
    review: Option<&str>,
) -> Result<u8, String> {
    let selection;
    let (path, kind, origin) = if builtin {
        builtin_name(target)?;
        (Path::new("."), "builtin", target)
    } else {
        selection = if let Some(expected) = review {
            let current = select(project, target, root)?;
            current.verify(expected)?;
            current
        } else {
            select_using(project, target, root, focused)?
        };
        let call = selection
            .catalog
            .callables
            .iter()
            .find(|c| Some(&c.name) == selection.function.as_ref())
            .ok_or("Choose one qualified function for inspection.")?;
        if call.symbol.as_ref().is_some_and(|s| {
            s.requires_private_input
                || !s.authored_surfaces.is_empty()
                || s.fields.iter().any(|f| hug_source::hide_default(&f.name))
        }) {
            return Err(
                "Choose a public function without registration or sensitive inputs.".into(),
            );
        }
        (
            selection.root.path.as_path(),
            selection.kind(),
            call.origin.as_str(),
        )
    };
    inspect::run(path, target, origin, kind, json).map_err(|reason| {
        if builtin {
            format!("{reason} Check sys.builtin_module_names in the selected interpreter. For a file-backed module, omit --builtin and review the library origin.")
        } else {
            reason
        }
    })
}
