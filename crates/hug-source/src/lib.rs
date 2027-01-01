//! Static Python discovery. No command selecting a target needs to import
//! candidates, including modules that have decorators or missing dependencies.

#![forbid(unsafe_code)]

pub mod adaptive;
mod catalog;
pub use parse::commands::{
    command_docs, commands, mounted_command_completions, mounted_command_flags,
    mounted_option_suggestions, OptionSuggestions,
};
pub mod library;
pub mod library_docs;
pub mod surface;
pub use catalog::example_edits;
pub use catalog::{
    example_catalog, example_integers_fit, read_examples, ExampleCase, ExampleCatalog,
    EXAMPLE_LIMIT,
};
mod examples;
pub use examples::{Example, ExampleExpectation, ExampleValue};
mod parse;
mod source;
pub use parse::modeling;
pub use parse::storage;
pub use parse::{
    actor_provider, ambiguous_module, analyze_editor, analyze_editor_workspace, check,
    check_report, check_text, check_with_examples, has_page_declaration,
    has_page_declaration_from_text, hide_default, inspect_adjacent, inspect_data, local_imports,
    numeric_page_path, numeric_pages_from_text, pages, pages_from_text, pages_in_workspace,
    pages_with_actor_in_workspace, script_metadata, stable_binding, symbols_from_text,
    ActorControl, ActorPageLayout, ActorReference, ByteSpan, CheckedComposition, Diagnostic,
    EditorAnalysis, FieldHover, LayoutNode, LayoutProperty, NumericPage, PageLayout, RowEdit,
    ScriptMetadata, Span, StorageField,
};
pub use parse::{
    control_section_catalog, table_section_catalog, FormSection, TableSection, TableSectionCatalog,
};
pub use parse::{section_catalog, sections_in_workspace, Section, SectionCatalog, SectionUse};

use serde::Serialize;
use std::fs;
use std::path::{Path, PathBuf};

/// Literal path grammar shared with the Python worker's route registrations.
pub fn literal_route(path: &str) -> bool {
    hug_core::route::parameters(path).is_ok_and(|names| names.is_empty())
}

/// A link must have a visible, single-line accessible name.
pub fn valid_link_label(label: &str) -> bool {
    !label.trim().is_empty() && printable(label)
}

/// One component key segment, following Python's str.isalnum() plus "_" and "-".
/// Rust's char::is_alphanumeric() also accepts some combining marks.
/// Newly assigned letters can still be unknown to an older Python runtime.
pub fn valid_component_key(key: &str) -> bool {
    use icu_properties::props::{GeneralCategory, GeneralCategoryGroup as Group};
    use icu_properties::CodePointMapData;

    !key.is_empty()
        && key.chars().all(|c| {
            if c.is_ascii() {
                return c.is_ascii_alphanumeric() || matches!(c, '_' | '-');
            }
            let category = CodePointMapData::<GeneralCategory>::new().get(c);
            Group::Letter.union(Group::Number).contains(category)
        })
}

/// Direct Hug registrations recognized in source inspection snapshots.
pub const AUTHORED_SURFACES: [&str; 16] = [
    "cli", "ui", "get", "post", "put", "patch", "delete", "head", "options", "stream", "page",
    "route", "desktop", "web", "tui", "mcp",
];

/// A required private parameter does not establish how the app checks access.
pub const PRIVATE_INPUT_GUIDANCE: &str = "This function needs private inputs from the application. Use it through the application and check its access rules.";

/// Public fields of one declared result record, before adapter selection.
#[derive(Clone, Debug, Serialize)]
pub struct OutputField {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub description: Option<String>,
    pub name: String,
    #[serde(rename = "type")]
    pub kind: String,
    /// Present only for a public record. An empty array means no public fields.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub fields: Option<Vec<OutputField>>,
}

/// Static presentation hints. A row shape neither publishes a result
/// nor verifies an HTTP response or the effects of a refresh.
#[derive(Clone, Debug, Serialize)]
pub struct DisplayRows {
    pub record: String,
    pub columns: Vec<OutputField>,
    pub output_only: Vec<String>,
    /// Only set for a checked, explicitly linked hug.Page reader.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub page_size: Option<u8>,
    /// Direct public hug.refresh declarations only, never inferred readers.
    pub after: Vec<String>,
    /// Possible local snapshot triggers. Never authority to invoke a reader.
    #[serde(skip)]
    pub passive_after: Vec<String>,
}

