//! What an application uses of Hug, compared with what it declares. An
//! environment with everything installed hides a missing extra until release.
use pep508_rs::Requirement;
use ruff_python_ast::{
    visitor::{self, Visitor},
    Expr, ExprCall, Stmt,
};
use ruff_text_size::{Ranged, TextRange};
use std::{collections::BTreeSet, fs, path::Path};

/// Names an application with only the core and hug-cli can use. The tables
/// repeat `hug/__init__.py` and `hug/_group.py`. tests/test_declared_needs.py
/// compares them.
const CORE: &str = "Busy Duration Email Entry Group GuaranteeError InputError Length NonEmpty \
Prepared Range RuleError describe ensure example local not_before prepare require required_if \
requires_positive";
const CLI: &str = "Argument Command Option run_saved";
const MCP: &str = "MCP MCPClient mcp";
const DEV: &str = "Abort BackgroundTasks BinaryInput BinaryOutput CLI CliRunner CommandError \
EffectError Exit File FileResponse MissingParameter Page ParameterConflict Post \
PydanticDatetime Reference Response ServerSentEvent TestClient TextAppend TextArea \
TextExclusive TextInput TextOutput UNSET Unique UnknownOption UploadFile UsageError \
add_middleware argument assets auth authentication bind bounds call cli collection column \
commands component config_dir confirm console context_factory count debug \
default_input_format default_output_format delete delete_context directive directives docs \
echo effect effect_policy effect_worker effects exception extend_api extensions form get \
handle head heading html image inject input_format launch library lifespan link managed \
markdown middleware middleware_class mount not_found openapi openapi_for_python_client \
option options output_format page parse patch post preview preview_image preview_table \
progress progressbar prompt prompts provider put pwa redirect refresh reqresp_middleware \
request_middleware response_middleware route row run schedule sink site startup static \
store stream style surface table test text tui type types ui use version_diff web";
const GROUP_CLI: &str = "cli complete main";
const GROUP_DEV: &str = "delete get head lifespan openapi options patch post put route stream";
const GROUP_SETTINGS: &str =
    "auto_head callback cli_help cli_result cli_stdout completion docs docs_url epilog \
finish markup max_body_size not_found openapi_extra openapi_url prefix provide \
redoc_url reflow require_command root schemas suggest_commands title \
validation_status webhooks";

fn has(table: &str, name: &str) -> bool {
    table.split_ascii_whitespace().any(|known| known == name)
}

/// The smallest extra that brings a public name, or None for the core.
fn extra(name: &str) -> Option<&'static str> {
    if has(CORE, name) {
        None
    } else if has(CLI, name) {
        Some("cli")
    } else if has(MCP, name) {
        Some("mcp")
    } else if has(DEV, name) {
        Some("dev")
    } else {
        None // A misspelled or unknown name is not a packaging question.
    }
}

pub(super) struct Need {
    pub(super) extra: &'static str,
    pub(super) shown: String,
    pub(super) range: TextRange,
}

#[derive(Default)]
struct Uses {
    modules: BTreeSet<String>,
    constructors: BTreeSet<String>,
    groups: BTreeSet<String>,
    needs: Vec<Need>,
}

impl Uses {
    fn need(&mut self, extra: Option<&'static str>, shown: String, range: TextRange) {
        if let Some(extra) = extra {
            self.needs.push(Need {
                extra,
                shown,
                range,
            });
        }
    }

