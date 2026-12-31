//! Explicit projection. Ordinary discovery never reads companions.
use crate::{
    examples::accepts, valid_link_label, Example, ExampleExpectation, ExampleValue, Symbol,
};
use serde::{
    de::{Error, MapAccess, Visitor},
    Deserialize, Deserializer, Serialize,
};
use std::{
    collections::BTreeMap,
    fmt, fs,
    io::{ErrorKind, Read},
};
#[path = "example_edits.rs"]
pub mod example_edits;

pub const EXAMPLE_LIMIT: usize = 65536;
#[derive(Serialize)]
pub struct ExampleCatalog {
    pub version: u8,
    pub cases: Vec<ExampleCase>,
    pub issues: Vec<String>,
}
#[derive(Serialize)]
pub struct ExampleCase {
    pub id: String,
    #[serde(flatten)]
    pub example: Example,
}
#[derive(Deserialize, Serialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct Companion {
    version: u8,
    cases: Vec<Entry>,
}
#[derive(Deserialize, Serialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct Entry {
    id: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    name: Option<String>,
    #[serde(deserialize_with = "unique")]
    inputs: BTreeMap<String, ExampleValue>,
    expectation: ExampleExpectation,
}
fn unique<'de, D: Deserializer<'de>>(
    decoder: D,
) -> Result<BTreeMap<String, ExampleValue>, D::Error> {
    struct Inputs;
    impl<'de> Visitor<'de> for Inputs {
        type Value = BTreeMap<String, ExampleValue>;
        fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
            f.write_str("unique named inputs")
        }
        fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<Self::Value, A::Error> {
            let mut result = BTreeMap::new();
            while let Some((key, value)) = map.next_entry()? {
                if result.insert(key, value).is_some() {
                    return Err(A::Error::custom("duplicate example input"));
                }
            }
            Ok(result)
        }
    }
    decoder.deserialize_map(Inputs)
}
/// Check integer tokens before decoding bounded example JSON. serde_json
/// otherwise turns some overflowing integers into f64, losing their kind
/// and precision. The caller must still deserialize to validate the JSON.
pub fn example_integers_fit(bytes: &[u8]) -> bool {
    let mut quoted = false;
    let mut i = 0;
    while let Some(&byte) = bytes.get(i) {
        i += 1;
        match byte {
            b'"' => quoted = !quoted,
            b'\\' if quoted => i += 1,
            b'-' | b'0'..=b'9' if !quoted => {
                let start = i - 1;
                let mut integer = true;
                while let Some(b'0'..=b'9' | b'.' | b'e' | b'E' | b'+' | b'-') = bytes.get(i) {
                    integer &= !matches!(bytes[i], b'.' | b'e' | b'E');
                    i += 1;
                }
                if integer
                    && !std::str::from_utf8(&bytes[start..i])
                        .is_ok_and(|token| token.parse::<i64>().is_ok())
                {
                    return false;
                }
            }
            _ => {}
        }
    }
    true
}

impl Companion {
    fn parse(text: &str) -> Option<Self> {
        (text.len() <= EXAMPLE_LIMIT && example_integers_fit(text.as_bytes()))
            .then(|| serde_json::from_str::<Self>(text).ok())
            .flatten()
            .filter(|data| data.version == 1)
    }
}

