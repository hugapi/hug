/// Identity shared by the CLI and separately built native editor. Protocol
/// revisions distinguish incompatible builds of the same development release.
pub const PROTOCOL_TAG: &str = concat!(env!("CARGO_PKG_VERSION"), "+protocol.28");

mod bounds;
pub use bounds::Bounds;
pub mod companion;
mod json;
mod records;
pub use json::{unique_document, unique_json};
pub const MAX_ROWS: usize = 32;
pub const MAX_COLUMNS: usize = 16;
pub mod route;
mod temporal;
pub use temporal::date as valid_date;
pub const MAX_ITEMS: usize = 128;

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
    pub nullable: bool,
    /// Python owns an omission sentinel with no public JSON default.
    /// This never grants permission to submit null.
    pub omit_if_missing: bool,
    pub default: Option<serde_json::Value>,
}

#[derive(Clone, Debug, PartialEq)]
pub enum Kind {
    Bounded(Box<Bounds>),
    Text,
    Strings,
    ScalarList(Box<Kind>),
    Records(Box<Plan>),
    Email,
    Date,
    Time,
    DateTime,
    NonEmpty,
    NonEmptyTextArea(u16),
    TextArea(u16),
    File {
        max_bytes: usize,
        accept: Option<String>,
    },
    Integer,
    Float,
    Boolean,
    Choices(Vec<String>),
}

impl Kind {
    pub fn repeated(&self) -> bool {
        matches!(self, Self::Strings | Self::ScalarList(_))
    }

    pub fn base(&self) -> &Kind {
        match self {
            Kind::Bounded(rule) => rule.base(),
            _ => self,
        }
    }

    pub const EMAIL_REQUIREMENT: &'static str = "an email address such as name@example.org";
    pub const NONEMPTY_REQUIREMENT: &'static str = "more than whitespace";
}

use serde_json::Value;
use std::collections::BTreeMap;

pub type Inputs = BTreeMap<String, Value>;
pub type Errors = Vec<FieldError>;

/// Raw parse diagnostics. Escape both fields before displaying them.
#[derive(Debug)]
pub struct CommandParseError<'a> {
    /// Only for an unknown long option, without its attached value.
    pub unknown_option: Option<&'a str>,
    pub message: String,
}

impl From<String> for CommandParseError<'_> {
    fn from(message: String) -> Self {
        Self {
            unknown_option: None,
            message,
        }
    }
}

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

/// Parse explicit command data only. Switches and interactive confirmation
/// have separate syntax. In particular, an empty word is never consent.
pub fn command_boolean(word: &str) -> Result<bool, &'static str> {
    match word.trim().to_ascii_lowercase().as_str() {
        "true" | "yes" | "on" | "1" | "t" | "y" => Ok(true),
        "false" | "no" | "off" | "0" | "f" | "n" => Ok(false),
        _ => Err("Input should be a valid boolean. Use true or false."),
    }
}

/// CPython refuses to read a longer decimal integer by default.
const MAX_INTEGER_DIGITS: usize = 4300;

/// Read an optional sign followed by ASCII digits. JSON numbers here hold at
/// most 64 bits, so a larger integer keeps its exact decimal spelling as text.
/// Only a command may receive one. Forms and queries share the JSON range.
pub const FLOAT_EXACT: &str = "a finite number that keeps every digit";

/// A whole number that a float would round is another number. Anything written
/// with a point or an exponent is a decimal and may be rounded.
pub fn exact(text: &str, value: f64) -> bool {
    let digits = text.strip_prefix(['+', '-']).unwrap_or(text);
    if digits.is_empty() || !digits.bytes().all(|b| b.is_ascii_digit()) {
        return true;
    }
    let digits = digits.trim_start_matches('0');
    let held = format!("{:.0}", value.abs());
    digits == held.trim_start_matches('0')
}

fn integer(text: &str, source: Source) -> Option<Value> {
    let digits = text.strip_prefix(['+', '-']).unwrap_or(text);
    if !(1..=MAX_INTEGER_DIGITS).contains(&digits.len()) {
        return None;
    }
    if let Ok(number) = text.parse::<i64>() {
        return Some(number.into());
    }
    (source == Source::Command && digits.bytes().all(|b| b.is_ascii_digit()))
        .then(|| Value::String(text.trim_start_matches('+').to_owned()))
}

/// A pragmatic address syntax check. No mailbox or DNS lookup.
fn email(address: &str) -> bool {
    let Some((user, host)) = address.split_once('@') else {
        return false;
    };
    address.len() <= 254
        && !user.is_empty()
        && user.len() <= 64
        && !user.starts_with('.')
        && !user.ends_with('.')
        && !user.contains("..")
        && user
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b".!#$%&'*+/=?^_`{|}~-".contains(&b))
        && host.contains('.')
        && host.split('.').all(|label| {
            !label.is_empty()
                && label.len() <= 63
                && !label.starts_with('-')
                && !label.ends_with('-')
                && label
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b == b'-')
        })
}

impl Field {
    pub fn required(&self) -> bool {
        self.default.is_none() && !self.omit_if_missing
    }

    pub fn named(&self) -> bool {
        self.keyword_only
            || !self.required()
            || self.nullable
            || matches!(
                self.kind,
                Kind::Strings | Kind::ScalarList(_) | Kind::Records(_)
            )
    }

