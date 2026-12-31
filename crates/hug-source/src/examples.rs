//! Public literal examples from source. Expectations never authorize execution.
use crate::{hide_default, valid_link_label, StaticField};
use ruff_python_ast::{Expr, ExprCall, Number, StmtFunctionDef, UnaryOp};
use ruff_python_parser::parse_expression;
use ruff_text_size::Ranged;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

#[derive(Clone, Debug, PartialEq, Serialize)]
#[serde(untagged)]
pub enum ExampleValue {
    Null,
    Bool(bool),
    Int(i64),
    Float(f64),
    Text(String),
}

// An untagged int/float fallback would silently round a rejected unsigned
// integer into a floating-point value. Preserve the scalar token kind.
impl<'de> Deserialize<'de> for ExampleValue {
    fn deserialize<D: serde::Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        use serde::de::{Error, Visitor};
        struct Scalar;
        impl Visitor<'_> for Scalar {
            type Value = ExampleValue;
            fn expecting(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
                f.write_str("a public scalar example")
            }
            fn visit_unit<E: Error>(self) -> Result<Self::Value, E> {
                Ok(ExampleValue::Null)
            }
            fn visit_bool<E: Error>(self, v: bool) -> Result<Self::Value, E> {
                Ok(ExampleValue::Bool(v))
            }
            fn visit_i64<E: Error>(self, v: i64) -> Result<Self::Value, E> {
                Ok(ExampleValue::Int(v))
            }
            fn visit_u64<E: Error>(self, v: u64) -> Result<Self::Value, E> {
                self.visit_i64(v.try_into().map_err(|_| E::custom(VALUE))?)
            }
            fn visit_f64<E: Error>(self, v: f64) -> Result<Self::Value, E> {
                if !v.is_finite() {
                    return Err(E::custom(VALUE));
                }
                Ok(ExampleValue::Float(v))
            }
            fn visit_str<E: Error>(self, v: &str) -> Result<Self::Value, E> {
                if v.len() > 4096 {
                    return Err(E::custom(VALUE));
                }
                Ok(ExampleValue::Text(v.to_owned()))
            }
        }
        deserializer.deserialize_any(Scalar)
    }
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(
    tag = "kind",
    content = "value",
    rename_all = "lowercase",
    deny_unknown_fields
)]
pub enum ExampleExpectation {
    #[serde(rename = "input")]
    Unspecified,
    Returns(ExampleValue),
    Raises(String),
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct Example {
    pub source: &'static str,
    pub line: usize,
    pub name: Option<String>,
    pub inputs: BTreeMap<String, ExampleValue>,
    pub expectation: ExampleExpectation,
}

const TRUST: &str = "Use a direct unshadowed import hug before declaring examples.";
const SHAPE: &str = "Use a literal hug.example with named inputs, an optional public label and at most one expectation.";
const VALUE: &str = "Use a short literal string, a finite number, a boolean or None.";
const BIND: &str =
    "Check the example against the current public signature and supply each required input once.";
const TYPE: &str = "Match each example input to its declared scalar type and public choices.";
const PRIVATE: &str = "Use a public example without private, sensitive or file inputs.";

pub(crate) fn literal(expr: &Expr) -> Result<ExampleValue, &'static str> {
    use ExampleValue::*;
    let (value, negative) = match expr {
        Expr::NoneLiteral(_) => return Ok(Null),
        Expr::BooleanLiteral(b) => return Ok(Bool(b.value)),
        Expr::StringLiteral(s) if s.value.to_str().len() <= 4096 => {
            return Ok(Text(s.value.to_str().to_owned()))
        }
        Expr::UnaryOp(op) if matches!(op.op, UnaryOp::UAdd | UnaryOp::USub) => {
            (&*op.operand, op.op == UnaryOp::USub)
        }
        _ => (expr, false),
    };
    let Expr::NumberLiteral(n) = value else {
        return Err(VALUE);
    };
    match &n.value {
        Number::Float(v) if v.is_finite() => Ok(Float(if negative { -*v } else { *v })),
        Number::Int(v) => {
            let magnitude = i128::from(v.as_u64().ok_or(VALUE)?);
            let signed = if negative { -magnitude } else { magnitude };
            Ok(Int(i64::try_from(signed).map_err(|_| VALUE)?))
        }
        _ => Err(VALUE),
    }
}

