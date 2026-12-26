//! Evidence for explicit local bindings only. A library may live outside the
//! workspace, so never look up or infer the imported function's signature.
use super::{aliases, BindingChanges, ControlFields, Names};
use crate::{hide_default, parse::parameter};
use ruff_python_ast::{Expr, ExprName, Stmt};
use ruff_text_size::Ranged;
use std::collections::{BTreeMap, BTreeSet};

fn public(name: &str) -> bool {
    name.is_ascii() && !name.starts_with('_')
}

pub(super) fn collect<'a>(
    body: &'a [Stmt],
    names: &Names<'_>,
    hug: usize,
) -> Vec<(&'a ExprName, ControlFields)> {
    if names.dynamic || !names.unique("hug") {
        return Vec::new();
    }
    let mut imports = BTreeMap::new();
    let mut forms = Vec::new();
    for stmt in body {
        match stmt {
            Stmt::ImportFrom(import) if import.level == 0 => {
                let Some(module) = import.module.as_deref() else {
                    continue;
                };
                if !module.split('.').all(public) || module.split('.').count() > 31 {
                    continue;
                }
                for alias in &import.names {
                    let function = alias.name.as_str();
                    if alias.asname.is_none() && public(function) && names.unique(function) {
                        imports.insert(function, module);
                    }
                }
            }
            Stmt::Assign(a) if stmt.start().to_usize() > hug => {
                let [Expr::Name(alias)] = a.targets.as_slice() else {
                    continue;
                };
                if public(&alias.id) && names.unique(&alias.id) {
                    if let Some(fields) = bound(&a.value, names, &imports) {
                        forms.push((alias, fields));
                    }
                }
            }
            _ => {}
        }
    }
    if !forms.is_empty() && !BindingChanges::stable(body, imports.keys().copied()) {
        forms.clear();
    }
    forms
}

fn bound(expr: &Expr, names: &Names<'_>, imports: &BTreeMap<&str, &str>) -> Option<ControlFields> {
    let Expr::Call(call) = expr else {
        return None;
    };
    let Expr::Attribute(bind) = &*call.func else {
        return None;
    };
    let Expr::Attribute(lib) = &*bind.value else {
        return None;
    };
    let [Expr::Name(function)] = call.arguments.args.as_ref() else {
        return None;
    };
    if bind.attr.as_str() != "bind"
        || lib.attr.as_str() != "library"
        || !matches!(&*lib.value, Expr::Name(n) if n.id=="hug")
        || !(1..=32).contains(&call.arguments.keywords.len())
    {
        return None;
    }
    let module = imports.get(function.id.as_str())?;
    let target = format!("{module}.{}", function.id);
    if target.len() > 1024 {
        return None;
    }
    let mut fields = Vec::new();
    let mut success = BTreeSet::new();
    let hints = aliases::Aliases::default();
    for kw in &call.arguments.keywords {
        let key = kw.arg.as_deref()?;
        let Expr::Name(kind) = &kw.value else {
            return None;
        };
        if !public(key)
            || hide_default(key)
            || !success.insert(key.to_string())
            || !matches!(kind.id.as_str(), "str" | "int" | "float" | "bool")
            || !names.unbound(&kind.id)
        {
            return None;
        }
        parameter(
            key,
            Some(&kw.value),
            None,
            "keyword_only",
            &hints,
            &mut Vec::new(),
            &mut fields,
        );
    }
    Some(ControlFields {
        source: None,
        library_target: Some(target),
        standalone_only: false,
        success,
        form: fields.into(),
        filters: Default::default(),
    })
}
