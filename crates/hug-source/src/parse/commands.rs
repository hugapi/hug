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

    fn command(&mut self, path: &Path, function: &StmtFunctionDef) -> Result<Value> {
        let cli = function
            .decorator_list
            .iter()
            .filter_map(|d| d.expression.as_call_expr())
            .filter(|c| member(c, "cli") == Some("hug"))
            .collect::<Vec<_>>();
        let [cli] = cli.as_slice() else {
            return Err(format!("Expected one @hug.cli on {}.", function.name));
        };
        if cli.arguments.args.len() > 1
            || cli
                .arguments
                .keywords
                .iter()
                .any(|k| !matches!(k.arg.as_deref(), Some("result" | "defaults" | "name")))
        {
            return Err("Inspect literal name, defaults and result policies only.".into());
        }
        let command = cli
            .arguments
            .find_argument_value("name", 0)
            .map(text)
            .transpose()?
            .unwrap_or(function.name.as_str());
        let result = cli
            .arguments
            .find_keyword("result")
            .map(|k| text(&k.value))
            .transpose()?;
        if !matches!(result, None | Some("status" | "silent")) {
            return Err("Unknown command result policy.".into());
        }
        let mut defaults = BTreeMap::new();
        if let Some(arg) = cli.arguments.find_keyword("defaults") {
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
        Ok(json!({"name":command,"result":result,"parameters":fields}))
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
        claims
            .entry(start)
            .or_default()
            .push(entry["name"].as_str()?.to_owned());
    }
    Some(claims)
}

fn read_commands(root: &Path, file: &Path) -> Result<Vec<(TextSize, Value)>> {
    let mut reader = Reader {
        root,
        files: BTreeMap::new(),
    };
    let path = root.join(file);
    reader.load(&path)?;
    let mut bindings = None;
    let body = &reader.files[&path];
    surfaces::hug_import(body, &mut bindings, false)
        .ok_or("Expected an unambiguous import hug.")?;
    let bindings = Names::module_bindings(body);
    let mut groups = BTreeSet::new();
    let mut selected = Vec::new();
    for stmt in &reader.files[&path] {
        match stmt {
            Stmt::Assign(a)
                if a.targets.len() == 1
                    && a.value.as_call_expr().and_then(|c| member(c, "Group")) == Some("hug") =>
            {
                if let Some(call) = a.value.as_call_expr() {
                    if !call.arguments.args.is_empty()
                        || call.arguments.find_keyword("name").is_some()
                    {
                        return Err("Select an unnamed console root.".into());
                    }
                }
                if let Some(owner) = surfaces::group_name(stmt, &bindings) {
                    groups.insert(owner);
                }
            }
            Stmt::Expr(e) => {
                let Some(call) = e.value.as_call_expr() else {
                    continue;
                };
                if member(call, "include").is_some_and(|owner| groups.contains(owner)) {
                    if !call.arguments.keywords.is_empty() {
                        return Err("Use an explicit list of command functions.".into());
                    }
                    if selected.len() + call.arguments.args.len() > 512 {
                        return Err("Inspect up to 512 commands.".into());
                    }
                    for arg in &call.arguments.args {
                        selected.push((
                            call.start(),
                            name(arg)
                                .ok_or("Use a function name in include().")?
                                .to_owned(),
                        ));
                    }
                }
            }
            _ => {}
        }
    }
    if groups.len() != 1 || selected.is_empty() {
        return Err("Expected one hug.Group and explicit command includes.".into());
    }
    if body.iter().any(|stmt| match stmt {
        Stmt::FunctionDef(f) => f.decorator_list.iter().any(|d| {
            d.expression
                .as_call_expr()
                .and_then(|c| member(c, "cli"))
                .is_some_and(|owner| groups.contains(owner))
        }),
        Stmt::Expr(e) => e
            .value
            .as_call_expr()
            .and_then(|outer| outer.func.as_call_expr())
            .and_then(|c| member(c, "cli"))
            .is_some_and(|owner| groups.contains(owner)),
        _ => false,
    }) {
        return Err("Mixed registration styles require live inspection.".into());
    }
    let mut commands = Vec::new();
    let mut seen = BTreeSet::new();
    for (_, key) in &selected {
        if !bindings.unique(key) {
            return Err(format!("Ambiguous command binding {key}."));
        }
    }
    for (start, key) in selected {
        let (file, original) = reader.imported(&path, &key)?.unwrap_or((path.clone(), key));
        reader.load(&file)?;
        let mut names = None;
        if surfaces::hug_import(&reader.files[&file], &mut names, false).is_none()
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
        let command = reader.command(&file, &function)?;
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
