//! What an application uses of Hug, compared with what it declares. An
//! environment with everything installed hides a missing extra until release.
use pep508_rs::Requirement;
use ruff_python_ast::{
    visitor::{self, Visitor},
    ExceptHandler, Expr, ExprCall, Pattern, Stmt,
};
use ruff_text_size::{Ranged, TextRange};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    path::Path,
};

/// Names an application with only the core and hug-cli can use. The tables
/// repeat those of the core, hug-cli and `_registry.py`. tests/test_declared_needs.py
/// compares them.
const CORE: &str =
    "Busy Duration Email Entry Group GuaranteeError InputError Length NonEmpty Page \
Prepared Range RuleError describe ensure example heading image link local not_before prepare progress require required_if \
File ServerSentEvent output_format override present provider requires_positive text";
const CLI: &str = "Argument Command Option run_saved";
const HTTP: &str = "TestClient asgi wsgi";
const STORAGE: &str = "Reference Unique store";
const TUI: &str = "tui ui";
const MCP: &str = "MCP MCPClient";
/// What hug.MCP takes from hug-mcp. Any other setting needs the SDK of MCP.
const MCP_SETTINGS: &str = "instructions name requires strict_input_validation version";
const TOOL_SETTINGS: &str = "annotations description fn name requires title";
/// What hug-mcp leaves to the SDK of MCP, on the class or on a server.
const MCP_MORE: &str = "Image Result as_tools completion disable elicit enable from_openapi \
hide http_app in_request log mount progress prompt render_prompt request_id reset resource show \
state versions with_context";
const DEV: &str = "Abort BackgroundTasks BinaryInput BinaryOutput CLI CliRunner CommandError \
EffectError Exit FileResponse MissingParameter ParameterConflict Post \
PydanticDatetime Response TextAppend TextArea \
TextExclusive TextInput TextOutput UNSET UnknownOption UploadFile UsageError \
add_middleware argument assets auth authentication bind bounds call cli collection column \
commands component config_dir confirm console context_factory count debug \
default_input_format default_output_format delete delete_context directive directives docs \
echo effect effect_policy effect_worker effects exception exceptions extend_api extensions form get \
handle head html inject input_format launch library lifespan managed \
markdown middleware middleware_class mount not_found openapi openapi_for_python_client \
option options page parse patch post preview preview_image preview_table \
progressbar prompt prompts put pwa redirect refresh reqresp_middleware \
request_middleware response_middleware route row run schedule sink site startup static \
stream style surface table test type types use version_diff web";
const GROUP_CLI: &str = "cli complete main";
const GROUP_HTTP: &str = "delete get head openapi options patch post put route";
const GROUP_DEV: &str = "lifespan stream";
const GROUP_SETTINGS: &str =
    "auto_head callback cli_help cli_result cli_stdout completion docs docs_url epilog \
finish markup not_found openapi_extra openapi_url provide \
redoc_url reflow require_command root schemas suggest_commands webhooks";
const GROUP_HTTP_SETTINGS: &str = "max_body_size prefix title validation_status";
/// What a route takes from hug-http. Any other setting is one of hug-dev.
const ROUTE_SETTINGS: &str =
    "deprecated description max_body_size method operation_id output path \
requires status summary tags";

const COMMAND_SETTINGS: &str =
    "defaults panel help_option short_help options_metavar epilog markup \
deprecated env_prefix hidden show_extra output aliases callback provide";
const MARKER_SETTINGS: &str = "atomic bounds case_sensitive check clamp default default_factory \
default_label env exists formats ge gt hidden lazy le lt maximum metavar \
minimum on_suggest parser path readable resolve show_choices show_env \
show_in_errors suggest writable";
const OPTION_SETTINGS: &str =
    "check_before_version confirmation count format hide_input ignore_empty_env \
prompt suggest_once suggest_stem trace_suggestions";
const ARGUMENT_SETTINGS: &str = "empty_is_false passthrough suggest_files";

fn has(table: &str, name: &str) -> bool {
    table.split_ascii_whitespace().any(|known| known == name)
}

/// The smallest extra that brings a public name, or None for the core.
fn extra(name: &str) -> Option<&'static str> {
    if has(CORE, name) {
        None
    } else if has(CLI, name) {
        Some("cli")
    } else if has(HTTP, name) {
        Some("http")
    } else if has(MCP, name) {
        Some("mcp")
    } else if has(STORAGE, name) {
        Some("storage")
    } else if has(TUI, name) {
        Some("tui")
    } else if name == "mcp" {
        Some("mcp-sdk")
    } else if has(DEV, name) {
        Some("dev")
    } else {
        None // A misspelled or unknown name is not a packaging question.
    }
}