    /// The public name of `hug.<name>`, wherever the module is called.
    fn public<'a>(&self, expr: &'a Expr) -> Option<&'a str> {
        let attribute = expr.as_attribute_expr()?;
        let module = attribute.value.as_name_expr()?;
        self.modules
            .contains(module.id.as_str())
            .then_some(attribute.attr.as_str())
    }

    fn makes_group(&self, expr: &Expr) -> bool {
        let Expr::Call(call) = expr else { return false };
        self.public(&call.func) == Some("Group")
            || matches!(call.func.as_ref(), Expr::Name(n) if self.constructors.contains(n.id.as_str()))
    }

    fn settings(&mut self, call: &ExprCall) {
        for keyword in &call.arguments.keywords {
            if let Some(name) = keyword.arg.as_deref().filter(|n| has(GROUP_SETTINGS, n)) {
                self.need(Some("dev"), format!("hug.Group({name}=)"), keyword.range());
            }
        }
    }

    fn assign(&mut self, target: &Expr, value: &Expr) {
        if let (Expr::Name(name), true) = (target, self.makes_group(value)) {
            self.groups.insert(name.id.to_string());
        }
    }
}

/// Code for type checkers does not run, and a caught ImportError is a choice.
fn optional(stmt: &Stmt) -> bool {
    let named = |expr: &Expr, wanted: &[&str]| {
        let name = match expr {
            Expr::Name(n) => n.id.as_str(),
            Expr::Attribute(a) => a.attr.as_str(),
            _ => return false,
        };
        wanted.contains(&name)
    };
    match stmt {
        Stmt::If(branch) => named(&branch.test, &["TYPE_CHECKING"]),
        Stmt::Try(attempt) => attempt.handlers.iter().any(|handler| {
            let caught = handler.as_except_handler().and_then(|h| h.type_.as_deref());
            let missing = ["ImportError", "ModuleNotFoundError"];
            match caught {
                Some(Expr::Tuple(all)) => all.elts.iter().any(|e| named(e, &missing)),
                Some(one) => named(one, &missing),
                None => false,
            }
        }),
        _ => false,
    }
}

impl<'a> Visitor<'a> for Uses {
    fn visit_stmt(&mut self, stmt: &'a Stmt) {
        if optional(stmt) {
            return;
        }
        match stmt {
            Stmt::Import(import) => {
                for name in &import.names {
                    let (root, rest) = name.name.split_once('.').unwrap_or((&name.name, ""));
                    if root != "hug" {
                        continue;
                    }
                    let member = rest.split('.').next().unwrap_or_default();
                    self.need(extra(member), format!("hug.{member}"), name.range());
                    if rest.is_empty() || name.asname.is_none() {
                        let bound = name.asname.as_ref().map_or("hug", |n| n.as_str());
                        self.modules.insert(bound.to_owned());
                    }
                }
            }
            Stmt::ImportFrom(import) if import.level == 0 => {
                let module = import.module.as_deref().unwrap_or_default();
                if module == "hug" {
                    for name in &import.names {
                        let member = name.name.as_str();
                        self.need(extra(member), format!("hug.{member}"), name.range());
                        if member == "Group" {
                            let bound = name.asname.as_ref().unwrap_or(&name.name);
                            self.constructors.insert(bound.to_string());
                        }
                    }
                } else if let Some(rest) = module.strip_prefix("hug.") {
                    let member = rest.split('.').next().unwrap_or_default();
                    self.need(extra(member), format!("hug.{member}"), import.range());
                }
            }
            Stmt::Assign(assign) => {
                for target in &assign.targets {
                    self.assign(target, &assign.value);
                }
            }
            Stmt::AnnAssign(assign) => {
                if let Some(value) = &assign.value {
                    self.assign(&assign.target, value);
                }
            }
            _ => {}
        }
        visitor::walk_stmt(self, stmt);
    }

    fn visit_expr(&mut self, expr: &'a Expr) {
        if let Some(name) = self.public(expr) {
            self.need(extra(name), format!("hug.{name}"), expr.range());
        } else if let Expr::Attribute(attribute) = expr {
            let owner = attribute.value.as_ref();
            let known = matches!(owner, Expr::Name(n) if self.groups.contains(n.id.as_str()));
            if known || self.makes_group(owner) {
                let method = attribute.attr.as_str();
                let extra = if has(GROUP_CLI, method) {
                    Some("cli")
                } else {
                    has(GROUP_DEV, method).then_some("dev")
                };
                self.need(extra, format!("Group.{method}"), expr.range());
            }
        }
        if self.makes_group(expr) {
            self.settings(expr.as_call_expr().expect("a group is a call"));
        }
        visitor::walk_expr(self, expr);
    }
}

