#[derive(Clone, Debug, PartialEq)]
pub struct Plan {
    pub name: String,
    pub doc: String,
    pub fields: Vec<Field>,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Field {
    pub name: String,
    pub kind: Kind,
    pub keyword_only: bool,
    pub default: Option<serde_json::Value>,
}

#[derive(Clone, Debug, PartialEq)]
pub enum Kind {
    Text,
    Integer,
    Float,
    Boolean,
    Choices(Vec<String>),
}

use serde_json::Value;
use std::collections::BTreeMap;

pub type Inputs = BTreeMap<String, Value>;
pub type Errors = Vec<FieldError>;

#[derive(Debug, PartialEq, serde::Serialize)]
pub struct FieldError {
    pub field: String,
    pub code: &'static str,
    pub message: String,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Source {
    Form,
    Query,
    Command,
    Json,
}

impl Field {
    pub fn named(&self) -> bool {
        self.keyword_only || self.default.is_some()
    }

    fn parse(&self, raw: &Value, source: Source) -> Result<Value, FieldError> {
        let text = raw.as_str();
        let external = source != Source::Json;
        let error = |code, expected: &str| FieldError {
            field: self.name.clone(),
            code,
            message: format!("{} must be {expected}.", self.name),
        };
        match &self.kind {
            Kind::Text if text.is_some() => Ok(raw.clone()),
            Kind::Text => Err(error("invalid_text", "text")),
            Kind::Choices(options) => text
                .filter(|s| options.iter().any(|o| o == s))
                .map(|_| raw.clone())
                .ok_or_else(|| error("invalid_choice", &format!("one of {}", options.join(", ")))),
            Kind::Float => raw
                .as_f64()
                .or_else(|| text.filter(|_| external)?.parse().ok())
                .filter(|v| v.is_finite())
                .map(Value::from)
                .ok_or_else(|| error("invalid_float", "a finite number")),
            Kind::Integer => raw
                .as_i64()
                .or_else(|| text.filter(|_| external)?.parse().ok())
                .map(Value::from)
                .ok_or_else(|| error("invalid_integer", "an integer")),
            Kind::Boolean => raw
                .as_bool()
                .or_else(|| text.filter(|_| external)?.parse().ok())
                .map(Value::from)
                .ok_or_else(|| error("invalid_boolean", "true or false")),
        }
    }
}

impl Plan {
    /// Only a fully validated input map may reach the user's callable.
    pub fn bind(&self, input: &Inputs, source: Source) -> Result<Inputs, Errors> {
        let mut args = Inputs::new();
        let mut errors = Errors::new();
        for name in input.keys() {
            if !self.fields.iter().any(|f| f.name == *name) {
                errors.push(FieldError {
                    field: name.clone(),
                    code: "unexpected",
                    message: "Unexpected argument.".into(),
                });
            }
        }
        for field in &self.fields {
            let name = &field.name;
            let parsed = match input.get(name) {
                Some(raw) => field.parse(raw, source),
                None if source == Source::Form
                    && field.kind == Kind::Boolean
                    && field.default.is_some() =>
                {
                    Ok(false.into())
                }
                None if field.default.is_some() => continue,
                None => Err(FieldError {
                    field: name.clone(),
                    code: "required",
                    message: format!("{name} is required."),
                }),
            };
            match parsed {
                Ok(value) => {
                    args.insert(name.clone(), value);
                }
                Err(msg) => {
                    errors.push(msg);
                }
            }
        }
        if errors.is_empty() {
            Ok(args)
        } else {
            Err(errors)
        }
    }

    pub fn check_flags(&self) -> Result<(), String> {
        let mut flags = std::collections::BTreeSet::from(["--help".to_owned()]);
        for field in self.fields.iter().filter(|f| f.named()) {
            let name = field.name.replace('_', "-");
            for prefix in ["--", "--no-"] {
                if prefix == "--no-" && !(field.kind == Kind::Boolean && field.default.is_some()) {
                    continue;
                }
                let flag = format!("{prefix}{name}");
                if !flags.insert(flag.clone()) {
                    return Err(format!("Conflicting flag {flag}. Rename {}.", field.name));
                }
            }
        }
        Ok(())
    }

    pub fn command(&self, tokens: &[String]) -> Result<Inputs, String> {
        let mut iter = tokens.iter();
        let mut positional = self.fields.iter().filter(|f| !f.named());
        let mut input = Inputs::new();
        let mut options = true;
        while let Some(arg) = iter.next() {
            let (field, value) = if options && arg == "--" {
                options = false;
                continue;
            } else if options && arg.starts_with("--") {
                if arg.contains('_') {
                    return Err(format!("Use {} instead of {arg}", arg.replace('_', "-")));
                }
                let option = arg[2..].replace('-', "_");
                let (name, negated) = match option.strip_prefix("no_") {
                    Some(name) if !self.fields.iter().any(|f| f.name == option) => (name, true),
                    _ => (option.as_str(), false),
                };
                let f = self
                    .fields
                    .iter()
                    .find(|f| f.named() && f.name == name)
                    .ok_or_else(|| format!("Unknown option {arg}"))?;
                let v = if f.kind == Kind::Boolean && f.default.is_some() {
                    Value::Bool(!negated)
                } else if negated {
                    return Err(format!("Unknown option {arg}"));
                } else {
                    Value::String(
                        iter.next()
                            .ok_or_else(|| format!("Missing value for {arg}"))?
                            .clone(),
                    )
                };
                (f, v)
            } else {
                (
                    positional.next().ok_or("Too many positional arguments")?,
                    Value::String(arg.clone()),
                )
            };
            if input.insert(field.name.clone(), value).is_some() {
                return Err(format!("{} was supplied twice", field.name));
            }
        }
        self.bind(&input, Source::Command).map_err(|errors| {
            errors
                .into_iter()
                .map(|e| format!("{} / {} · {}", e.field, e.code, e.message))
                .collect::<Vec<_>>()
                .join("\n")
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    fn plan() -> Plan {
        Plan {
            name: "quote".into(),
            doc: String::new(),
            fields: vec![
                Field {
                    name: "weight".into(),
                    keyword_only: false,
                    kind: Kind::Float,
                    default: None,
                },
                Field {
                    name: "large".into(),
                    keyword_only: false,
                    kind: Kind::Boolean,
                    default: Some(true.into()),
                },
            ],
        }
    }
    #[test]
    fn missing_checkbox_is_false_only_for_form() {
        let provided = Inputs::from([("weight".into(), json!(0))]);
        assert_eq!(
            plan().bind(&provided, Source::Form).unwrap()["large"],
            false
        );
        assert!(!plan()
            .bind(&provided, Source::Json)
            .unwrap()
            .contains_key("large"));
    }
    #[test]
    fn reject_unknown_missing_and_bad_values() {
        for x in [
            json!("NaN"),
            json!("inf"),
            json!(true),
            json!(null),
            json!(""),
        ] {
            let provided = Inputs::from([("weight".into(), x)]);
            assert!(plan().bind(&provided, Source::Form).is_err());
        }
        let errors = plan()
            .bind(&Inputs::from([("other".into(), true.into())]), Source::Json)
            .unwrap_err();
        assert_eq!(errors.len(), 2);
    }
    #[test]
    fn duplicate_arguments_fail() {
        assert!(plan()
            .command(&["2".into(), "--weight".into(), "4".into()])
            .is_err());
        assert_eq!(
            plan().command(&["2".into(), "--no-large".into()]).unwrap()["large"],
            false
        );
    }
}