/// Every part that hug[dev] brings beside hug-dev.
const ALL: [&str; 5] = ["cli", "http", "mcp", "storage", "tui"];

pub(super) struct Need {
    pub(super) extra: &'static str,
    pub(super) shown: String,
    pub(super) range: TextRange,
}

const CONSTRUCTORS: &str = "Argument Group MCP Option tui ui";

#[derive(Clone, Default)]
struct Names {
    modules: BTreeSet<String>,
    /// What hug.Group, hug.MCP and others of CONSTRUCTORS are called here.
    constructors: BTreeMap<String, String>,
    /// What holds a Group or an MCP server.
    objects: BTreeMap<String, &'static str>,
}

impl Names {
    /// What holds after one of several branches ran. A name that any of them
    /// took is unknown, and one that any of them gave is known.
    fn after(mut self, branches: &[Self]) -> Self {
        let before = self.clone();
        for branch in branches {
            self.modules.extend(branch.modules.iter().cloned());
            self.objects.extend(branch.objects.clone());
            let known = branch.constructors.iter();
            self.constructors
                .extend(known.map(|(name, what)| (name.clone(), what.clone())));
        }
        for branch in branches {
            self.modules
                .retain(|n| branch.modules.contains(n) || !before.modules.contains(n));
            self.objects
                .retain(|n, _| branch.objects.contains_key(n) || !before.objects.contains_key(n));
            self.constructors.retain(|n, _| {
                branch.constructors.contains_key(n) || !before.constructors.contains_key(n)
            });
        }
        self
    }

    fn forget(&mut self, name: &str) {
        self.modules.remove(name);
        self.constructors.remove(name);
        self.objects.remove(name);
    }
}

