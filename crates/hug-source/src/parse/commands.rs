//! Read a literal console composition without loading the Python application.
//! Only follow explicit local imports. Never guess a dynamic binding.
use super::{bindings::Names, surfaces};
use crate::{
    examples::{literal, ExampleValue},
    source,
};
use ruff_python_ast::{Expr, ExprCall, Stmt, StmtFunctionDef};
use ruff_text_size::{Ranged, TextRange, TextSize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};

type Result<T> = std::result::Result<T, String>;

fn name(expr: &Expr) -> Option<&str> {
    expr.as_name_expr().map(|n| n.id.as_str())
}

fn member<'a>(call: &'a ExprCall, method: &str) -> Option<&'a str> {
    let attr = call.func.as_attribute_expr()?;
    (attr.attr.as_str() == method).then(|| name(&attr.value))?
}

fn text(expr: &Expr) -> Result<&str> {
    match expr {
        Expr::StringLiteral(s) => Ok(s.value.to_str()),
        _ => Err("Expected literal command metadata.".into()),
    }
}

fn value(expr: &Expr) -> Result<Value> {
    match expr {
        Expr::BooleanLiteral(b) => Ok(json!(b.value)),
        Expr::NoneLiteral(_) => Ok(Value::Null),
        Expr::List(l) => Ok(json!(l
            .elts
            .iter()
            .map(text)
            .collect::<Result<Vec<_>>>()?)),
        Expr::Tuple(t) => Ok(json!(t
            .elts
            .iter()
            .map(text)
            .collect::<Result<Vec<_>>>()?)),
        _ => Ok(json!(text(expr)?)),
    }
}

struct Reader<'a> {
    root: &'a Path,
    entry: &'a Path,
    files: BTreeMap<PathBuf, Vec<Stmt>>,
}

