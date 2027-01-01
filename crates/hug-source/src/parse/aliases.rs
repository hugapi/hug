//! Direct public Literal and Annotated assignments in the current module.
use super::{
    bindings::Names, exports::Exports, nullable_member, redaction, simple_type, typing_name,
};
use ruff_python_ast::{Expr, Stmt};
use ruff_text_size::{Ranged, TextSize};
use std::collections::BTreeMap;

#[derive(Default)]
pub(crate) struct Aliases<'a> {
    pub(super) enums: super::enums::Enums<'a>,
    pub(super) outputs: super::outputs::Outputs,
    pub(super) records: super::records::Records<'a>,
    pub(super) values: BTreeMap<&'a str, &'a Expr>,
    constructors: BTreeMap<&'a str, TextSize>,
    literal: Option<TextSize>,
    typing: Option<TextSize>,
    pub(super) hug: Option<TextSize>,
    annotated: Option<TextSize>,
    pydantic: BTreeMap<&'a str, (&'a str, TextSize)>,
    bytes_unbound: bool,
    str_unbound: bool,
    int_unbound: bool,
    float_unbound: bool,
}

impl Aliases<'_> {
    pub(crate) fn constructor(&self, expr: &Expr, name: &str) -> bool {
        matches!(expr, Expr::Name(n) if n.id == name && self.constructors.get(name).is_some_and(|at| *at < expr.start()))
    }

    pub(crate) fn enum_result(&self, hint: &Expr, value: &Expr) -> Option<String> {
        let index = self.enums.member(hint, value)?;
        let text = self.enums.get(hint)?.choices.get(index)?;
        (text.len() <= 4096).then(|| text.clone())
    }

    pub(crate) fn choice(&self, ty: &str, expr: &Expr) -> Option<usize> {
        self.enums.example(ty, expr)
    }

    /// Only recognize names imported once and before use. Do not import a
    /// package or resolve attributes dynamically during source inspection.
    pub(super) fn pydantic_member<'a>(&'a self, expr: &'a Expr) -> Option<&'a str> {
        let (name, attr) = match expr {
            Expr::Name(n) => (n, None),
            Expr::Attribute(a) => (a.value.as_name_expr()?, Some(a.attr.as_str())),
            _ => return None,
        };
        let &(imported, start) = self.pydantic.get(name.id.as_str())?;
        if start >= expr.start() {
            return None;
        }
        match (imported, attr) {
            ("pydantic", member) => member,
            (member, None) => Some(member),
            _ => None,
        }
    }

    pub(super) fn trusted_file(&self, annotated: &Expr) -> bool {
        self.bytes_unbound && self.trusted_annotation(annotated)
    }

    pub(super) fn trusted_text(&self, expr: &Expr) -> bool {
        self.str_unbound
            && matches!(expr, Expr::Subscript(sub) if self.trusted_annotation(&sub.value))
    }

    pub(super) fn trusted_scalar(&self, annotated: &Expr, scalar: &str) -> bool {
        self.trusted_annotation(annotated)
            && match scalar {
                "int" => self.int_unbound,
                "float" => self.float_unbound,
                "str" => self.str_unbound,
                _ => false,
            }
    }

    fn trusted_annotation(&self, annotated: &Expr) -> bool {
        self.typing_annotation(annotated) && self.hug.is_some_and(|at| at < annotated.start())
    }

    pub(super) fn typing_annotation(&self, annotated: &Expr) -> bool {
        let import = match annotated {
            Expr::Name(_) => self.annotated,
            Expr::Attribute(_) => self.typing,
            _ => None,
        };
        import.is_some_and(|at| at < annotated.start())
    }

    // Offering choices for publication needs stronger evidence than a
    // syntactic Literal-shaped hint. Require a unique typing import.
    pub(super) fn trusted_literal(&self, expr: &Expr) -> bool {
        let Expr::Subscript(sub) = expr else {
            return false;
        };
        let import = match sub.value.as_ref() {
            Expr::Name(_) => self.literal,
            Expr::Attribute(_) => self.typing,
            _ => None,
        };
        import.is_some_and(|at| at < expr.start())
    }
}