    /// Only declared fields, including a bounded, canonical row index, can
    /// receive a public correction from application code.
    pub fn addresses(&self, path: &str) -> bool {
        if path == self.name {
            return true;
        }
        let Kind::Records(item) = &self.kind else {
            return false;
        };
        let Some((index, child)) = path
            .strip_prefix(&self.name)
            .and_then(|tail| tail.strip_prefix('['))
            .and_then(|rest| rest.split_once("]."))
        else {
            return false;
        };
        index
            .parse::<usize>()
            .is_ok_and(|i| i < MAX_ROWS && i.to_string() == index)
            && item.fields.iter().any(|f| f.name == child)
    }

    pub fn validate_default(&self) -> Result<(), String> {
        if let Some(value) = &self.default {
            self.parse(value, Source::Json)
                .map_err(|e| format!("Invalid default. {}", e.message))?;
        }
        Ok(())
    }

    fn parse(&self, raw: &Value, source: Source) -> Result<Value, FieldError> {
        if self.nullable && raw.is_null() {
            return Ok(Value::Null);
        }
        let text = raw.as_str();
        let external = source != Source::Json;
        let error = |code, expected: &str| FieldError {
            field: self.name.clone(),
            code,
            message: format!("{} must be {expected}.", self.name),
        };
        let value = match self.kind.base() {
            Kind::Bounded(_) => unreachable!(),
            Kind::File { .. } => Err(error("invalid_file", "a selected file")),
            // Only an empty factory default is valid. Actual rows bind via their subplan.
            Kind::Records(_) => raw
                .as_array()
                .filter(|rows| rows.is_empty())
                .map(|_| raw.clone())
                .ok_or_else(|| error("invalid_rows", "an empty list default")),
            Kind::ScalarList(kind) => {
                let values = raw
                    .as_array()
                    .filter(|items| items.len() <= MAX_ITEMS)
                    .ok_or_else(|| error("invalid_list", "a list of up to 128 values"))?;
                let item = Field {
                    name: self.name.clone(),
                    kind: *kind.clone(),
                    omit_if_missing: false,
                    keyword_only: false,
                    nullable: false,
                    default: None,
                };
                values
                    .iter()
                    .map(|value| item.parse(value, source))
                    .collect::<Result<Vec<_>, _>>()
                    .map(Value::Array)
            }
            Kind::Strings => raw
                .as_array()
                .filter(|items| items.len() <= MAX_ITEMS && items.iter().all(Value::is_string))
                .map(|_| raw.clone())
                .ok_or_else(|| error("invalid_string_list", "a list of up to 128 strings")),
            Kind::Date => text
                .filter(|s| temporal::date(s))
                .map(|_| raw.clone())
                .ok_or_else(|| error("invalid_date", "a date such as 2026-12-31")),
            Kind::Time => text
                .filter(|s| temporal::time(s))
                .map(|_| raw.clone())
                .ok_or_else(|| error("invalid_time", "a local time such as 14:30")),
            Kind::DateTime => text
                .filter(|s| temporal::datetime(s))
                .map(|_| raw.clone())
                .ok_or_else(|| {
                    error(
                        "invalid_datetime",
                        "a local date and time such as 2026-12-31T14:30",
                    )
                }),
            Kind::Email => text
                .filter(|s| email(s))
                .map(|_| raw.clone())
                .ok_or_else(|| error("invalid_email", Kind::EMAIL_REQUIREMENT)),
            Kind::NonEmpty | Kind::NonEmptyTextArea(_) => text
                .filter(|s| !s.trim().is_empty())
                .map(|_| raw.clone())
                .ok_or_else(|| error("empty", Kind::NONEMPTY_REQUIREMENT)),
            Kind::Text | Kind::TextArea(_) if text.is_some() => Ok(raw.clone()),
            Kind::Text | Kind::TextArea(_) => Err(error("invalid_text", "text")),
            Kind::Choices(options) => text
                .filter(|s| options.iter().any(|o| o == s))
                .map(|_| raw.clone())
                .ok_or_else(|| error("invalid_choice", &format!("one of {}", options.join(", ")))),
            Kind::Float => raw
                .as_f64()
                .or_else(|| text.filter(|_| external)?.parse().ok())
                .filter(|v| v.is_finite())
                .ok_or_else(|| error("invalid_float", "a finite number"))
                .and_then(|v| {
                    let exact = match raw {
                        Value::Number(n) => exact(&n.to_string(), v),
                        _ => exact(text.unwrap_or_default(), v),
                    };
                    exact
                        .then(|| Value::from(v))
                        .ok_or_else(|| error("invalid_float", FLOAT_EXACT))
                }),
            Kind::Integer => raw
                .as_i64()
                .map(Value::from)
                .or_else(|| integer(text.filter(|_| external)?, source))
                .ok_or_else(|| error("invalid_integer", "an integer")),
            Kind::Boolean => {
                match (source, text) {
                    (Source::Command, Some(word)) => command_boolean(word)
                        .map(Value::Bool)
                        .map_err(|message| FieldError {
                            field: self.name.clone(),
                            code: "invalid_boolean",
                            message: message.into(),
                        }),
                    _ => raw
                        .as_bool()
                        .or_else(|| text.filter(|_| external)?.parse().ok())
                        .map(Value::from)
                        .ok_or_else(|| error("invalid_boolean", "true or false")),
                }
            }
        }?;
        if let Kind::Bounded(rule) = &self.kind {
            if let Some(key) = rule.violation(&value) {
                if source == Source::Command && rule.scalar != "str" {
                    return Err(FieldError {
                        field: self.name.clone(),
                        code: "outside_bounds",
                        message: rule.correction(key),
                    });
                }
                return Err(error("outside_bounds", &rule.requirement()));
            }
        }
        Ok(value)
    }
}