impl Reader<'_> {
    fn load(&mut self, path: &Path) -> Result<()> {
        if self.files.contains_key(path) {
            return Ok(());
        }
        let canonical = path
            .canonicalize()
            .map_err(|_| format!("Cannot resolve {}", path.display()))?;
        if !canonical.starts_with(self.root)
            || !canonical.is_file()
            || self.files.len() >= 128
            || canonical.metadata().map_err(|e| e.to_string())?.len() > 1024 * 1024
        {
            return Err(
                "Use up to 128 local Python files of at most 1 MiB each for command inspection."
                    .into(),
            );
        }
        let code = source::read(&canonical)?;
        let module = ruff_python_parser::parse_module(&code).map_err(|e| e.to_string())?;
        self.files.insert(
            path.to_owned(),
            module.into_syntax().body.into_iter().collect(),
        );
        Ok(())
    }

    fn imported(&self, path: &Path, key: &str) -> Result<Option<(PathBuf, String)>> {
        let mut found = None;
        for stmt in &self.files[path] {
            let Stmt::ImportFrom(import) = stmt else {
                continue;
            };
            for alias in &import.names {
                if alias.asname.as_ref().unwrap_or(&alias.name) != key {
                    continue;
                }
                let module = import.module.as_deref();
                if found.is_some() {
                    return Err(format!("Ambiguous import {key}."));
                }
                let mut base = if import.level == 0 {
                    self.root.to_owned()
                } else {
                    path.ancestors()
                        .nth(import.level as usize)
                        .ok_or("Invalid relative import.")?
                        .to_owned()
                };
                if let Some(module) = module {
                    base.extend(module.split('.'));
                    if import.level == 0 {
                        let mut sibling = self
                            .entry
                            .parent()
                            .ok_or("Missing entry directory.")?
                            .to_owned();
                        sibling.extend(module.split('.'));
                        let exists = |p: &Path| {
                            p.with_extension("py").is_file() || p.join("__init__.py").is_file()
                        };
                        if sibling != base && exists(&sibling) {
                            if exists(&base) {
                                return Err(format!("Ambiguous command import {module}."));
                            }
                            base = sibling;
                        }
                    }
                }
                if !base.starts_with(self.root) {
                    return Err("Import escapes command root.".into());
                }
                let file = base.with_extension("py");
                let package = base.join("__init__.py");
                let target = match (module.is_some() && file.is_file(), package.is_file()) {
                    (true, false) => file,
                    (false, true) => package,
                    (true, true) => return Err(format!("Ambiguous package {key}.")),
                    _ => return Err(format!("Cannot resolve local import {key}.")),
                };
                found = Some((target, alias.name.to_string()));
            }
        }
        Ok(found)
    }

    fn resolve(&mut self, path: &Path, key: &str) -> Result<(PathBuf, String)> {
        let mut seen = BTreeSet::new();
        let mut current = (path.to_owned(), key.to_owned());
        for _ in 0..16 {
            let (file, symbol) = &current;
            self.load(file)?;
            if !seen.insert(current.clone())
                || !Names::module_bindings(&self.files[file]).unique(symbol)
            {
                return Err(format!("Cyclic or ambiguous local binding {symbol}."));
            }
            // A re-export may also register the imported callable. Following
            // only its import would silently discard that module's policy.
            if file != self.entry
                && self.files[file].iter().any(|stmt| {
                    let Some(call) = surfaces::outer(stmt) else {
                        return false;
                    };
                    let factory = call.func.as_call_expr().unwrap_or(call);
                    member(factory, "cli").is_some()
                        && call
                            .arguments
                            .args
                            .iter()
                            .any(|arg| name(arg) == Some(symbol.as_str()))
                })
            {
                return Err(format!("Review the external CLI declaration for {symbol}."));
            }
            let Some(next) = self.imported(file, symbol)? else {
                return Ok(current);
            };
            current = next;
        }
        Err("Limit command re-exports to 16 local modules.".into())
    }

    fn field(&mut self, path: &Path, annotation: &Expr) -> Result<Value> {
        if let Some(key) = name(annotation) {
            if matches!(key, "str" | "bool" | "float" | "int" | "Path") {
                return Ok(json!({"type":key,"nullable":false}));
            }
            let (file, original) = self.resolve(path, key)?;
            let mut definitions = self.files[&file].iter().filter_map(|s| match s {
                Stmt::Assign(a)
                    if a.targets.len() == 1 && name(&a.targets[0]) == Some(original.as_str()) =>
                {
                    Some(&a.value)
                }
                _ => None,
            });
            let expr = definitions
                .next()
                .ok_or_else(|| format!("Cannot resolve annotation {key}."))?;
            if definitions.next().is_some() {
                return Err(format!("Ambiguous annotation {key}."));
            }
            return option(expr, &self.files[&file]);
        }
        option(annotation, &self.files[path])
    }

    fn command(
        &mut self,
        path: &Path,
        function: &StmtFunctionDef,
        selection: Selection,
    ) -> Result<Value> {
        let mut declarations = function
            .decorator_list
            .iter()
            .filter_map(|d| d.expression.as_call_expr())
            .filter(|c| member(c, "cli") == Some("hug"));
        let original = declarations.next();
        if original.is_some()
            && function
                .decorator_list
                .iter()
                .take_while(|d| {
                    d.expression.as_call_expr().and_then(|c| member(c, "cli")) != Some("hug")
                })
                .any(|d| {
                    d.expression
                        .as_call_expr()
                        .and_then(surfaces::receiver)
                        .is_none_or(|(owner, _)| owner != "hug")
                })
        {
            return Err("Apply @hug.cli outside the wrapper.".into());
        }
        if declarations.next().is_some()
            || (original.is_some()
                && surfaces::hug_import(&self.files[path], &mut None, false).is_none())
            || (original.is_none() && matches!(selection.registration, Registration::Include))
        {
            return Err(format!("Expected one @hug.cli on {}.", function.name));
        }
        let registration = match &selection.registration {
            Registration::Explicit(call) => Some(call.as_ref()),
            _ => None,
        };
        let mut command = function.name.as_str();
        let mut defaults = BTreeMap::new();
        let (mut result, mut source) = selection
            .policy
            .as_ref()
            .map(|(value, owner)| (value.as_str(), owner.as_str()))
            .unwrap_or(("data", "default"));
        for cli in [original, registration].into_iter().flatten() {
            if cli.arguments.args.len() > 1
                || cli.arguments.keywords.iter().any(|k| {
                    !matches!(
                        k.arg.as_deref(),
                        Some("result" | "defaults" | "name" | "output")
                    )
                })
            {
                return Err(
                    "Inspect literal name, defaults, output and result policies only.".into(),
                );
            }
            if let Some(n) = cli.arguments.find_argument_value("name", 0) {
                command = text(n)?;
            }
            let keyword = |key| cli.arguments.find_keyword(key);
            match (keyword("result"), keyword("output")) {
                (Some(k), None) => {
                    result = policy(&k.value)?;
                    source = "command";
                }
                (None, Some(k)) if text(&k.value)? == "json" => {
                    result = "data";
                    source = "output";
                }
                (None, None) => {}
                _ => return Err("Choose one literal result policy or JSON output.".into()),
            }
            if let Some(arg) = keyword("defaults") {
                let Expr::Dict(dict) = &arg.value else {
                    return Err("Use literal CLI defaults.".into());
                };
                for pair in &dict.items {
                    let key = text(pair.key.as_ref().ok_or("Expected a literal default key.")?)?;
                    defaults.insert(key, default_value(&pair.value));
                }
            }
        }
        if function.parameters.vararg.is_some() || function.parameters.kwarg.is_some() {
            return Err("Use explicit command parameters.".into());
        }
        let mut fields = Vec::new();
        for param in function.parameters.iter_non_variadic_params() {
            let key = param.name().as_str();
            if key.starts_with('_') {
                continue;
            }
            let mut field = self.field(
                path,
                param
                    .parameter
                    .annotation()
                    .ok_or("Annotate each command parameter.")?,
            )?;
            field["name"] = json!(key);
            if let Some(v) = defaults.remove(key) {
                field["default"] = v;
                field["default_source"] = json!("command");
            } else if field.get("default").is_some() {
                field["default_source"] = json!("option");
            } else if let Some(expr) = param.default() {
                field["default"] = default_value(expr);
                field["default_source"] = json!("python");
            }
            if field.get("default").is_some()
                && (super::hide_default(key) || field["hide_input"] == true)
            {
                field["default"] = json!({"hidden":true});
            }
            if field.get("positional").is_none() {
                field["positional"] = json!(
                    field.get("default").is_none()
                        && !function
                            .parameters
                            .kwonlyargs
                            .iter()
                            .any(|p| p.name().as_str() == key)
                );
            }
            if field["positional"] != true {
                let flag = key.replace('_', "-");
                field["flag"] = json!(format!("--{flag}"));
                if field["nullable"] == true {
                    field["null"] = json!(format!("--null-{flag}"));
                }
                if field["type"] == "bool"
                    && field.get("default").is_some()
                    && field.get("negative").is_none()
                {
                    field["negative"] = json!(format!("--no-{flag}"));
                }
            }
            fields.push(field);
        }
        if !defaults.is_empty() {
            return Err("Unknown CLI default.".into());
        }
        Ok(
            json!({"name":format!("{}{command}",selection.prefix),"result":result,"result_source":source,"parameters":fields}),
        )
    }
}

