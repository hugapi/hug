//! Read a literal console composition without loading the Python application.
//! Only follow explicit local imports. Never guess a dynamic binding.
mod docs;
mod standalone;
use super::{bindings::Names, surfaces};
use crate::{
    examples::{literal, ExampleValue},
    source,
};
use docs::Prose;
use hug_core::Bounds;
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
    view: View,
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

    fn field(&mut self, path: &Path, annotation: &Expr) -> Result<(Value, Option<Bounds>)> {
        if let Some(field) = stream_field(annotation, &self.files[path]) {
            return Ok((field, None));
        }
        if let Some(key) = name(annotation) {
            if matches!(key, "str" | "bool" | "float" | "int" | "Path") {
                return Ok((json!({"type":key,"nullable":false}), None));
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
        parent: Option<&Prose>,
    ) -> Result<Value> {
        let Inputs { mut markers } = input_decorators(function, &self.files[path])?;
        let mut public_choices: BTreeSet<String> = match &selection.registration {
            Registration::Script { public_choices, .. } => public_choices.iter().cloned().collect(),
            _ => BTreeSet::new(),
        };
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
                    !markers
                        .values()
                        .map(|(_, start)| *start)
                        .any(|start| start == d.expression.start())
                        && d.expression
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
        let (script_markup, script_positional_collections) = match &selection.registration {
            Registration::Script {
                markup,
                positional_collections,
                ..
            } => (*markup, *positional_collections),
            _ => (None, false),
        };
        if matches!(selection.registration, Registration::Script { .. })
            && (script_markup.is_some() || original.is_none())
            && function.decorator_list.iter().any(|decorator| {
                !original
                    .into_iter()
                    .map(Ranged::start)
                    .chain(markers.values().map(|(_, start)| *start))
                    .any(|start| start == decorator.expression.start())
            })
        {
            return Err("Use a plain function or literal CLI decorators for a script.".into());
        }
        let registration = match &selection.registration {
            Registration::Explicit(call) => Some(call.as_ref()),
            _ => None,
        };
        let mut command = function.name.as_str();
        let mut help_option = true;
        let mut defaults = BTreeMap::new();
        let (mut result, mut source) = selection
            .policy
            .as_ref()
            .map(|(value, owner)| (value.as_str(), owner.as_str()))
            .unwrap_or(("data", "default"));
        let mut prose = parent.map(|group| group.command(super::documentation(&function.body)));
        for cli in [original, registration].into_iter().flatten() {
            if cli.arguments.args.len() > 1
                || cli.arguments.keywords.iter().any(|k| {
                    !matches!(
                        k.arg.as_deref(),
                        Some("result" | "defaults" | "name" | "output" | "help_option")
                    ) && !(parent.is_some()
                        && matches!(
                            k.arg.as_deref(),
                            Some("help" | "epilog" | "hidden" | "markup")
                        ))
                })
            {
                return Err(
                    "Inspect literal name, defaults, output and result policies only.".into(),
                );
            }
            if let Some(doc) = &mut prose {
                doc.read(cli, "help")?;
            }
            if let Some(n) = cli.arguments.find_argument_value("name", 0) {
                command = text(n)?;
            }
            let keyword = |key| cli.arguments.find_keyword(key);
            if let Some(setting) = keyword("help_option") {
                let Expr::BooleanLiteral(flag) = &setting.value else {
                    return Err("Use a literal boolean help_option setting.".into());
                };
                help_option &= flag.value;
            }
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
        let mut explicit_switches = 0;
        let mut variadic_positional = false;
        for param in function.parameters.iter_non_variadic_params() {
            let key = param.name().as_str();
            if key.starts_with('_') {
                continue;
            }
            let annotation = param
                .parameter
                .annotation()
                .ok_or("Annotate each command parameter.");
            let decorator = markers.remove(key);
            let public_choice = public_choices.remove(key);
            let mut rule = None;
            let mut field = if self.view == View::Launcher
                && annotation.is_err()
                && decorator.is_none()
            {
                // Infer only the switch shape of a literal scalar default.
                // A factory, arbitrary expression or untyped required argument
                // cannot establish a safe public option for the launcher.
                let ty = param
                    .default()
                    .and_then(super::literal)
                    .ok_or("Use a scalar default or annotate the command parameter.")?;
                json!({"type":ty,"nullable":false})
            } else if let Some((Input::Marker(kind, call), _)) = decorator {
                let annotation = annotation?;
                let body = &self.files[path];
                let (annotation, shared) = match annotation {
                    Expr::Subscript(sub)
                        if name(&sub.value) == Some("Annotated")
                            && imported(body, "typing", "Annotated") =>
                    {
                        match sub.slice.as_tuple_expr().map(|t| t.elts.as_slice()) {
                            Some([base, Expr::StringLiteral(s)]) => {
                                (base, super::prose::clean(s.value.to_str()))
                            }
                            _ => (annotation, None),
                        }
                    }
                    _ => (annotation, None),
                };
                // Do not silently replace an Annotated alias with decorator metadata.
                if name(annotation).is_some_and(|label| {
                    !direct_type(label, body) && stream_field(annotation, body).is_none()
                }) || matches!(annotation,Expr::Subscript(sub) if name(&sub.value)==Some("Annotated"))
                {
                    return Err(format!("{key}: use one command marker on a direct type."));
                }
                let (mut field, bounds) = if kind == "count" {
                    if name(annotation) != Some("int")
                        || !Names::module_bindings(body).unbound("int")
                    {
                        return Err(format!("{key}: use count on a plain int."));
                    }
                    let (field, bounds) = counter(call.ok_or("Supply a count declaration.")?)?;
                    (field, Some(bounds))
                } else if kind == "prompts" {
                    let args = &call.ok_or("Supply prompt labels.")?.arguments;
                    let (mut field, bounds) = marked_field(annotation, body, None, false, true)?;
                    let label = if let Some(label) = args.args.get(1) {
                        for kw in &args.keywords {
                            let Some(setting @ ("hide_input" | "confirmation")) = kw.arg.as_deref()
                            else {
                                return Err("Use only hide_input or confirmation.".into());
                            };
                            let Expr::BooleanLiteral(flag) = &kw.value else {
                                return Err("Use literal booleans for prompt settings.".into());
                            };
                            field[setting] = json!(flag.value);
                        }
                        text(label)?
                    } else {
                        text(
                            &args
                                .find_keyword(key)
                                .ok_or("Supply a prompt label.")?
                                .value,
                        )?
                    };
                    if label.trim().is_empty() || !crate::printable(label) {
                        return Err(format!("{key}: use a printable, single-line prompt label."));
                    }
                    if super::hide_default(key) && field["hide_input"] != true {
                        return Err(format!("{key}: use hide_input=True for sensitive input."));
                    }
                    field["prompt"] = json!(label);
                    (field, bounds)
                } else {
                    marked_field(annotation, body, call, kind != "option", true)?
                };
                if let Some(text) = shared.filter(|_| field.get("help").is_none()) {
                    field["shared_help"] = json!(text);
                }
                rule = bounds;
                field
            } else if let Some((Input::Parser, _)) = decorator {
                if defaults.contains_key(key) {
                    return Err(format!("{key}: declare the typed default in Python."));
                }
                // Positionality follows the Python signature below.
                let (base, nullable) = optional_base(annotation?);
                let ty = name(base)
                    .filter(|label| direct_type(label, &self.files[path]))
                    .ok_or("Annotate a parser with its direct result type.")?;
                json!({"type":ty,"nullable":nullable,"parser":true})
            } else if public_choice
                && decorator.is_none()
                && !matches!(annotation?,Expr::Subscript(s) if name(&s.value)==Some("Annotated"))
            {
                // A disclosure declaration must preserve normal parameter binding.
                let base = annotation?;
                let kind = match base {
                    Expr::Subscript(s) => name(&s.value),
                    _ => name(base),
                }
                .ok_or("Use a direct choice annotation.")?;
                let mut field = json!({"type":kind, "nullable":false});
                if !script_positional_collections
                    && (matches!(kind, "list" | "set" | "frozenset") || variable_tuple(base))
                {
                    field["positional"] = json!(false);
                }
                field
            } else if script_positional_collections
                && decorator.is_none()
                && !matches!(annotation?,Expr::Subscript(s) if name(&s.value)==Some("Annotated"))
                && !function
                    .parameters
                    .kwonlyargs
                    .iter()
                    .any(|p| p.name().as_str() == key)
                && param.default().is_none()
                && positional_collection_kind(annotation?, &self.files[path]).is_some()
            {
                let kind = positional_collection_kind(annotation?, &self.files[path]).unwrap();
                json!({"type":kind, "nullable":false})
            } else {
                let (field, bounds) = self.field(path, annotation?)?;
                rule = bounds;
                field
            };
            if public_choice {
                if !has_choice(annotation?, &self.files[path]) {
                    return Err(format!(
                        "{key}: public_choices needs an Enum or Literal choice."
                    ));
                }
                if field["show_in_errors"] == true {
                    return Err(format!("{key}: specify show_in_errors only once."));
                }
                field["show_in_errors"] = json!(true);
            }
            if let Some(text) = field.as_object_mut().unwrap().remove("shared_help") {
                if !super::hide_default(key)
                    && field["hidden"] != true
                    && field["hide_input"] != true
                {
                    field["help"] = text;
                }
            }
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
            if field["default_factory"] == true && field.get("default").is_some() {
                return Err(format!("{key}: choose a factory or a default."));
            }
            if field.get("file_mode").is_some() && field.get("default").is_some() {
                return Err(format!("{key}: file streams require explicit input."));
            }
            if let Some((Input::Bounds(expr), _)) = decorator {
                let scalar = bound_scalar(annotation?, &self.files[path])?;
                rule = Some(read_bounds(scalar, expr)?);
            }
            if let Some(rule) = rule {
                if let Some(default) = field.get("default") {
                    if !rule.accepts(default)
                        || (rule.scalar == "float"
                            && default
                                .as_i64()
                                .is_some_and(|n| n as f64 as i128 != i128::from(n)))
                    {
                        return Err(format!(
                            "{key}: choose a numeric default within its bounds."
                        ));
                    }
                }
                // An inclusive clamp still validates the Python default. For
                // supplied inputs it adjusts the value instead of rejecting it.
                if field.get("clamp").is_none() {
                    field["bounds"] = json!(rule);
                }
            }
            if let Some(pair) = field.get("clamp") {
                let int = field["type"] == "int";
                if (!int && field["type"] != "float") || field["count"] == true {
                    return Err("Use clamp on a plain numeric parameter.".into());
                }
                if int && (0..2usize).any(|i| !pair[i].is_null() && !pair[i].is_i64()) {
                    return Err("Use integer clamp limits for an integer.".into());
                }
                let reversed = if int {
                    pair[0]
                        .as_i64()
                        .zip(pair[1].as_i64())
                        .is_some_and(|(a, b)| a > b)
                } else {
                    pair[0]
                        .as_f64()
                        .zip(pair[1].as_f64())
                        .is_some_and(|(a, b)| a > b)
                };
                if reversed {
                    return Err("Put clamp limits in increasing order.".into());
                }
            }
            if let Some(count) = field.get("count") {
                if !count.is_boolean()
                    || (count == true
                        && (field["type"] != "int"
                            || field["nullable"] == true
                            || field["positional"] == true))
                {
                    return Err("Use count=True on a non-nullable integer option.".into());
                }
            }
            // Only marked options have positional=false before signature inference.
            // Check the default before redaction, without exposing it in the report.
            if field["positional"] == false
                && field["type"] == "bool"
                && field["nullable"] == false
                && field["default"].is_boolean()
                && field["prompt"].is_null()
                && field["parser"] != true
                && field["count"] != true
            {
                explicit_switches += 1;
            }
            if field.get("default").is_some()
                && (super::hide_default(key) || field["hide_input"] == true)
            {
                field["default"] = json!({"hidden":true});
            }
            let keyword = function
                .parameters
                .kwonlyargs
                .iter()
                .any(|p| p.name().as_str() == key);
            let before_slash = function
                .parameters
                .posonlyargs
                .iter()
                .any(|p| p.name().as_str() == key);
            if field["positional"] == true && keyword {
                return Err(format!(
                    "{key}: a keyword-only parameter cannot be a CLI argument."
                ));
            }
            if field.get("positional").is_none() {
                field["positional"] =
                    json!(before_slash || (field.get("default").is_none() && !keyword));
            }
            if field["positional"] == true && annotation.is_ok_and(is_variadic_collection) {
                if variadic_positional {
                    return Err(
                        "Only required scalars or fixed tuples may follow a variadic argument."
                            .into(),
                    );
                }
                variadic_positional = true;
            }
            if field["positional"] != true {
                let flag = key.replace('_', "-");
                let only_negative = negative_only(&field)?;
                if let Some(names) = field
                    .get("names")
                    .and_then(Value::as_array)
                    .filter(|names| !names.is_empty())
                {
                    if field.get("short").is_some() || field.get("aliases").is_some() {
                        return Err(format!("{key}: use names or short and aliases."));
                    }
                    let primary = names
                        .iter()
                        .find(|n| n.as_str().is_some_and(|s| s.starts_with("--")))
                        .unwrap_or(&names[0])
                        .clone();
                    field["aliases"] = json!(names
                        .iter()
                        .filter(|name| **name != primary)
                        .collect::<Vec<_>>());
                    field["flag"] = primary;
                } else if !only_negative {
                    field["flag"] = json!(format!("--{flag}"));
                }
                if field["nullable"] == true {
                    field["null"] = json!(format!("--null-{flag}"));
                }
                if field.get("negative").is_some_and(|v| !v.is_null())
                    && (field["type"] != "bool" || field.get("default").is_none())
                {
                    return Err(format!(
                        "{key}: negative requires an optional boolean flag."
                    ));
                }
                // A prompt also makes a required bool a switch, without supplying a default.
                if field["type"] == "bool"
                    && (field.get("default").is_some()
                        || field["prompt"]
                            .as_str()
                            .is_some_and(|text| !text.is_empty()))
                {
                    split_negative(&mut field)?;
                    if !only_negative
                        && field["negative"].is_null()
                        && field["names"].as_array().is_none_or(Vec::is_empty)
                    {
                        field["negative"] = json!(format!("--no-{flag}"));
                    } else if field["negative"] == false {
                        field.as_object_mut().unwrap().remove("negative");
                    }
                }
            }
            if field["passthrough"] == true
                && (["default", "env", "parser", "default_factory", "formats"]
                    .iter()
                    .any(|key| field.get(*key).is_some())
                    || ["path", "exists", "resolve", "readable", "writable"]
                        .iter()
                        .any(|key| field[*key] == true || field[*key].is_string())
                    || function
                        .parameters
                        .kwonlyargs
                        .iter()
                        .any(|p| p.name().as_str() == key))
            {
                return Err(format!(
                    "{key}: use a plain positional list[str] without defaults for passthrough."
                ));
            }
            if field["on_suggest"] == true
                && (!public_input(&field)
                    || !field["env"].is_null()
                    || !field["prompt"].is_null()
                    || field["trace_suggestions"] == true
                    || field["suggest"].as_array().is_none_or(Vec::is_empty))
            {
                return Err(format!("{key}: on_suggest needs public suggestions without prompts, environment sources or tracing."));
            }
            if field["suggest_files"] == true && !public_input(&field) {
                return Err(format!(
                    "{key}: suggest_files needs a public free-text argument."
                ));
            }
            if field["show_in_errors"] == true
                && (!public_input(&field)
                    || !field["env"].is_null()
                    || !field["prompt"].is_null()
                    || field["default_factory"] == true
                    || (matches!(field["type"].as_str(), Some("Path" | "str"))
                        && field.get("default").is_some()))
            {
                return Err(format!(
                    "{key}: show_in_errors needs a public input without fallbacks."
                ));
            }
            fields.push(field);
        }
        // Resolve references after binding every flag. Only argv order matters.
        for target in &fields {
            if let Some(source) = target["suggest_stem"].as_str() {
                validate_stem(&fields, target, source)?;
            }
        }
        if fields.len() != 1 + explicit_switches
            && fields.iter().any(|field| field["passthrough"] == true)
        {
            return Err(
                "Use passthrough alone or with explicit defaulted boolean switches.".into(),
            );
        }
        if let Some(key) = markers.keys().next() {
            return Err(format!("Unknown CLI parameter {key}."));
        }
        if let Some(key) = public_choices.iter().next() {
            return Err(format!("Unknown CLI parameter {key}."));
        }
        if !defaults.is_empty() {
            return Err("Unknown CLI default.".into());
        }
        let mut report = json!({"name":format!("{}{command}",selection.prefix),"result":result,"result_source":source,"parameters":fields});
        if !help_option {
            report["help_option"] = json!(false);
        }
        if let Some(mut prose) = prose {
            result_prose(&self.files[path], function, &mut report);
            if let Some(markup) = script_markup {
                prose.script_markup(markup)?;
            }
            prose.describe(&mut report)?;
        }
        Ok(report)
    }
}

fn public_input(field: &Value) -> bool {
    field["hidden"] != true
        && field["hide_input"] != true
        && field["show_choices"] != false
        && field["parser"] != true
        && field["confirmation"] != true
        && ["name", "flag", "short", "aliases", "env"]
            .iter()
            .flat_map(|key| {
                let value = &field[key];
                value
                    .as_array()
                    .map_or(std::slice::from_ref(value), Vec::as_slice)
            })
            .filter_map(Value::as_str)
            .all(|name| !super::hide_default(&name.replace(['-', '.'], "_")))
}

fn validate_stem(fields: &[Value], target: &Value, source: &str) -> Result<()> {
    let public = |field: &Value| field["positional"] == false && public_input(field);
    if !public(target)
        || target["type"] != "str"
        || target["path"] == true
        || target["path"].is_string()
        || target["format"].is_string()
        || target["suggest"].as_array().is_some_and(|v| !v.is_empty())
    {
        return Err("Use suggest_stem on a public text option without other suggestions.".into());
    }
    if !fields.iter().any(|field| {
        field["name"] == source
            && public(field)
            && field["path"] != "directory"
            && (field["file_mode"].is_string()
                || field["type"] == "Path"
                || (field["type"] == "str" && (field["path"] == true || field["path"] == "file")))
    }) {
        return Err("Use a public file or path option as the suggest_stem source.".into());
    }
    Ok(())
}

fn field_flags(field: &Value) -> impl Iterator<Item = &str> {
    ["flag", "short", "null", "negative", "negative_short"]
        .iter()
        .filter_map(|key| field[key].as_str())
        .chain(
            field["aliases"]
                .as_array()
                .into_iter()
                .flatten()
                .filter_map(Value::as_str),
        )
}

/// The binder keeps canonical names even for positional inputs and renamed
/// switches. Reserve only hidden spellings here. Visible ones are checked
/// separately, so an exact alias may retain its original polarity.
fn hidden_bindings(fields: &[Value]) -> BTreeSet<String> {
    let mut hidden = BTreeSet::new();
    for field in fields {
        let name = field["name"].as_str().unwrap().replace('_', "-");
        let flag = format!("--{name}");
        if field["flag"] != flag
            && !field["names"]
                .as_array()
                .is_some_and(|names| names.iter().any(|n| n == &flag))
        {
            hidden.insert(flag);
        }
        if field["nullable"] == true && field["null"].is_null() {
            hidden.insert(format!("--null-{name}"));
        }
        if field["type"] == "bool"
            && (field.get("default").is_some() || field["prompt"].is_string())
        {
            let inverse = format!("--no-{name}");
            if field["negative"] != inverse {
                hidden.insert(inverse);
            }
        }
    }
    hidden
}

fn negative_only(field: &Value) -> Result<bool> {
    if field["positive"] != false {
        return Ok(false);
    }
    if field["type"] != "bool"
        || field["nullable"] == true
        || field.get("default").is_none()
        || !(field["negative"].is_string() || field["negative"].is_array())
        || field["names"]
            .as_array()
            .is_some_and(|names| !names.is_empty())
        || field.get("short").is_some()
        || field["aliases"]
            .as_array()
            .is_some_and(|aliases| !aliases.is_empty())
    {
        return Err(
            "Use positive=False on a defaulted boolean with only explicit negative flags.".into(),
        );
    }
    Ok(true)
}

/// Expose the two spellings separately so conflict checks see both.
fn split_negative(field: &mut Value) -> Result<()> {
    if field["negative"].is_array() {
        let pair = field["negative"].take();
        let names = pair.as_array().unwrap();
        if names.len() != 2 {
            return Err("Use one long and one short negative flag.".into());
        }
        for name in names {
            let key = if name.as_str().is_some_and(|s| s.starts_with("--")) {
                "negative"
            } else {
                "negative_short"
            };
            if !field[key].is_null() {
                return Err("Use one long and one short negative flag.".into());
            }
            field[key] = name.clone();
        }
    } else if field["negative"]
        .as_str()
        .is_some_and(|s| s.starts_with('-') && !s.starts_with("--"))
    {
        field["negative_short"] = field["negative"].take();
    }
    Ok(())
}

// Keep path and text defaults private, just like live command help.
fn default_value(expr: &Expr) -> Value {
    match literal(expr) {
        Ok(ExampleValue::Text(_)) | Err(_) => json!({"hidden":true}),
        Ok(value) => json!(value),
    }
}

// Only describe an unambiguous Hug stream declaration. Never follow a
// command's path or attempt to open a file to determine its type.
fn stream_field(annotation: &Expr, body: &[Stmt]) -> Option<Value> {
    let (key, qualified) = match annotation {
        Expr::Attribute(attr) if name(&attr.value) == Some("hug") => (attr.attr.as_str(), true),
        Expr::Name(n) => (n.id.as_str(), false),
        _ => return None,
    };
    let mode = match key {
        "TextInput" => "r",
        "BinaryInput" => "rb",
        "TextOutput" => "w",
        "BinaryOutput" => "wb",
        "TextAppend" => "a",
        "TextExclusive" => "x",
        _ => return None,
    };
    if qualified {
        surfaces::hug_import(body, &mut None, false)?;
    } else if !Names::collect(body).unique(key)
        || !body.iter().any(|stmt| {
            matches!(stmt, Stmt::ImportFrom(import) if import.level == 0
            && import.module.as_deref() == Some("hug")
            && import.names.iter().any(|n| n.name.as_str() == key && n.asname.is_none()))
        })
    {
        return None;
    }
    Some(json!({"type":key,"nullable":false,"path":true,"file_mode":mode}))
}

fn imported(body: &[Stmt], module: &str, key: &str) -> bool {
    Names::collect(body).unique(key)
        && body.iter().any(|stmt| {
            matches!(stmt,Stmt::ImportFrom(import) if import.level == 0
            && import.module.as_deref()==Some(module)
            && import.names.iter().any(|n| n.name.as_str()==key && n.asname.is_none()))
        })
}

fn direct_type(label: &str, body: &[Stmt]) -> bool {
    matches!(label, "str" | "int" | "float" | "bool" | "Path")
        || body
            .iter()
            .any(|stmt| matches!(stmt, Stmt::ClassDef(c) if c.name.as_str() == label))
}

fn numeric_pair(expr: &Expr, setting: &str) -> Result<[ExampleValue; 2]> {
    let Expr::Tuple(pair) = expr else {
        return Err(format!("Use {setting}=(lower, upper)."));
    };
    let [low, high] = pair.elts.as_slice() else {
        return Err(format!("Use two limits for {setting}."));
    };
    let number = |expr: &Expr| match literal(expr) {
        Ok(v @ (ExampleValue::Int(_) | ExampleValue::Float(_) | ExampleValue::Null)) => Ok(v),
        _ => Err(format!("Use numeric limits or None for {setting}.")),
    };
    let pair = [number(low)?, number(high)?];
    if matches!(pair, [ExampleValue::Null, ExampleValue::Null]) {
        return Err(format!("Specify at least one {setting} limit."));
    }
    Ok(pair)
}

fn counter(call: &ExprCall) -> Result<(Value, Bounds)> {
    let args = &call.arguments;
    let mut field = json!({"type":"int","nullable":false,"count":true,"positional":false});
    let mut limits = BTreeMap::from([("ge".to_owned(), 0.into())]);
    if args.args.len() > 2 || (args.args.len() == 2 && args.find_keyword("short").is_some()) {
        return Err("Use count(name, short) or count(short).".into());
    }
    let mut short = args
        .find_argument_value("short", 1)
        .filter(|v| !matches!(v, Expr::NoneLiteral(_)));
    if let Some(flag) = args
        .find_argument_value("name", 0)
        .filter(|v| text(v).is_ok_and(|s| s.starts_with('-')))
    {
        if short.replace(flag).is_some() {
            return Err("Supply the short flag only once.".into());
        }
    }
    for kw in &args.keywords {
        let key = kw.arg.as_deref().ok_or("Use named count settings.")?;
        match key {
            "name" | "short" => (),
            "maximum" if matches!(kw.value, Expr::NoneLiteral(_)) => (),
            "minimum" | "maximum" => {
                let Ok(ExampleValue::Int(n)) = literal(&kw.value) else {
                    return Err("Use literal integer count limits.".into());
                };
                if n < 0 {
                    return Err("Use nonnegative count limits.".into());
                }
                let bound = if key == "minimum" { "ge" } else { "le" };
                limits.insert(bound.to_owned(), n.into());
            }
            "help" => field[key] = json!(text(&kw.value)?),
            "env"
                if matches!(
                    kw.value,
                    Expr::StringLiteral(_) | Expr::Tuple(_) | Expr::NoneLiteral(_)
                ) =>
            {
                field[key] = value(&kw.value)?
            }
            _ => return Err(format!("Unsupported count setting {key}.")),
        }
    }
    if let Some(expr) = short {
        let flag = text(expr)?;
        if flag.len() != 2 || !valid_flag(flag) {
            return Err("Use a short flag such as -v.".into());
        }
        field["short"] = json!(flag);
    }
    Ok((field, Bounds::new("int", limits)?))
}

fn bound_scalar<'a>(base: &'a Expr, body: &[Stmt]) -> Result<&'a str> {
    name(base)
        .filter(|ty| matches!(*ty, "int" | "float") && Names::module_bindings(body).unbound(ty))
        .ok_or_else(|| "Use bounds on a plain int or float.".into())
}

