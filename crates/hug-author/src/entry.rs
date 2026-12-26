//! Preserve the selected application module and add only missing imports.
use ruff_python_ast::{
    visitor::{self, Visitor},
    Expr, Stmt,
};
use ruff_text_size::Ranged;
use std::collections::{BTreeMap, BTreeSet};

pub(super) type Imports = BTreeMap<String, BTreeSet<String>>;

struct Uses<'a> {
    pending: &'a BTreeSet<&'a str>,
    conflict: bool,
}
impl<'a> Visitor<'a> for Uses<'_> {
    fn visit_expr(&mut self, expr: &'a Expr) {
        if let Expr::Name(n) = expr {
            self.conflict |= self.pending.contains(n.id.as_str());
        }
        visitor::walk_expr(self, expr);
    }
}

pub(super) fn prepare(
    source: &str,
    name: Option<&str>,
    imports: Imports,
) -> Result<String, String> {
    with_binding(source, name, imports, None)
}

pub(super) fn with_binding(
    source: &str,
    name: Option<&str>,
    mut imports: Imports,
    binding: Option<&str>,
) -> Result<String, String> {
    if source.len() > 16 * 1024 * 1024 {
        return Err("Select a smaller entry module.".into());
    }
    let parsed = ruff_python_parser::parse_module(source)
        .map_err(|_| "Fix the application syntax before adding a page.")?;
    let mut insertion = None;
    let mut existing = BTreeSet::new();
    let mut leading = true;
    for (i, stmt) in parsed.syntax().body.iter().enumerate() {
        match stmt {
            Stmt::Expr(s) if i == 0 && matches!(&*s.value, Expr::StringLiteral(_)) => continue,
            Stmt::Import(group) => {
                for alias in &group.names {
                    existing.insert(
                        alias
                            .asname
                            .as_ref()
                            .map_or_else(|| alias.name.split('.').next().unwrap(), |n| n.as_str()),
                    );
                    if leading && alias.name.as_str() == "hug" && alias.asname.is_none() {
                        insertion = Some(stmt.end().to_usize());
                    }
                }
            }
            Stmt::ImportFrom(group) => {
                for alias in &group.names {
                    existing.insert(alias.asname.as_ref().unwrap_or(&alias.name).as_str());
                    if group.level == 0 && alias.asname.is_none() {
                        if let Some(names) = group
                            .module
                            .as_ref()
                            .and_then(|m| imports.get_mut(m.as_str()))
                        {
                            names.remove(alias.name.as_str());
                        }
                    }
                }
            }
            Stmt::FunctionDef(f) => {
                existing.insert(f.name.as_str());
                leading = false;
            }
            Stmt::ClassDef(c) => {
                existing.insert(c.name.as_str());
                leading = false;
            }
            _ => leading = false,
        }
        if leading && insertion.is_some() {
            insertion = Some(stmt.end().to_usize());
        }
    }
    let end = insertion.ok_or("Choose an entry with a direct import hug in its import section.")?;
    let pending = imports
        .values()
        .flatten()
        .map(String::as_str)
        .chain(name)
        .collect::<BTreeSet<_>>();
    let mut uses = Uses {
        pending: &pending,
        conflict: false,
    };
    uses.visit_body(&parsed.syntax().body);
    if uses.conflict || !existing.is_disjoint(&pending) {
        return Err(
            "A new name would change another binding or reference in this application.".into(),
        );
    }
    let mut output = source.to_owned();
    let offset = source[end..]
        .find('\n')
        .map_or(source.len(), |n| end + n + 1);
    let suffix = source[end..offset].trim();
    if !suffix.is_empty() && !suffix.starts_with('#') {
        return Err("Keep imports on their own lines before adding a page.".into());
    }
    let newline = if source.contains("\r\n") {
        "\r\n"
    } else {
        "\n"
    };
    let mut extra = String::new();
    if !source[..offset].ends_with('\n') {
        extra.push_str(newline);
    }
    for (module, names) in imports {
        if !names.is_empty() {
            extra.push_str(&format!(
                "from {module} import {}{newline}",
                names.into_iter().collect::<Vec<_>>().join(", ")
            ));
        }
    }
    if let Some(binding) = binding {
        extra.push_str(newline);
        extra.push_str(binding);
        extra.push_str(newline);
    }
    output.insert_str(offset, &extra);
    if name.is_some() && !output.ends_with('\n') {
        output.push_str(newline);
    }
    Ok(output)
}