#[derive(Clone, Debug, Serialize)]
pub struct Composition {
    pub local: bool,
    pub dependencies: Vec<String>,
    pub hug_signature: String,
    pub unresolved: Option<String>,
}

impl Composition {
    /// Plain text shared by the checker, terminal and inert form preview.
    pub fn describe(&self, name: &str, signature: &str) -> String {
        let hug = match &self.unresolved {
            Some(reason) => format!("unresolved ({reason})"),
            None => format!("{name}{}", self.hug_signature),
        };
        let mut text = format!(
            "Python: {name}{signature} (local: {})\nHug: {hug}",
            self.local
        );
        for edge in &self.dependencies {
            text.push_str("\n  ");
            text.push_str(edge);
        }
        text
    }
}

/// Public labels from a direct requirement. No claim about effective access.
#[derive(Clone, Debug, Serialize)]
pub struct DeclaredSecurity {
    pub scheme: String,
    pub scopes: Vec<String>,
}

/// A source fact, not permission to publish or import a callable.
#[derive(Clone, Debug, Serialize)]
pub struct Symbol {
    /// Keep absolute filesystem paths out of machine-readable public output.
    #[serde(skip)]
    pub path: PathBuf,
    pub name: String,
    pub line: usize,
    /// One-based line of a bare NotImplementedError placeholder. A syntax
    /// hint only, without resolving the exception or granting edit access.
    #[serde(skip)]
    pub placeholder_line: Option<usize>,
    pub doc: String,
    /// Full authored documentation for guide rendering. Inspection and
    /// comparison snapshots intentionally retain only the summary line.
    #[serde(skip)]
    pub docstring: String,
    pub signature: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub composition: Option<Composition>,
    pub evidence: &'static str,
    pub public: bool,
    pub return_type: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub return_description: Option<String>,

    #[serde(skip_serializing_if = "Option::is_none")]
    pub output_fields: Option<Vec<OutputField>>,
    /// Scalar display kinds from a verified local dataclass. This omits
    /// constraints and choice domains, so keep it out of API snapshots.
    #[serde(skip)]
    pub(crate) visual_list: Option<DisplayRows>,
    pub is_async: bool,
    pub fields: Vec<StaticField>,
    /// A temporary command cannot supply these inputs. Keep their names private.
    #[serde(skip)]
    pub requires_private_input: bool,
    /// Includes defaulted private parameters. Do not disclose their names or values.
    #[serde(skip)]
    pub has_private_input: bool,
    /// Direct source registrations in authored order. Absence is inconclusive.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub authored_surfaces: Vec<&'static str>,
    /// Literal checks on direct route and group declarations only.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub authored_security: Vec<DeclaredSecurity>,
    /// Only project values on explicit request.
    #[serde(skip)]
    pub examples: Vec<Example>,
    #[serde(skip)]
    pub example_eligible: bool,
    #[serde(skip)]
    pub library_bindable: bool,
    pub warnings: Vec<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub script: Option<ScriptMetadata>,
}

#[derive(Clone, Debug, Serialize)]
pub struct FileMetadata {
    pub max_bytes: usize,
    pub accept: Option<String>,
}

/// A fixed condition, never a predicate result or source of authority.
#[derive(Clone, Debug, Serialize)]
pub struct Requirement {
    pub field: String,
    pub op: &'static str,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub equals: Option<String>,
}

#[derive(Clone, Debug, Serialize)]
pub struct StaticField {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub description: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub type_source: Option<&'static str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub requirement: Option<Requirement>,
    /// Bare scalar children of a repeated dataclass, never populated from live rows.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub item_fields: Vec<StaticField>,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub reference: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub duration_unit: Option<&'static str>,
    /// Dotted public integer that must be positive before enabling this switch.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub requires_positive: Option<String>,
    pub name: String,
    #[serde(rename = "type")]
    pub annotation: Option<String>,
    #[serde(skip)]
    pub inferred_from_default: bool,
    /// Literal kind independent of the annotation. No default value is disclosed.
    #[serde(skip)]
    pub literal_default: Option<&'static str>,
    #[serde(skip)]
    pub rows: Option<u16>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub file: Option<FileMetadata>,
    #[serde(skip)]
    file_hint: bool,
    pub control: Option<&'static str>,
    /// Exact syntax evidence. An opaque annotation can also appear as a null type.
    #[serde(skip)]
    raw_text_eligible: bool,
    /// Text rules are independent of the widget. Absence is not proof of plain text.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub validation: Option<&'static str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub bounds: Option<hug_core::Bounds>,
    pub binding: &'static str,
    /// Python display text, only for known safe defaults. An optional
    /// parameter with no value here has a redacted or computed default.
    pub default: Option<String>,
    pub choices: Vec<String>,
    /// Index into public choices for a single, statically matched string default.
    #[serde(skip)]
    pub default_choice: Option<usize>,
    #[serde(skip)]
    trusted_literal: bool,
    pub required: bool,
    pub reason: String,
}