fn read_bounds(scalar: &str, expr: &Expr) -> Result<Bounds> {
    let mut limits = BTreeMap::new();
    for (key, value) in ["ge", "le"].into_iter().zip(numeric_pair(expr, "bounds")?) {
        if let Value::Number(n) = json!(value) {
            limits.insert(key.to_owned(), n);
        }
    }
    Bounds::new(scalar, limits).map_err(str::to_owned)
}

#[derive(Clone, Copy)]
enum Input<'a> {
    Marker(&'a str, Option<&'a ExprCall>),
    Bounds(&'a Expr),
    Parser,
}

#[derive(Default)]
struct Inputs<'a> {
    markers: BTreeMap<&'a str, (Input<'a>, TextSize)>,
}

/// Read only direct Hug declarations, without evaluating a decorator or its arguments.
fn input_decorators<'a>(function: &'a StmtFunctionDef, body: &[Stmt]) -> Result<Inputs<'a>> {
    let mut inputs = Inputs::default();
    let mut add = |key: &'a str, input: Input<'a>, start: TextSize| -> Result<()> {
        if key.starts_with('_') || key.is_empty() {
            return Err("Use a public CLI parameter name.".into());
        }
        if inputs.markers.insert(key, (input, start)).is_some() {
            return Err(format!("{key}: declare only one CLI input marker."));
        }
        Ok(())
    };
    let single = || {
        let mut params = function.parameters.iter_non_variadic_params();
        match (params.next(), params.next()) {
            (Some(param), None) => Ok(param.name().as_str()),
            _ => Err("Specify the CLI parameter name.".to_owned()),
        }
    };
    for decorator in &function.decorator_list {
        let expr = &decorator.expression;
        let start = expr.start();
        let call = expr.as_call_expr();
        let target = call.map_or(expr, |c| &c.func);
        let (kind, qualified) = match target {
            Expr::Attribute(attr) if name(&attr.value) == Some("hug") => (attr.attr.as_str(), true),
            Expr::Name(id) => (id.id.as_str(), false),
            _ => continue,
        };
        match kind {
            "option" | "argument" => {}
            "bounds" | "count" | "parse" | "prompts" if call.is_some() => {}
            _ => continue,
        }
        if qualified {
            surfaces::hug_import(body, &mut None, false)
                .ok_or("Expected an unambiguous import hug.")?;
        } else if !imported(body, "hug", kind) {
            return Err(format!("Expected an unambiguous import of hug.{kind}."));
        }
        let Some(call) = call else {
            add(single()?, Input::Marker(kind, None), start)?;
            continue;
        };
        let positional = kind == "argument";
        let args = &call.arguments;
        if positional && args.args.len() > 1 {
            return Err("Use keyword arguments for positional input settings.".into());
        }
        if args.args.iter().any(|a| matches!(a, Expr::Starred(_))) {
            return Err("Use literal command metadata.".into());
        }
        if kind == "prompts" {
            let marker = Input::Marker(kind, Some(call));
            match args.args.as_slice() {
                [] if !args.keywords.is_empty() => {
                    for kw in &args.keywords {
                        let key = kw.arg.as_deref().ok_or("Use named prompt labels.")?;
                        add(key, marker, start)?;
                    }
                }
                [key, _] => add(text(key)?, marker, start)?,
                _ => return Err("Supply named labels or one parameter name and label.".into()),
            }
            continue;
        }
        if kind == "bounds" {
            if !args.args.is_empty() || args.keywords.is_empty() {
                return Err("Supply named pairs for CLI bounds.".into());
            }
            for kw in &args.keywords {
                let key = kw
                    .arg
                    .as_deref()
                    .ok_or("Use literal parameter names for bounds.")?;
                add(key, Input::Bounds(&kw.value), start)?;
            }
            continue;
        }
        if kind == "parse" {
            if args.args.len() < 2 || !args.keywords.is_empty() {
                return Err("Supply a parser and explicit parameter names.".into());
            }
            for arg in args.args.iter().skip(1) {
                add(text(arg)?, Input::Parser, start)?;
            }
            continue;
        }
        if !args.args.is_empty() && args.find_keyword("name").is_some() {
            return Err("Supply the parameter name only once.".into());
        }
        let target = match args.find_argument_value("name", 0) {
            None | Some(Expr::NoneLiteral(_)) => None,
            Some(expr) => Some(text(expr)?),
        };
        let key = if let Some(key) = target.filter(|key| positional || !key.starts_with(['-', '/']))
        {
            key
        } else if let Some(flag) = target.filter(|flag| slash_flag(flag)) {
            let inferred = flag[1..].replace('-', "_");
            function
                .parameters
                .iter_non_variadic_params()
                .map(|param| param.name().as_str())
                .find(|name| *name == inferred)
                .ok_or_else(|| format!("Unknown CLI parameter {inferred}."))?
        } else {
            single()?
        };
        add(key, Input::Marker(kind, Some(call)), start)?;
    }
    Ok(inputs)
}

