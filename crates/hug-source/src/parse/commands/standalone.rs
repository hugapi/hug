//! Read direct, local Command bindings. Never evaluate computed metadata.
use super::*;

struct Imports<'a> {
    module: bool,
    annotated: bool,
    direct: BTreeSet<&'a str>,
}

impl<'a> Imports<'a> {
    fn collect(body: &'a [Stmt], bindings: &Names) -> Self {
        let mut direct = BTreeSet::new();
        for stmt in body {
            let Stmt::ImportFrom(i) = stmt else { continue };
            if i.level == 0 && i.module.as_deref() == Some("hug") {
                for alias in &i.names {
                    if alias.asname.is_none() && bindings.unique(alias.name.as_str()) {
                        direct.insert(alias.name.as_str());
                    }
                }
            }
        }
        Self {
            annotated: imported(body, "typing", "Annotated"),
            module: surfaces::hug_import(body, &mut None, false).is_some(),
            direct,
        }
    }

    fn matches(&self, call: &ExprCall, key: &str) -> bool {
        self.module && member(call, key) == Some("hug")
            || self.direct.contains(key) && name(&call.func) == Some(key)
    }
}

fn metadata(call: &ExprCall, field: &mut Value, imports: &Imports) -> Result<()> {
    let is = |key| imports.matches(call, key);
    let positional = is("Argument");
    if !positional && !is("Option") {
        return Err("Expected a literal hug.Option or hug.Argument.".into());
    }
    field["positional"] = json!(positional);
    if let Some(first) = call.arguments.args.first() {
        if call.arguments.args.len() != 1 {
            return Err("Use one short name or names=(...).".into());
        }
        field[if positional { "help" } else { "short" }] = json!(text(first)?);
    }
    for kw in &call.arguments.keywords {
        let key = kw
            .arg
            .as_ref()
            .ok_or("Use literal option keywords.")?
            .as_str();
        if key == "panel" || key == "group" && !positional {
            if field.get("group").is_some() {
                return Err("Declare a help panel only once.".into());
            }
            field["group"] = json!(text(&kw.value)?);
            continue;
        }
        if positional && key != "help" {
            return Err(format!("Unsupported Argument setting {key}."));
        }
        field[key] = match key {
            "positive" => {
                let Expr::BooleanLiteral(setting) = &kw.value else {
                    return Err("Use a literal boolean for positive.".into());
                };
                json!(setting.value)
            }
            "names" | "short" | "negative" | "aliases" | "exclusive" => value(&kw.value)?,
            "choices" => {
                let items = match &kw.value {
                    Expr::List(seq) => Some(seq.elts.as_slice()),
                    Expr::Tuple(seq) => Some(seq.elts.as_slice()),
                    _ => None,
                };
                items
                    .and_then(|items| {
                        items
                            .iter()
                            .map(literal)
                            .collect::<std::result::Result<Vec<_>, _>>()
                            .ok()
                    })
                    .map(|items| json!(items))
                    .unwrap_or_else(|| json!({"unresolved":true}))
            }
            "help" | "implicit" => value(&kw.value)
                .or_else(|_| literal(&kw.value).map(|v| json!(v)))
                .unwrap_or_else(|_| json!({"unresolved":true})),
            _ => {
                return Err(format!(
                    "Standalone Command does not support {key}. Use Group."
                ))
            }
        };
    }
    Ok(())
}