#[derive(Default)]
struct Uses {
    names: Names,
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
        self.names
            .modules
            .contains(module.id.as_str())
            .then_some(attribute.attr.as_str())
    }

    /// The public name that a call constructs, such as Group or Option.
    fn constructs<'a>(&'a self, call: &'a ExprCall) -> Option<&'a str> {
        match call.func.as_ref() {
            Expr::Name(name) => Some(self.names.constructors.get(name.id.as_str())?),
            other => self.public(other),
        }
    }

    /// "Group" or "MCP", for an expression that gives one.
    fn object(&self, expr: &Expr) -> Option<&'static str> {
        match expr {
            Expr::Name(name) => self.names.objects.get(name.id.as_str()).copied(),
            Expr::Call(call) => match self.constructs(call)? {
                "Group" => Some("Group"),
                "MCP" => Some("MCP"),
                _ => None,
            },
            Expr::Named(named) => self.object(&named.value),
            _ => None,
        }
    }

    /// Settings of a server that hug-mcp leaves to the SDK.
    fn server(&mut self, call: &ExprCall) {
        let method = call
            .func
            .as_attribute_expr()
            .filter(|attribute| self.object(&attribute.value) == Some("MCP"))
            .map(|attribute| attribute.attr.as_str());
        let (shown, known) = match method {
            Some("tool") => ("MCP.tool", TOOL_SETTINGS),
            Some("run") => ("MCP.run", "transport"),
            None if self.constructs(call) == Some("MCP") => ("hug.MCP", MCP_SETTINGS),
            _ => return,
        };
        for keyword in &call.arguments.keywords {
            let name = keyword.arg.as_deref().unwrap_or_default();
            let served = name == "transport"
                && keyword
                    .value
                    .as_string_literal_expr()
                    .is_some_and(|text| text.value.to_str() != "stdio");
            if !name.is_empty() && !has(known, name) || served {
                self.need(
                    Some("mcp-sdk"),
                    format!("{shown}({name}=)"),
                    keyword.range(),
                );
            }
        }
    }

    /// Settings that only hug-dev acts on, in a call that hug-cli has as well.
    fn settings(&mut self, call: &ExprCall) {
        let method = call
            .func
            .as_attribute_expr()
            .filter(|attribute| self.object(&attribute.value) == Some("Group"))
            .map(|attribute| attribute.attr.as_str());
        // Called, these register a function for hug-dev. Used, they are a terminal.
        if let Some(name @ ("tui" | "ui")) = self.constructs(call) {
            let shown = format!("hug.{name}()");
            self.need(Some("dev"), shown, call.range());
            return;
        }
        let (shown, tables): (&str, &[&str]) = match (method, self.constructs(call)) {
            (Some("cli"), _) => ("Group.cli", &[COMMAND_SETTINGS]),
            (Some("include"), _) => ("Group.include", &[]),
            (Some(route), _) if has(GROUP_HTTP, route) && route != "openapi" => {
                for keyword in &call.arguments.keywords {
                    let name = keyword.arg.as_deref().unwrap_or_default();
                    if !name.is_empty() && !has(ROUTE_SETTINGS, name) {
                        let shown = format!("Group.{route}({name}=)");
                        self.need(Some("dev"), shown, keyword.range());
                    }
                }
                return;
            }
            (_, Some("Group")) => ("hug.Group", &[GROUP_SETTINGS]),
            (_, Some("Option")) => ("hug.Option", &[MARKER_SETTINGS, OPTION_SETTINGS]),
            (_, Some("Argument")) => ("hug.Argument", &[MARKER_SETTINGS, ARGUMENT_SETTINGS]),
            _ => return,
        };
        for keyword in &call.arguments.keywords {
            let name = keyword.arg.as_deref().unwrap_or_default();
            if shown == "Group.cli"
                && name == "output"
                && keyword
                    .value
                    .as_string_literal_expr()
                    .is_some_and(|text| text.value.to_str() == "json")
            {
                continue;
            }
            let encoded = shown == "Group.cli"
                && name == "result"
                && keyword
                    .value
                    .as_string_literal_expr()
                    .is_some_and(|text| matches!(text.value.to_str(), "data" | "stdout"));
            let http = match shown {
                "hug.Group" => has(GROUP_HTTP_SETTINGS, name),
                "Group.include" => name == "prefix",
                _ => false,
            };
            if http {
                self.need(Some("http"), format!("{shown}({name}=)"), keyword.range());
            }
            if encoded || tables.iter().any(|table| has(table, name)) {
                self.need(Some("dev"), format!("{shown}({name}=)"), keyword.range());
            }
        }
    }

    /// Bind a target after its value was read, as Python does.
    fn assign(&mut self, target: &Expr, object: Option<&'static str>) {
        if let Expr::Name(name) = target {
            self.names.forget(name.id.as_str());
            if let Some(object) = object {
                self.names.objects.insert(name.id.to_string(), object);
            }
        } else {
            self.visit_expr(target);
        }
    }

    /// Read something whose names mean nothing outside it.
    fn inside(&mut self, read: impl FnOnce(&mut Self)) {
        let outside = self.names.clone();
        read(self);
        self.names = outside;
    }
}

/// Code for type checkers does not run, and a caught ImportError is a choice.
/// This is the rest of such a statement, which does run.
fn optional(stmt: &Stmt) -> Option<Vec<&Stmt>> {
    let named = |expr: &Expr, wanted: &[&str]| {
        let name = match expr {
            Expr::Name(n) => n.id.as_str(),
            Expr::Attribute(a) => a.attr.as_str(),
            _ => return false,
        };
        wanted.contains(&name)
    };
    match stmt {
        Stmt::If(branch) if named(&branch.test, &["TYPE_CHECKING"]) => Some(
            branch
                .elif_else_clauses
                .iter()
                .flat_map(|clause| &clause.body)
                .collect(),
        ),
        Stmt::Try(attempt) => {
            let handlers = || {
                attempt
                    .handlers
                    .iter()
                    .filter_map(|h| h.as_except_handler())
            };
            let missing = ["ImportError", "ModuleNotFoundError"];
            let caught = handlers().any(|handler| match handler.type_.as_deref() {
                Some(Expr::Tuple(all)) => all.elts.iter().any(|e| named(e, &missing)),
                Some(one) => named(one, &missing),
                None => false,
            });
            caught.then(|| {
                handlers()
                    .flat_map(|handler| &handler.body)
                    .chain(&attempt.finalbody)
                    .collect()
            })
        }
        _ => None,
    }
}

