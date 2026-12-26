//! Explicit examples are reference HTML only, never Markdown, assets or search keywords.
use super::escape;
use crate::static_tools::{example_call, literal};
use hug_source::{read_examples, ExampleExpectation, Symbol};
use std::fmt::Write;

pub(super) fn render(symbol: &Symbol) -> Result<String, String> {
    let catalog = read_examples(symbol)?;
    if let Some(issue) = catalog.issues.first() {
        return Err(format!(
            "{}: {issue} Review hug inspect TARGET --examples.",
            symbol.name
        ));
    }
    if catalog.cases.is_empty() {
        return Ok(String::new());
    }
    let mut html = String::from("<h2>Examples</h2><p>From source. No examples were run.</p><ol>");
    for case in catalog.cases {
        let example = case.example;
        html.push_str("<li>");
        if let Some(name) = &example.name {
            write!(html, "<strong>{}</strong> ", escape(name)).unwrap();
        }
        let origin = match example.source {
            "decorator" => format!("Decorator on line {}", example.line),
            "doctest" => format!("Doctest on line {}", example.line),
            _ => format!("Companion · {}", case.id),
        };
        write!(
            html,
            "<small>{}</small><pre><code>{}</code></pre>",
            escape(&origin),
            escape(&example_call(symbol, &example))
        )
        .unwrap();
        match example.expectation {
            ExampleExpectation::Unspecified => html.push_str("<p>Inputs only</p>"),
            ExampleExpectation::Returns(value) => write!(
                html,
                "<p>Expected result <code>{}</code></p>",
                escape(&literal(&value))
            )
            .unwrap(),
            ExampleExpectation::Raises(name) => write!(
                html,
                "<p>Expected exception <code>{}</code></p>",
                escape(&name)
            )
            .unwrap(),
        }
        html.push_str("</li>");
    }
    html.push_str("</ol>");
    Ok(html)
}
