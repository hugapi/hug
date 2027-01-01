//! Expand literal same-module lookups without evaluating defaults or importing code.
use super::{aliases::Aliases, checks::member, redaction, signature_with_aliases, StaticField};
use crate::Composition;
use ruff_python_ast::{Expr, Stmt, StmtFunctionDef};
use ruff_text_size::Ranged;
use std::collections::BTreeMap;

#[derive(Default)]
struct Link<'a> {
    name: &'a str,
    prefix: &'a str,
    aliases: BTreeMap<&'a str, &'a str>,
}

fn string(expr: &Expr) -> Option<&str> {
    let Expr::StringLiteral(value) = expr else {
        return None;
    };
    Some(value.value.to_str())
}

fn link(expr: &Expr) -> Option<Link<'_>> {
    let mut link = Link::default();
    let target = if let Expr::Call(call) = expr {
        if member(call) != Some("bind") || call.arguments.args.len() != 1 {
            return None;
        }
        for kw in &call.arguments.keywords {
            match kw.arg.as_ref()?.as_str() {
                "prefix" => link.prefix = string(&kw.value)?,
                "aliases" => {
                    let Expr::Dict(dict) = &kw.value else {
                        return None;
                    };
                    for item in &dict.items {
                        link.aliases
                            .insert(string(item.key.as_ref()?)?, string(&item.value)?);
                    }
                }
                _ => return None,
            }
        }
        &call.arguments.args[0]
    } else {
        expr
    };
    link.name = target.as_name_expr()?.id.as_str();
    Some(link)
}

fn calls<'a>(
    f: &'a StmtFunctionDef,
    body: &'a [Stmt],
) -> impl Iterator<Item = &'a ruff_python_ast::ExprCall> {
    f.decorator_list
        .iter()
        .filter_map(|d| d.expression.as_call_expr())
        .filter(move |call| {
            member(call) == Some("inject")
                || body.iter().any(|stmt| {
                    let local = |alias: &ruff_python_ast::Alias| {
                        alias.asname.as_ref().unwrap_or(&alias.name).to_string()
                    };
                    match (stmt, call.func.as_ref()) {
                        (Stmt::ImportFrom(import), Expr::Name(name))
                            if import.level == 0
                                && import.module.as_ref().is_some_and(|m| m.as_str() == "hug") =>
                        {
                            import.names.iter().any(|alias| {
                                alias.name.as_str() == "inject" && local(alias) == name.id.as_str()
                            })
                        }
                        (Stmt::Import(import), Expr::Attribute(attr))
                            if attr.attr.as_str() == "inject" =>
                        {
                            attr.value.as_name_expr().is_some_and(|name| {
                                import.names.iter().any(|alias| {
                                    alias.name.as_str() == "hug" && local(alias) == name.id.as_str()
                                })
                            })
                        }
                        _ => false,
                    }
                })
        })
}

pub(super) fn helpers(body: &[Stmt]) -> std::collections::BTreeSet<&str> {
    body.iter()
        .filter_map(Stmt::as_function_def_stmt)
        .flat_map(|f| calls(f, body))
        .flat_map(|call| &call.arguments.keywords)
        .filter_map(|kw| link(&kw.value).map(|l| l.name))
        .collect()
}

pub(super) fn expand(
    f: &StmtFunctionDef,
    body: &[Stmt],
    hints: &Aliases<'_>,
    fields: &mut Vec<StaticField>,
) -> Option<Composition> {
    calls(f, body).next()?;
    let mut review = Composition {
        local: f
            .decorator_list
            .iter()
            .any(|d| d.expression.as_call_expr().and_then(member) == Some("managed")),
        dependencies: vec![],
        hug_signature: String::new(),
        unresolved: None,
    };
    let mut tree = Tree {
        body,
        hints,
        review: &mut review,
        fields: vec![],
        origins: BTreeMap::new(),
        targets: calls(f, body)
            .flat_map(|call| &call.arguments.keywords)
            .filter_map(|kw| kw.arg.as_ref().map(|id| id.to_string()))
            .collect(),
    };
    let result = tree.visit(f, f.name.as_str(), "", &Link::default(), 0);
    if let Err(reason) = result {
        tree.review.unresolved = Some(reason);
        fields.clear();
    } else {
        *fields = tree.fields;
        let parts = fields
            .iter()
            .map(|field| {
                let mut s = field.name.clone();
                if let Some(ty) = &field.annotation {
                    s.push_str(&format!(": {ty}"));
                }
                if !field.required {
                    s.push_str(&format!(" = {}", field.default.as_deref().unwrap_or("...")));
                }
                s
            })
            .collect::<Vec<_>>();
        review.hug_signature = if parts.is_empty() {
            "()".into()
        } else {
            format!("(*, {})", parts.join(", "))
        };
        if let Some(annotation) = super::return_annotation(f, hints) {
            review.hug_signature.push_str(&format!(" -> {annotation}"));
        }
    }
    Some(review)
}