// Keep path and text defaults private, just like live command help.
fn default_value(expr: &Expr) -> Value {
    match literal(expr) {
        Ok(ExampleValue::Text(_)) | Err(_) => json!({"hidden":true}),
        Ok(value) => json!(value),
    }
}

fn option(annotation: &Expr, body: &[Stmt]) -> Result<Value> {
    let names = Names::collect(body);
    let imported = |module: &str, key: &str| {
        names.unique(key)
            && body.iter().any(|stmt| {
                let Stmt::ImportFrom(import) = stmt else {
                    return false;
                };
                import.level == 0
                    && import.module.as_deref() == Some(module)
                    && import
                        .names
                        .iter()
                        .any(|n| n.name.as_str() == key && n.asname.is_none())
            })
    };
    let Expr::Subscript(sub) = annotation else {
        return Err("Expected an Annotated command field.".into());
    };
    let Expr::Tuple(items) = sub.slice.as_ref() else {
        return Err("Expected Annotated[type, Option(...)].".into());
    };
    let [base, Expr::Call(call)] = items.elts.as_slice() else {
        return Err("Expected one Option or Argument.".into());
    };
    if name(&sub.value) != Some("Annotated") || !imported("typing", "Annotated") {
        return Err("Expected Annotated metadata.".into());
    }
    let qualified = || surfaces::hug_import(body, &mut None, false).is_some();
    let positional = match name(&call.func) {
        Some("Option") if imported("hug", "Option") => false,
        Some("Argument") if imported("hug", "Argument") => true,
        _ if member(call, "Option") == Some("hug") && qualified() => false,
        _ if member(call, "Argument") == Some("hug") && qualified() => true,
        _ => return Err("Unknown command metadata.".into()),
    };
    let (base, nullable) = match base {
        Expr::Subscript(s) if name(&s.value) == Some("Optional") => (s.slice.as_ref(), true),
        Expr::BinOp(b)
            if b.op == ruff_python_ast::Operator::BitOr
                && matches!(b.right.as_ref(), Expr::NoneLiteral(_)) =>
        {
            (b.left.as_ref(), true)
        }
        _ => (base, false),
    };
    let kind = match base {
        Expr::Subscript(s) => name(&s.value),
        _ => name(base),
    }
    .ok_or("Unknown CLI annotation.")?;
    let mut field = json!({"type":kind,"nullable":nullable,"positional":positional});
    if call.arguments.args.len() > 1 {
        return Err("Use keyword arguments for additional command metadata.".into());
    }
    if let Some(first) = call.arguments.args.first() {
        field[if positional { "help" } else { "short" }] = json!(text(first)?);
    }
    for keyword in &call.arguments.keywords {
        let key = keyword
            .arg
            .as_ref()
            .ok_or("Use explicit option metadata.")?
            .as_str();
        if key == "default" && !positional {
            if literal(&keyword.value).is_err() {
                return Err("Use a scalar literal for an option default.".into());
            }
            field[key] = default_value(&keyword.value);
            continue;
        }
        if !matches!(
            key,
            "short"
                | "negative"
                | "aliases"
                | "exists"
                | "format"
                | "path"
                | "help"
                | "env"
                | "prompt"
                | "hide_input"
                | "confirmation"
        ) {
            return Err(format!("Unsupported CLI metadata {key}."));
        }
        field[key] = value(&keyword.value)?;
    }
    Ok(field)
}