impl Plan {
    /// Only a fully validated input map may reach the user's callable.
    pub fn bind(&self, input: &Inputs, source: Source) -> Result<Inputs, Errors> {
        self.bind_with_file(input, source, None)
    }

    /// File content never enters the serializable input map. Validate the
    /// selected part alongside ordinary fields and return only text arguments.
    pub fn bind_with_file(
        &self,
        input: &Inputs,
        source: Source,
        file: Option<(&str, usize)>,
    ) -> Result<Inputs, Errors> {
        let flat;
        let input = if source == Source::Json && self.fields.iter().any(|f| f.name.contains('.')) {
            flat = records::flatten(self, input)?;
            &flat
        } else {
            input
        };
        let mut args = Inputs::new();
        let mut errors = Errors::new();
        for name in input.keys() {
            if source == Source::Form
                && name
                    .strip_prefix("_hug_null.")
                    .is_some_and(|key| self.fields.iter().any(|f| f.name == key && f.nullable))
            {
                continue;
            }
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
            if let Kind::File { max_bytes, .. } = field.kind {
                let error = match file {
                    Some((key, size))
                        if source == Source::Form && key == name && !input.contains_key(name) =>
                    {
                        if size <= max_bytes {
                            continue;
                        }
                        (
                            "file_too_large",
                            format!("Choose a file of at most {max_bytes} bytes."),
                        )
                    }
                    _ => ("required", "Choose a file.".to_string()),
                };
                errors.push(FieldError {
                    field: name.clone(),
                    code: error.0,
                    message: error.1,
                });
                continue;
            }
            if field.nullable && source == Source::Form {
                if let Some(marker) = input.get(&format!("_hug_null.{name}")) {
                    if marker == "true" {
                        args.insert(name.clone(), Value::Null);
                    } else {
                        errors.push(FieldError {
                            field: name.clone(),
                            code: "invalid_null",
                            message: "Invalid null selection.".into(),
                        });
                    }
                    continue;
                }
            }
            // A blank native number control submits an empty string. Keep
            // defaulted and nullable controls distinct from an omitted input.
            let raw = input.get(name).filter(|value| {
                !(source == Source::Form
                    && field.default.is_none()
                    && !field.nullable
                    && matches!(field.kind.base(), Kind::Integer | Kind::Float)
                    && value.as_str() == Some(""))
            });
            if let (Some(raw), Kind::Records(item)) = (raw, &field.kind) {
                match records::rows(name, item, raw, source) {
                    Ok(rows) => {
                        args.insert(name.clone(), rows);
                    }
                    Err(issues) => errors.extend(issues),
                }
                continue;
            }
            let parsed = match raw {
                Some(raw) => field.parse(raw, source),
                None if source == Source::Form
                    && field.kind == Kind::Boolean
                    && field.default.is_some() =>
                {
                    Ok(false.into())
                }
                // A disabled placeholder is absent from browser submissions.
                // Only the explicit form marker may select null.
                None if !field.required()
                    && !(source == Source::Form && field.default == Some(Value::Null)) =>
                {
                    continue
                }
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
            for prefix in ["--", "--no-", "--null-"] {
                if prefix == "--null-" && !field.nullable {
                    continue;
                }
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

    fn unknown_option(&self, arg: &str, named: impl Fn(&Field) -> bool) -> String {
        let error = format!("Unknown option {arg}");
        // Bound edit-distance work on arbitrary input. Never guess between ties.
        let option = &arg[2..];
        if !(4..=64).contains(&option.len()) {
            return error;
        }
        let mut matches = self
            .fields
            .iter()
            .filter(|f| named(f) && f.name.len() <= 64)
            .map(|f| f.name.replace('_', "-"))
            .filter(|name| strsim::levenshtein(option, name) == 1);
        match (matches.next(), matches.next()) {
            (Some(name), None) => format!("{error}. Did you mean --{name}?"),
            _ => error,
        }
    }

    pub fn command(&self, tokens: &[String]) -> Result<Inputs, String> {
        self.command_with_positionals(tokens, &[])
    }

    /// Explicit positional bindings and their optional fallback text. Never
    /// feed fallback text back through flag parsing.
    pub fn command_with_positionals(
        &self,
        tokens: &[String],
        positionals: &[(String, Option<String>)],
    ) -> Result<Inputs, String> {
        let input = self.command_inputs(tokens, positionals)?;
        self.bind_command(&input)
    }

    /// Parse argv and environment fallbacks before applying per-call defaults.
    /// The result is unvalidated. Always call bind_command before dispatch.
    pub fn command_inputs(
        &self,
        tokens: &[String],
        positionals: &[(String, Option<String>)],
    ) -> Result<Inputs, String> {
        self.command_inputs_with_widths(tokens, positionals, &BTreeMap::new(), false)
    }

    /// As command_inputs, but the caller has explicitly designated surplus
    /// positional words as public. The caller must still escape diagnostics.
    pub fn command_inputs_showing_extra(
        &self,
        tokens: &[String],
        positionals: &[(String, Option<String>)],
    ) -> Result<Inputs, String> {
        self.command_inputs_with_widths(tokens, positionals, &BTreeMap::new(), true)
    }

    /// Reserve fixed-size positional groups following a collection. Widths
    /// describe argv layout only. Bind and validate all values before dispatch.
    pub fn command_inputs_with_widths(
        &self,
        tokens: &[String],
        positionals: &[(String, Option<String>)],
        widths: &BTreeMap<String, usize>,
        show_extra: bool,
    ) -> Result<Inputs, String> {
        self.command_inputs_detailed(tokens, positionals, widths, show_extra)
            .map_err(|error| error.message)
    }

    /// As command_inputs_with_widths, retaining the offending option for
    /// callers that distinguish unknown flags from other syntax errors.
    pub fn command_inputs_detailed<'a>(
        &self,
        tokens: &'a [String],
        positionals: &[(String, Option<String>)],
        widths: &BTreeMap<String, usize>,
        show_extra: bool,
    ) -> Result<Inputs, CommandParseError<'a>> {
        self.parse_command(tokens, positionals, &[], show_extra, None, widths)
    }

    /// Only the caller can authorize a public text option. Even then, expose
    /// its value only for a misplaced pair immediately after the terminator.
    pub fn command_inputs_showing_option<'a>(
        &self,
        tokens: &'a [String],
        positionals: &[(String, Option<String>)],
        widths: &BTreeMap<String, usize>,
        flag: &str,
    ) -> Result<Inputs, CommandParseError<'a>> {
        self.parse_command(tokens, positionals, &[], false, Some(flag), widths)
    }