fn result_prose(body: &[Stmt], function: &StmtFunctionDef, report: &mut Value) {
    let Some(ret) = function.returns.as_deref() else {
        return;
    };
    if let Ok(exports) = super::exports::read(body) {
        let aliases = super::aliases::collect(body, &exports, &mut None);
        if let Some(text) = super::prose::description(ret, &aliases) {
            report["return_description"] = json!(text);
        }
    }
}

fn option(annotation: &Expr, body: &[Stmt]) -> Result<(Value, Option<Bounds>)> {
    let Expr::Subscript(sub) = annotation else {
        return Err("Expected an Annotated command field.".into());
    };
    let Expr::Tuple(items) = sub.slice.as_ref() else {
        return Err("Expected Annotated[type, Option(...)].".into());
    };
    let is_range = |call: &ExprCall| {
        (member(call, "Range") == Some("hug")
            && surfaces::hug_import(body, &mut None, false).is_some())
            || (name(&call.func) == Some("Range") && imported(body, "hug", "Range"))
    };
    if name(&sub.value) != Some("Annotated") || !imported(body, "typing", "Annotated") {
        return Err("Expected Annotated metadata.".into());
    }
    let (base, marks) = items
        .elts
        .split_first()
        .ok_or("Expected command metadata.")?;
    let mut shared = None;
    let mut calls = Vec::new();
    for mark in marks {
        match mark {
            Expr::StringLiteral(s) if shared.is_none() => shared = Some(s.value.to_str()),
            Expr::Call(call) => calls.push(call),
            _ => return Err("Expected one Option or Argument.".into()),
        }
    }
    let shared = shared.and_then(super::prose::clean);
    let (call, range) = match calls.as_slice() {
        [] if marks.len() == 1 => {
            let (base, nullable) = optional_base(base);
            let ty = name(base)
                .filter(|t| direct_type(t, body))
                .ok_or("Expected a direct command type.")?;
            let mut field = json!({"type":ty,"nullable":nullable});
            if let Some(text) = shared {
                field["shared_help"] = json!(text);
            }
            return Ok((field, None));
        }
        [call] => (*call, None),
        [a, b] if is_range(a) => (*b, Some(*a)),
        [a, b] if is_range(b) => (*a, Some(*b)),
        _ => return Err("Expected one Option or Argument.".into()),
    };
    let qualified = || surfaces::hug_import(body, &mut None, false).is_some();
    let positional = match name(&call.func) {
        Some("Option") if imported(body, "hug", "Option") => false,
        Some("Argument") if imported(body, "hug", "Argument") => true,
        _ if member(call, "Option") == Some("hug") && qualified() => false,
        _ if member(call, "Argument") == Some("hug") && qualified() => true,
        _ => return Err("Unknown command metadata.".into()),
    };
    let (mut field, mut rule) = marked_field(base, body, Some(call), positional, false)?;
    if let Some(text) = shared.filter(|_| field.get("help").is_none()) {
        field["shared_help"] = json!(text);
    }
    if let Some(range) = range {
        let scalar = bound_scalar(base, body)?;
        if !range.arguments.args.is_empty() || field.get("clamp").is_some() || rule.is_some() {
            return Err("Use named Range limits without clamp or other bounds.".into());
        }
        rule = Some(
            super::bounds::literal_bounds(scalar, range, false)
                .ok_or("Use literal numeric Range limits.")??,
        );
    }
    Ok((field, rule))
}