/// Inspect the direct function inclusions of a console entry file.
pub fn commands(root: &Path, file: &Path) -> Result<Value> {
    let contract = read_commands(root, file)?;
    if let Some((_, message)) = contract.errors.first() {
        return Err(format!("{message} Use result='data' to print the value."));
    }
    Ok(json!({"commands":contract.commands}))
}

#[derive(Default)]
pub(super) struct Contract {
    commands: Vec<Value>,
    pub labels: BTreeMap<TextSize, Vec<String>>,
    pub errors: Vec<(TextRange, String)>,
}

pub(super) fn contract(file: &Path) -> Option<Contract> {
    let path = file.canonicalize().ok()?;
    let cwd = std::env::current_dir().ok()?;
    let root = if path.starts_with(&cwd) {
        &cwd
    } else {
        path.parent()?
    };
    read_commands(root, &path).ok()
}

fn policy(expr: &Expr) -> Result<&str> {
    match text(expr)? {
        value @ ("data" | "status" | "silent") => Ok(value),
        _ => Err("Unknown command result policy.".into()),
    }
}

enum Registration {
    Include,
    Plain,
    Explicit(Box<ExprCall>),
}

struct Selection {
    start: TextSize,
    key: String,
    registration: Registration,
    policy: Option<(String, String)>,
    prefix: String,
}

#[derive(Default)]
struct Group {
    prefix: String,
    policy: Option<(String, String)>,
    commands: Vec<Selection>,
}

impl Group {
    fn add(&mut self, mut command: Selection) {
        if command.policy.is_none() {
            command.policy.clone_from(&self.policy);
        }
        command.prefix.insert_str(0, &self.prefix);
        self.commands.push(command);
    }
}

// Consume each child at its inclusion site. Reject ambiguous graphs rather
// than guessing which application the caller intended to inspect.
fn selections(body: &[Stmt]) -> Result<Vec<Selection>> {
    surfaces::hug_import(body, &mut None, false).ok_or("Expected an unambiguous import hug.")?;
    let bindings = Names::module_bindings(body);
    let mut groups = BTreeMap::<&str, Group>::new();
    let mut count = 0;
    for stmt in body {
        if let Some(owner) = surfaces::group_name(stmt, &bindings) {
            let call = surfaces::outer(stmt).unwrap();
            if member(call, "Group") != Some("hug") {
                continue;
            }
            if call.arguments.keywords.iter().any(|k| k.arg.is_none()) {
                return Err("Use explicit group settings.".into());
            }
            let prefix = call
                .arguments
                .find_argument_value("name", 0)
                .map(text)
                .transpose()?
                .map(|n| format!("{n} "))
                .unwrap_or_default();
            let policy = call
                .arguments
                .find_keyword("cli_result")
                .map(|k| policy(&k.value))
                .transpose()?
                .map(|v| (v.to_owned(), owner.to_owned()));
            groups.insert(
                owner,
                Group {
                    prefix,
                    policy,
                    ..Group::default()
                },
            );
            continue;
        }
        let add = |group: &mut Group, start, key: &str, registration| {
            group.add(Selection {
                start,
                key: key.to_owned(),
                registration,
                policy: None,
                prefix: String::new(),
            });
        };
        if let Stmt::FunctionDef(f) = stmt {
            for d in &f.decorator_list {
                let Some(call) = d.expression.as_call_expr() else {
                    continue;
                };
                if let Some(group) = member(call, "cli").and_then(|o| groups.get_mut(o)) {
                    add(
                        group,
                        call.start(),
                        f.name.as_str(),
                        Registration::Explicit(Box::new(call.clone())),
                    );
                    count += 1;
                }
            }
        }
        let Stmt::Expr(e) = stmt else { continue };
        let Some(call) = e.value.as_call_expr() else {
            continue;
        };
        let factory = call.func.as_call_expr();
        let Some((owner, method)) = surfaces::receiver(factory.unwrap_or(call)) else {
            continue;
        };
        if !groups.contains_key(owner) || !matches!(method, "cli" | "include") {
            continue;
        }
        let args = &call.arguments.args;
        if !call.arguments.keywords.is_empty()
            || args.is_empty()
            || factory.is_some() && (args.len() != 1 || method != "cli")
        {
            return Err("Select explicit command functions.".into());
        }
        if method == "include" && args.len() == 1 {
            if let Some(child) = name(&args[0]).and_then(|n| groups.remove(n)) {
                let parent = groups
                    .get_mut(owner)
                    .ok_or("Cannot include a group in itself.")?;
                for command in child.commands {
                    parent.add(command);
                }
                continue;
            }
        }
        let group = groups.get_mut(owner).unwrap();
        count += args.len();
        if count > 512 {
            return Err("Inspect up to 512 commands.".into());
        }
        for arg in args {
            let key = name(arg).ok_or("Use a function name for command registration.")?;
            let registration = match factory {
                Some(c) => Registration::Explicit(Box::new(c.clone())),
                None if method == "include" => Registration::Include,
                None => Registration::Plain,
            };
            add(group, call.start(), key, registration);
        }
    }
    if groups.len() != 1 || count == 0 || count > 512 {
        return Err("Expected one console root with 1 to 512 commands.".into());
    }
    let selected = groups.into_values().next().unwrap().commands;
    for command in &selected {
        if !bindings.unique(&command.key) {
            return Err(format!("Ambiguous command binding {}.", command.key));
        }
    }
    Ok(selected)
}

