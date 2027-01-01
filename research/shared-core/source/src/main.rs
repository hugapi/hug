//! source FILE... prints each public function with its line and parameters.
//! measure_source.py does the same work in Python and compares the answers.
use ruff_python_ast::{Expr, Stmt};
use ruff_text_size::Ranged;
use std::io::Write;

fn main() {
    let mut out = std::io::BufWriter::new(std::io::stdout().lock());
    for path in std::env::args().skip(1) {
        let text = std::fs::read_to_string(&path).expect("UTF-8 source");
        let parsed = ruff_python_parser::parse_module(&text).expect("valid Python");
        for statement in &parsed.syntax().body {
            let Stmt::FunctionDef(function) = statement else {
                continue;
            };
            if function.name.starts_with('_') {
                continue;
            }
            let start = function.name.start().to_usize();
            let line = 1 + text[..start].bytes().filter(|byte| *byte == b'\n').count();
            write!(out, "{path}:{line} {}", function.name).unwrap();
            for parameter in &function.parameters {
                write!(out, " {}", parameter.name()).unwrap();
                if let Some(Expr::Name(name)) = parameter.annotation() {
                    write!(out, ":{}", name.id).unwrap();
                }
            }
            writeln!(out).unwrap();
        }
    }
}