fn optional_base(base: &Expr) -> (&Expr, bool) {
    match base {
        Expr::Subscript(s) if name(&s.value) == Some("Optional") => (s.slice.as_ref(), true),
        Expr::BinOp(b)
            if b.op == ruff_python_ast::Operator::BitOr
                && matches!(b.right.as_ref(), Expr::NoneLiteral(_)) =>
        {
            (b.left.as_ref(), true)
        }
        _ => (base, false),
    }
}

fn long_flag_name(name: &str) -> bool {
    name.as_bytes().first().is_some_and(u8::is_ascii_alphabetic)
        && name.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'-')
}

fn slash_flag(flag: &str) -> bool {
    flag.strip_prefix('/').is_some_and(long_flag_name)
}

fn valid_flag(flag: &str) -> bool {
    if matches!(
        flag,
        "--no-input"
            | "-h"
            | "--help"
            | "--completion"
            | "--install-completion"
            | "--version"
            | "--traceback"
    ) {
        return false;
    }
    if let Some(long) = flag.strip_prefix("--") {
        long_flag_name(long)
    } else {
        flag.starts_with('-') && flag.len() == 2 && flag.as_bytes()[1].is_ascii_alphabetic()
    }
}

// Lower exact spellings to the same fields as Option(names=..., negative=...).
fn option_flags(call: &ExprCall, field: &mut Value) -> Result<()> {
    let args = &call.arguments;
    let first = args
        .find_argument_value("name", 0)
        .and_then(|expr| text(expr).ok())
        .filter(|name| name.starts_with(['-', '/']));
    let flags = first
        .into_iter()
        .map(Ok)
        .chain(args.args.iter().skip(1).map(text))
        .collect::<Result<Vec<_>>>()?;
    if flags.is_empty() {
        return Ok(());
    }
    let paired = flags
        .iter()
        .any(|flag| flag.contains('/') && !slash_flag(flag));
    if field.get("names").is_some()
        || ((first.is_some() || paired)
            && ["positive", "negative", "short", "aliases"]
                .iter()
                .any(|key| field.get(*key).is_some()))
    {
        return Err("Declare flag spellings only once.".into());
    }
    let mut negatives = Vec::new();
    if paired {
        let mut positives = Vec::new();
        for flag in &flags {
            let (yes, no) = flag
                .split_once('/')
                .ok_or("Pair every flag with its negative.")?;
            if !yes.is_empty() {
                positives.push(yes);
            }
            negatives.push(no);
        }
        if positives.is_empty() {
            field["positive"] = json!(false);
        } else if positives.len() == flags.len() {
            field["names"] = json!(positives);
        } else {
            return Err("Use only negative or only paired flags.".into());
        }
    } else if field["positive"] == false {
        if field.get("negative").is_some() {
            return Err("Declare negative flags only once.".into());
        }
        negatives = flags;
    } else {
        field["names"] = json!(flags);
    }
    if !negatives.is_empty() {
        if negatives.iter().any(|flag| !valid_flag(flag)) {
            return Err("Use valid negative flag spellings.".into());
        }
        field["negative"] = if negatives.len() == 1 {
            json!(negatives[0])
        } else {
            json!(negatives)
        };
    }
    Ok(())
}