pub(crate) fn accepts(field: &StaticField, value: &ExampleValue) -> bool {
    use ExampleValue::*;
    if field.control.is_none()
        || field.name.starts_with('_')
        || hide_default(&field.name)
        || field.has_file_hint()
    {
        return false;
    }
    if let Some(rule) = &field.bounds {
        if !matches!(value, Null) && !rule.accepts(&serde_json::json!(value)) {
            return false;
        }
    }
    let ty = field.annotation.as_deref().unwrap_or_default();
    match value {
        Null => field.nullable(),
        Text(text) if !field.choices.is_empty() => field.choices.contains(text),
        _ => matches!(
            (ty.strip_suffix(" | None").unwrap_or(ty), value),
            ("bool", Bool(_)) | ("int", Int(_)) | ("float", Int(_) | Float(_)) | ("str", Text(_))
        ),
    }
}

fn inputs(
    call: &ExprCall,
    fields: &[StaticField],
    positional: bool,
) -> Result<BTreeMap<String, ExampleValue>, &'static str> {
    let mut values = BTreeMap::new();
    let mut add = |field: &StaticField, expr: &Expr| {
        let value = literal(expr)?;
        if !accepts(field, &value) {
            if field.bounds.is_some() {
                return Err("Check this example against the current scalar type and bounds. Keep the expected result for review.");
            }
            return Err(TYPE);
        }
        if values.insert(field.name.clone(), value).is_some() {
            return Err(BIND);
        }
        Ok(())
    };
    for (index, arg) in call.arguments.args.iter().enumerate() {
        let field = fields.get(index).ok_or(BIND)?;
        if !positional || !matches!(field.binding, "positional_only" | "positional_or_keyword") {
            return Err(BIND);
        }
        add(field, arg)?;
    }
    for keyword in &call.arguments.keywords {
        let name = keyword.arg.as_deref().ok_or(BIND)?;
        let field = fields
            .iter()
            .find(|f| {
                f.name == name && matches!(f.binding, "positional_or_keyword" | "keyword_only")
            })
            .ok_or(BIND)?;
        add(field, &keyword.value)?;
    }
    if fields
        .iter()
        .any(|f| f.required && !values.contains_key(&f.name))
    {
        return Err(BIND);
    }
    Ok(values)
}

// Follow only the direct hug.example call and the explicitly supported methods.
fn decorator(expr: &Expr) -> Option<(&ExprCall, Vec<&ExprCall>)> {
    let mut current = expr;
    let mut methods = Vec::new();
    while let Expr::Call(call) = current {
        let Expr::Attribute(attr) = call.func.as_ref() else {
            return None;
        };
        if attr.attr.as_str() == "example"
            && matches!(attr.value.as_ref(),Expr::Name(n) if n.id.as_str()=="hug")
        {
            return Some((call, methods));
        }
        methods.push(call);
        current = &attr.value;
    }
    None
}

fn decorated(
    call: &ExprCall,
    methods: Vec<&ExprCall>,
    fields: &[StaticField],
    line: usize,
) -> Result<Example, &'static str> {
    use ExampleExpectation::*;
    let mut name = None;
    let mut expectation = Unspecified;
    for step in methods {
        let Expr::Attribute(method) = step.func.as_ref() else {
            return Err(SHAPE);
        };
        let ([arg], []) = (
            step.arguments.args.as_ref(),
            step.arguments.keywords.as_ref(),
        ) else {
            return Err(SHAPE);
        };
        match (method.attr.as_str(), arg) {
            ("named", Expr::StringLiteral(s)) if name.is_none() => {
                let label = s.value.to_str();
                if !valid_link_label(label) || label.trim().chars().count() > 80 {
                    return Err("Use a printable nonempty example name of at most 80 characters.");
                }
                name = Some(label.trim().to_owned())
            }
            ("returns", _) if expectation == Unspecified => expectation = Returns(literal(arg)?),
            ("raises", Expr::Attribute(error))
                if expectation == Unspecified
                    && error.attr.as_str() == "InputError"
                    && matches!(error.value.as_ref(),Expr::Name(n) if n.id=="hug") =>
            {
                expectation = Raises("InputError".into())
            }
            ("raises", Expr::Name(error))
                if expectation == Unspecified && !error.id.starts_with('_') =>
            {
                expectation = Raises(error.id.to_string())
            }
            _ => return Err(SHAPE),
        }
    }
    Ok(Example {
        source: "decorator",
        line,
        name,
        inputs: inputs(call, fields, false)?,
        expectation,
    })
}

pub(crate) fn collect(
    function: &StmtFunctionDef,
    fields: &[StaticField],
    docstring: &str,
    source: &str,
    trusted_hug: bool,
    warnings: &mut Vec<String>,
) -> Vec<Example> {
    scan(
        function,
        fields,
        docstring,
        source,
        trusted_hug,
        |line, correction, _| warnings.push(format!("Example at line {line}: {correction}")),
    )
}