pub(super) fn collect<'a>(
    body: &'a [Stmt],
    exports: &Exports<'_>,
    bindings: &mut Option<Names<'a>>,
) -> Aliases<'a> {
    let mut aliases = Aliases::default();
    for stmt in body {
        match stmt {
            Stmt::ImportFrom(i) if i.level == 0 => {
                for a in &i.names {
                    if a.asname.is_none()
                        && matches!(
                            (i.module.as_deref(), a.name.as_str()),
                            (Some("decimal"), "Decimal") | (Some("datetime"), "date")
                        )
                    {
                        let names = bindings.get_or_insert_with(|| Names::collect(body));
                        if !names.dynamic && names.unique(&a.name) {
                            aliases.constructors.insert(a.name.as_str(), i.end());
                        }
                    }
                }
            }
            _ => {}
        }
        match stmt {
            Stmt::ImportFrom(i)
                if i.level == 0 && i.module.as_ref().is_some_and(|m| m == "pydantic") =>
            {
                for alias in &i.names {
                    let name = alias.asname.as_ref().unwrap_or(&alias.name);
                    aliases
                        .pydantic
                        .insert(name.as_str(), (alias.name.as_str(), i.start()));
                }
            }
            Stmt::ImportFrom(i)
                if i.level == 0 && i.module.as_ref().is_some_and(|m| m == "typing") =>
            {
                if i.names
                    .iter()
                    .any(|a| a.name.as_str() == "Literal" && a.asname.is_none())
                {
                    aliases.literal = Some(i.start());
                }
                if i.names
                    .iter()
                    .any(|a| a.name.as_str() == "Annotated" && a.asname.is_none())
                {
                    aliases.annotated = Some(i.start());
                }
            }
            Stmt::Import(i) => {
                for alias in i.names.iter().filter(|a| a.name.as_str() == "pydantic") {
                    let name = alias.asname.as_ref().unwrap_or(&alias.name);
                    aliases
                        .pydantic
                        .insert(name.as_str(), ("pydantic", i.start()));
                }
                if i.names
                    .iter()
                    .any(|a| a.name.as_str() == "typing" && a.asname.is_none())
                {
                    aliases.typing = Some(i.start());
                }
                if i.names
                    .iter()
                    .any(|a| a.name.as_str() == "hug" && a.asname.is_none())
                {
                    aliases.hug = Some(i.start());
                }
            }
            Stmt::Assign(a) => {
                let ([Expr::Name(name)], Expr::Subscript(sub)) =
                    (a.targets.as_slice(), a.value.as_ref())
                else {
                    continue;
                };
                if !matches!(typing_name(&sub.value), Some("Literal" | "Annotated")) {
                    continue;
                }
                let origin = match sub.value.as_ref() {
                    Expr::Name(n) if n.id == "Literal" && aliases.literal.is_some() => "Literal",
                    Expr::Name(n) if n.id == "Annotated" && aliases.annotated.is_some() => {
                        "Annotated"
                    }
                    Expr::Attribute(_) if aliases.typing.is_some() => "typing",
                    _ => continue,
                };
                // Deferred annotations can see later assignments. Never choose
                // between bindings, even if the declarations look identical.
                let names = bindings.get_or_insert_with(|| Names::collect(body));
                let id = name.id.as_str();
                if !names.dynamic
                    && names.unique(origin)
                    && names.unique(id)
                    && simple_type(id).is_none()
                    && exports.includes(id)
                    && !redaction(id).1
                {
                    aliases.values.insert(id, a.value.as_ref());
                }
            }
            _ => {}
        }
    }
    if aliases.hug.is_some()
        || !aliases.pydantic.is_empty()
        || aliases.literal.is_some()
        || aliases.typing.is_some()
        || aliases.annotated.is_some()
    {
        let names = bindings.get_or_insert_with(|| Names::collect(body));
        aliases
            .pydantic
            .retain(|name, _| !names.dynamic && names.unique(name));
        aliases.bytes_unbound = names.unbound("bytes");
        aliases.str_unbound = names.unbound("str");
        aliases.int_unbound = names.unbound("int");
        aliases.float_unbound = names.unbound("float");
        if names.dynamic || !names.unique("hug") {
            aliases.hug = None;
        }
        if names.dynamic || !names.unique("Annotated") {
            aliases.annotated = None;
        }
        if names.dynamic || !names.unique("Literal") {
            aliases.literal = None;
        }
        if names.dynamic || !names.unique("typing") {
            aliases.typing = None;
        }
    }
    // A large choice set can be referenced thousands of times in a small
    // file. Bound expansion before copying values into per-field evidence.
    // Count the whole module so target selection and hover stay consistent.
    aliases.enums = super::enums::collect(body, exports, bindings);
    if !aliases.values.is_empty() || !aliases.enums.is_empty() {
        let mut remaining = 4 * 1024 * 1024usize;
        for stmt in body {
            let Stmt::FunctionDef(f) = stmt else { continue };
            for param in f.parameters.iter() {
                let Some(expr) = param.annotation() else {
                    continue;
                };
                // Mirror parameter() while charging both a documented alias
                // and any named choice set its underlying type references.
                let ty = super::prose::bare(expr, &aliases);
                let member = nullable_member(ty).unwrap_or(ty);
                let base = super::prose::bare(member, &aliases);
                let mut previous = None;
                for reference in [expr, ty, member, base] {
                    let Expr::Name(n) = reference else { continue };
                    if previous == Some(n.start()) {
                        continue;
                    }
                    previous = Some(n.start());
                    let cost = aliases.enums.get(reference).map_or(0, |def| def.cost)
                        + aliases
                            .values
                            .get(n.id.as_str())
                            .map_or(0, |value| value.range().len().to_usize());
                    let Some(rest) = remaining.checked_sub(cost) else {
                        return Aliases::default();
                    };
                    remaining = rest;
                }
            }
        }
    }
    aliases.outputs = super::outputs::collect(body, exports, bindings, &aliases);
    aliases.records = super::records::collect(body, exports, bindings, &aliases);
    aliases
}