fn variable_tuple(base: &Expr) -> bool {
    let Expr::Subscript(s) = base else {
        return false;
    };
    name(&s.value) == Some("tuple")
        && matches!(s.slice.as_ref(), Expr::Tuple(items) if matches!(items.elts.last(), Some(Expr::EllipsisLiteral(_))))
}

fn is_variadic_collection(annotation: &Expr) -> bool {
    let base = match annotation {
        Expr::Subscript(s) if name(&s.value) == Some("Annotated") => match s.slice.as_ref() {
            Expr::Tuple(items) => items.elts.first().unwrap_or(annotation),
            other => other,
        },
        _ => annotation,
    };
    let (base, _) = optional_base(base);
    matches!(base, Expr::Subscript(s) if matches!(name(&s.value), Some("list" | "set" | "frozenset")))
        || variable_tuple(base)
}

fn positional_collection_kind<'a>(base: &'a Expr, body: &[Stmt]) -> Option<&'a str> {
    let Expr::Subscript(s) = base else {
        return None;
    };
    let bindings = Names::module_bindings(body);
    let (kind, item) = match name(&s.value)? {
        kind @ ("list" | "set" | "frozenset") if bindings.unbound(kind) => (kind, s.slice.as_ref()),
        "tuple" if bindings.unbound("tuple") && variable_tuple(base) => {
            let Expr::Tuple(items) = s.slice.as_ref() else {
                return None;
            };
            if items.elts.len() != 2 {
                return None;
            }
            ("tuple", &items.elts[0])
        }
        _ => return None,
    };
    let scalar = name(item).is_some_and(|label| {
        (matches!(label, "str" | "int" | "float" | "bool") && bindings.unbound(label))
            || (label == "Path" && imported(body, "pathlib", "Path"))
    });
    if scalar || has_choice(item, body) {
        Some(kind)
    } else {
        None
    }
}

// Check the declaration only. Do not evaluate class bodies or expose choice values.
fn has_choice(base: &Expr, body: &[Stmt]) -> bool {
    let base = match base {
        Expr::Subscript(s) if name(&s.value) == Some("Annotated") => {
            let Expr::Tuple(items) = s.slice.as_ref() else {
                return false;
            };
            let Some(base) = items.elts.first() else {
                return false;
            };
            base
        }
        _ => base,
    };
    let enums = super::exports::read(body)
        .map(|exports| super::enums::collect(body, &exports, &mut None))
        .unwrap_or_default();
    let word = |expr: &Expr| {
        matches!(
            literal(expr),
            Ok(ExampleValue::Text(_) | ExampleValue::Bool(_) | ExampleValue::Int(_))
        )
    };
    let choice = |item: &Expr| match item {
        Expr::Subscript(s)
            if name(&s.value) == Some("Literal") && imported(body, "typing", "Literal") =>
        {
            match s.slice.as_ref() {
                Expr::Tuple(items) => !items.elts.is_empty() && items.elts.iter().all(word),
                item => word(item),
            }
        }
        _ => enums.get(item).is_some(),
    };
    match base {
        Expr::Subscript(s)
            if name(&s.value).is_some_and(|kind| {
                matches!(kind, "tuple" | "list" | "set" | "frozenset")
                    && Names::module_bindings(body).unbound(kind)
            }) =>
        {
            match s.slice.as_ref() {
                Expr::Tuple(items) => items.elts.iter().any(choice),
                item => choice(item),
            }
        }
        item => choice(item),
    }
}

