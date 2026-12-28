//! Opt-in local inspection. Never use a stub to select a handler for execution.
use super::{bindings::Names, literal, parse_source, select_body, source, Symbol};
use ruff_python_ast::{Expr, Stmt, StmtFunctionDef};
use std::{collections::BTreeMap, io::Read, path::Path};

const LIMIT: u64 = 1 << 20;

/// Fill missing scalar annotations before normal control and example analysis.
/// Only the in-memory syntax tree changes. Keep discovery and editing source-only.
pub fn inspect_adjacent(original: Symbol) -> Symbol {
    if !original.public || original.has_private_input || original.evidence != "source" {
        return original;
    }
    inspect(&original).unwrap_or(original)
}

fn declarations(path: &Path) -> Option<super::ModModule> {
    if path.extension().is_none_or(|ext| ext != "py")
        || std::env::var_os("HUG_STUB_PATH").is_some_and(|value| !value.is_empty())
    {
        return None;
    }
    let stub = path.with_extension("pyi");
    let file = hug_core::companion::open(&stub).ok()?;
    if !file.metadata().ok()?.is_file() {
        return None;
    }
    let mut text = String::new();
    file.take(LIMIT + 1).read_to_string(&mut text).ok()?;
    if text.len() as u64 > LIMIT {
        return None;
    }
    Some(parse_source(&stub, &text).ok()?.0.into_syntax())
}

/// For saved example checks only. Parse the stub once for the file and
/// commit a function's annotations only if the entire declaration matches.
pub(super) fn example_body(path: &Path, body: &[Stmt]) -> Option<Vec<Stmt>> {
    let declarations = declarations(path)?;
    let names = Names::collect(&declarations.body);
    let hints: BTreeMap<_, _> = declarations
        .body
        .iter()
        .filter_map(|stmt| match stmt {
            Stmt::FunctionDef(f) if names.unique(&f.name) => Some((f.name.as_str(), f)),
            _ => None,
        })
        .collect();
    let exports = super::exports::read(body).ok()?;
    let mut result = body.to_vec();
    for stmt in &mut result {
        let Stmt::FunctionDef(f) = stmt else { continue };
        if !exports.includes(&f.name) || f.parameters.iter().any(|p| p.name().starts_with('_')) {
            continue;
        }
        if let Some(hint) = hints.get(f.name.as_str()) {
            let mut candidate = f.clone();
            if fill(&mut candidate, hint, &names).is_some() {
                *f = candidate;
            }
        }
    }
    Some(result)
}

fn inspect(original: &Symbol) -> Option<Symbol> {
    let path = &original.path;
    let declarations = declarations(path)?;
    let names = Names::collect(&declarations.body);
    if !names.unique(&original.name) {
        return None;
    }
    let hint = declarations.body.iter().find_map(|stmt| match stmt {
        Stmt::FunctionDef(f) if f.name.as_str() == original.name => Some(f),
        _ => None,
    })?;
    let text = source::read(path).ok()?;
    let (parsed, metadata) = parse_source(path, &text).ok()?;
    let mut module = parsed.into_syntax();
    let function = module.body.iter_mut().find_map(|stmt| match stmt {
        Stmt::FunctionDef(f) if f.name.as_str() == original.name => Some(f),
        _ => None,
    })?;
    fill(function, hint, &names)?;
    let mut result = select_body(
        path,
        &text,
        &module.body,
        metadata,
        false,
        |name| name == original.name,
        None,
    )
    .ok()?
    .pop()?;
    for (field, prior) in result.fields.iter_mut().zip(&original.fields) {
        if prior.annotation != field.annotation
            || prior.inferred_from_default && !field.inferred_from_default
        {
            field.type_source = Some("adjacent");
            field.reason.push_str(" from adjacent .pyi");
        }
    }
    Some(result)
}

fn simple(annotation: &Expr, names: &Names<'_>) -> Option<&'static str> {
    match annotation {
        Expr::Name(n) if names.unbound(&n.id) => match n.id.as_str() {
            "int" => Some("int"),
            "float" => Some("float"),
            "str" => Some("str"),
            "bool" => Some("bool"),
            _ => None,
        },
        Expr::Subscript(s)
            if matches!(&*s.value, Expr::Name(n) if n.id == "list")
                && names.unbound("list")
                && simple(&s.slice, names) == Some("str") =>
        {
            Some("list[str]")
        }
        _ => None,
    }
}

fn fill(function: &mut StmtFunctionDef, hint: &StmtFunctionDef, names: &Names<'_>) -> Option<()> {
    let args = &mut function.parameters;
    let hints = &hint.parameters;
    if !hint.decorator_list.is_empty()
        || function.is_async != hint.is_async
        || args.vararg.is_some()
        || args.kwarg.is_some()
        || hints.vararg.is_some()
        || hints.kwarg.is_some()
    {
        return None;
    }
    let mut changed = false;
    for (group, typed) in [
        (&mut args.posonlyargs, &hints.posonlyargs),
        (&mut args.args, &hints.args),
        (&mut args.kwonlyargs, &hints.kwonlyargs),
    ] {
        if group.len() != typed.len() {
            return None;
        }
        for (arg, stub) in group.iter_mut().zip(typed) {
            if arg.name().as_str() != stub.name().as_str()
                || arg.default().is_some() != stub.default().is_some()
            {
                return None;
            }
            if arg.parameter.annotation.is_some() || stub.parameter.annotation.is_none() {
                continue;
            }
            let kind = simple(stub.parameter.annotation()?, names)?;
            if let Some(default) = arg.default() {
                let actual = literal(default)?;
                if actual != kind && !(actual == "int" && kind == "float") {
                    return None;
                }
            }
            arg.parameter
                .annotation
                .clone_from(&stub.parameter.annotation);
            changed = true;
        }
    }
    if function.returns.is_none()
        && hint
            .returns
            .as_deref()
            .and_then(|ty| simple(ty, names))
            .is_some()
    {
        function.returns.clone_from(&hint.returns);
        changed = true;
    }
    changed.then_some(())
}
