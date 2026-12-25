//! Inline script metadata (HOPE 322). Only comments are eligible. Parsing
//! never evaluates markers, accesses the environment or resolves packages.
use pep440_rs::VersionSpecifiers;
use pep508_rs::Requirement;
use ruff_python_ast::token::Tokens;
use ruff_text_size::{Ranged, TextRange};
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize)]
pub struct ScriptMetadata {
    pub line: usize,
    pub requires_python: Option<String>,
    pub dependencies: Vec<String>,
}

// Never forward TOML, parser errors containing excerpts, or tool configuration
// to reports. These can contain private index URLs or authentication data.
#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "kebab-case")]
struct Block {
    requires_python: Option<toml::Spanned<String>>,
    #[serde(default)]
    dependencies: Vec<toml::Spanned<String>>,
    #[serde(rename = "tool")]
    _tool: Option<toml::Table>,
}

pub(super) struct Issue {
    pub(super) range: TextRange,
    pub(super) previous: Option<TextRange>,
    pub(super) reason: &'static str,
}

const START: &str = "# /// script";
const END: &str = "# ///";
const DUPLICATE: &str = "Duplicate script metadata. Keep a single # /// script block.";

pub(super) fn read(source: &str, tokens: &Tokens) -> Result<Option<ScriptMetadata>, Issue> {
    if !source.contains(START) {
        return Ok(None);
    }
    let mut first = None;
    let mut result = None;
    for token in tokens.iter().filter(|token| token.kind().is_comment()) {
        let start = token.start().to_usize();
        let header = &source[token.range()];
        if !header.starts_with(START) || (start != 0 && source.as_bytes()[start - 1] != b'\n') {
            continue;
        }
        if header != START {
            if header.trim_end() == START {
                return Err(Issue {
                    range: token.range(),
                    previous: None,
                    reason: "Remove trailing whitespace after # /// script.",
                });
            }
            continue;
        }
        if first.is_some() {
            return Err(Issue {
                range: token.range(),
                previous: first,
                reason: DUPLICATE,
            });
        }
        first = Some(token.range());

        // The final delimiter in an uninterrupted run wins. A TOML multiline
        // string can itself contain a line reading '///'.
        let mut comments = vec![];
        let mut end = None;
        let mut offset = token.end().to_usize() + 1;
        for line in source.get(offset..).unwrap_or("").lines() {
            let content = match line {
                "#" => "",
                _ => match line.strip_prefix("# ") {
                    Some(content) => content,
                    None => break,
                },
            };
            let range = TextRange::new(
                (offset as u32).into(),
                ((offset + line.len()) as u32).into(),
            );
            if line == START {
                return Err(Issue {
                    range,
                    previous: first,
                    reason: DUPLICATE,
                });
            }
            if line == END {
                end = Some(comments.len());
            }
            comments.push((content, range));
            offset += line.len() + 1;
        }
        let end = end.ok_or(Issue {
            range: token.range(),
            previous: None,
            reason:
                "Unclosed script metadata. Prefix content lines with '# ' and close with '# ///'.",
        })?;
        let line = 1 + super::newlines(&source[..start]);
        result = Some(parse(&comments[..end], line, token.range())?);
    }
    Ok(result)
}

fn parse(
    comments: &[(&str, TextRange)],
    line: usize,
    header: TextRange,
) -> Result<ScriptMetadata, Issue> {
    let mut data = String::new();
    let mut lines = Vec::new();
    for (content, range) in comments {
        lines.push((data.len(), *range));
        data.push_str(content);
        data.push('\n');
    }
    let invalid = |offset: usize, reason| {
        let row = lines.partition_point(|(start, _)| *start <= offset);
        let range = if row == 0 { header } else { lines[row - 1].1 };
        Issue {
            range,
            previous: None,
            reason,
        }
    };
    let block: Block = toml::from_str(&data).map_err(|error| {
        invalid(
            error.span().map_or(0, |s| s.start),
            "Invalid script metadata. Use TOML with a requires-python string, \
             dependencies array of strings or [tool] table.",
        )
    })?;
    if let Some(spec) = &block.requires_python {
        let value = spec.get_ref();
        if value.chars().any(char::is_control) || value.parse::<VersionSpecifiers>().is_err() {
            return Err(invalid(
                spec.span().start,
                "Invalid requires-python version specifier. Try '>=3.12'.",
            ));
        }
    }
    for dependency in &block.dependencies {
        let value = dependency.get_ref();
        if value.split(';').next().is_some_and(|s| s.contains('@')) {
            return Err(invalid(
                dependency.span().start,
                "Direct URL dependencies are unsupported. Use a package name and version constraint.",
            ));
        }
        if value.chars().any(char::is_control) || value.parse::<Requirement>().is_err() {
            return Err(invalid(
                dependency.span().start,
                "Invalid script dependency. Use a Python package specifier such as 'pillow>=10'.",
            ));
        }
    }
    Ok(ScriptMetadata {
        line,
        requires_python: block.requires_python.map(toml::Spanned::into_inner),
        dependencies: block
            .dependencies
            .into_iter()
            .map(toml::Spanned::into_inner)
            .collect(),
    })
}