fn marked_field(
    annotation: &Expr,
    body: &[Stmt],
    call: Option<&ExprCall>,
    positional: bool,
    decorated: bool,
) -> Result<(Value, Option<Bounds>)> {
    let (base, nullable) = optional_base(annotation);
    let mut pair = None;
    let mut limits = BTreeMap::new();
    let mut field = if let Some(stream) = stream_field(base, body) {
        if nullable {
            return Err("File streams require explicit input.".into());
        }
        stream
    } else {
        let kind = match base {
            Expr::Subscript(s) => name(&s.value),
            _ => name(base),
        }
        .ok_or("Unknown CLI annotation.")?;
        json!({"type":kind,"nullable":nullable})
    };
    field["positional"] = json!(positional);
    let args = call.map_or(&[][..], |c| c.arguments.args.as_slice());
    if !decorated && args.len() > 1 {
        return Err("Use keyword arguments for additional command metadata.".into());
    } else if let Some(first) = args.first().filter(|_| !decorated) {
        field[if positional { "help" } else { "short" }] = json!(text(first)?);
    }
    for keyword in call.into_iter().flat_map(|c| &c.arguments.keywords) {
        let key = keyword
            .arg
            .as_ref()
            .ok_or("Use explicit option metadata.")?
            .as_str();
        if decorated && key == "name" {
            continue;
        }
        if field.get(key).is_some() {
            return Err(format!("Supply {key} only once."));
        }
        if key == "suggest_stem" && !positional {
            field[key] = json!(text(&keyword.value)?);
            continue;
        }
        if positional
            && matches!(
                key,
                "short"
                    | "negative"
                    | "count"
                    | "aliases"
                    | "format"
                    | "prompt"
                    | "hide_input"
                    | "confirmation"
                    | "group"
                    | "choices"
                    | "exclusive"
                    | "implicit"
            )
        {
            return Err(format!("{key} requires an option."));
        }
        if field.get("file_mode").is_some()
            && !matches!(
                key,
                "short"
                    | "atomic"
                    | "check"
                    | "names"
                    | "aliases"
                    | "help"
                    | "env"
                    | "prompt"
                    | "hide_input"
                    | "confirmation"
                    | "hidden"
                    | "metavar"
                    | "panel"
                    | "show_env"
            )
        {
            return Err("Use file streams without extra conversions.".into());
        }
        if key == "bounds" {
            if pair.replace(&keyword.value).is_some() {
                return Err("Supply bounds only once.".into());
            }
            continue;
        }
        let endpoint = match key {
            "minimum" => "ge",
            "maximum" => "le",
            other => other,
        };
        if matches!(endpoint, "ge" | "gt" | "le" | "lt") {
            let Value::Number(number) = json!(literal(&keyword.value)?) else {
                return Err("Use literal numeric limits.".into());
            };
            if limits.insert(endpoint.to_owned(), number).is_some() {
                return Err(format!("Supply the {endpoint} endpoint only once."));
            }
            continue;
        }
        if key == "clamp" {
            field[key] = match &keyword.value {
                Expr::BooleanLiteral(setting) => json!(setting.value),
                value => json!(numeric_pair(value, "clamp")?),
            };
            continue;
        }
        if matches!(key, "check" | "parser" | "default_factory" | "on_suggest") {
            // Report validation metadata without resolving or invoking user code.
            field[key] = json!(true);
            continue;
        }
        if matches!(key, "show_choices" | "show_in_errors")
            || (key == "suggest_files" && positional)
            || (matches!(key, "positive" | "suggest_once" | "trace_suggestions") && !positional)
        {
            let Expr::BooleanLiteral(setting) = &keyword.value else {
                return Err(format!("Use a literal boolean for {key}."));
            };
            field[key] = json!(setting.value);
            continue;
        }
        if key == "passthrough" && positional {
            let Expr::BooleanLiteral(setting) = &keyword.value else {
                return Err("Use a literal boolean for passthrough.".into());
            };
            if setting.value
                && (nullable
                    || !matches!(base, Expr::Subscript(s)
                if name(&s.value) == Some("list") && name(&s.slice) == Some("str")))
            {
                return Err("Passthrough needs a list[str] argument.".into());
            }
            field[key] = json!(setting.value);
            continue;
        }
        if key == "atomic" {
            let Expr::BooleanLiteral(setting) = &keyword.value else {
                return Err("Use a literal boolean for atomic.".into());
            };
            if setting.value && !matches!(field["file_mode"].as_str(), Some("w" | "wb")) {
                return Err("Use atomic replacement with TextOutput or BinaryOutput.".into());
            }
            field["atomic"] = json!(setting.value);
            continue;
        }
        if key == "names" && !positional {
            field["names"] = value(&keyword.value)?;
            continue;
        }
        if matches!(key, "implicit" | "group" | "exclusive" | "choices") {
            field["standalone_only"] = json!(key);
            continue;
        }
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
                | "count"
                | "suggest"
                | "aliases"
                | "exists"
                | "readable"
                | "writable"
                | "resolve"
                | "formats"
                | "hidden"
                | "metavar"
                | "panel"
                | "show_env"
                | "default_label"
                | "case_sensitive"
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
        field[key] = if key == "suggest" {
            match &keyword.value {
                Expr::List(items) => {
                    json!(items.elts.iter().map(value).collect::<Result<Vec<_>>>()?)
                }
                Expr::Tuple(items) => {
                    json!(items.elts.iter().map(value).collect::<Result<Vec<_>>>()?)
                }
                _ => return Err("Use literal suggestions.".into()),
            }
        } else {
            value(&keyword.value)?
        };
    }
    // File suggestions are completion metadata only. Do not change the
    // argument's type, default, help label, or validation into a path.
    if field["suggest_files"] == true
        && (name(base) != Some("str")
            || !Names::module_bindings(body).unbound("str")
            || field["suggest"].as_array().is_some_and(|v| !v.is_empty())
            || [
                "path", "exists", "resolve", "readable", "writable", "hidden",
            ]
            .iter()
            .any(|key| field.get(*key).is_some_and(|v| v != false)))
    {
        return Err(
            "Use suggest_files on a public str argument without path checks or other suggestions."
                .into(),
        );
    }
    if field["path"] == "readable_file" {
        field["path"] = json!("file");
        field["exists"] = json!(true);
        field["readable"] = json!(true);
    }
    if field["show_in_errors"] == true {
        let checked_path = (name(base) == Some("str")
            || (name(base) == Some("Path") && imported(body, "pathlib", "Path")))
            && (matches!(field["path"].as_str(), Some("file" | "directory"))
                || ["exists", "readable", "writable"]
                    .iter()
                    .any(|key| field[*key] == true));
        if nullable || !(checked_path || has_choice(base, body)) {
            return Err("Use show_in_errors on a direct choice or checked path.".into());
        }
    }
    if field.get("file_mode").is_some() && field["check"] == true && field["atomic"] != true {
        return Err("Use check with atomic=True on TextOutput or BinaryOutput.".into());
    }
    if let Some(call) = call.filter(|_| decorated && !positional) {
        option_flags(call, &mut field)?;
    }
    if let Some(words) = field.get("names") {
        let names = words.as_array().ok_or("Supply a sequence of flag names.")?;
        let mut seen = BTreeSet::new();
        for word in names {
            let flag = word.as_str().ok_or("Use literal flag names.")?;
            if !(valid_flag(flag) || slash_flag(flag)) || !seen.insert(flag) {
                return Err(format!("Invalid or duplicate option {flag}."));
            }
        }
    }
    if field["trace_suggestions"] == true || field["suggest_once"] == true {
        let repeated = matches!(base, Expr::Subscript(s) if
            (name(&s.value)==Some("list") && name(&s.slice)==Some("str"))
            || (variable_tuple(base) && matches!(s.slice.as_ref(), Expr::Tuple(t)
                if t.elts.len() == 2 && name(&t.elts[0]) == Some("str"))));
        if field["suggest_once"] == true
            && (!repeated || field["suggest"].as_array().is_none_or(Vec::is_empty))
        {
            return Err(
                "Use suggest_once on a repeated text option with public suggestions.".into(),
            );
        }
        if field["trace_suggestions"] == true
            && (field["suggest"].as_array().is_none_or(Vec::is_empty)
                || (!repeated && name(base) != Some("str"))
                || !Names::module_bindings(body).unbound("str")
                || field["case_sensitive"] == false
                || field["count"] == true
                || field["path"] == true
                || field["path"].is_string()
                || !field["format"].is_null()
                || !field["formats"].is_null())
        {
            return Err("Use trace_suggestions with public free-text suggestions.".into());
        }
    }
    if field["clamp"] == false {
        field.as_object_mut().unwrap().remove("clamp");
    }
    let rule = if field["clamp"] == true {
        if pair.is_some()
            || limits.is_empty()
            || limits.contains_key("gt")
            || limits.contains_key("lt")
        {
            return Err("Use clamp=True with inclusive endpoints only.".into());
        }
        field["clamp"] = json!([limits.get("ge"), limits.get("le")]);
        Some(Bounds::new(bound_scalar(annotation, body)?, limits)?)
    } else if pair.is_none() && limits.is_empty() {
        None
    } else {
        if field.get("clamp").is_some() || (pair.is_some() && !limits.is_empty()) {
            return Err("Choose bounds, individual limits or clamp.".into());
        }
        let scalar = bound_scalar(annotation, body)?;
        Some(match pair {
            Some(expr) => read_bounds(scalar, expr)?,
            None => Bounds::new(scalar, limits)?,
        })
    };
    Ok((field, rule))
}

/// Inspect the direct function inclusions of a console entry file.
pub fn commands(root: &Path, file: &Path) -> Result<Value> {
    report(root, file, View::Inspect)
}

/// Describe literal CLI help without loading the application. The report
/// includes hidden declarations for tooling. Omit them from published pages.
pub fn command_docs(root: &Path, file: &Path) -> Result<Value> {
    report(root, file, View::Docs)
}

#[derive(Clone, Copy, PartialEq)]
enum View {
    Inspect,
    Docs,
    Launcher,
}

/// Read only command paths and option spellings published by a Python file.
/// A group used by a script or an imported library need not be mounted in
/// the file's CLI. Never advertise it based solely on its declaration.
pub fn mounted_command_flags(
    root: &Path,
    file: &Path,
) -> Result<BTreeMap<String, BTreeSet<String>>> {
    mounted_flags(root, file, false)
}

/// Include the built-in help spelling only where the command accepts it.
pub fn mounted_command_completions(
    root: &Path,
    file: &Path,
) -> Result<BTreeMap<String, BTreeSet<String>>> {
    mounted_flags(root, file, true)
}

/// Literal, public completion metadata. Defaults and runtime hooks stay private.
pub struct OptionSuggestions {
    pub flag: String,
    pub aliases: Vec<String>,
    pub help: String,
    pub words: Vec<(String, String)>,
    pub once: bool,
    pub trace: bool,
}

