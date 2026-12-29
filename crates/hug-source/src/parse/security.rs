//! Literal requirements on directly decorated HTTP functions. Only published
//! scheme and scope labels leave the tree. Never follow verifier expressions.
use super::{bindings::Names, surfaces};
use crate::DeclaredSecurity;
use ruff_python_ast::{Expr, ExprCall, Stmt};
use std::collections::BTreeMap;

fn auth(call: &ExprCall) -> Option<&str> {
    let Expr::Attribute(method) = &*call.func else {
        return None;
    };
    let Expr::Attribute(module) = &*method.value else {
        return None;
    };
    if !matches!(&*module.value, Expr::Name(name) if name.id == "hug")
        || !matches!(module.attr.as_str(), "auth" | "authentication")
    {
        return None;
    }
    Some(method.attr.as_str())
}

fn literal(expr: &Expr) -> Option<&str> {
    let Expr::StringLiteral(value) = expr else {
        return None;
    };
    let value = value.value.to_str();
    (!value.is_empty() && value.bytes().all(|b| b.is_ascii_graphic())).then_some(value)
}

#[derive(Default)]
struct Declarations<'a> {
    schemes: BTreeMap<&'a str, &'a str>,
    checks: BTreeMap<&'a str, DeclaredSecurity>,
    groups: BTreeMap<&'a str, Vec<DeclaredSecurity>>,
}

impl Declarations<'_> {
    fn check(&self, expr: &Expr) -> Option<DeclaredSecurity> {
        if let Expr::Name(name) = expr {
            return self.checks.get(name.id.as_str()).cloned();
        }
        let Expr::Call(call) = expr else { return None };
        let mut scopes = Vec::new();
        let scheme = match auth(call) {
            Some("basic") => "Basic",
            Some("bearer") => "Bearer",
            Some("api_key") => "ApiKey",
            Some("token") => "Token",
            None => {
                let (owner, "require") = surfaces::receiver(call)? else {
                    return None;
                };
                let name = self.schemes.get(owner)?;
                if !call.arguments.keywords.is_empty() {
                    return None;
                }
                for arg in &call.arguments.args {
                    let scope = literal(arg)?;
                    if scope.contains(['"', '\\']) {
                        return None;
                    }
                    scopes.push(scope.to_owned());
                }
                name
            }
            _ => return None,
        };
        Some(DeclaredSecurity {
            scheme: scheme.to_owned(),
            scopes,
        })
    }

    fn requires(&self, call: &ExprCall) -> Vec<DeclaredSecurity> {
        let Some(arg) = call.arguments.find_keyword("requires") else {
            return Vec::new();
        };
        let checks = match &arg.value {
            Expr::Tuple(tuple) => tuple.elts.as_slice(),
            Expr::List(list) => list.elts.as_slice(),
            expr => std::slice::from_ref(expr),
        };
        checks.iter().filter_map(|expr| self.check(expr)).collect()
    }
}

pub(super) fn collect<'a>(
    body: &'a [Stmt],
    bindings: &mut Option<Names<'a>>,
) -> BTreeMap<&'a str, Vec<DeclaredSecurity>> {
    let mut result = BTreeMap::new();
    let Some(import) = surfaces::hug_import(body, bindings, false) else {
        return result;
    };
    let names = bindings.as_ref().expect("hug_import collected bindings");
    let mut known = Declarations::default();
    known.groups.insert("hug", Vec::new());
    for stmt in &body[import + 1..] {
        if let Some(group) = surfaces::group_name(stmt, names) {
            if let Some(call) = surfaces::outer(stmt) {
                known.groups.insert(group, known.requires(call));
            }
        } else if let Stmt::Assign(assign) = stmt {
            let [Expr::Name(target)] = assign.targets.as_slice() else {
                continue;
            };
            let target = target.id.as_str();
            if !names.unique(target) {
                continue;
            }
            let Some(call) = surfaces::outer(stmt) else {
                continue;
            };
            if auth(call) == Some("oauth2") {
                if let Some(label) = call
                    .arguments
                    .find_keyword("name")
                    .and_then(|k| literal(&k.value))
                {
                    if label
                        .bytes()
                        .all(|c| c.is_ascii_alphanumeric() || b"._-".contains(&c))
                    {
                        known.schemes.insert(target, label);
                    }
                }
            } else if let Some(check) = known.check(&assign.value) {
                known.checks.insert(target, check);
            }
        } else if let Stmt::FunctionDef(function) = stmt {
            let mut checks = Vec::new();
            for decorator in &function.decorator_list {
                let Expr::Call(call) = &decorator.expression else {
                    continue;
                };
                let Some((owner, method)) = surfaces::receiver(call) else {
                    continue;
                };
                let Some(group) = known.groups.get(owner) else {
                    continue;
                };
                if !matches!(
                    method,
                    "route"
                        | "get"
                        | "post"
                        | "put"
                        | "patch"
                        | "delete"
                        | "head"
                        | "options"
                        | "stream"
                ) {
                    continue;
                }
                checks.extend(group.iter().cloned());
                checks.extend(known.requires(call));
            }
            if !checks.is_empty() {
                result.insert(function.name.as_str(), checks);
            }
        }
    }
    result
}