fn read_commands(root: &Path, file: &Path) -> Result<Contract> {
    let path = root.join(file);
    let mut reader = Reader {
        root,
        entry: &path,
        files: BTreeMap::new(),
    };
    reader.load(&path)?;
    let selected = selections(&reader.files[&path])?;
    let mut contract = Contract::default();
    let mut seen = BTreeSet::new();
    for selection in selected {
        let start = selection.start;
        let key = &selection.key;
        let (file, original) = reader.resolve(&path, key)?;
        let mut functions = reader.files[&file].iter().filter_map(|stmt| match stmt {
            Stmt::FunctionDef(f) if f.name.as_str() == original.as_str() => Some(f),
            _ => None,
        });
        let function = functions
            .next()
            .ok_or_else(|| format!("Unresolved command {original}."))?
            .clone();
        if functions.next().is_some() {
            return Err(format!("Ambiguous command {original}."));
        }
        let command = reader.command(&file, &function, selection)?;
        let mut flags =
            BTreeSet::from(["--help", "-h", "--version", "--completion", "--traceback"]);
        for field in command["parameters"].as_array().unwrap() {
            for flag in ["flag", "short", "null", "negative"]
                .iter()
                .filter_map(|key| field[key].as_str())
                .chain(
                    field["aliases"]
                        .as_array()
                        .into_iter()
                        .flatten()
                        .filter_map(Value::as_str),
                )
            {
                if !flags.insert(flag) {
                    return Err(format!("Conflicting command option {flag}."));
                }
            }
        }
        if !seen.insert(command["name"].to_string()) {
            return Err("Duplicate command.".into());
        }
        let label = command["name"].as_str().unwrap();
        contract.labels.entry(start).or_default().push(
            label
                .split_whitespace()
                .last()
                .ok_or("Empty command name.")?
                .to_owned(),
        );
        if command["result"] == "status" {
            let hint = function.returns.as_deref().and_then(|expr| match expr {
                Expr::NoneLiteral(_) => Some("None"),
                Expr::Subscript(s) => name(&s.value),
                Expr::BinOp(b) if b.op == ruff_python_ast::Operator::BitOr => Some("union"),
                _ => name(expr).or_else(|| text(expr).ok()),
            });
            if let Some(
                kind @ ("int" | "str" | "float" | "bytes" | "None" | "Path" | "list" | "dict"
                | "tuple" | "set" | "Optional" | "Union" | "union"),
            ) = hint
            {
                let owner = command["result_source"].as_str().unwrap();
                contract.errors.push((
                    TextRange::at(start, TextSize::from(1)),
                    format!(
                        "Command {label} returns {kind}, but status from {owner} requires bool."
                    ),
                ));
            }
        }
        contract.commands.push(command);
    }
    Ok(contract)
}