pub(super) struct Declared {
    extras: BTreeSet<&'static str>,
    pub(super) place: &'static str,
}

impl Declared {
    /// None when nothing here says what Hug comes from.
    fn read<'a>(
        requirements: impl Iterator<Item = &'a str>,
        place: &'static str,
        complete: bool,
    ) -> Option<Self> {
        let mut extras = BTreeSet::new();
        let mut found = complete;
        for text in requirements {
            let Ok(requirement) = text.parse::<Requirement>() else {
                continue;
            };
            match requirement.name.to_string().as_str() {
                "hug" => {
                    found = true;
                    for extra in &requirement.extras {
                        match extra.to_string().as_str() {
                            "cli" => drop(extras.insert("cli")),
                            "mcp" | "everything" | "all" => extras.extend(["cli", "dev", "mcp"]),
                            // Every other extra adds one part to the full toolkit.
                            _ => extras.extend(["cli", "dev"]),
                        }
                    }
                }
                "hug-cli" => {
                    found = true;
                    extras.insert("cli");
                }
                "hug-dev" => {
                    found = true;
                    extras.extend(["cli", "dev"]);
                }
                // The mcp extra of Hug adds this package to the full toolkit.
                "mcp" => drop(extras.insert("mcp")),
                _ => {}
            }
        }
        found.then_some(Self { extras, place })
    }

    /// Hug itself runs a script, so one may list only its other dependencies.
    pub(super) fn script(dependencies: &[String]) -> Option<Self> {
        Self::read(
            dependencies.iter().map(String::as_str),
            "the script metadata",
            false,
        )
    }

    /// The nearest pyproject.toml with a [project] table that lists its
    /// dependencies. An optional group counts, since an application may split them.
    pub(super) fn project(file: &Path) -> Option<Self> {
        let file = file.canonicalize().ok()?;
        let config = file
            .ancestors()
            .skip(1)
            .map(|folder| folder.join("pyproject.toml"))
            .find(|path| path.is_file())?;
        let document: toml::Table = toml::from_str(&fs::read_to_string(config).ok()?).ok()?;
        let project = document.get("project")?.as_table()?;
        let name = project.get("name")?.as_str()?;
        let dynamic = project.get("dynamic").and_then(|d| d.as_array());
        let computed = dynamic.is_some_and(|names| {
            names.iter().any(|name| {
                matches!(
                    name.as_str(),
                    Some("dependencies" | "optional-dependencies")
                )
            })
        });
        // The packages of Hug are what an application would declare.
        if computed || matches!(name, "hug" | "hug-cli" | "hug-dev") {
            return None;
        }
        let groups = [
            project.get("optional-dependencies"),
            document.get("dependency-groups"),
        ];
        let optional = groups
            .into_iter()
            .flatten()
            .filter_map(|table| table.as_table())
            .flat_map(|table| table.values());
        let listed = project
            .get("dependencies")
            .into_iter()
            .chain(optional)
            .filter_map(|list| list.as_array())
            .flatten()
            .filter_map(|item| item.as_str());
        Self::read(listed, "pyproject.toml", true)
    }

    /// The first use of each extra that is missing. One that brings the others
    /// stands for them.
    pub(super) fn missing(&self, body: &[Stmt]) -> Vec<Need> {
        let mut uses = Uses::default();
        for stmt in body {
            uses.visit_stmt(stmt);
        }
        let mut seen = BTreeSet::new();
        let mut needs = uses.needs;
        needs.retain(|need| !self.extras.contains(need.extra) && seen.insert(need.extra));
        // hug[mcp] brings hug[dev], which brings hug[cli].
        let widest = ["mcp", "dev", "cli"].into_iter().find(|e| seen.contains(e));
        needs.retain(|need| Some(need.extra) == widest);
        needs
    }
}
