//! Literal string enums declared in this module. Never evaluate class bodies.
use super::{bindings::Names, exports::Exports, redaction, simple_type};
use ruff_python_ast::{Expr, Stmt, StmtClassDef};
use ruff_text_size::{Ranged, TextSize};
use std::{collections::BTreeMap, rc::Rc};

#[derive(Default)]
pub(super) struct Enums<'a>(BTreeMap<&'a str, (TextSize, Rc<Definition<'a>>)>);

pub(super) struct Definition<'a> {
    members: BTreeMap<&'a str, usize>,
    pub(super) choices: Vec<String>,
    pub(super) cost: usize,
}

impl Enums<'_> {
    pub(super) fn get(&self, expr: &Expr) -> Option<&Definition<'_>> {
        let Expr::Name(name) = expr else { return None };
        let (end, def) = self.0.get(name.id.as_str())?;
        (*end < expr.start()).then_some(def)
    }

    pub(super) fn is_empty(&self) -> bool {
        self.0.is_empty()
    }

    pub(super) fn example(&self, ty: &str, value: &Expr) -> Option<usize> {
        let Expr::Attribute(attr) = value else {
            return None;
        };
        let (end, def) = self.0.get(ty)?;
        if *end >= value.start() || !std::ptr::eq(def.as_ref(), self.get(&attr.value)?) {
            return None;
        }
        def.members.get(attr.attr.as_str()).copied()
    }

    pub(super) fn member(&self, ty: &Expr, value: &Expr) -> Option<usize> {
        let Expr::Attribute(attr) = value else {
            return None;
        };
        let def = self.get(ty)?;
        if !std::ptr::eq(def, self.get(&attr.value)?) {
            return None;
        }
        def.members.get(attr.attr.as_str()).copied()
    }
}

fn definition(class: &StmtClassDef) -> Option<Definition<'_>> {
    let mut choices = Vec::new();
    let mut members = BTreeMap::new();
    let mut values = BTreeMap::new();
    for (index, stmt) in class.body.iter().enumerate() {
        if index == 0
            && matches!(stmt, Stmt::Expr(e) if matches!(e.value.as_ref(), Expr::StringLiteral(_)))
        {
            continue;
        }
        let Stmt::Assign(a) = stmt else { return None };
        let [Expr::Name(name)] = a.targets.as_slice() else {
            return None;
        };
        let id = name.id.as_str();
        if id.starts_with('_') || id == "mro" || redaction(id).1 {
            return None;
        }
        let position = match a.value.as_ref() {
            Expr::StringLiteral(lit) if !lit.value.is_implicit_concatenated() => {
                let text = lit.value.to_str();
                if text.contains(['\r', '\n']) {
                    return None;
                }
                *values.entry(text).or_insert_with(|| {
                    choices.push(text.to_owned());
                    choices.len() - 1
                })
            }
            Expr::Name(n) => *members.get(n.id.as_str())?,
            _ => return None,
        };
        if members.insert(id, position).is_some() {
            return None;
        }
    }
    let cost = choices.iter().map(|s| 24 + s.len()).sum();
    (!choices.is_empty()).then_some(Definition {
        members,
        choices,
        cost,
    })
}

pub(super) fn collect<'a>(
    body: &'a [Stmt],
    exports: &Exports<'_>,
    bindings: &mut Option<Names<'a>>,
) -> Enums<'a> {
    let mut found = Enums::default();
    let mut bases = BTreeMap::new();
    let mut modules = Vec::new();
    for stmt in body {
        match stmt {
            Stmt::ImportFrom(i) if i.level == 0 && i.module.as_deref() == Some("enum") => {
                for import in &i.names {
                    if matches!(import.name.as_str(), "Enum" | "StrEnum") {
                        bases.insert(
                            import.asname.as_ref().unwrap_or(&import.name).as_str(),
                            import.name.as_str(),
                        );
                    }
                }
            }
            Stmt::Import(i) => {
                for import in &i.names {
                    if import.name.as_str() == "enum" {
                        modules.push(import.asname.as_ref().unwrap_or(&import.name).as_str());
                    }
                }
            }
            Stmt::ClassDef(c)
                if (!bases.is_empty() || !modules.is_empty())
                    && c.decorator_list.is_empty()
                    && c.type_params.is_none() =>
            {
                let Some(args) = &c.arguments else { continue };
                let Some((base, mixins)) = args.args.split_last() else {
                    continue;
                };
                let names = bindings.get_or_insert_with(|| Names::collect(body));
                let name = c.name.as_str();
                if !args.keywords.is_empty()
                    || names.dynamic
                    || !names.unique(name)
                    || !exports.includes(name)
                    || simple_type(name).is_some()
                    || redaction(name).1
                {
                    continue;
                }
                let kind = match base {
                    Expr::Name(n) if names.unique(n.id.as_str()) => {
                        bases.get(n.id.as_str()).copied()
                    }
                    Expr::Attribute(attr) if matches!(attr.value.as_ref(),Expr::Name(n) if modules.contains(&n.id.as_str()) && names.unique(n.id.as_str())) => {
                        Some(attr.attr.as_str())
                    }
                    _ => None,
                };
                if !matches!(kind, Some("Enum" | "StrEnum"))
                    || !(mixins.is_empty()
                        || matches!(mixins, [Expr::Name(n)] if n.id=="str" && names.unbound("str") && kind==Some("Enum")))
                {
                    continue;
                }
                if let Some(def) = definition(c) {
                    found.0.insert(name, (c.end(), Rc::new(def)));
                }
            }
            Stmt::Assign(a) if !found.is_empty() => {
                let ([Expr::Name(id)], Expr::Name(other)) =
                    (a.targets.as_slice(), a.value.as_ref())
                else {
                    continue;
                };
                let name = id.id.as_str();
                if let Some((_, def)) = found.0.get(other.id.as_str()) {
                    if exports.includes(name)
                        && bindings.as_ref().is_some_and(|n| n.unique(name))
                        && !redaction(name).1
                        && simple_type(name).is_none()
                    {
                        found.0.insert(name, (a.end(), def.clone()));
                    }
                }
            }
            _ => {}
        }
    }
    found
}
