//! Conservative candidates, never instructions to rewrite another Python binding.
use crate::Workspace;
use hug_source::ByteSpan;
use ruff_python_ast::{
    visitor::source_order::{self, SourceOrderVisitor},
    Expr, Identifier, Stmt,
};
use ruff_text_size::{Ranged, TextRange};
use serde::Serialize;

#[derive(Debug, Serialize)]
pub struct PageReference {
    pub path: String,
    pub line: usize,
    pub span: ByteSpan,
    pub kind: &'static str,
}

struct Scan<'a> {
    file: &'a str,
    name: &'a str,
    address: Option<&'a str>,
    skip: Option<TextRange>,
    lines: Vec<usize>,
    matches: Vec<PageReference>,
}

impl Scan<'_> {
    fn record(&mut self, node: &impl Ranged, kind: &'static str) {
        let start = node.start().to_usize();
        self.matches.push(PageReference {
            path: self.file.into(),
            line: self.lines.partition_point(|n| *n <= start),
            span: ByteSpan {
                start,
                end: node.end().to_usize(),
            },
            kind,
        });
    }
}

// Use parsed Python names for NFKC equality. Keep original byte ranges for navigation.
impl<'a> SourceOrderVisitor<'a> for Scan<'_> {
    fn visit_identifier(&mut self, id: &'a Identifier) {
        if id.as_str() == "*" {
            self.record(id, "wildcard");
        } else if id.as_str() == self.name && Some(id.range()) != self.skip {
            self.record(id, "identifier");
        }
    }

    fn visit_expr(&mut self, expr: &'a Expr) {
        match expr {
            Expr::Name(n) if n.id.as_str() == self.name => self.record(expr, "identifier"),
            Expr::StringLiteral(s)
                if s.value.to_str() == self.name || Some(s.value.to_str()) == self.address =>
            {
                self.record(expr, "literal")
            }
            Expr::Attribute(a) if a.attr.as_str() == "__dict__" => self.record(expr, "dynamic"),
            Expr::Call(c) => {
                let called = match c.func.as_ref() {
                    Expr::Name(n) => n.id.as_str(),
                    Expr::Attribute(a) => a.attr.as_str(),
                    _ => "",
                };
                if matches!(called, "exec" | "eval" | "globals" | "locals" | "vars")
                    || (matches!(called, "getattr" | "setattr" | "delattr" | "hasattr")
                        && !matches!(c.arguments.args.get(1), Some(Expr::StringLiteral(_))))
                {
                    self.record(&*c.func, "dynamic");
                }
            }
            _ => {}
        }
        source_order::walk_expr(self, expr);
    }
}

pub(super) fn scan(
    file: &str,
    text: &str,
    name: &str,
    omit_definition: bool,
    address: Option<&str>,
) -> Result<Vec<PageReference>, String> {
    let parsed = ruff_python_parser::parse_module(text)
        .map_err(|_| format!("Check Python syntax in {file} before reviewing references."))?;
    let body = &parsed.syntax().body;
    let skip = body.iter().find_map(|stmt| match stmt {
        Stmt::FunctionDef(f) if omit_definition && f.name.as_str() == name => Some(f.name.range()),
        _ => None,
    });
    let mut scan = Scan {
        file,
        name,
        address,
        skip,
        lines: std::iter::once(0)
            .chain(
                text.match_indices(['\r', '\n'])
                    .filter(|(i, _)| !text[*i..].starts_with("\r\n"))
                    .map(|(i, _)| i + 1),
            )
            .collect(),
        matches: vec![],
    };
    scan.visit_body(body);
    Ok(scan.matches)
}

pub(super) fn workspace(
    files: &Workspace,
    path: &str,
    source: &str,
    page: &str,
    address: Option<&str>,
) -> Result<Vec<PageReference>, String> {
    let mut matches = vec![];
    for (file, text) in files {
        if file.ends_with(".py") {
            let input = if file == path { source } else { text };
            matches.extend(scan(file, input, page, file == path, address)?);
        }
    }
    Ok(matches)
}