impl<'a> Visitor<'a> for Uses {
    fn visit_stmt(&mut self, stmt: &'a Stmt) {
        if let Some(rest) = optional(stmt) {
            rest.into_iter().for_each(|stmt| self.visit_stmt(stmt));
            return;
        }
        match stmt {
            // Decorators, defaults and annotations belong to the code around.
            Stmt::FunctionDef(function) => {
                for decorator in &function.decorator_list {
                    self.visit_decorator(decorator);
                }
                if let Some(types) = &function.type_params {
                    self.visit_type_params(types);
                }
                self.visit_parameters(&function.parameters);
                if let Some(returns) = &function.returns {
                    self.visit_annotation(returns);
                }
                self.inside(|this| {
                    for parameter in function.parameters.iter() {
                        this.names.forget(parameter.name());
                    }
                    this.visit_body(&function.body);
                });
                self.names.forget(&function.name);
                return;
            }
            Stmt::ClassDef(class) => {
                for decorator in &class.decorator_list {
                    self.visit_decorator(decorator);
                }
                if let Some(types) = &class.type_params {
                    self.visit_type_params(types);
                }
                if let Some(arguments) = &class.arguments {
                    self.visit_arguments(arguments);
                }
                self.inside(|this| this.visit_body(&class.body));
                self.names.forget(&class.name);
                return;
            }
            Stmt::Assign(assign) => {
                let object = self.object(&assign.value);
                self.visit_expr(&assign.value);
                for target in &assign.targets {
                    self.assign(target, object);
                }
                return;
            }
            Stmt::AnnAssign(assign) => {
                self.visit_annotation(&assign.annotation);
                if let Some(value) = &assign.value {
                    let object = self.object(value);
                    self.visit_expr(value);
                    self.assign(&assign.target, object);
                } else if !assign.target.is_name_expr() {
                    self.visit_expr(&assign.target);
                }
                return;
            }
            Stmt::Import(import) => {
                for name in &import.names {
                    let (root, rest) = name.name.split_once('.').unwrap_or((&name.name, ""));
                    let bound = name.asname.as_ref().map_or(root, |n| n.as_str());
                    self.names.forget(bound);
                    if root != "hug" {
                        continue;
                    }
                    let member = rest.split('.').next().unwrap_or_default();
                    self.need(extra(member), format!("hug.{member}"), name.range());
                    if rest.is_empty() || name.asname.is_none() {
                        self.names.modules.insert(bound.to_owned());
                    }
                }
            }
            Stmt::ImportFrom(import) => {
                for name in &import.names {
                    self.names
                        .forget(name.asname.as_ref().unwrap_or(&name.name));
                }
                let module = import.module.as_deref().unwrap_or_default();
                if import.level != 0 {
                    return;
                }
                if module == "hug" {
                    for name in &import.names {
                        let member = name.name.as_str();
                        self.need(extra(member), format!("hug.{member}"), name.range());
                        if has(CONSTRUCTORS, member) {
                            let bound = name.asname.as_ref().unwrap_or(&name.name);
                            let bound = bound.to_string();
                            self.names.constructors.insert(bound, member.to_owned());
                        }
                    }
                } else if let Some(rest) = module.strip_prefix("hug.") {
                    let member = rest.split('.').next().unwrap_or_default();
                    self.need(extra(member), format!("hug.{member}"), import.range());
                }
            }
            Stmt::Match(choice) => {
                self.visit_expr(&choice.subject);
                let before = self.names.clone();
                let mut branches = Vec::new();
                for case in &choice.cases {
                    self.names = before.clone();
                    visitor::walk_match_case(self, case);
                    branches.push(self.names.clone());
                }
                self.names = before.after(&branches);
                return;
            }
            _ => {}
        }
        visitor::walk_stmt(self, stmt);
    }

    fn visit_except_handler(&mut self, handler: &'a ExceptHandler) {
        let ExceptHandler::ExceptHandler(caught) = handler;
        if let Some(kind) = &caught.type_ {
            self.visit_expr(kind);
        }
        if let Some(name) = &caught.name {
            self.names.forget(name);
        }
        self.visit_body(&caught.body);
    }

    fn visit_pattern(&mut self, pattern: &'a Pattern) {
        let bound = match pattern {
            Pattern::MatchAs(held) => held.name.as_ref(),
            Pattern::MatchStar(held) => held.name.as_ref(),
            Pattern::MatchMapping(held) => held.rest(),
            _ => None,
        };
        visitor::walk_pattern(self, pattern);
        if let Some(name) = bound {
            self.names.forget(name);
        }
    }