    /// Validate all command inputs together, including any programmatic defaults.
    pub fn bind_command(&self, input: &Inputs) -> Result<Inputs, String> {
        self.bind(input, Source::Command).map_err(|errors| {
            errors
                .into_iter()
                .map(|e| format!("{} / {} · {}", e.field, e.code, e.message))
                .collect::<Vec<_>>()
                .join("\n")
        })
    }

    /// Check the surrounding syntax of an eager version request. Values,
    /// missing required fields and defaults are deliberately left unbound.
    pub fn check_version_args(
        &self,
        tokens: &[String],
        positionals: &[(String, Option<String>)],
    ) -> Result<(), String> {
        self.parse_command(
            tokens,
            positionals,
            &["--version"],
            false,
            None,
            &BTreeMap::new(),
        )
        .map(|_| ())
        .map_err(|error| error.message)
    }

    /// Validate surrounding options without resolving inputs or executing user code.
    pub fn check_help_args(
        &self,
        tokens: &[String],
        positionals: &[(String, Option<String>)],
    ) -> Result<(), String> {
        self.parse_command(
            tokens,
            positionals,
            &["-h", "--help"],
            false,
            None,
            &BTreeMap::new(),
        )
        .map(|_| ())
        .map_err(|error| error.message)
    }

    fn parse_command<'a>(
        &self,
        tokens: &'a [String],
        positionals: &[(String, Option<String>)],
        eager: &[&str],
        show_extra: bool,
        show_extra_option: Option<&str>,
        widths: &BTreeMap<String, usize>,
    ) -> Result<Inputs, CommandParseError<'a>> {
        let named = |field: &Field| {
            field.named() && !positionals.iter().any(|(name, _)| *name == field.name)
        };
        let mut iter = tokens.iter();
        let mut positional = self.fields.iter().filter(|f| !named(f)).peekable();
        let mut tail = Vec::new();
        let rest = match self.fields.as_slice() {
            [field]
                if !field.keyword_only
                    && matches!(field.kind, Kind::Strings | Kind::ScalarList(_)) =>
            {
                Some(field)
            }
            _ => None,
        };
        let mut input = Inputs::new();
        let mut options = true;
        let mut public_pair = None;
        while let Some(arg) = iter.next() {
            let (field, value) = if options && arg == "--" {
                options = false;
                if let (Some(flag), [key, value]) = (show_extra_option, iter.as_slice()) {
                    if key == flag && public_option_pair(flag, value, &self.fields, named) {
                        public_pair = Some(value);
                    }
                }
                continue;
            } else if options && eager.contains(&arg.as_str()) {
                continue;
            } else if options && matches!(arg.as_str(), "-h" | "--help") {
                return Err(
                    format!("Use {arg} alone for help or -- {arg} for positional text.").into(),
                );
            } else if options && arg.starts_with("--") {
                // Keep values (including underscores and further equals signs)
                // out of option-name normalization and usage diagnostics.
                let (arg, attached) = match arg.split_once('=') {
                    Some((flag, value)) => (flag, Some(value)),
                    None => (arg.as_str(), None),
                };
                if arg.contains('_') {
                    return Err(format!("Use {} instead of {arg}", arg.replace('_', "-")).into());
                }
                let option = arg[2..].replace('-', "_");
                if let Some(name) = option
                    .strip_prefix("null_")
                    .filter(|key| self.fields.iter().any(|f| f.nullable && f.name == *key))
                {
                    if attached.is_some() {
                        return Err(
                            format!("{arg} takes no value. Use {arg} alone to pass null.").into(),
                        );
                    }
                    if input.insert(name.to_owned(), Value::Null).is_some() {
                        return Err(format!("{name} was supplied twice").into());
                    }
                    continue;
                }
                let (name, negated) = match option.strip_prefix("no_") {
                    Some(name) if !self.fields.iter().any(|f| named(f) && f.name == option) => {
                        (name, true)
                    }
                    _ => (option.as_str(), false),
                };
                let f = self
                    .fields
                    .iter()
                    .find(|f| named(f) && f.name == name)
                    .ok_or_else(|| CommandParseError {
                        unknown_option: Some(arg),
                        message: self.unknown_option(arg, named),
                    })?;
                let v = if f.kind == Kind::Boolean && f.default.is_some() {
                    // A following boolean word may still be positional data.
                    let extra_bool = matches!(
                        iter.as_slice().first().map(String::as_str),
                        Some("true" | "false")
                    ) && positional.clone().next().is_none();
                    if attached.is_some() || extra_bool {
                        let flag = f.name.replace('_', "-");
                        return Err(
                            format!("Use --{flag} for true or --no-{flag} for false.").into()
                        );
                    }
                    Value::Bool(!negated)
                } else if negated {
                    return Err(CommandParseError {
                        unknown_option: Some(arg),
                        message: format!("Unknown option {arg}"),
                    });
                } else {
                    // Never consume a switch such as --dry-run as a missing
                    // text value. Attached values are always literal data.
                    let value = attached
                        .or_else(|| iter.next().map(String::as_str))
                        .ok_or_else(|| format!("Missing value for {arg}"))?;
                    if attached.is_none() && (value.starts_with("--") || value == "-h") {
                        return Err(format!(
                            "Missing value for {arg}. Use {arg}=VALUE for text that looks like an option."
                        ).into());
                    }
                    Value::String(value.to_owned())
                };
                (f, v)
            } else if positional.peek().is_some_and(|f| f.kind.repeated()) {
                // After removing switches and their values we can reserve
                // the required trailing words from right to left.
                tail.push(Value::String(arg.clone()));
                continue;
            } else {
                (
                    positional.next().or(rest).ok_or_else(|| {
                        // If the flag filled a positional slot, the remaining
                        // unmatched value is private even for an authorized pair.
                        if let Some(value) = public_pair.filter(|_| iter.len() == 1) {
                            return format!("Unexpected extra arguments after --: {arg} {value}");
                        }
                        if show_extra
                            && !arg.starts_with('-')
                            && !arg.contains('=')
                            && arg.len() <= 256
                        {
                            format!("Unexpected extra argument: {arg}")
                        } else {
                            "Too many positional arguments".to_owned()
                        }
                    })?,
                    Value::String(arg.clone()),
                )
            };
            if field.kind.repeated() {
                let entry = input
                    .entry(field.name.clone())
                    .or_insert_with(|| Value::Array(vec![]));
                if let Value::Array(items) = entry {
                    items.push(value);
                    continue;
                }
            }
            if input.insert(field.name.clone(), value).is_some() {
                return Err(format!("{} was supplied twice", field.name).into());
            }
        }
        // Eager display checks skip binding and trailing positional requirements.
        if !eager.is_empty() {
            return Ok(input);
        }
        if let Some(many) = positional.find(|f| f.kind.repeated()) {
            for field in positional.rev() {
                let width = widths.get(&field.name).copied().unwrap_or_default();
                if !field.required() || (field.kind.repeated() && width == 0) {
                    return Err(
                        "Only required scalars or fixed tuples may follow a variadic argument."
                            .to_owned()
                            .into(),
                    );
                }
                if field.kind.repeated() {
                    if tail.is_empty() {
                        continue;
                    }
                    if tail.len() < width {
                        return Err(
                            format!("Argument '{}' takes {width} values.", field.name).into()
                        );
                    }
                    let words = tail.split_off(tail.len() - width);
                    input.insert(field.name.clone(), Value::Array(words));
                } else if let Some(value) = tail.pop() {
                    input.insert(field.name.clone(), value);
                }
            }
            if !tail.is_empty() {
                input.insert(many.name.clone(), Value::Array(tail));
            }
        }
        for (name, fallback) in positionals {
            if let Some(value) = fallback {
                input
                    .entry(name.clone())
                    .or_insert_with(|| Value::String(value.clone()));
            }
        }
        Ok(input)
    }
}