pub fn mounted_option_suggestions(
    root: &Path,
    file: &Path,
    path: &str,
) -> Result<Vec<OptionSuggestions>> {
    let report = report(root, file, View::Launcher)?;
    let command = report["commands"]
        .as_array()
        .unwrap()
        .iter()
        .find(|c| c["name"] == path && c["hidden"] == false)
        .ok_or("No visible command.")?;
    let mut options = vec![];
    for field in command["parameters"].as_array().unwrap() {
        if field["positional"] != false
            || !public_input(field)
            || !field["prompt"].is_null()
            || !field["env"].is_null()
            || !field_flags(field).all(valid_flag)
        {
            continue;
        }
        let Some(flag) = field["flag"].as_str() else {
            continue;
        };
        let mut words = vec![];
        for item in field["suggest"].as_array().into_iter().flatten() {
            let (word, label) = match item {
                Value::String(word) => (word.as_str(), ""),
                Value::Array(pair) if pair.len() == 2 => (
                    pair[0].as_str().ok_or("Use a literal word.")?,
                    pair[1].as_str().ok_or("Use a literal label.")?,
                ),
                _ => return Err("Use public suggestions.".into()),
            };
            words.push((word.to_owned(), label.to_owned()));
        }
        let help = field["help"]
            .as_str()
            .unwrap_or_default()
            .trim_end_matches("{default}")
            .trim();
        if !words.is_empty() || !help.is_empty() {
            options.push(OptionSuggestions {
                flag: flag.into(),
                aliases: field["short"]
                    .as_str()
                    .into_iter()
                    .chain(
                        field["aliases"]
                            .as_array()
                            .into_iter()
                            .flatten()
                            .filter_map(Value::as_str),
                    )
                    .map(str::to_owned)
                    .collect(),
                help: help.into(),
                words,
                once: field["suggest_once"] == true,
                trace: field["trace_suggestions"] == true,
            });
        }
    }
    Ok(options)
}

fn mounted_flags(
    root: &Path,
    file: &Path,
    include_help: bool,
) -> Result<BTreeMap<String, BTreeSet<String>>> {
    let report = report(root, file, View::Launcher)?;
    let mut visible = BTreeMap::new();
    for command in report["commands"].as_array().unwrap() {
        if command["hidden"] != false {
            continue;
        }
        let mut flags: BTreeSet<_> = command["parameters"]
            .as_array()
            .unwrap()
            .iter()
            .filter(|field| field["hidden"] != true && field["positional"] == false)
            .flat_map(field_flags)
            .map(str::to_owned)
            .collect();
        if include_help && command["help_option"] != false {
            flags.insert("--help".to_owned());
        }
        visible.insert(command["name"].as_str().unwrap().to_owned(), flags);
    }
    Ok(visible)
}

fn report(root: &Path, file: &Path, view: View) -> Result<Value> {
    let contract = read_commands(root, file, view)?;
    if let Some((_, message, hint)) = contract.errors.first() {
        return Err(format!("{message} {hint}"));
    }
    let mut report = json!({"commands":contract.commands});
    if view != View::Inspect {
        report["groups"] = json!(contract.groups);
        if contract.standalone {
            report["standalone"] = json!(true);
        }
    } else if !contract.sections.is_empty() {
        report["groups"] = json!(contract.sections);
    }
    Ok(report)
}

#[derive(Default)]
pub(super) struct Contract {
    commands: Vec<Value>,
    groups: Vec<Value>,
    standalone: bool,
    sections: BTreeMap<String, Section>,
    pub labels: BTreeMap<TextSize, Vec<String>>,
    pub errors: Vec<(TextRange, String, &'static str)>,
}

pub(super) fn contract(file: &Path) -> Option<Contract> {
    let path = file.canonicalize().ok()?;
    let cwd = std::env::current_dir().ok()?;
    let root = if path.starts_with(&cwd) {
        &cwd
    } else {
        path.parent()?
    };
    read_commands(root, &path, View::Inspect).ok()
}

fn policy(expr: &Expr) -> Result<&str> {
    match text(expr)? {
        value @ ("data" | "status" | "silent" | "stdout") => Ok(value),
        _ => Err("Unknown command result policy.".into()),
    }
}

enum Registration {
    Include,
    Script {
        markup: Option<&'static str>,
        positional_collections: bool,
        public_choices: Vec<String>,
    },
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
    docs: BTreeMap<String, Prose>,
    standalone: bool,
    sections: BTreeMap<String, Section>,
}

#[derive(Default, PartialEq, serde::Serialize)]
struct Section {
    #[serde(skip_serializing_if = "Option::is_none")]
    panel: Option<String>,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    deprecated: bool,
}

impl Section {
    fn read(call: &ExprCall) -> Result<Self> {
        let panel = call.arguments.find_keyword("panel");
        let deprecated = call.arguments.find_keyword("deprecated");
        if member(call, "Group") == Some("hug") && (panel.is_some() || deprecated.is_some()) {
            return Err("Use hug.CLI for command panel and deprecation settings.".into());
        }
        let panel = match panel.map(|kw| &kw.value) {
            None | Some(Expr::NoneLiteral(_)) => None,
            Some(expr) => {
                let label = text(expr)?;
                if label.trim().is_empty() || !crate::printable(label) {
                    return Err("Use a printable, single-line command panel name.".into());
                }
                Some(label.to_owned())
            }
        };
        let deprecated = match deprecated.map(|kw| &kw.value) {
            None => false,
            Some(Expr::BooleanLiteral(setting)) => setting.value,
            _ => return Err("Use a literal boolean deprecated setting.".into()),
        };
        Ok(Self { panel, deprecated })
    }
}

impl Group {
    fn include(&mut self, child: Group) -> Result<()> {
        if child.commands.is_empty() {
            return Ok(());
        }
        for (path, doc) in child.docs {
            if path.is_empty() {
                return Err("Use a named subgroup for command documentation.".into());
            }
            let path = format!("{}{path}", self.prefix);
            if self.docs.insert(path.clone(), doc).is_some() {
                return Err(format!("Conflicting command documentation for {path}."));
            }
        }
        for (path, section) in child.sections {
            let path = format!("{}{path}", self.prefix);
            if self
                .sections
                .get(&path)
                .is_some_and(|other| *other != section)
            {
                return Err(format!("Conflicting command help for {path}."));
            }
            self.sections.insert(path, section);
        }
        for command in child.commands {
            self.add(command);
        }
        Ok(())
    }

    fn unnamed(&mut self) {
        let prefix = std::mem::take(&mut self.prefix);
        if prefix.is_empty() {
            return;
        }
        for command in &mut self.commands {
            command.prefix = command.prefix.replacen(&prefix, "", 1);
        }
        let root = prefix.trim_end();
        let inner = |path: String| match path.strip_prefix(&prefix) {
            Some(rest) => rest.to_owned(),
            None if path == root => String::new(),
            None => path,
        };
        self.docs = std::mem::take(&mut self.docs)
            .into_iter()
            .map(|(path, doc)| (inner(path), doc))
            .collect();
        self.sections = std::mem::take(&mut self.sections)
            .into_iter()
            .map(|(path, section)| (inner(path), section))
            .collect();
    }