    fn visit_expr(&mut self, expr: &'a Expr) {
        match expr {
            // A loop, a with statement and others bind a name this way.
            Expr::Name(name) if !name.ctx.is_load() => {
                self.names.forget(name.id.as_str());
                return;
            }
            Expr::Named(named) => {
                let object = self.object(&named.value);
                self.visit_expr(&named.value);
                self.assign(&named.target, object);
                return;
            }
            Expr::Lambda(lambda) => {
                if let Some(parameters) = &lambda.parameters {
                    self.visit_parameters(parameters);
                }
                self.inside(|this| {
                    for parameter in lambda.parameters.iter().flat_map(|p| p.iter()) {
                        this.names.forget(parameter.name());
                    }
                    this.visit_expr(&lambda.body);
                });
                return;
            }
            Expr::ListComp(_) | Expr::SetComp(_) | Expr::DictComp(_) | Expr::Generator(_) => {
                self.inside(|this| visitor::walk_expr(this, expr));
                return;
            }
            _ => {}
        }
        if let Some(name) = self.public(expr) {
            self.need(extra(name), format!("hug.{name}"), expr.range());
        } else if let Expr::Attribute(attribute) = expr {
            let method = attribute.attr.as_str();
            let object = self.object(&attribute.value);
            let class = match attribute.value.as_ref() {
                Expr::Name(name) => self.names.constructors.get(name.id.as_str()),
                _ => None,
            };
            let server = object == Some("MCP")
                || class.is_some_and(|name| name == "MCP")
                || self.public(&attribute.value) == Some("MCP");
            if self.public(&attribute.value) == Some("output_format") && method != "json_convert" {
                self.need(
                    Some("dev"),
                    format!("hug.output_format.{method}"),
                    expr.range(),
                );
            } else if server && has(MCP_MORE, method) {
                self.need(Some("mcp-sdk"), format!("MCP.{method}"), expr.range());
            } else if object == Some("Group") {
                let extra = if has(GROUP_CLI, method) {
                    Some("cli")
                } else if has(GROUP_HTTP, method) {
                    Some("http")
                } else {
                    has(GROUP_DEV, method).then_some("dev")
                };
                self.need(extra, format!("Group.{method}"), expr.range());
            }
        }
        if let Expr::Call(call) = expr {
            self.settings(call);
            self.server(call);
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
        let (mut found, mut protocol) = (complete, false);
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
                            "http" => drop(extras.insert("http")),
                            "mcp" => drop(extras.insert("mcp")),
                            "storage" => drop(extras.insert("storage")),
                            "tui" => drop(extras.insert("tui")),
                            "tasks" => {} // A package of its own on the core.
                            "mcp-sdk" | "everything" | "all" => {
                                extras.extend(ALL);
                                extras.extend(["dev", "mcp-sdk"]);
                            }
                            // Every other extra adds one part to the full toolkit.
                            _ => {
                                extras.extend(ALL);
                                extras.insert("dev");
                            }
                        }
                    }
                }
                "hug-cli" => {
                    found = true;
                    extras.insert("cli");
                }
                name @ ("hug-mcp" | "hug-storage" | "hug-tui") => {
                    found = true;
                    extras.extend(ALL.iter().filter(|e| name.strip_prefix("hug-") == Some(e)));
                }
                "hug-http" => {
                    found = true;
                    extras.insert("http");
                }
                "hug-dev" => {
                    found = true;
                    extras.extend(["cli", "http", "storage", "tui", "dev"]);
                }
                "mcp" => protocol = true,
                _ => {}
            }
        }
        // The mcp-sdk extra of Hug adds this package to the full toolkit.
        if protocol && extras.contains("dev") {
            extras.extend(["mcp", "mcp-sdk"]);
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
        if computed
            || name == "hug"
            || name == "hug-dev"
            || name.strip_prefix("hug-").is_some_and(|n| ALL.contains(&n))
        {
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
        // hug[mcp-sdk] brings hug[dev], which has what hug[cli] and hug[http] have.
        let covered: &[&str] = if seen.contains("mcp-sdk") {
            &["cli", "http", "mcp", "storage", "tui", "dev"]
        } else if seen.contains("dev") {
            &["cli", "http", "mcp", "storage", "tui"]
        } else {
            &[]
        };
        needs.retain(|need| !covered.contains(&need.extra));
        needs
    }
}