// Python str.isprintable() excludes C* and Z* except ASCII space.
fn printable(value: &str) -> bool {
    use icu_properties::props::{GeneralCategory, GeneralCategoryGroup as Group};
    use icu_properties::CodePointMapData;

    let categories = CodePointMapData::<GeneralCategory>::new();
    let excluded = Group::Other.union(Group::Separator);
    value
        .chars()
        .all(|c| c == ' ' || !excluded.contains(categories.get(c)))
}

/// Only for an explicitly chosen local function. Keep discovery, automatic
/// layout, example eligibility and Python type evidence unchanged.
pub fn selected_text(symbol: &Symbol) -> Symbol {
    let mut selected = symbol.clone();
    if selected.public
        && selected.library_bindable
        && selected.placeholder_line.is_none()
        && selected.evidence == "source"
        && selected.path.extension().is_some_and(|ext| ext == "py")
        && selected.warnings.is_empty()
        && selected.authored_surfaces.is_empty()
        && !selected.requires_private_input
    {
        for field in &mut selected.fields {
            if field.raw_text_eligible && field.control.is_none() {
                field.control = Some("text");
                field.reason = "Source type unknown. Explicit selection uses raw text unless a compatible stub supplies a type.".into();
            }
        }
    }
    selected
}

impl Symbol {
    /// Keep cursor and limit in ordinary signatures but never in the
    /// controls of a verified, linked page reader.
    pub fn adaptive_fields(&self) -> impl Iterator<Item = &StaticField> {
        let paged = self
            .display_rows()
            .is_some_and(|row| row.page_size.is_some());
        self.fields
            .iter()
            .filter(move |f| !paged || !matches!(f.name.as_str(), "cursor" | "limit"))
    }

    /// Display hints stay separate from declared API contracts. Elide the
    /// whole shape if any field name signals sensitive information.
    pub fn display_rows(&self) -> Option<&DisplayRows> {
        self.visual_list.as_ref().filter(|rows| {
            self.public
                && !rows.columns.is_empty()
                && rows.columns.iter().all(|f| {
                    !f.name.starts_with('_') && !hide_default(&f.name) && f.fields.is_none()
                })
        })
    }
}

impl StaticField {
    /// Raw text selected by the caller, without a declared Python type.
    pub fn is_selected_text(&self) -> bool {
        self.raw_text_eligible && self.control == Some("text")
    }

    /// Explicit selection intent, including a declaration we cannot validate.
    pub fn has_file_hint(&self) -> bool {
        self.file_hint
    }

    /// An eligible filter still needs explicit selection on a table.
    pub fn table_filter(&self) -> bool {
        self.binding == "keyword_only"
            && !matches!(self.name.as_str(), "cursor" | "limit")
            && self.control == Some("select")
            && self.trusted_literal
            && self.default_choice.is_some()
            && self.printable_choices()
    }

    fn printable_choices(&self) -> bool {
        self.choices
            .iter()
            .all(|value| !value.trim().is_empty() && printable(value))
    }

    /// The source-only counterpart of the live plan's named argument rule.
    pub fn named(&self) -> bool {
        !self.required
            || self.binding == "keyword_only"
            || self.nullable()
            || matches!(self.control, Some("repeatable_text" | "repeatable_record"))
    }

    pub fn nullable(&self) -> bool {
        self.control
            .is_some_and(|control| control.starts_with("nullable_"))
    }
}

/// A public class declaration is a source reference, never a runnable target.
pub struct ClassDeclaration {
    pub path: PathBuf,
    pub line: usize,
    pub name: String,
}

#[derive(Default)]
pub struct Inventory {
    pub classes: Vec<ClassDeclaration>,
    pub functions: Vec<Symbol>,
}

/// Inspect a file or tree in one parse per module. Function resolution and
/// application registration never consult the class inventory.
pub fn inventory(root: &Path, file: Option<&Path>) -> Result<Inventory, String> {
    let mut result = Inventory::default();
    if let Some(file) = file {
        result.functions = parse::index(&python_file(root, file)?, &mut result.classes)?;
    } else {
        for path in files(root)? {
            result
                .functions
                .extend(parse::index(&path, &mut result.classes).map_err(incomplete)?);
        }
    }
    Ok(result)
}

