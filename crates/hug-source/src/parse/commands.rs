//! Read a literal console composition without loading the Python application.
//! Only follow explicit local imports. Never guess a dynamic binding.
use super::{bindings::Names, surfaces};
use crate::source;
use ruff_python_ast::{Expr, ExprCall, Stmt, StmtFunctionDef};
use ruff_text_size::{Ranged, TextSize};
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
                let Some(module) = &import.module else {
                    continue;
                };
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
                base.extend(module.split('.'));
                found = Some((base.with_extension("py"), alias.name.to_string()));
            }
        }
        Ok(found)
    }

    fn field(&mut self, path: &Path, annotation: &Expr) -> Result<Value> {
        if let Some(key) = name(annotation) {
            if matches!(key, "str" | "bool" | "float" | "int" | "Path") {
                return Ok(json!({"type":key,"nullable":false}));
            }
            if !Names::module_bindings(&self.files[path]).unique(key) {
                return Err(format!("Ambiguous annotation {key}."));
            }
            let (file, original) = self
                .imported(path, key)?
                .unwrap_or_else(|| (path.to_owned(), key.to_string()));
            self.load(&file)?;
            if !Names::module_bindings(&self.files[&file]).unique(&original) {
                return Err(format!("Ambiguous annotation {key}."));
            }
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
        let cli = match &selection.registration {
            Registration::Include => {
                let mut declarations = function
                    .decorator_list
                    .iter()
                    .filter_map(|d| d.expression.as_call_expr())
                    .filter(|c| member(c, "cli") == Some("hug"));
                let first = declarations.next();
                if first.is_none() || declarations.next().is_some() {
                    return Err(format!("Expected one @hug.cli on {}.", function.name));
                }
                first
            }
            Registration::Plain => None,
            Registration::Explicit(call) => Some(call.as_ref()),
        };
        if let Some(cli) = cli {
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
        }
        let command = cli
            .and_then(|c| c.arguments.find_argument_value("name", 0))
            .map(text)
            .transpose()?
            .unwrap_or(function.name.as_str());
        let keyword = |key| cli.and_then(|c| c.arguments.find_keyword(key));
        let explicit = keyword("result").map(|k| policy(&k.value)).transpose()?;
        let output = keyword("output").map(|k| text(&k.value)).transpose()?;
        let (result, source) = match (explicit, output, selection.policy.as_ref()) {
            (Some(value), None, _) => (value, "command"),
            (None, Some("json"), _) => ("data", "output"),
            (None, None, Some((value, owner))) => (value.as_str(), owner.as_str()),
            (None, None, None) => ("data", "default"),
            _ => return Err("Choose one literal result policy or JSON output.".into()),
        };
        let mut defaults = BTreeMap::new();
        if let Some(arg) = keyword("defaults") {
            let Expr::Dict(dict) = &arg.value else {
                return Err("Use literal CLI defaults.".into());
            };
            for pair in &dict.items {
                let key = text(pair.key.as_ref().ok_or("Expected a literal default key.")?)?;
                defaults.insert(key, default_value(&pair.value));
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
            let default = defaults
                .remove(key)
                .or_else(|| param.default().map(default_value));
            if let Some(v) = default {
                field["default"] = v;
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
    match expr {
        Expr::BooleanLiteral(b) => json!(b.value),
        Expr::NoneLiteral(_) => Value::Null,
        _ => json!({"hidden":true}),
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
    let entries = read_commands(root, file)?;
    Ok(json!({"commands":entries.into_iter().map(|(_,value)|value).collect::<Vec<_>>()}))
}

/// Disk checks can reuse resolved names, without weakening isolated editor checks.
pub(crate) fn claims(file: &Path) -> Option<BTreeMap<TextSize, Vec<String>>> {
    let path = file.canonicalize().ok()?;
    let mut claims = BTreeMap::<_, Vec<_>>::new();
    for (start, entry) in read_commands(path.parent()?, &path).ok()? {
        claims.entry(start).or_default().push(
            entry["name"]
                .as_str()?
                .split_whitespace()
                .last()?
                .to_owned(),
        );
    }
    Some(claims)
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

fn read_commands(root: &Path, file: &Path) -> Result<Vec<(TextSize, Value)>> {
    let mut reader = Reader {
        root,
        files: BTreeMap::new(),
    };
    let path = root.join(file);
    reader.load(&path)?;
    let selected = selections(&reader.files[&path])?;
    let mut commands = Vec::new();
    let mut seen = BTreeSet::new();
    for selection in selected {
        let start = selection.start;
        let key = &selection.key;
        let (file, original) = reader
            .imported(&path, key)?
            .unwrap_or_else(|| (path.clone(), key.clone()));
        reader.load(&file)?;
        let mut names = None;
        if matches!(selection.registration, Registration::Include)
            && surfaces::hug_import(&reader.files[&file], &mut names, false).is_none()
            || !Names::module_bindings(&reader.files[&file]).unique(&original)
        {
            return Err(format!("Unresolved command declaration for {original}."));
        }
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
        commands.push((start, command));
    }
    Ok(commands)
}