fn parameter(annotation: &Expr, imports: &Imports, marker: Option<&Expr>) -> Result<Value> {
    let mut field = json!({"positional":false,"nullable":false});
    let mut base = annotation;
    let mut declaration = marker;
    let mut help = None;
    if let Expr::Subscript(s) = base {
        if name(&s.value) == Some("Annotated") {
            if !imports.annotated {
                return Err("Use an unambiguous typing.Annotated import.".into());
            }
            let Expr::Tuple(t) = s.slice.as_ref() else {
                return Err("Expected Annotated[type, option].".into());
            };
            if declaration.is_some() && !matches!(t.elts.as_slice(), [_, Expr::StringLiteral(_)]) {
                return Err("Duplicate command declaration.".into());
            }
            match t.elts.as_slice() {
                [inner, meta] => {
                    base = inner;
                    if meta.as_call_expr().is_some() {
                        declaration = Some(meta);
                    } else {
                        help = Some(meta);
                    }
                }
                [inner, description @ Expr::StringLiteral(_), meta @ Expr::Call(_)]
                | [inner, meta, description] => {
                    base = inner;
                    declaration = Some(meta);
                    help = Some(description);
                }
                _ => return Err("Use one marker and optional help.".into()),
            }
        }
    }
    if let Some(expr) = declaration {
        metadata(
            expr.as_call_expr().ok_or("Use literal command metadata.")?,
            &mut field,
            imports,
        )?;
    }
    if let Some(description) = help.filter(|_| field.get("help").is_none()) {
        field["shared_help"] = text(description)
            .map(|s| json!(s))
            .unwrap_or_else(|_| json!({"unresolved":true}));
    }
    if let Expr::Subscript(s) = base {
        if name(&s.value) == Some("Optional") {
            field["nullable"] = json!(true);
            base = &s.slice;
        }
    }
    if let Expr::BinOp(b) = base {
        if b.op == ruff_python_ast::Operator::BitOr
            && matches!(b.right.as_ref(), Expr::NoneLiteral(_))
        {
            field["nullable"] = json!(true);
            base = &b.left;
        }
    }
    match base {
        Expr::Subscript(s) if name(&s.value) == Some("list") => {
            field["type"] = json!("list");
            field["item"] = json!(name(&s.slice).ok_or("Expected a list item type.")?);
        }
        Expr::Subscript(s) if name(&s.value) == Some("Literal") => {
            if field.get("choices").is_some() {
                return Err("Choose Literal or choices.".into());
            }
            let values = match s.slice.as_ref() {
                Expr::Tuple(t) => t.elts.as_slice(),
                item => std::slice::from_ref(item),
            };
            field["choices"] = json!(values
                .iter()
                .map(literal)
                .collect::<std::result::Result<Vec<_>, _>>()?);
            field["type"] = json!(if field["choices"][0].is_string() {
                "str"
            } else {
                "int"
            });
        }
        _ => field["type"] = json!(name(base).ok_or("Unresolved command type.")?),
    }
    Ok(field)
}

struct Parameter<'a> {
    key: &'a str,
    annotation: &'a Expr,
    default: Option<&'a Expr>,
    required: bool,
}

fn parameters<'a>(
    body: &'a [Stmt],
    f: &'a StmtFunctionDef,
    bindings: &Names,
) -> Result<Vec<Parameter<'a>>> {
    let mut params = Vec::new();
    for param in f.parameters.iter_non_variadic_params() {
        params.push(Parameter {
            key: param.name().as_str(),
            annotation: param
                .parameter
                .annotation()
                .ok_or("Annotate each command parameter.")?,
            default: param.default(),
            required: param.default().is_none(),
        });
    }
    let Some(kwargs) = &f.parameters.kwarg else {
        return Ok(params);
    };
    let Some(Expr::Subscript(unpack)) = kwargs.annotation() else {
        return Err("Use **kwargs: Unpack[TypedDict].".into());
    };
    let typing = |key: &str| {
        bindings.unique(key) && body.iter().any(|stmt| {
            matches!(stmt, Stmt::ImportFrom(i) if i.level==0 && i.module.as_deref()==Some("typing")
            && i.names.iter().any(|n|n.name.as_str()==key && n.asname.is_none()))
        })
    };
    if !params.is_empty() || name(&unpack.value) != Some("Unpack") || !typing("Unpack") {
        return Err("Use a sole **kwargs: Unpack[TypedDict] parameter.".into());
    }
    let key = name(&unpack.slice).ok_or("Use a local TypedDict.")?;
    let class = body
        .iter()
        .find_map(|stmt| match stmt {
            Stmt::ClassDef(c) if c.name.as_str() == key && bindings.unique(key) => Some(c),
            _ => None,
        })
        .ok_or("Expected a unique local TypedDict.")?;
    let bases = class.arguments.as_ref().ok_or("Expected a TypedDict.")?;
    if !class.decorator_list.is_empty()
        || bases.args.len() != 1
        || name(&bases.args[0]) != Some("TypedDict")
        || !typing("TypedDict")
    {
        return Err("Use a direct TypedDict declaration.".into());
    }
    let mut total = true;
    for kw in &bases.keywords {
        match (kw.arg.as_deref(), &kw.value) {
            (Some("total"), Expr::BooleanLiteral(value)) => total = value.value,
            _ => return Err("Use a literal total on TypedDict.".into()),
        }
    }
    let mut seen = BTreeSet::new();
    for stmt in &class.body {
        let field = match stmt {
            Stmt::AnnAssign(a) if a.value.is_none() => a,
            Stmt::Expr(e) if text(&e.value).is_ok() => continue,
            Stmt::Pass(_) => continue,
            _ => return Err("Declare annotated fields without defaults on TypedDict.".into()),
        };
        let key = name(&field.target).ok_or("Expected a named field.")?;
        if !seen.insert(key) {
            return Err(format!("Duplicate TypedDict key {key}."));
        }
        let mut annotation = field.annotation.as_ref();
        let mut required = total;
        if let Expr::Subscript(s) = annotation {
            if let Some(kind @ ("Required" | "NotRequired")) = name(&s.value) {
                if !typing(kind) {
                    return Err(format!("Expected an unambiguous typing import for {kind}."));
                }
                required = kind == "Required";
                annotation = &s.slice;
            }
        }
        params.push(Parameter {
            key,
            annotation,
            required,
            default: None,
        });
    }
    Ok(params)
}