/// Keep module-only renderer diagnostics for non-module filenames even when
/// exports or private names remove every declaration from the public list.
pub fn declares_functions(file: &Path) -> Result<bool, String> {
    selected_file(Path::new("."), file, true).map(|items| !items.is_empty())
}

/// List every public function in path and source order. Fail a partial scan:
/// a malformed file could hide another candidate with the requested name.
pub fn discover(root: &Path) -> Result<Vec<Symbol>, String> {
    let mut symbols = vec![];
    for path in files(root)? {
        symbols.extend(parse::module(&path, false).map_err(incomplete)?);
    }
    Ok(symbols)
}

fn incomplete(error: String) -> String {
    format!("{error}\nCannot establish a complete index. Fix the file or select a function with file.py:name.")
}

fn files(root: &Path) -> Result<Vec<PathBuf>, String> {
    let mut files = vec![];
    project::walk(&absolute(root)?, &[], None, false, |path| {
        files.push(path);
        std::ops::ControlFlow::Continue(())
    })?;
    files.sort();
    Ok(files)
}

fn reparse_point(metadata: &fs::Metadata) -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        metadata.file_attributes() & 0x400 != 0
    }
    #[cfg(not(windows))]
    metadata.is_symlink()
}

// Keep the lazy project selector and full discovery on the same exclusions.
// The visitor may stop once it has enough evidence, before sorting or parsing.
fn visit_files(
    root: &Path,
    visit: impl FnMut(PathBuf) -> std::ops::ControlFlow<()>,
) -> Result<(), String> {
    project::walk(root, &[], None, true, visit).map(|_| ())
}

#[derive(Default)]
struct Matches {
    symbols: Vec<Symbol>,
    // Python identifiers cannot contain newlines. Keep a compact list so
    // spelling suggestions cost no extra reads and no per-name allocation.
    alternatives: String,
}

fn search(paths: &[PathBuf], target: &str) -> Result<Matches, String> {
    let mut result = Matches::default();
    for path in paths {
        let symbols = parse::select(path, false, |name| {
            if name == target {
                true
            } else {
                if result.symbols.is_empty() {
                    result.alternatives.push_str(name);
                    result.alternatives.push('\n');
                }
                false
            }
        })
        .map_err(incomplete)?;
        result.symbols.extend(symbols);
    }
    Ok(result)
}

/// Decide whether an unqualified name belongs to the existing bare selector.
/// Ambiguity is a match too. Never turn index errors into directory launches.
pub fn has_bare_function(root: &Path, target: &str) -> Result<bool, String> {
    named(&absolute(root)?, target).map(|(symbols, _)| !symbols.is_empty())
}

fn named(root: &Path, target: &str) -> Result<(Vec<Symbol>, Vec<String>), String> {
    let paths = files(root)?;
    let threads = paths
        .len()
        .div_ceil(16)
        .min(12)
        .min(std::thread::available_parallelism().map_or(1, usize::from));
    let parts = if threads < 2 {
        vec![search(&paths, target)?]
    } else {
        std::thread::scope(|scope| {
            let mut tasks = vec![];
            for chunk in paths.chunks(paths.len().div_ceil(threads)) {
                tasks.push(
                    std::thread::Builder::new()
                        .stack_size(8 * 1024 * 1024)
                        .spawn_scoped(scope, move || search(chunk, target))
                        .map_err(|e| format!("Cannot start project scan: {e}"))?,
                );
            }
            // Join in file order, including on errors. The first bad path,
            // ambiguity choices and tied suggestions are deterministic.
            tasks
                .into_iter()
                .map(|task| task.join().map_err(|_| "Project scan failed")?)
                .collect::<Result<Vec<_>, String>>()
        })?
    };
    let mut symbols = vec![];
    let mut alternatives = vec![];
    for part in parts {
        symbols.extend(part.symbols);
        alternatives.push(part.alternatives);
    }
    Ok((symbols, alternatives))
}

fn absolute(path: &Path) -> Result<PathBuf, String> {
    path.canonicalize()
        .map_err(|e| format!("{}: {e}", path.display()))
}

/// Search one explicitly chosen file without loading its neighbours.
pub fn discover_file(root: &Path, file: &Path) -> Result<Vec<Symbol>, String> {
    selected_file(root, file, false)
}

fn selected_file(root: &Path, file: &Path, allow_private: bool) -> Result<Vec<Symbol>, String> {
    parse::module(&python_file(root, file)?, allow_private)
}