struct Tree<'a, 'b> {
    body: &'a [Stmt],
    hints: &'a Aliases<'b>,
    review: &'a mut Composition,
    fields: Vec<StaticField>,
    origins: BTreeMap<String, String>,
    targets: Vec<String>,
}

impl Tree<'_, '_> {
    fn visit(
        &mut self,
        f: &StmtFunctionDef,
        path: &str,
        prefix: &str,
        binding: &Link<'_>,
        depth: usize,
    ) -> Result<(), String> {
        if depth >= 32 || self.review.dependencies.len() >= 512 || path.len() > 4096 {
            return Err("Simplify the loader tree".into());
        }
        let mut links = BTreeMap::new();
        for call in calls(f, self.body) {
            if member(call) != Some("inject") {
                return Err(format!(
                    "{path}: spell the decorator as hug.inject for static review"
                ));
            }
            if !call.arguments.args.is_empty() || call.arguments.keywords.is_empty() {
                return Err(format!("{path}: name each lookup"));
            }
            for kw in &call.arguments.keywords {
                let name = kw
                    .arg
                    .as_ref()
                    .ok_or("Use explicit injection names")?
                    .as_str();
                if name.starts_with('_')
                    || links
                        .insert(
                            name,
                            link(&kw.value)
                                .ok_or("Use a named loader and literal binding options")?,
                        )
                        .is_some()
                {
                    return Err(format!("{path}: bind each public input once"));
                }
            }
        }
        if !f.parameters.posonlyargs.is_empty()
            || f.parameters.vararg.is_some()
            || f.parameters.kwarg.is_some()
        {
            return Err(format!("{path}: use named parameters"));
        }
        if binding.aliases.keys().any(|key| {
            key.starts_with('_')
                || links.contains_key(key)
                || !f.parameters.iter().any(|p| p.name().as_str() == *key)
        }) {
            return Err(format!("{path}: alias only public loader leaves"));
        }
        let (_, raw) = signature_with_aliases(f, self.hints);
        for p in f.parameters.iter().filter(|p| !p.name().starts_with('_')) {
            let name = p.name().as_str();
            let origin = format!("{path}.{name}");
            if let Some(child) = links.remove(name) {
                let mut matches = self
                    .body
                    .iter()
                    .filter_map(Stmt::as_function_def_stmt)
                    .filter(|other| other.name.as_str() == child.name);
                let loader = matches
                    .next()
                    .ok_or_else(|| format!("{origin}: unresolved loader"))?;
                if matches.next().is_some() || loader.start() >= f.start() {
                    return Err(format!("{origin}: cycle or ambiguous loader declaration"));
                }
                if !matches!(
                    loader.returns.as_deref(),
                    Some(Expr::Name(_) | Expr::Attribute(_))
                ) {
                    return Err(format!("{origin}: declare a concrete loader return class"));
                }
                if let (Some(want), Some(actual)) = (
                    p.annotation().and_then(super::annotation),
                    loader.returns.as_deref().and_then(super::annotation),
                ) {
                    let simple =
                        |ty: &str| matches!(ty, "str" | "bool" | "int" | "float" | "bytes");
                    if simple(&want) && simple(&actual) && want != actual {
                        return Err(format!(
                            "{origin}: expected {want}, loader returns {actual}"
                        ));
                    }
                }
                let label = if child.name.starts_with('_') {
                    "private loader"
                } else {
                    child.name
                };
                let branch = format!("{origin} <- {label}");
                self.review.dependencies.push(branch.clone());
                self.visit(
                    loader,
                    &branch,
                    &format!("{prefix}{}", child.prefix),
                    &child,
                    depth + 1,
                )?;
            } else {
                let public = format!(
                    "{prefix}{}",
                    binding.aliases.get(name).copied().unwrap_or(name)
                );
                if self.targets.contains(&public) {
                    return Err(format!(
                        "{origin}: choose a distinct public name for {public}"
                    ));
                }
                if !crate::library::public_identifier(&public)
                    || public != name && (redaction(name).1 || redaction(&public).1)
                {
                    return Err(format!("{origin}: choose a public, non-sensitive alias"));
                }
                for mut field in raw
                    .iter()
                    .filter(|v| v.name.split('.').next() == Some(name))
                    .cloned()
                {
                    field.name = format!("{public}{}", &field.name[name.len()..]);
                    if let Some(first) = self.origins.insert(field.name.clone(), origin.clone()) {
                        return Err(format!(
                            "{} collides at {first} and {origin}. Use hug.bind with a prefix",
                            field.name
                        ));
                    }
                    field.binding = "keyword_only";
                    field.trusted_literal = false;
                    self.fields.push(field);
                }
            }
        }
        if !links.is_empty() {
            return Err(format!("{path}: unknown injection target"));
        }
        Ok(())
    }
}