fn help_sections(call: &ExprCall) -> Result<BTreeMap<&str, (&str, &Expr)>> {
    let mut fields = BTreeMap::new();
    let Some(help) = call.arguments.find_keyword("help") else {
        return Ok(fields);
    };
    let Expr::Dict(groups) = &help.value else {
        return Err("Use literal help sections.".into());
    };
    let mut titles = BTreeSet::new();
    for group in &groups.items {
        let title = text(group.key.as_ref().ok_or("Use a literal help section.")?)?;
        if !titles.insert(title) {
            return Err(format!("Duplicate help section {title}."));
        }
        let Expr::Dict(entries) = &group.value else {
            return Err("Map parameter names to help strings.".into());
        };
        for pair in &entries.items {
            let key = text(pair.key.as_ref().ok_or("Use literal parameter names.")?)?;
            if fields.insert(key, (title, &pair.value)).is_some() {
                return Err(format!("Duplicate help for {key}."));
            }
        }
    }
    Ok(fields)
}

fn describe(body: &[Stmt], call: &ExprCall, bindings: &Names, imports: &Imports) -> Result<Value> {
    if call.arguments.args.len() > 1 {
        return Err("Use Command(handler, options=...).".into());
    }
    let key = call
        .arguments
        .find_argument_value("handler", 0)
        .and_then(name)
        .ok_or("Use a local command function.")?;
    let Some(f) = body.iter().find_map(|stmt| match stmt {
        Stmt::FunctionDef(f) if f.name.as_str() == key && bindings.unique(key) => Some(f),
        _ => None,
    }) else {
        return Ok(
            json!({"name":key,"parameters":null,"unresolved":"handler","result_source":"standalone"}),
        );
    };
    if !f.decorator_list.is_empty()
        || f.is_async
        || f.parameters.vararg.is_some()
        || !f.parameters.posonlyargs.is_empty()
    {
        return Err(format!(
            "{key}: use a plain synchronous function without CLI policy."
        ));
    }
    let mut options = BTreeMap::new();
    let mut flags = BTreeSet::from(["--help".to_owned(), "-h".to_owned()]);
    if call.arguments.find_keyword("version").is_some() {
        flags.insert("--version".to_owned());
    }
    let mut mapping = false;
    for kw in &call.arguments.keywords {
        let label = kw
            .arg
            .as_ref()
            .ok_or("Use explicit command settings.")?
            .as_str();
        match label {
            "section_starts" | "help" | "handler" | "version" | "usage" | "description"
            | "group" | "positional_group" | "version_help" | "abbreviate" | "repeat"
            | "error_format" | "result" => continue,
            "options" => (),
            _ => return Err(format!("Unknown command setting {label}.")),
        }
        if mapping {
            return Err("Supply options only once.".into());
        }
        mapping = true;
        let Expr::Dict(dict) = &kw.value else {
            return Ok(
                json!({"name":key,"parameters":null,"unresolved":"options","result_source":"standalone"}),
            );
        };
        for pair in &dict.items {
            let k = text(pair.key.as_ref().ok_or("Use literal parameter names.")?)?;
            if options.insert(k, &pair.value).is_some() {
                return Err(format!("Duplicate option {k}."));
            }
        }
    }
    let mut fields = Vec::new();
    let mut variadic = false;
    let mut help = help_sections(call)?;
    let mut starts = BTreeMap::new();
    if let Some(kw) = call.arguments.find_keyword("section_starts") {
        let Expr::Dict(groups) = &kw.value else {
            return Err("Use a literal section_starts mapping.".into());
        };
        for pair in &groups.items {
            let key = text(pair.key.as_ref().ok_or("Use literal parameter names.")?)?;
            let title = text(&pair.value)?;
            if title.is_empty() || starts.insert(key, title).is_some() {
                return Err(format!("Invalid or duplicate section start {key}."));
            }
        }
    }
    if !starts.is_empty() && !help.is_empty() {
        return Err("Use section_starts with inline help only.".into());
    }
    let mut section = None;
    for param in parameters(body, f, bindings)? {
        let k = param.key;
        let mut field = parameter(param.annotation, imports, options.remove(k))
            .map_err(|e| format!("{k}: {e}"))?;
        field["required"] = json!(param.required);
        if let Some((title, description)) = help.remove(k) {
            if field.get("help").is_some() || field.get("group").is_some() {
                return Err(format!("Duplicate help for {k}."));
            }
            field["group"] = json!(title);
            field["help"] = text(description)
                .map(|s| json!(s))
                .unwrap_or_else(|_| json!({"unresolved":true}));
        }
        if let Some(shared) = field.as_object_mut().unwrap().remove("shared_help") {
            if field.get("help").is_none() && !super::super::hide_default(k) {
                field["help"] = shared;
            }
        }
        if k.starts_with('_')
            || !matches!(
                field["type"].as_str(),
                Some("int" | "str" | "bool" | "float" | "list" | "Path")
            )
            || (field["type"] == "list" && !matches!(field["item"].as_str(), Some("str" | "Path")))
        {
            return Err(format!("{k}: unsupported standalone parameter."));
        }
        if field["positional"] == true {
            if variadic || field["type"] == "bool" || (field["type"] != "list" && !param.required) {
                return Err(format!("{k}: use required scalars then a trailing list."));
            }
            variadic = field["type"] == "list";
        }
        field["name"] = json!(k);
        // Decide this before a sensitive name hides its default.
        let starts_on = param
            .default
            .is_some_and(|default| default_value(default) == true);
        if let Some(default) = param.default {
            field["default"] = if super::super::hide_default(k) {
                json!({"hidden":true})
            } else {
                default_value(default)
            };
            field["default_source"] = json!("python");
        }
        section = starts.remove(k).or(section);
        if let Some(title) = section {
            if field.get("group").is_none() {
                field["group"] = json!(title);
            }
        }
        if field.get("group").is_none() {
            let (setting, default) = if field["positional"] == true {
                ("positional_group", "positional arguments")
            } else {
                ("group", "options")
            };
            field["group"] = match call.arguments.find_keyword(setting) {
                Some(kw) => json!(text(&kw.value)?),
                None => json!(default),
            };
        }
        if field["positional"] != true {
            let mut names = Vec::new();
            let only_negative = negative_only(&field)?;
            if let Some(items) = field["names"].as_array().filter(|v| !v.is_empty()) {
                if field.get("short").is_some() || field.get("aliases").is_some() {
                    return Err(format!("{k}: use names or short and aliases."));
                }
                names.extend(items.iter().cloned());
            } else if !only_negative {
                if let Some(short) = field.get("short") {
                    names.push(short.clone());
                }
                names.push(json!(format!("--{}", k.replace('_', "-"))));
                if let Some(items) = field["aliases"].as_array() {
                    names.extend(items.iter().cloned());
                }
            }
            // Explicit names on a switch that starts off are the whole spelling.
            let renamed = field["names"].as_array().is_some_and(|v| !v.is_empty());
            if field["type"] == "bool"
                && !param.required
                && (starts_on || !renamed)
                && field.get("negative").is_none()
            {
                field["negative"] = json!(format!("--no-{}", k.replace('_', "-")));
            }
            if field["negative"] == false {
                field.as_object_mut().unwrap().remove("negative");
            } else if let Some(pair) = field["negative"].as_array() {
                names.extend(pair.iter().cloned());
                split_negative(&mut field)?;
            } else if let Some(negative) = field.get("negative") {
                names.push(negative.clone());
            }
            for flag in &names {
                let flag = flag.as_str().ok_or("Expected literal flag name.")?;
                if !flags.insert(flag.to_owned()) {
                    return Err(format!("Duplicate flag {flag}."));
                }
            }
            field["flag"] = names
                .iter()
                .find(|v| v.as_str().is_some_and(|s| s.starts_with("--")))
                .unwrap_or(&names[0])
                .clone();
            field["names"] = json!(names);
        }
        fields.push(field);
    }
    if let Some(k) = starts.keys().next() {
        return Err(format!("Unknown section start {k}."));
    }
    if let Some(k) = help.keys().next() {
        return Err(format!("Unknown help parameter {k}."));
    }
    if let Some(k) = options.keys().next() {
        return Err(format!("Unknown command parameter {k}."));
    }
    let mut report =
        json!({"name":key,"parameters":fields,"result":"exit","result_source":"standalone"});
    result_prose(body, f, &mut report);
    Ok(report)
}

pub(super) fn read(body: &[Stmt]) -> Contract {
    let bindings = Names::module_bindings(body);
    let imports = Imports::collect(body, &bindings);
    let mut contract = Contract::default();
    for call in body
        .iter()
        .filter_map(surfaces::outer)
        .filter(|c| imports.matches(c, "Command"))
    {
        match describe(body, call, &bindings, &imports) {
            Ok(command) => contract.commands.push(command),
            Err(message) => contract.errors.push((
                call.range(),
                message,
                "Check the command signature and option declarations.",
            )),
        }
    }
    contract
}
