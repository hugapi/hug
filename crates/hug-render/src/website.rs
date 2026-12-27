//! A CSS subset for composed HTML sites. No stylesheet, asset or network lookup.
//! The compiler emits one scoped rule per selected element. The editor's review
//! is data only and is never treated as trusted stylesheet output.
use serde::{Deserialize, Serialize};
use std::{collections::BTreeSet, fmt::Write, path::Path};
use toml::Spanned;

const SCOPE: &str = ".hug.composed main";
const FORMAT: &str = "Use [_html] with version = 1 and a css string in the sibling .hug.toml.";
const UNSUPPORTED: &str =
    "Use plain scoped rules only. Imports, URLs, escapes and external resources are unavailable.";
const MANUAL: &str =
    "Edit this [_html] declaration by hand to preserve its comments and other settings.";

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct Review {
    pub version: u8,
    pub css: String,
    pub scope: String,
    pub selectors: Vec<String>,
    pub resources: Vec<String>,
}

#[derive(Deserialize)]
struct Document {
    _html: Option<Spanned<Styles>>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Styles {
    version: Spanned<u8>,
    css: Spanned<String>,
}

fn read(text: &str) -> Result<Option<Spanned<Styles>>, String> {
    if text.len() > 65536 {
        return Err("Limit the companion .hug.toml to 64 KiB.".into());
    }
    let document: Document = toml::from_str(text).map_err(|_| FORMAT)?;
    if let Some(style) = &document._html {
        if *style.get_ref().version.get_ref() != 1 {
            return Err(FORMAT.into());
        }
    }
    Ok(document._html)
}

fn bounded(value: &str, unit: &str, low: f64, high: f64) -> bool {
    let Some(n) = value.strip_suffix(unit) else {
        return false;
    };
    n.len() <= 6
        && n.bytes().all(|b| b.is_ascii_digit() || b == b'.')
        && !n.ends_with('.')
        && n.parse::<f64>().is_ok_and(|v| (low..=high).contains(&v))
}

fn compile(css: &str) -> Result<(String, Vec<String>), String> {
    if css.len() > 4096 || css.trim().is_empty() {
        return Err("Provide 1 to 4096 bytes of scoped CSS or reset the website style.".into());
    }
    if !css
        .bytes()
        .all(|c| c.is_ascii_alphanumeric() || b" \t\n\r-.:;#{}".contains(&c))
    {
        return Err(UNSUPPORTED.into());
    }
    let mut output = String::new();
    let mut selectors = Vec::new();
    let mut tail = css.trim();
    while !tail.is_empty() {
        let (selector, body) = tail.split_once('{').ok_or(UNSUPPORTED)?;
        let selector = selector.trim();
        let (declarations, rest) = body.split_once('}').ok_or(UNSUPPORTED)?;
        tail = rest.trim();
        let group = match selector {
            ".row" | ".column" | ".reader" => true,
            "h1" | "h2" | "h3" | "h4" | "h5" | "h6" | "p" | ".page-link" => false,
            _ => {
                return Err("Choose h1 through h6, p, .page-link, .row, .column or .reader.".into())
            }
        };
        if selectors.iter().any(|s| s == selector) {
            return Err("Combine declarations for each website selector in a single rule.".into());
        }
        selectors.push(selector.to_owned());
        // Keep announcement, status, destructive action and error copy unchanged.
        let target = if selector == "p" {
            "p:not([class]):not(form *)"
        } else {
            selector
        };
        write!(output, "{SCOPE} {target}{{").unwrap();
        let declarations = declarations.trim().trim_end_matches(';');
        let mut keys = BTreeSet::new();
        for declaration in declarations.split(';') {
            let (key, value) = declaration.split_once(':').ok_or(UNSUPPORTED)?;
            let (key, value) = (key.trim(), value.trim());
            if !keys.insert(key) {
                return Err("Use each property only once in a website rule.".into());
            }
            let valid = match key {
                "gap" if group => bounded(value, "rem", 0.5, 3.),
                "color" if !group => {
                    crate::Site {
                        accent: Some(value.into()),
                        ..Default::default()
                    }
                    .validate()?;
                    true
                }
                "font-family" if !group => {
                    matches!(value, "serif" | "system-ui" | "sans-serif" | "monospace")
                }
                "font-size" if !group => bounded(value, "rem", 1., 3.),
                "line-height" if !group => bounded(value, "", 1.2, 2.),
                "font-weight" if !group => matches!(value, "400" | "500" | "600" | "700" | "800"),
                "text-align" if !group => matches!(value, "start" | "center" | "end"),
                _ => false,
            };
            if !valid {
                return Err(if group {
                    "Choose gap from 0.5rem to 3rem for rows, columns or readers."
                } else {
                    "Use a readable color, font-family, font-size (1–3rem), font-weight, line-height (1.2–2) or text-align."
                }.into());
            }
            write!(output, "{key}:{value};").unwrap();
        }
        output.push('}');
    }
    Ok((output, selectors))
}

/// Inspect complete companion text without reading files or importing the application.
pub fn describe(text: &str) -> Result<Option<Review>, String> {
    read(text)?
        .map(|style| {
            let css = style.into_inner().css.into_inner().replace("\r\n", "\n");
            let (_, selectors) = compile(&css)?;
            Ok(Review {
                version: 1,
                css,
                scope: SCOPE.into(),
                selectors,
                resources: vec![],
            })
        })
        .transpose()
}

pub(crate) fn stylesheet(text: &str) -> Result<String, String> {
    match read(text)? {
        Some(style) => compile(style.get_ref().css.get_ref()).map(|(rules, _)| rules),
        None => Ok(String::new()),
    }
}

impl crate::PreparedSite {
    /// Attach a reviewed HTML theme at a trusted web launch only.
    pub fn with_website(mut self, source: &Path) -> Result<Self, String> {
        if let Some(bytes) = crate::presentation_source(source)? {
            let text = std::str::from_utf8(&bytes).map_err(|_| FORMAT)?;
            self.css.push_str(&stylesheet(text)?);
        }
        Ok(self)
    }
}

/// Return only proposed bytes. The caller reviews the diff, checks the source
/// and settings again before saving, then owns undo and recovery.
pub fn plan(text: &str, css: Option<&str>) -> Result<String, String> {
    let previous = read(text)?;
    let mut output = text.to_owned();
    let newline = if text.contains("\r\n") { "\r\n" } else { "\n" };
    let normalized = css.map(|style| style.replace("\r\n", "\n"));
    if let Some(css) = &normalized {
        compile(css)?;
        let prefix = if css.starts_with('\n') { newline } else { "" };
        let value = format!("'''{prefix}{}'''", css.replace('\n', newline));
        if let Some(old) = previous {
            let field = &old.get_ref().css;
            if field.get_ref().replace("\r\n", "\n") != *css {
                output.replace_range(field.span(), &value);
            }
        } else {
            if !output.is_empty() && !output.ends_with('\n') {
                output.push_str(newline);
            }
            write!(
                output,
                "[_html]{newline}version = 1{newline}css = {value}{newline}"
            )
            .unwrap();
        }
    } else if let Some(old) = previous {
        let start = old.span().start;
        if !text[start..].starts_with("[_html]") {
            return Err(MANUAL.into());
        }
        let mut remove = Vec::with_capacity(3);
        remove.push(start..start + "[_html]".len());
        for (name, span) in [
            ("version", old.get_ref().version.span()),
            ("css", old.get_ref().css.span()),
        ] {
            let line = text[..span.start].rfind('\n').map_or(0, |i| i + 1);
            if text[line..span.start]
                .trim()
                .strip_suffix('=')
                .map(str::trim)
                != Some(name)
            {
                return Err(MANUAL.into());
            }
            remove.push(line..span.end);
        }
        remove.sort_by_key(|span| span.start);
        for mut span in remove.into_iter().rev() {
            if text[span.end..].starts_with(newline) {
                span.end += newline.len();
            }
            output.replace_range(span, "");
        }
    }
    if describe(&output)?.map(|r| r.css) != normalized {
        return Err(MANUAL.into());
    }
    Ok(output)
}