impl Entry {
    fn safe(&self) -> bool {
        !self.id.is_empty()
            && shareable(&self.id)
            && safe_case(self.name.as_deref(), &self.inputs, &self.expectation)
            && self.id.len() <= 80
            && self
                .id
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || b"_-".contains(&c))
            && self
                .name
                .as_ref()
                .is_none_or(|n| valid_link_label(n) && n.chars().count() <= 80 && n.trim() == n)
            && match &self.expectation {
                ExampleExpectation::Raises(n) => {
                    n.len() <= 80
                        && n.as_bytes().first().is_some_and(u8::is_ascii_alphabetic)
                        && n.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_')
                }
                _ => true,
            }
    }

    fn valid(&self, target: &Symbol) -> bool {
        self.safe()
            && self.inputs.iter().all(|(key, value)| {
                target.fields.iter().any(|f| {
                    &f.name == key
                        && matches!(f.binding, "positional_or_keyword" | "keyword_only")
                        && accepts(f, value)
                })
            })
            && target
                .fields
                .iter()
                .all(|f| !f.required || self.inputs.contains_key(&f.name))
    }
}
/// Validate an exact in-memory candidate without executing the target.
pub fn example_catalog(target: &Symbol, companion: Option<&str>) -> ExampleCatalog {
    let mut catalog = ExampleCatalog {
        version: 1,
        cases: vec![],
        issues: target
            .warnings
            .iter()
            .filter(|w| w.starts_with("Example at line "))
            .cloned()
            .collect(),
    };
    if !target.example_eligible {
        if companion.is_some() || !target.examples.is_empty() {
            catalog.issues.push(
                "Choose a public function with supported, nonsensitive scalar inputs.".into(),
            );
        }
        return catalog;
    }
    for example in &target.examples {
        catalog.cases.push(ExampleCase {
            id: format!("{}:{}", example.source, example.line),
            example: example.clone(),
        });
    }
    let Some(text) = companion else {
        return catalog;
    };
    let Some(data) = Companion::parse(text) else {
        catalog
            .issues
            .push("Check the version 1 examples file, unique keys and 64 KiB limit.".into());
        return catalog;
    };
    let repair = example_edits::stale(target, &data);
    for (index, entry) in data.cases.into_iter().enumerate() {
        if !entry.valid(target)
            || catalog.cases.iter().any(|c| {
                c.id == entry.id
                    || c.example.inputs == entry.inputs
                    || entry.name.is_some() && c.example.name == entry.name
            })
        {
            let guidance = match &repair {
                Some((stale, fields)) if index == *stale => format!(
                    "unknown inputs [{}], required inputs missing [{}]. Review the keys in the examples file and keep the expected result independent.",
                    fields.previous.join(", "),
                    fields.missing.join(", ")
                ),
                _ => "check the signature, unique id, label and inputs.".into(),
            };
            catalog
                .issues
                .push(format!("Companion case {}: {guidance}", index + 1));
            continue;
        }
        catalog.cases.push(ExampleCase {
            id: entry.id,
            example: Example {
                source: "companion",
                line: 0,
                name: entry.name,
                typed: Default::default(),
                correction: None,
                typed_return: None,
                inputs: entry.inputs,
                expectation: entry.expectation,
            },
        });
    }
    catalog
}
pub fn read_examples(target: &Symbol) -> Result<ExampleCatalog, String> {
    let path = target
        .path
        .with_extension(format!("{}.examples.json", target.name));
    let error = || {
        format!(
            "{}: use a regular UTF-8 examples file up to 64 KiB.",
            path.display()
        )
    };
    match fs::symlink_metadata(&path) {
        Err(e) if e.kind() == ErrorKind::NotFound => return Ok(example_catalog(target, None)),
        Ok(meta) if meta.is_file() && meta.len() <= EXAMPLE_LIMIT as u64 => {}
        _ => return Err(error()),
    }
    let mut text = String::new();
    hug_core::companion::open(&path)
        .and_then(|file| {
            if !file.metadata()?.is_file() {
                return Err(std::io::Error::from(ErrorKind::InvalidInput));
            }
            file.take(EXAMPLE_LIMIT as u64 + 1)
                .read_to_string(&mut text)
        })
        .map_err(|_| error())?;
    Ok(example_catalog(target, Some(&text)))
}

