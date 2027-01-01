//! One scalar rule for the binder, output projection, examples and OpenAPI.
use crate::Kind;
use serde::Serialize;
use serde_json::{json, Number, Value};
use std::cmp::Ordering;
use std::collections::BTreeMap;

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct Bounds {
    pub scalar: &'static str,
    limits: BTreeMap<String, Number>,
}

impl Bounds {
    pub fn new(scalar: &str, limits: BTreeMap<String, Number>) -> Result<Self, &'static str> {
        let scalar = match scalar {
            "int" => "int",
            "float" => "float",
            "str" => "str",
            _ => return Err("Choose int or float for Range and str for Length."),
        };
        if limits.is_empty() || limits.len() > 2 {
            return Err("Supply one or two bounds.");
        }
        if limits.contains_key("gt") && limits.contains_key("ge")
            || limits.contains_key("lt") && limits.contains_key("le")
        {
            return Err("Choose only one bound on each side.");
        }
        // Test for an actual representable interval, including exclusive endpoints.
        let (mut first, mut last) = (i64::MIN, i64::MAX);
        let (mut low, mut high) = (f64::MIN, f64::MAX);
        let empty = "No value satisfies these bounds.";
        for (key, value) in &limits {
            if scalar == "float" {
                let n = value.as_f64().ok_or("Use finite bounds.")?;
                if value.is_i64() && n as i128 != i128::from(value.as_i64().unwrap())
                    || value.is_u64() && !value.is_i64()
                {
                    return Err("Choose an integer bound exactly representable as a float.");
                }
                match key.as_str() {
                    "ge" => low = n,
                    "gt" => low = n.next_up(),
                    "le" => high = n,
                    "lt" => high = n.next_down(),
                    _ => return Err("Use ge, gt, le or lt for Range."),
                }
            } else {
                let n = value
                    .as_i64()
                    .ok_or("Choose signed 64-bit integer bounds.")?;
                match (scalar, key.as_str()) {
                    ("int", "ge") => first = n,
                    ("int", "gt") => first = n.checked_add(1).ok_or(empty)?,
                    ("int", "le") => last = n,
                    ("int", "lt") => last = n.checked_sub(1).ok_or(empty)?,
                    ("str", "min") if n >= 0 => first = n,
                    ("str", "max") if n >= 0 => last = n,
                    _ => {
                        return Err(
                            "Use ge, gt, le or lt for Range or nonnegative min and max for Length.",
                        )
                    }
                }
            }
        }
        if first > last || low > high {
            return Err(empty);
        }
        Ok(Self { scalar, limits })
    }

    pub fn base(&self) -> &'static Kind {
        match self.scalar {
            "int" => &Kind::Integer,
            "float" => &Kind::Float,
            _ => &Kind::Text,
        }
    }

    /// Text is never an integer here. Only the binder writes one as text.
    pub fn accepts(&self, value: &Value) -> bool {
        !(self.scalar == "int" && value.is_string()) && self.violation(value).is_none()
    }

    /// An integer below or above everything 64 bits can hold.
    pub fn accepts_beyond(&self, negative: bool) -> bool {
        let text = if negative { "-" } else { "" };
        self.scalar == "int" && self.violation(&text.into()).is_none()
    }

    pub(crate) fn violation(&self, value: &Value) -> Option<&str> {
        let length = value.as_str().map(|s| s.chars().count() as i64);
        self.limits.iter().find_map(|(key, bound)| {
            let order = match self.scalar {
                // The binder keeps infinity as text.
                "float" => match value.as_str() {
                    Some("inf") => Some(Ordering::Greater),
                    Some("-inf") => Some(Ordering::Less),
                    _ => value
                        .as_f64()
                        .filter(|n| n.is_finite())
                        .and_then(|v| v.partial_cmp(&bound.as_f64()?)),
                },
                "int" => match value {
                    // The binder keeps an integer beyond every 64-bit bound as text.
                    Value::String(big) if big.starts_with('-') => Some(Ordering::Less),
                    Value::String(_) => Some(Ordering::Greater),
                    _ => value.as_i64().map(|v| v.cmp(&bound.as_i64().unwrap())),
                },
                _ => length.map(|v| v.cmp(&bound.as_i64().unwrap())),
            };
            let valid = order.is_some_and(|o| match key.as_str() {
                "gt" => o.is_gt(),
                "lt" => o.is_lt(),
                "ge" | "min" => o.is_ge(),
                _ => o.is_le(),
            });
            (!valid).then_some(key.as_str())
        })
    }

    pub(crate) fn correction(&self, key: &str) -> String {
        let comparison = match key {
            "gt" => "greater than",
            "lt" => "less than",
            "ge" => "greater than or equal to",
            "le" => "less than or equal to",
            _ => return self.requirement(),
        };
        format!("Input should be {comparison} {}.", self.limits[key])
    }

    pub fn requirement(&self) -> String {
        let mut parts = Vec::new();
        for key in ["ge", "gt", "min", "le", "lt", "max"] {
            if let Some(n) = self.limits.get(key) {
                let phrase = match key {
                    "gt" => "greater than",
                    "lt" => "less than",
                    "ge" | "min" => "at least",
                    _ => "at most",
                };
                parts.push(format!("{phrase} {n}"));
            }
        }
        if self.scalar == "str" {
            format!("{} characters long", parts.join(" and "))
        } else {
            parts.join(" and ")
        }
    }

    pub fn annotation(&self) -> String {
        let name = if self.scalar == "str" {
            "Length"
        } else {
            "Range"
        };
        let args = self
            .limits
            .iter()
            .map(|(k, n)| format!("{k}={n}"))
            .collect::<Vec<_>>()
            .join(", ");
        format!("Annotated[{}, hug.{name}({args})]", self.scalar)
    }

    pub fn schema(&self) -> Value {
        let mut schema = match self.scalar {
            "int" => json!({"type":"integer","format":"int64"}),
            "float" => json!({"type":"number","format":"double"}),
            _ => json!({"type":"string"}),
        };
        for (key, value) in &self.limits {
            let name = match key.as_str() {
                "ge" => "minimum",
                "gt" => "exclusiveMinimum",
                "le" => "maximum",
                "lt" => "exclusiveMaximum",
                "min" => "minLength",
                _ => "maxLength",
            };
            schema[name] = value.clone().into();
        }
        schema
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn parse(scalar: &str, limits: &str) -> Result<Bounds, &'static str> {
        Bounds::new(scalar, serde_json::from_str(limits).unwrap())
    }

    #[test]
    fn endpoints_remain_exact_and_independent_of_controls() {
        let rule = parse("int", r#"{"ge":9007199254740993,"lt":9007199254740995}"#).unwrap();
        assert!(!rule.accepts(&json!(9007199254740992_i64)));
        assert!(rule.accepts(&json!(9007199254740993_i64)));
        assert!(rule.accepts(&json!(9007199254740994_i64)));
        assert!(!rule.accepts(&json!(9007199254740995_i64)));
        assert_eq!(rule.schema()["exclusiveMaximum"], 9007199254740995_i64);

        let rule = parse("float", r#"{"gt":-0.5,"le":0}"#).unwrap();
        assert!(!rule.accepts(&json!(-0.5)));
        assert!(rule.accepts(&json!(-0.25)));
        assert!(rule.accepts(&json!(-0.0)));
        assert!(!rule.accepts(&json!(0.1)));
        assert!(!rule.accepts(&json!(false)));
    }

    #[test]
    fn impossible_and_incompatible_bounds_fail_at_planning() {
        for (scalar, bounds) in [
            ("float", r#"{"ge":9007199254740993}"#),
            ("float", r#"{"gt":0.0,"lt":5e-324}"#),
            ("int", r#"{"gt":0,"lt":1}"#),
            ("int", r#"{"gt":9223372036854775807}"#),
            ("int", r#"{"lt":-9223372036854775808}"#),
            ("int", r#"{"ge":0.5}"#),
            ("int", r#"{"gt":1,"ge":2}"#),
            ("str", r#"{"min":-1}"#),
            ("str", r#"{"min":5,"max":2}"#),
            ("str", r#"{"gt":0}"#),
            ("float", r#"{}"#),
        ] {
            assert!(parse(scalar, bounds).is_err(), "{scalar} {bounds}");
        }
    }
}