    fn add(&mut self, mut command: Selection) {
        if command.policy.is_none() {
            command.policy.clone_from(&self.policy);
        }
        command.prefix.insert_str(0, &self.prefix);
        self.commands.push(command);
    }
}

fn group_constructor(call: &ExprCall) -> bool {
    surfaces::publishes_cli(call)
        || matches!(
            surfaces::receiver(call),
            Some(("hug", "Group" | "CLI" | "commands"))
        )
}

// Consume each child at its inclusion site. Reject ambiguous graphs rather
// than guessing which application the caller intended to inspect.
fn selections(body: &[Stmt], view: View) -> Result<Group> {
    let docs = view != View::Inspect;
    if view == View::Docs
        && !body
            .iter()
            .filter_map(surfaces::outer)
            .any(group_constructor)
    {
        return docs::guarded_command(body);
    }
    surfaces::hug_import(body, &mut None, false).ok_or("Expected an unambiguous import hug.")?;
    let bindings = Names::module_bindings(body);
    let mut groups = BTreeMap::<&str, Group>::new();
    let mut mounted = None;
    let mut direct = Group::default();
    let mut count = 0;
    let add = |group: &mut Group, start, key: &str, registration| {
        group.add(Selection {
            start,
            key: key.to_owned(),
            registration,
            policy: None,
            prefix: String::new(),
        });
    };
    let mut available = BTreeSet::new();
    let mut local = BTreeSet::new();
    for stmt in body {
        // Constructor arguments are evaluated at the assignment, so a later
        // declaration cannot supply a command, even if its name is unique.
        match stmt {
            Stmt::FunctionDef(f) => {
                available.insert(f.name.as_str());
                local.insert(f.name.as_str());
            }
            Stmt::ImportFrom(import) => available.extend(
                import
                    .names
                    .iter()
                    .map(|a| a.asname.as_ref().unwrap_or(&a.name).as_str()),
            ),
            _ => {}
        }
        if let Some(call) = surfaces::outer(stmt).filter(|call| surfaces::publishes_cli(call)) {
            if mounted.is_some()
                || call.arguments.args.is_empty()
                || !call.arguments.keywords.is_empty()
            {
                return Err("Publish one CLI with named functions.".into());
            }
            let mut group = Group::default();
            for arg in &call.arguments.args {
                let key = name(arg)
                    .filter(|key| local.contains(key))
                    .ok_or("Publish previously defined local functions by name.")?;
                count += 1;
                add(&mut group, call.start(), key, Registration::Plain);
            }
            groups.insert("hug.CLI.publish", group);
            mounted = Some(("hug.CLI.publish", call.end()));
            continue;
        }
        if view == View::Launcher
            && ruff_python_ast::helpers::any_over_stmt(
                stmt,
                |e| matches!(e, Expr::Attribute(attr) if attr.attr.as_str() == "mount" && name(&attr.value) == Some("hug")),
            )
        {
            let call = surfaces::outer(stmt)
                .filter(|c| member(c, "mount") == Some("hug"))
                .ok_or("Expected a top-level hug.mount(app).")?;
            let [arg] = call.arguments.args.as_ref() else {
                return Err("Expected hug.mount(app).".into());
            };
            let owner = name(arg).ok_or("Expected a literal command group.")?;
            if !matches!(stmt, Stmt::Expr(_))
                || mounted.is_some()
                || !groups.contains_key(owner)
                || !call.arguments.keywords.is_empty()
            {
                return Err("Expected one unambiguous hug.mount(app).".into());
            }
            mounted = Some((owner, call.start()));
            continue;
        }
        if let Some(owner) = surfaces::group_name(stmt, &bindings) {
            let call = surfaces::outer(stmt).unwrap();
            if member(call, "commands") == Some("hug") {
                let args = &call.arguments;
                if args.args.len() > 1
                    || args.args.iter().any(|a| matches!(a, Expr::Starred(_)))
                    || (!args.args.is_empty() && args.find_keyword("name").is_some())
                {
                    return Err("Supply at most one group name to commands().".into());
                }
                if let Some(first) = args.args.first() {
                    if !matches!(first, Expr::NoneLiteral(_)) {
                        text(first).map_err(|_| {
                            "Pass callback= for setup or a literal group name to commands()."
                        })?;
                    }
                }
                if args.find_keyword("require_command").is_some() {
                    return Err("Use CLI() to change require_command.".into());
                }
            }
            if call.arguments.keywords.iter().any(|k| k.arg.is_none()) {
                return Err("Use explicit group settings.".into());
            }
            if call.arguments.find_keyword("help_option").is_some() {
                return Err("Use help_option on individual commands only.".into());
            }
            let prefix = surfaces::group_label(call)
                .filter(|expr| !matches!(expr, Expr::NoneLiteral(_)))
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
            let mut group = Group {
                prefix,
                policy,
                ..Group::default()
            };
            // Keep empty sections until all mounts have been checked for conflicts.
            let section = Section::read(call)?;
            if let Some(path) = group.prefix.strip_suffix(' ') {
                group.sections.insert(path.to_owned(), section);
            }
            if docs {
                let mut prose = Prose::default();
                prose.read(call, "cli_help")?;
                group.docs.insert(group.prefix.trim_end().to_owned(), prose);
            }
            if let Some(keyword) = call.arguments.find_keyword("commands") {
                if member(call, "Group") == Some("hug") {
                    return Err("Use CLI() or commands() for initial commands.".into());
                }
                let items: &[Expr] = match &keyword.value {
                    Expr::NoneLiteral(_) => &[],
                    Expr::List(l) => &l.elts,
                    Expr::Tuple(t) => &t.elts,
                    _ => return Err("Supply a literal list or tuple of command functions.".into()),
                };
                for item in items {
                    if matches!(item, Expr::Lambda(_)) {
                        continue;
                    }
                    let key = name(item)
                        .filter(|key| available.contains(key))
                        .ok_or("Use a previously defined or imported command function.")?;
                    count += 1;
                    if count > 512 {
                        return Err("Inspect up to 512 commands.".into());
                    }
                    add(&mut group, call.start(), key, Registration::Plain);
                }
            }
            groups.insert(owner, group);
            continue;
        }
        if let Stmt::FunctionDef(f) = stmt {
            for d in &f.decorator_list {
                let Some(call) = d.expression.as_call_expr() else {
                    if let Some(group) =
                        surfaces::bare_cli(&d.expression).and_then(|o| groups.get_mut(o))
                    {
                        add(
                            group,
                            d.expression.start(),
                            f.name.as_str(),
                            Registration::Plain,
                        );
                        count += 1;
                    }
                    continue;
                };
                if view == View::Launcher && member(call, "cli") == Some("hug") {
                    add(
                        &mut direct,
                        call.start(),
                        f.name.as_str(),
                        Registration::Include,
                    );
                    count += 1;
                }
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
                parent.include(child)?;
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
    docs::check_group_runs(body, &groups)?;
    if view == View::Launcher {
        if !direct.commands.is_empty() {
            if !groups.is_empty() || mounted.is_some() {
                return Err("Use direct commands or one mounted group.".into());
            }
            // Reuse the same visibility and field checks as a group root.
            groups.insert("hug", direct);
        } else {
            let (owner, start) = mounted.ok_or("Expected a mounted command group.")?;
            if !groups
                .get(owner)
                .is_some_and(|root| root.commands.iter().all(|c| c.start < start))
            {
                return Err("Register commands before mounting the root group.".into());
            }
        }
    }
    if docs && groups.is_empty() {
        return Err(docs::NO_APP.into());
    }
    if groups.len() != 1 || count == 0 || count > 512 {
        return Err("Expected one console root with 1 to 512 commands.".into());
    }
    let mut selected = groups.into_values().next().unwrap();
    // A name counts where a group is included or mounted, not where it starts.
    if view != View::Launcher
        && !body
            .iter()
            .filter_map(surfaces::outer)
            .any(|call| member(call, "mount") == Some("hug"))
    {
        selected.unnamed();
    }
    for command in &selected.commands {
        if !bindings.unique(&command.key) {
            return Err(format!("Ambiguous command binding {}.", command.key));
        }
    }
    Ok(selected)
}

fn read_commands(root: &Path, file: &Path, view: View) -> Result<Contract> {
    let docs = view != View::Inspect;
    let path = root.join(file);
    if view == View::Launcher
        && (path.extension().is_none_or(|ext| ext != "py")
            || !path.starts_with(root)
            || path.canonicalize().as_ref().ok() != Some(&path))
    {
        return Err("Select a local Python source file.".into());
    }
    let mut reader = Reader {
        root,
        entry: &path,
        view,
        files: BTreeMap::new(),
    };
    reader.load(&path)?;
    let body = &reader.files[&path];
    let mut contract = if docs {
        Contract::default()
    } else {
        standalone::read(body)
    };
    if (!contract.commands.is_empty() || !contract.errors.is_empty())
        && !body
            .iter()
            .filter_map(surfaces::outer)
            .any(group_constructor)
    {
        return Ok(contract);
    }
    let mut selected = selections(body, view)?;
    if docs {
        contract.standalone = selected.standalone;
        contract.groups = docs::groups(&mut selected.docs);
    }
    contract.sections = selected.sections;
    contract
        .sections
        .retain(|_, section| section != &Section::default());
    let mut seen = BTreeSet::new();
    for selection in selected.commands {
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
        let parent = selected.docs.get(selection.prefix.trim_end());
        let command = reader.command(&file, &function, selection, parent)?;
        let mut flags = BTreeSet::from([
            "--help",
            "-h",
            "--version",
            "--completion",
            "--install-completion",
            "--traceback",
        ]);
        let fields = command["parameters"].as_array().unwrap();
        let hidden = hidden_bindings(fields);
        for field in fields {
            if let Some(setting) = field["standalone_only"].as_str() {
                contract.errors.push((
                    TextRange::at(start, TextSize::from(1)),
                    format!(
                        "{}: {setting} requires a standalone command.",
                        field["name"].as_str().unwrap()
                    ),
                    "Use short, aliases or Literal for portable declarations.",
                ));
            }
            for flag in field_flags(field) {
                if hidden.contains(flag) || !flags.insert(flag) {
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
                    "Use result='data' to print the value.",
                ));
            }
        }
        contract.commands.push(command);
    }
    Ok(contract)
}