// A guard against accidental reuse. Authors still review which synthetic inputs to share.
pub(crate) fn shareable(text: &str) -> bool {
    let lower = text.trim().to_ascii_lowercase();
    !lower.contains(['\\', '\0'])
        && !lower.split_whitespace().any(|part| {
            part.starts_with(['/', '~'])
                || part.starts_with("./")
                || part.starts_with("../")
                || part.contains("://")
                || part.as_bytes().get(1..3) == Some(b":/")
        })
        && ![
            "bearer ",
            "basic ",
            "password=",
            "password:",
            "token=",
            "token:",
            "api_key=",
            "api-key:",
            "authorization:",
            "-----begin ",
            "ghp_",
            "github_pat_",
            "sk-live-",
            "sk_live_",
        ]
        .iter()
        .any(|p| lower.contains(p))
}

// Exact documentation origins only. A parsed host alone would also admit
// credentials, ports, paths, queries and fragments.
fn documentation_origin(text: &str) -> bool {
    let lower = text.to_ascii_lowercase();
    let Some(host) = lower
        .strip_prefix("https://")
        .or_else(|| lower.strip_prefix("http://"))
    else {
        return false;
    };
    matches!(
        host.strip_suffix('/').unwrap_or(host),
        "example.com" | "example.net" | "example.org"
    )
}

// A return may quote the leading punctuation of an already public input.
// Never accept arbitrary backslashes in inputs, labels or filesystem paths.
fn escaped_markup(value: &ExampleValue, inputs: &BTreeMap<String, ExampleValue>) -> bool {
    let ExampleValue::Text(text) = value else {
        return false;
    };
    let Some(original) = text.strip_prefix('\\') else {
        return false;
    };
    original.starts_with(['[', '(', '*', '_', '`', '#', '!', '>'])
        && !original.contains('/')
        && inputs
            .values()
            .any(|v| matches!(v, ExampleValue::Text(s) if s == original))
}

// Only allow isolated division operators inside a numeric expression.
// Keep the path guard unchanged for labels, expected output and free text.
fn arithmetic_input(text: &str) -> bool {
    use ruff_python_ast::{Expr, Operator, UnaryOp};
    fn numeric(expr: &Expr, depth: usize) -> bool {
        if depth > 32 {
            return false;
        }
        match expr {
            Expr::NumberLiteral(_) => true,
            Expr::UnaryOp(unary) if matches!(unary.op, UnaryOp::UAdd | UnaryOp::USub) => {
                numeric(&unary.operand, depth + 1)
            }
            Expr::BinOp(op)
                if matches!(
                    op.op,
                    Operator::Add
                        | Operator::Sub
                        | Operator::Mult
                        | Operator::Div
                        | Operator::FloorDiv
                        | Operator::Mod
                        | Operator::Pow
                ) =>
            {
                numeric(&op.left, depth + 1) && numeric(&op.right, depth + 1)
            }
            _ => false,
        }
    }
    text.len() <= 256
        && text.contains(" /")
        && text
            .bytes()
            .all(|c| c.is_ascii_digit() || b" .+-*/%()".contains(&c))
        && text
            .split_whitespace()
            .filter(|part| part.contains('/'))
            .all(|part| matches!(part, "/" | "//"))
        && ruff_python_parser::parse_expression(text.trim())
            .is_ok_and(|p| numeric(&p.syntax().body, 0))
}

pub(crate) fn safe_case(
    name: Option<&str>,
    inputs: &BTreeMap<String, ExampleValue>,
    expectation: &ExampleExpectation,
) -> bool {
    let safe = |v: &ExampleValue| match v {
        ExampleValue::Text(text) => shareable(text) || documentation_origin(text),
        _ => true,
    };
    name.is_none_or(shareable)
        && inputs
            .values()
            .all(|v| safe(v) || matches!(v, ExampleValue::Text(t) if arithmetic_input(t)))
        && match expectation {
            ExampleExpectation::Returns(value) => safe(value) || escaped_markup(value, inputs),
            ExampleExpectation::Raises(name) => shareable(name),
            ExampleExpectation::Unspecified => true,
        }
}