fn python_file(root: &Path, file: &Path) -> Result<PathBuf, String> {
    let path = absolute(&root.join(file))?;
    if !path.is_file() || !path.extension().is_some_and(|ext| ext == "py") {
        return Err(format!("Expected a Python file, got {}", path.display()));
    }
    Ok(path)
}

fn dotted_module(root: &Path, module: &str) -> Result<Vec<Symbol>, String> {
    let mut base = root.to_path_buf();
    for part in module.split('.') {
        if part.is_empty() || part.contains(['/', '\\', ':']) {
            return Err(format!(
                "Invalid module {module:?}. Use file.py:name for a path."
            ));
        }
        base.push(part);
    }
    let file = base.with_extension("py");
    let init = base.join("__init__.py");
    let mut symbols = vec![];
    let mut found = false;
    for path in [&file, &init] {
        if path
            .try_exists()
            .map_err(|e| format!("{}: {e}", path.display()))?
        {
            let location = absolute(path)?;
            if !location.is_file() {
                return Err(format!(
                    "Expected a Python file, got {}",
                    location.display()
                ));
            }
            if !location.starts_with(root) {
                return Err(format!(
                    "Module {module} resolves outside {}",
                    root.display()
                ));
            }
            symbols.extend(parse::module(&location, false)?);
            found = true;
        }
    }
    if !found {
        return Err(format!(
            "No local module {module}. Checked {} and {}.",
            file.display(),
            init.display()
        ));
    }
    Ok(symbols)
}

fn lookup(root: &Path, target: &str, local: bool) -> Result<Vec<Symbol>, String> {
    let root = absolute(root)?;
    let mut names = Vec::new();
    let (mut symbols, name) = if let Some((file, name)) = target.rsplit_once(':') {
        (selected_file(&root, Path::new(file), local)?, name)
    } else if let Some((module, name)) = target.rsplit_once('.') {
        (dotted_module(&root, module)?, name)
    } else {
        let (symbols, alternatives) = named(&root, target)?;
        names = alternatives;
        (symbols, target)
    };
    if !symbols.iter().any(|s| s.name == name) {
        let nearest = symbols
            .iter()
            .map(|s| s.name.as_str())
            .chain(names.iter().flat_map(|block| block.lines()))
            .filter(|s| !s.starts_with('_'))
            .max_by_key(|candidate| (strsim::jaro_winkler(name, candidate) * 100.0) as u32);
        let hint = nearest
            .map(|s| format!(" Did you mean {s}?"))
            .unwrap_or_default();
        let reason = if name.starts_with('_') {
            " Private helpers require an explicit file.py:name with run or inspect."
        } else {
            " Check the spelling and __all__."
        };
        return Err(format!(
            "No matching function {target:?} in {}.{reason}{hint}",
            root.display()
        ));
    }
    symbols.retain(|s| s.name == name);
    Ok(symbols)
}

/// Interactive UIs may offer a choice across files, but must never pick for the user.
pub fn candidates(root: &Path, target: &str) -> Result<Vec<Symbol>, String> {
    lookup(root, target, false)
}

fn unique(root: &Path, target: &str, local: bool) -> Result<Symbol, String> {
    let mut symbols = lookup(root, target, local)?;
    if symbols.len() == 1 {
        return Ok(symbols.remove(0));
    }
    let root = absolute(root)?;
    let mut message = format!("Ambiguous function {target:?}. Choose one of:");
    for symbol in symbols {
        let path = symbol.path.strip_prefix(&root).unwrap_or(&symbol.path);
        message.push_str(&format!(
            "\n  {}:{} (line {})",
            path.display(),
            symbol.name,
            symbol.line
        ));
    }
    Err(message)
}

/// Resolve a public function for generated interfaces.
pub fn resolve(root: &Path, target: &str) -> Result<Symbol, String> {
    unique(root, target, false)
}

/// For local run and inspect only. Explicit file:symbol may select private helpers.
pub fn resolve_local(root: &Path, target: &str) -> Result<Symbol, String> {
    unique(root, target, true)
}

/// A literal form reset or focus target in one normalized editor buffer.
/// Indices refer to the named sibling's matching analysis, or this one locally.
pub struct ResetTarget {
    pub sibling: Option<std::sync::Arc<str>>,
    pub span: std::ops::Range<usize>,
    pub fields: std::ops::Range<usize>,
    pub selected: Option<usize>,
    pub group: usize,
}

pub mod project;
