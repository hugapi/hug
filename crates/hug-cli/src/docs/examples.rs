//! Explicit examples are reference HTML only, never Markdown, assets or search keywords.
use super::{escape, project};
use crate::static_tools::{example_call, typed_literal};
use hug_source::{read_examples, ExampleCatalog, ExampleExpectation, Symbol};
use std::{fmt::Write, path::Path};

fn checked(root: &Path, symbol: &Symbol) -> Result<ExampleCatalog, String> {
    let catalog = read_examples(symbol)?;
    if let Some(issue) = catalog.issues.first() {
        let target = project::target(&project::relative(root, symbol)?, &symbol.name);
        return Err(format!("{issue} Review hug inspect {target} --examples."));
    }
    Ok(catalog)
}

/// Show publication scope without printing user-supplied labels or values.
/// Build the whole report before printing, just as export validates before writing.
pub(super) fn explain(
    root: &Path,
    config: &project::Config,
    report: &mut String,
) -> Result<(), String> {
    let mut total = 0;
    for symbol in project::symbols(root, config)? {
        let path = project::relative(root, &symbol)?;
        let cases = checked(root, &symbol)?.cases;
        if cases.is_empty() {
            continue;
        }
        total += cases.len();
        let mut decorators = 0;
        let mut doctests = 0;
        let mut companions = 0;
        let mut inputs = 0;
        let mut returns = 0;
        let mut raises = 0;
        for case in cases {
            match case.example.source {
                "decorator" => decorators += 1,
                "doctest" => doctests += 1,
                _ => companions += 1,
            }
            match case.example.expectation {
                ExampleExpectation::Unspecified => inputs += 1,
                ExampleExpectation::Returns(_) => returns += 1,
                ExampleExpectation::Raises(_) => raises += 1,
            }
        }
        let target = project::target(&path, &symbol.name);
        write!(
            report,
            "\n\nhug inspect {target} --examples\n  \
             Decorators {decorators} · Doctests {doctests} · Companion cases {companions}\n  \
             Inputs only {inputs} · Expected results {returns} · Expected exceptions {raises}"
        )
        .unwrap();
    }
    write!(
        report,
        "\n\nExamples selected for export: {total}. Review labels, inputs and expectations before sharing.\n\
         Guides and docstrings are included even without --examples."
    )
    .unwrap();
    Ok(())
}

pub(super) fn render(root: &Path, symbol: &Symbol) -> Result<String, String> {
    let catalog = checked(root, symbol)?;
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
                escape(&typed_literal(
                    &value,
                    example.typed_return,
                    symbol.return_type.as_deref()
                ))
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
