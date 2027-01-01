//! Opt-in local inspection. Never use a stub to select a handler for execution.
use super::{bindings::Names, literal, parse_source, select_body, source, Symbol};
use ruff_python_ast::{Expr, Operator, Stmt, StmtFunctionDef};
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

// Match the disposable fixture check before it renames the script. Only
// establish absence here. Never read a declaration from an override root.
fn overrides_clear(path: &Path) -> bool {
    let Some(value) = std::env::var_os("HUG_STUB_PATH") else {
        return true;
    };
    let mut roots = std::env::split_paths(&value)
        .filter(|root| !root.as_os_str().is_empty())
        .peekable();
    if roots.peek().is_none() {
        return true;
    }
    let Some(name) = path.file_stem().and_then(|s| s.to_str()) else {
        return false;
    };
    // A package may bind a different dotted name in the trusted worker.
    let absent = |p: &Path| {
        p.symlink_metadata()
            .is_err_and(|e| e.kind() == std::io::ErrorKind::NotFound)
    };
    crate::library::public_identifier(name)
        && absent(&path.with_file_name("__init__.py"))
        && roots.all(|root| {
            let base = root.join(name);
            absent(&base.join("__init__.pyi")) && absent(&base.with_extension("pyi"))
        })
}

fn declarations(path: &Path) -> Option<super::ModModule> {
    if path.extension().is_none_or(|ext| ext != "py") || !overrides_clear(path) {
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

/// For inspection and saved example checks. Parse the stub once per file and
/// commit a function's annotations only if the entire declaration matches.
pub(super) fn example_body(path: &Path, body: &[Stmt]) -> Option<Vec<Stmt>> {
    let declarations = declarations(path)?;
    let types = StubTypes::collect(&declarations.body);
    let hints: BTreeMap<_, _> = declarations
        .body
        .iter()
        .filter_map(|stmt| match stmt {
            Stmt::FunctionDef(f) if types.names.unique(&f.name) => Some((f.name.as_str(), f)),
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
            if fill(&mut candidate, hint, &types).is_some() {
                *f = candidate;
            }
        }
    }
    Some(result)
}

fn inspect(original: &Symbol) -> Option<Symbol> {
    let path = &original.path;
    if original.composition.is_some() {
        let text = source::read(path).ok()?;
        let (parsed, metadata) = parse_source(path, &text).ok()?;
        let body = example_body(path, &parsed.syntax().body)?;
        let mut result = select_body(
            path,
            &text,
            &body,
            metadata,
            false,
            |name| name == original.name,
            (super::Inputs::Disk, None),
        )
        .ok()?
        .pop()?;
        mark_fields(&mut result, original);
        return Some(result);
    }
    let declarations = declarations(path)?;
    let types = StubTypes::collect(&declarations.body);
    if !types.names.unique(&original.name) {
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
    fill(function, hint, &types)?;
    let mut result = select_body(
        path,
        &text,
        &module.body,
        metadata,
        false,
        |name| name == original.name,
        (super::Inputs::Disk, None),
    )
    .ok()?
    .pop()?;
    mark_fields(&mut result, original);
    // A compatible stub may document only the missing types it supplied.
    // Never transplant stub expressions or its import bindings into source.
    for (field, old) in result.fields.iter_mut().zip(&original.fields) {
        if field.description.is_none()
            && field.type_source == Some("adjacent")
            && field.name == old.name
            && !super::redaction(&field.name).1
        {
            if let Some(ty) = hint
                .parameters
                .iter()
                .find(|p| p.name().as_str() == field.name)
                .and_then(|p| p.annotation())
            {
                field.description = types.documented(ty).map(|(_, text)| text);
            }
        }
    }
    if original.return_type.is_none()
        && result.return_type.is_some()
        && result.return_description.is_none()
    {
        result.return_description = hint
            .returns
            .as_deref()
            .and_then(|ty| types.documented(ty))
            .map(|(_, text)| text);
    }
    Some(result)
}

pub(super) fn mark_fields(result: &mut Symbol, original: &Symbol) {
    for (field, prior) in result.fields.iter_mut().zip(&original.fields) {
        if prior.annotation != field.annotation
            || prior.inferred_from_default && !field.inferred_from_default
        {
            field.type_source = Some("adjacent");
            field.reason.push_str(" from adjacent .pyi");
        }
    }
}

/// Resolve only explicit, unique bindings in the stub's own namespace.
/// Never consult the application module or import a dependency for an alias.
struct StubTypes<'a> {
    names: Names<'a>,
    aliases: BTreeMap<&'a str, &'a str>,
    modules: BTreeMap<&'a str, &'a str>,
}

fn supported(module: &str, target: &str) -> bool {
    matches!(
        (module, target),
        ("builtins", "float" | "str" | "int" | "bool" | "list")
            | (
                "typing" | "typing_extensions",
                "Optional" | "TypeAlias" | "Annotated"
            )
    )
}

impl<'a> StubTypes<'a> {
    fn collect(body: &'a [Stmt]) -> Self {
        let names = Names::collect(body);
        let mut types = Self {
            names,
            aliases: BTreeMap::new(),
            modules: BTreeMap::new(),
        };
        if types.names.dynamic {
            return types;
        }
        for stmt in body {
            match stmt {
                Stmt::Import(i) => {
                    for alias in &i.names {
                        let name = alias.name.as_str();
                        let local = alias.asname.as_ref().unwrap_or(&alias.name).as_str();
                        if matches!(name, "builtins" | "typing" | "typing_extensions")
                            && types.names.unique(local)
                        {
                            types.modules.insert(local, name);
                        }
                    }
                }
                Stmt::ImportFrom(i) if i.level == 0 => {
                    let Some(module) = &i.module else { continue };
                    for alias in &i.names {
                        let target = alias.name.as_str();
                        let local = alias.asname.as_ref().unwrap_or(&alias.name).as_str();
                        if types.names.unique(local)
                            && (local == target || types.names.unbound(target))
                            && supported(module.as_str(), target)
                        {
                            types.aliases.insert(local, target);
                        }
                    }
                }
                Stmt::Assign(a) if a.targets.len() == 1 => {
                    types.direct_alias(&a.targets[0], &a.value)
                }
                Stmt::AnnAssign(a) if types.aliases.get("TypeAlias") == Some(&"TypeAlias") => {
                    if let (Expr::Name(n), Some(value)) = (&*a.annotation, a.value.as_deref()) {
                        if n.id == "TypeAlias" {
                            types.direct_alias(&a.target, value);
                        }
                    }
                }
                _ => {}
            }
        }
        types
    }

    // Follow a direct Mass = float, never chains, calls or builtin rebindings.
    fn direct_alias(&mut self, target: &'a Expr, value: &'a Expr) {
        if let (Expr::Name(local), Expr::Name(value)) = (target, value) {
            if self.names.unique(&local.id)
                && self.names.unbound(&value.id)
                && supported("builtins", &value.id)
                && !supported("builtins", &local.id)
            {
                self.aliases.insert(local.id.as_str(), value.id.as_str());
            }
        }
    }

    fn normalize_name(&self, expr: &mut Expr) -> Option<()> {
        if let Expr::Attribute(attr) = expr {
            let Expr::Name(module) = &*attr.value else {
                return None;
            };
            let owner = self.modules.get(module.id.as_str())?;
            if !supported(owner, &attr.attr) || !self.names.unbound(&attr.attr) {
                return None;
            }
            let mut name = module.clone();
            name.id = attr.attr.as_str().into();
            *expr = Expr::Name(name);
            return Some(());
        }
        let Expr::Name(name) = expr else { return None };
        if let Some(&target) = self.aliases.get(name.id.as_str()) {
            name.id = target.into();
        } else if !self.names.unbound(&name.id) {
            return None;
        }
        Some(())
    }

    fn scalar(&self, expr: &mut Expr) -> Option<()> {
        self.normalize_name(expr)?;
        matches!(expr, Expr::Name(n) if matches!(n.id.as_str(), "int" | "float" | "str" | "bool"))
            .then_some(())
    }

    fn documented<'b>(&self, expr: &'b Expr) -> Option<(&'b Expr, String)> {
        let sub = expr.as_subscript_expr()?;
        let imported = match sub.value.as_ref() {
            Expr::Name(n) => self.aliases.get(n.id.as_str()) == Some(&"Annotated"),
            Expr::Attribute(a) if a.attr.as_str() == "Annotated" => matches!(
                self.modules.get(a.value.as_name_expr()?.id.as_str()),
                Some(&"typing" | &"typing_extensions")
            ),
            _ => false,
        };
        let [base, Expr::StringLiteral(text)] = sub.slice.as_tuple_expr()?.elts.as_slice() else {
            return None;
        };
        imported.then_some((base, super::prose::clean(text.value.to_str())?))
    }

    fn annotation(&self, expr: &Expr) -> Option<Box<Expr>> {
        let expr = self.documented(expr).map_or(expr, |(base, _)| base);
        let mut expr = Box::new(expr.clone());
        match &mut *expr {
            Expr::BinOp(pair) if pair.op == Operator::BitOr => {
                match (&mut *pair.left, &mut *pair.right) {
                    (inner, Expr::NoneLiteral(_)) | (Expr::NoneLiteral(_), inner) => {
                        self.scalar(inner)?
                    }
                    _ => return None,
                }
            }
            Expr::Subscript(sub) => {
                self.normalize_name(&mut sub.value)?;
                self.scalar(&mut sub.slice)?;
                match (&*sub.value, &*sub.slice) {
                    (Expr::Name(n), Expr::Name(s)) if n.id == "list" && s.id == "str" => (),
                    (Expr::Name(n), _) if n.id == "Optional" => (),
                    _ => return None,
                }
            }
            other => self.scalar(other)?,
        }
        Some(expr)
    }
}

fn fill(
    function: &mut StmtFunctionDef,
    hint: &StmtFunctionDef,
    types: &StubTypes<'_>,
) -> Option<()> {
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
            let annotation = types.annotation(stub.parameter.annotation()?)?;
            if let Some(default) = arg.default() {
                let nullable = super::nullable_member(&annotation);
                let kind = super::annotation(nullable.unwrap_or(&annotation))?;
                if !(nullable.is_some() && matches!(default, Expr::NoneLiteral(_))) {
                    let actual = literal(default)?;
                    if actual != kind && !(actual == "int" && kind == "float") {
                        return None;
                    }
                }
            }
            arg.parameter.annotation = Some(annotation);
            changed = true;
        }
    }
    if function.returns.is_none() {
        function.returns = hint.returns.as_deref().and_then(|ty| types.annotation(ty));
        changed |= function.returns.is_some();
    }
    changed.then_some(())
}