pub(crate) fn scan(
    function: &StmtFunctionDef,
    fields: &[StaticField],
    docstring: &str,
    source: &str,
    trusted_hug: bool,
    mut report: impl FnMut(usize, &'static str, bool),
) -> Vec<Example> {
    let mut cases: Vec<Example> = Vec::new();
    if function.decorator_list.is_empty() && !docstring.contains(">>> ") {
        return cases;
    }
    let sensitive = function
        .parameters
        .iter()
        .any(|p| p.name().starts_with('_') || hide_default(p.name()))
        || fields
            .iter()
            .any(|field| field.has_file_hint() || field.annotation.as_deref() == Some("bytes"));
    // Decorators and documentation arrive in source order.
    let (mut offset, mut current_line) = (0, 1);
    let mut line_at = |start: usize| {
        current_line += source.as_bytes()[offset..start]
            .iter()
            .filter(|&&b| b == b'\n')
            .count();
        offset = start;
        current_line
    };
    for item in &function.decorator_list {
        let Some((call, methods)) = decorator(&item.expression) else {
            continue;
        };
        let line = line_at(item.start().to_usize());
        let result = if !trusted_hug {
            Err(TRUST)
        } else if sensitive {
            Err(PRIVATE)
        } else {
            decorated(call, methods, fields, line)
        };
        let issue = match result {
            Ok(ref c)
                if !crate::catalog::safe_case(c.name.as_deref(), &c.inputs, &c.expectation) =>
            {
                PRIVATE
            }
            Ok(case)
                if cases.iter().any(|other| {
                    case.inputs == other.inputs || (case.name.is_some() && case.name == other.name)
                }) =>
            {
                "Give each example distinct inputs and each named case a distinct label."
            }
            Ok(case) => {
                cases.push(case);
                continue;
            }
            Err(issue) => issue,
        };
        report(line, issue, matches!(issue, TRUST | SHAPE | VALUE));
    }
    if !docstring.contains(">>> ") {
        return cases;
    }
    let Some(doc) = function.body.first() else {
        return cases;
    };
    let base = line_at(doc.start().to_usize());
    // An escaped newline in a docstring is not a physical source line.
    let aligned = source[doc.range()].matches('\n').count() == docstring.matches('\n').count();
    if !aligned {
        report(
            base,
            "Write each doctest prompt and its expected result on separate source lines.",
            true,
        );
        return cases;
    }
    let mut lines = docstring.lines().enumerate().peekable();
    while let Some((index, prompt)) = lines.next() {
        let Some(code) = prompt.trim().strip_prefix(">>> ") else {
            continue;
        };
        let Ok(parsed) = parse_expression(code.trim()) else {
            continue;
        };
        let Expr::Call(call) = parsed.syntax().body.as_ref() else {
            continue;
        };
        if !matches!(call.func.as_ref(),Expr::Name(name) if name.id.as_str() == function.name.as_str())
        {
            continue;
        }
        let Some((_, output)) = lines.next_if(|(_, s)| !s.trim_start().starts_with(">>> ")) else {
            continue;
        };
        // A multi-line transcript may contain prints, tracebacks or further code.
        if lines
            .peek()
            .is_some_and(|(_, s)| !s.trim().is_empty() && !s.trim_start().starts_with(">>> "))
        {
            continue;
        }
        let line = base + index;
        let result = (|| {
            if sensitive {
                return Err(PRIVATE);
            }
            let inputs = inputs(call, fields, true)?;
            if code.contains("# doctest:") {
                return Err("Keep doctest directives in trusted tests only.");
            }
            let expected = parse_expression(output.trim()).map_err(|_| VALUE)?;
            let value = literal(&expected.syntax().body)?;
            Ok(Example {
                source: "doctest",
                line,
                name: None,
                inputs,
                expectation: ExampleExpectation::Returns(value),
            })
        })();
        match result {
            Ok(ref c) if !crate::catalog::safe_case(None, &c.inputs, &c.expectation) => {
                report(line, PRIVATE, false)
            }
            Ok(case) if cases.iter().any(|other| other.inputs == case.inputs) => {
                report(line, "Use one example for each set of inputs.", false)
            }
            Ok(case) => cases.push(case),
            Err(issue) => report(line, issue, !matches!(issue, BIND | TYPE | PRIVATE)),
        }
    }
    cases
}