fn public_option_pair(
    flag: &str,
    value: &str,
    fields: &[Field],
    named: impl Fn(&Field) -> bool,
) -> bool {
    let Some(label) = flag.strip_prefix("--") else {
        return false;
    };
    if flag.len() > 256
        || !label.starts_with(|c: char| c.is_ascii_alphabetic())
        || !label
            .split('-')
            .all(|part| !part.is_empty() && part.bytes().all(|b| b.is_ascii_alphanumeric()))
        || value.is_empty()
        || value.len() > 256
        || value.starts_with('-')
        || !value
            .chars()
            .all(|c| c.is_alphanumeric() || matches!(c, '-' | '_'))
    {
        return false;
    }
    let key = label.replace('-', "_");
    fields
        .iter()
        .any(|f| f.name == key && f.kind == Kind::Text && named(f))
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
                    omit_if_missing: false,
                    keyword_only: false,
                    nullable: false,
                    kind: Kind::Float,
                    default: None,
                },
                Field {
                    name: "large".into(),
                    omit_if_missing: false,
                    keyword_only: false,
                    nullable: false,
                    kind: Kind::Boolean,
                    default: Some(true.into()),
                },
            ],
        }
    }
    #[test]
    fn unknown_options_retain_only_the_spelling_and_original_diagnostic() {
        let mut plan = plan();
        plan.fields[0].keyword_only = true;
        for (flag, message) in [
            ("--larg", "Unknown option --larg. Did you mean --large?"),
            ("--no-weight", "Unknown option --no-weight"),
        ] {
            let args = [format!("{flag}=private=payload")];
            let error = plan
                .command_inputs_detailed(&args, &[], &BTreeMap::new(), false)
                .unwrap_err();
            assert_eq!(error.unknown_option, Some(flag));
            assert_eq!(error.message, message);
            assert_eq!(plan.command_inputs(&args, &[]).unwrap_err(), message);
        }
        for args in [
            ["--", "--larg"],
            ["--weight", "--larg"],
            ["--large", "true"],
        ] {
            let args = args.map(String::from);
            let error = plan
                .command_inputs_detailed(&args, &[], &BTreeMap::new(), true)
                .unwrap_err();
            assert_eq!(error.unknown_option, None);
        }
    }

    #[test]
    fn boolean_words_are_only_command_inputs() {
        let field = &plan().fields[1];
        for (word, expected) in [(" On ", true), ("YES", true), ("0", false), ("N", false)] {
            let raw = json!(word);
            assert_eq!(field.parse(&raw, Source::Command), Ok(json!(expected)));
            for source in [Source::Json, Source::Form, Source::Query] {
                assert_eq!(
                    field.parse(&raw, source).unwrap_err().code,
                    "invalid_boolean"
                );
            }
        }
        for raw in [json!(" "), json!("2"), json!(1), json!(null)] {
            assert_eq!(
                field.parse(&raw, Source::Command).unwrap_err().code,
                "invalid_boolean"
            );
        }
    }

    #[test]
    fn a_float_never_rounds_a_whole_number() {
        let field = Field {
            kind: Kind::Float,
            ..plan().fields[0].clone()
        };
        let limit = 1_i64 << 53;
        for (raw, expected) in [
            (json!(2), Some(2.0)),
            (json!(-limit), Some(-9007199254740992.0)),
            (json!(limit + 1), None),
            (json!(-limit - 1), None),
            (json!(u64::MAX), None),
            (json!(0.1), Some(0.1)),
            (json!("0"), Some(0.0)),
            (json!("-0"), Some(-0.0)),
            (json!("+007"), Some(7.0)),
            (json!("9007199254740993"), None),
            (json!("9007199254740993.0"), Some(9007199254740992.0)),
            (
                json!("1180591620717411303424"),
                Some(1180591620717411303424.0),
            ),
            (json!("1180591620717411303425"), None),
        ] {
            let read = field.parse(&raw, Source::Command);
            match expected {
                Some(value) => assert_eq!(read, Ok(json!(value)), "{raw}"),
                None => assert!(
                    read.unwrap_err().message.ends_with("keeps every digit."),
                    "{raw}"
                ),
            }
        }
    }

    #[test]
    fn integers_are_strict_and_only_commands_exceed_the_wire_range() {
        let field = Field {
            kind: Kind::Integer,
            ..plan().fields[0].clone()
        };
        let sources = [Source::Command, Source::Query, Source::Form];
        for (word, expected) in [("+2", 2), ("-0", 0), ("007", 7)] {
            for source in sources {
                assert_eq!(field.parse(&json!(word), source), Ok(json!(expected)));
            }
        }
        for word in [
            "", "+", " 2", "2 ", "1_000", "٣", "２", "--2", "+-2", "2.0", "0x2",
        ] {
            for source in sources {
                assert_eq!(
                    field.parse(&json!(word), source).unwrap_err().code,
                    "invalid_integer"
                );
            }
        }
        let padded = "0".repeat(MAX_INTEGER_DIGITS + 1);
        assert!(field.parse(&json!(padded), Source::Command).is_err());
        let rule = Bounds::new("int", serde_json::from_value(json!({"ge": 0})).unwrap()).unwrap();
        assert!(rule.accepts(&json!(0)) && rule.accepts_beyond(false));
        assert!(!rule.accepts(&json!("hello")) && !rule.accepts_beyond(true));
        let long = "9".repeat(MAX_INTEGER_DIGITS);
        for (word, expected) in [
            ("9223372036854775808", "9223372036854775808"),
            ("+9223372036854775808", "9223372036854775808"),
            ("-9223372036854775809", "-9223372036854775809"),
            (&long, &long),
        ] {
            assert_eq!(
                field.parse(&json!(word), Source::Command),
                Ok(json!(expected))
            );
            for source in [Source::Query, Source::Form, Source::Json] {
                assert!(field.parse(&json!(word), source).is_err());
            }
        }
        assert!(field.parse(&json!(long + "9"), Source::Command).is_err());

        let bounded = |limits| Field {
            kind: Kind::Bounded(Box::new(
                Bounds::new("int", serde_json::from_str(limits).unwrap()).unwrap(),
            )),
            ..field.clone()
        };
        let big = [json!("9223372036854775808"), json!("-9223372036854775809")];
        for value in &big {
            let error = bounded(r#"{"ge":0,"le":5}"#)
                .parse(value, Source::Command)
                .unwrap_err();
            assert_eq!(error.code, "outside_bounds");
        }
        let floor = bounded(r#"{"gt":0}"#);
        assert!(floor.parse(&big[0], Source::Command).is_ok());
        assert!(floor.parse(&big[1], Source::Command).is_err());
    }

    #[test]
    fn repeated_positionals_reserve_a_trailing_scalar() {
        let mut quote = plan();
        let mut names = quote.fields[0].clone();
        names.name = "names".into();
        names.kind = Kind::Strings;
        quote.fields.insert(0, names);
        let fields = [("names".into(), None)];
        let args = ["first", "--no-large", "second", "3"].map(String::from);
        let bound = quote.command_with_positionals(&args, &fields).unwrap();
        assert_eq!(bound["names"], json!(["first", "second"]));
        assert_eq!(bound["weight"], json!(3.0));
        assert_eq!(bound["large"], json!(false));
        assert!(quote
            .command_with_positionals(&["3".into()], &fields)
            .is_err());
    }

    #[test]
    fn repeated_positionals_reserve_a_fixed_group_before_a_scalar() {
        let mut quote = plan();
        let mut words = quote.fields[0].clone();
        words.kind = Kind::Strings;
        for name in ["pair", "items"] {
            words.name = name.into();
            quote.fields.insert(0, words.clone());
        }
        let fields = [("items".into(), None), ("pair".into(), None)];
        let args = ["a", "--no-large", "b", "--", "-x", "-y", "2"].map(String::from);
        let widths = BTreeMap::from([("pair".into(), 2)]);
        assert!(quote.command_inputs(&args, &fields).is_err());
        let parsed = quote
            .command_inputs_with_widths(&args, &fields, &widths, false)
            .unwrap();
        let bound = quote.bind_command(&parsed).unwrap();
        assert_eq!(bound["items"], json!(["a", "b"]));
        assert_eq!(bound["pair"], json!(["-x", "-y"]));
        assert_eq!(bound["weight"], json!(2.0));
        assert_eq!(bound["large"], json!(false));
        let short = ["private", "2"].map(String::from);
        assert_eq!(
            quote
                .command_inputs_with_widths(&short, &fields, &widths, false)
                .unwrap_err(),
            "Argument 'pair' takes 2 values."
        );
    }

    #[test]
    fn positional_fallback_is_data_and_cli_values_win() {
        let mut quote = plan();
        quote.fields[0].default = Some(json!(3.0));
        let fields = [("weight".into(), Some("4".into()))];
        assert_eq!(
            quote.command_with_positionals(&[], &fields).unwrap()["weight"],
            json!(4.0)
        );
        let args = ["--no-large".into(), "5".into()];
        let values = quote.command_with_positionals(&args, &fields).unwrap();
        assert_eq!(values["weight"], json!(5.0));
        assert_eq!(values["large"], json!(false));
        assert!(quote
            .command_with_positionals(&["--weight=9".into()], &fields)
            .is_err());
        let bad = [("weight".into(), Some("--large".into()))];
        assert!(quote.command_with_positionals(&[], &bad).is_err());
    }

    #[test]
    fn omission_without_a_json_default_does_not_authorize_null_or_path_capture() {
        let mut patch = plan();
        let empty = Inputs::new();
        assert!(patch.bind(&empty, Source::Json).is_err());
        patch.fields[0].omit_if_missing = true;
        assert!(patch.validate_route("/items/{weight}").is_err());
        assert_eq!(patch.bind(&empty, Source::Json).unwrap(), empty);
        let mut supplied = Inputs::from([("weight".into(), Value::Null)]);
        assert!(patch.bind(&supplied, Source::Json).is_err());
        supplied.insert("weight".into(), json!(0.0));
        assert_eq!(patch.bind(&supplied, Source::Json).unwrap(), supplied);
        patch.fields[0].nullable = true;
        supplied.insert("weight".into(), Value::Null);
        assert_eq!(patch.bind(&supplied, Source::Json).unwrap(), supplied);
    }

    #[test]
    fn only_a_matching_bounded_file_part_can_supply_bytes() {
        let mut form = plan();
        form.fields[0].kind = Kind::File {
            max_bytes: 4,
            accept: None,
        };
        let empty = Inputs::new();
        for size in [0, 4] {
            let bound = form
                .bind_with_file(&empty, Source::Form, Some(("weight", size)))
                .unwrap();
            assert_eq!(bound, Inputs::from([("large".into(), json!(false))]));
        }
        let error = form
            .bind_with_file(&empty, Source::Form, Some(("weight", 5)))
            .unwrap_err();
        assert_eq!(error[0].code, "file_too_large");
        assert!(form
            .bind_with_file(&empty, Source::Form, Some(("other", 4)))
            .is_err());
        for source in [Source::Json, Source::Query, Source::Form] {
            let text = Inputs::from([("weight".into(), json!("local.png"))]);
            assert!(form.bind(&text, source).is_err());
            assert!(form
                .bind_with_file(&text, source, Some(("weight", 1)))
                .is_err());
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
    fn only_blank_required_form_numbers_use_missing_field_feedback() {
        for (kind, invalid) in [
            (Kind::Integer, "invalid_integer"),
            (Kind::Float, "invalid_float"),
        ] {
            let mut plan = plan();
            plan.fields[0].kind = kind;
            let blank = Inputs::from([("weight".into(), json!(""))]);
            let missing = plan.bind(&Inputs::new(), Source::Form).unwrap_err();
            assert_eq!(missing[0].code, "required");
            assert_eq!(plan.bind(&blank, Source::Form).unwrap_err(), missing);
            for source in [Source::Json, Source::Command, Source::Query] {
                assert_eq!(plan.bind(&blank, source).unwrap_err()[0].code, invalid);
            }
            let malformed = Inputs::from([("weight".into(), json!("10x"))]);
            assert_eq!(
                plan.bind(&malformed, Source::Form).unwrap_err()[0].code,
                invalid
            );
            plan.fields[0].default = Some(json!(5));
            assert_eq!(
                plan.bind(&blank, Source::Form).unwrap_err()[0].code,
                invalid
            );
            plan.fields[0].default = None;
            plan.fields[0].nullable = true;
            assert_eq!(
                plan.bind(&blank, Source::Form).unwrap_err()[0].code,
                invalid
            );
        }
    }

    #[test]
    fn suggest_only_one_close_named_option_without_its_value() {
        let mut p = plan();
        let typo = ["--larg=private".into()];
        assert_eq!(
            p.command(&typo).unwrap_err(),
            "Unknown option --larg. Did you mean --large?"
        );
        assert_eq!(
            p.command(&["--weigh".into()]).unwrap_err(),
            "Unknown option --weigh"
        );
        let mut other = p.fields[1].clone();
        other.name = "lark".into();
        p.fields.push(other);
        assert_eq!(p.command(&typo).unwrap_err(), "Unknown option --larg");
    }

    #[test]
    fn attached_values_are_data_and_switches_take_no_value() {
        let mut p = plan();
        let err = p
            .command(&["2".into(), "--large=false".into()])
            .unwrap_err();
        assert!(err.contains("--no-large"));
        assert_eq!(
            p.command(&["2".into(), "--large".into(), "false".into()])
                .unwrap_err(),
            err
        );
        p.fields[0].kind = Kind::Text;
        assert_eq!(
            p.command(&["--large".into(), "false".into()]).unwrap()["weight"],
            "false"
        );
        p.fields[1].kind = Kind::Text;
        p.fields[1].nullable = true;
        p.fields[1].default = None;
        for value in ["", "--help", "a_b=c=d"] {
            let input = p
                .command(&[format!("--large={value}"), "2".into()])
                .unwrap();
            assert_eq!(input["large"], value);
        }
        for flag in ["--null-large", "--unknown", "--wrong_spelling"] {
            let err = p
                .command(&["2".into(), format!("{flag}=private_value")])
                .unwrap_err();
            assert!(!err.contains("private"));
        }
        assert!(p
            .command(&["2".into(), "--large=".into(), "--large".into(), "x".into()])
            .is_err());
    }

    #[test]
    fn only_explicitly_public_surplus_words_appear_in_errors() {
        let p = plan();
        let words = ["1".into(), "second".into(), "third".into()];
        assert_eq!(
            p.command_inputs(&words, &[]).unwrap_err(),
            "Too many positional arguments"
        );
        assert_eq!(
            p.command_inputs_showing_extra(&words, &[]).unwrap_err(),
            "Unexpected extra argument: second"
        );
        for word in ["--password", "token=private", &"x".repeat(257)] {
            let args = ["1".into(), "--".into(), word.into()];
            assert_eq!(
                p.command_inputs_showing_extra(&args, &[]).unwrap_err(),
                "Too many positional arguments"
            );
        }
    }

    #[test]
    fn public_option_pair_requires_exact_unmatched_terminator_tail() {
        let mut p = plan();
        p.fields[0].name = "name".into();
        p.fields[0].kind = Kind::Text;
        p.fields[0].keyword_only = true;
        let error = |words: &[&str], flag: &str| {
            let args = words.iter().map(|s| s.to_string()).collect::<Vec<_>>();
            p.command_inputs_showing_option(&args, &[], &BTreeMap::new(), flag)
                .unwrap_err()
                .message
        };
        for value in ["Camila", "Éva-2_李", &"é".repeat(128)] {
            assert_eq!(
                error(&["--name", "private", "--", "--name", value], "--name"),
                format!("Unexpected extra arguments after --: --name {value}")
            );
        }
        let private = "Too many positional arguments";
        for value in [
            "",
            "-abc",
            "--",
            "a=b",
            "a b",
            "a\nb",
            "a\x1bb",
            "a\u{2028}b",
            "one/two",
            "a@b",
            &"é".repeat(129),
        ] {
            assert_eq!(error(&["--", "--name", value], "--name"), private);
        }
        for words in [
            &["--", "--name"][..],
            &["--", "--name=private", "private"],
            &["--", "--name", "private", "more"],
            &["private", "--", "--name", "Camila"],
            &["--", "private", "--name", "Camila"],
            &["--", "--", "--name", "Camila"],
            &["--", "--other", "private"],
            &["private", "more"],
        ] {
            assert_eq!(error(words, "--name"), private);
        }
        for flag in [
            "--large",
            "--unknown",
            "--name=",
            "--na_me",
            "--bad pair",
            "---name",
            "-n",
        ] {
            assert_eq!(error(&["--", flag, "private"], flag), private);
        }
        let args = ["--", "--name", "Camila"].map(String::from);
        assert_eq!(p.command_inputs(&args, &[]).unwrap_err(), private);
        assert_eq!(
            p.command_inputs_showing_extra(&args, &[]).unwrap_err(),
            private
        );
        assert_eq!(
            p.command_inputs_showing_option(&args[1..], &[], &BTreeMap::new(), "--name")
                .unwrap()["name"],
            "Camila"
        );
        p.fields.push(Field {
            name: "first".into(),
            keyword_only: false,
            ..p.fields[0].clone()
        });
        for words in [
            vec!["--", "--name", "private"],
            vec!["--", "first", "--name", "private"],
        ] {
            let args = words.into_iter().map(String::from).collect::<Vec<_>>();
            assert_eq!(
                p.command_inputs_showing_option(&args, &[], &BTreeMap::new(), "--name")
                    .unwrap_err()
                    .message,
                private
            );
        }
    }

    #[test]
    fn a_named_value_cannot_swallow_an_option_or_terminator() {
        let mut p = plan();
        p.fields[0].kind = Kind::Text;
        p.fields[0].keyword_only = true;
        for option in [
            "--large",
            "--no-large",
            "--help",
            "-h",
            "--",
            "--old=private",
        ] {
            let error = p.command(&["--weight".into(), option.into()]).unwrap_err();
            assert!(error.starts_with("Missing value for --weight"));
            assert!(error.contains("--weight=VALUE"));
            assert!(!error.contains("private"));
            let input = p.command(&[format!("--weight={option}")]).unwrap();
            assert_eq!(input["weight"], option);
        }
        for value in ["-", "", "-4", "-12.5", "text=--large"] {
            let input = p.command(&["--weight".into(), value.into()]).unwrap();
            assert_eq!(input["weight"], value);
        }
        p.fields[0].keyword_only = false;
        let input = p.command(&["--".into(), "--no-large".into()]).unwrap();
        assert_eq!(input["weight"], "--no-large");
        assert!(!input.contains_key("large"));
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
