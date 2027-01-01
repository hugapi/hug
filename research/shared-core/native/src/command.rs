//! A saved command: its option table, and how typed words bind to it.
//!
//! Values are positions in the original words, never copies, so a file name
//! that is not valid UTF-8 reaches Python unchanged.
use hug_core::{Field, Inputs, Kind, Plan, Source};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::HashMap;

pub const VERSION: u32 = 1;

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Scalar {
    Bool,
    Int,
    Str,
    Path,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(untagged)]
pub enum Usage {
    Text(String),
    Parts(Vec<String>),
}

/// One option, or a positional when it has no flags.
#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Item {
    pub name: String,
    pub kind: Scalar,
    pub section: String,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub flags: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub negatives: Vec<String>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub required: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub many: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub choices: Vec<Value>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub implicit: Option<Value>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub exclusive: Option<String>,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    pub help: String,
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Command {
    pub plan: u32,
    /// The function to import and call, as "module:name".
    pub handler: String,
    pub description: String,
    pub usage: Option<Usage>,
    pub version: Option<String>,
    pub abbreviate: bool,
    pub repeat_last: bool,
    pub error_format: String,
    /// The first parameter leads the help when it is positional.
    pub leading: Option<String>,
    /// Help is always first. Version follows when the command has one.
    pub items: Vec<Item>,
}

/// Part of one original word. A cluster such as `-vq` leaves `-q`, which is a
/// dash followed by the word from `shift + 1`.
#[derive(Clone, Copy, Debug)]
pub struct Span {
    pub index: usize,
    pub shift: usize,
    pub start: usize,
}

#[derive(Debug)]
pub enum Bound {
    Bool(bool),
    /// A JSON number, or exact decimal text beyond 64 bits.
    Int(Value),
    Text(Span),
    Declared(Value),
}

#[derive(Debug)]
pub enum Problem {
    Explicit(String, Span),
    Expected(String),
    Integer(String, Span),
    Choice(String, Bound, String),
    Ambiguous(Span, String),
    Conflict(String, String),
    Repeated(String),
    Missing(String),
    Unknown(Vec<Span>),
}

pub enum Outcome {
    Help,
    Version,
    /// One entry for each supplied item, in declaration order.
    Values(Vec<(usize, Vec<Bound>)>),
}

struct Word {
    index: usize,
    shift: usize,
    text: String,
}

impl Word {
    fn from(&self, start: usize) -> Span {
        Span {
            index: self.index,
            shift: self.shift,
            start,
        }
    }
}

impl Item {
    fn label(&self) -> String {
        self.flags.join("/")
    }

    fn kind(&self) -> Kind {
        match self.kind {
            Scalar::Bool => Kind::Boolean,
            Scalar::Int => Kind::Integer,
            Scalar::Str if !self.choices.is_empty() => Kind::Choices(
                self.choices
                    .iter()
                    .filter_map(|c| c.as_str().map(Into::into))
                    .collect(),
            ),
            Scalar::Str | Scalar::Path => Kind::Text,
        }
    }

    /// The shared core decides whether a word is a valid value.
    fn accepts(&self, text: &str) -> Option<Value> {
        let plan = Plan {
            name: String::new(),
            doc: String::new(),
            fields: vec![Field {
                name: self.name.clone(),
                kind: self.kind(),
                keyword_only: true,
                nullable: false,
                omit_if_missing: false,
                default: None,
            }],
        };
        let input = Inputs::from([(self.name.clone(), text.into())]);
        plan.bind(&input, Source::Command).ok()?.remove(&self.name)
    }

    fn convert(&self, label: &str, word: &Word, start: usize) -> Result<Bound, Problem> {
        let text = tail(&word.text, start);
        let span = word.from(start);
        let bound = match (self.kind, self.accepts(text)) {
            (Scalar::Int, Some(value)) => Bound::Int(value),
            (Scalar::Int, None) => return Err(Problem::Integer(label.into(), span)),
            (_, Some(_)) => return Ok(Bound::Text(span)),
            (_, None) => return Err(self.refuse(label, Bound::Text(span))),
        };
        match &bound {
            Bound::Int(value) if !self.choices.is_empty() && !self.choices.contains(value) => {
                Err(self.refuse(label, bound))
            }
            _ => Ok(bound),
        }
    }

    fn refuse(&self, label: &str, value: Bound) -> Problem {
        let choices: Vec<_> = self
            .choices
            .iter()
            .map(|c| c.as_str().map_or_else(|| c.to_string(), Into::into))
            .collect();
        Problem::Choice(label.into(), value, choices.join(", "))
    }
}

/// The text after `start` characters.
fn tail(text: &str, start: usize) -> &str {
    text.char_indices()
        .nth(start)
        .map_or("", |(at, _)| &text[at..])
}

/// `-3` and `-.5` are values, not switches.
fn negative_number(word: &str) -> bool {
    let Some(rest) = word.strip_prefix('-') else {
        return false;
    };
    let digits = |s: &str| s.bytes().all(|b| b.is_ascii_digit());
    match rest.split_once('.') {
        Some((whole, part)) => digits(whole) && !part.is_empty() && digits(part),
        None => !rest.is_empty() && digits(rest),
    }
}

struct Match<'a> {
    index: usize,
    item: &'a Item,
    /// As declared, even when typed as an abbreviation.
    flag: String,
    /// Where a value joined to the flag starts.
    attached: Option<usize>,
    /// Joined without `=`, so `-vq` may be `-v` followed by `-q`.
    clustered: bool,
}

struct Parser<'a> {
    command: &'a Command,
    /// In declaration order, for abbreviations.
    order: Vec<&'a str>,
    flags: HashMap<&'a str, usize>,
}

impl Command {
    pub fn load(text: &[u8]) -> Result<Self, String> {
        #[derive(Deserialize)]
        struct Header {
            plan: u32,
        }
        let header: Header = serde_json::from_slice(text).map_err(|e| e.to_string())?;
        if header.plan != VERSION {
            return Err(format!(
                "This command was built for plan {}, and Hug reads plan {VERSION}. \
                 Rebuild it with the installed Hug.",
                header.plan
            ));
        }
        serde_json::from_slice(text).map_err(|e| e.to_string())
    }

    /// Checks needed once, when a plan is saved.
    pub fn check(&self) -> Result<(), String> {
        let mut seen = HashMap::new();
        for item in &self.items {
            for flag in &item.flags {
                if seen.insert(flag, ()).is_some() {
                    return Err(format!("Duplicate flag {flag}."));
                }
            }
        }
        let named = |index: usize| self.items.get(index).map(|item| item.name.as_str());
        if named(0) != Some("help") || self.version.is_some() && named(1) != Some("version") {
            return Err("List help first, then version.".into());
        }
        if self.handler.split_once(':').is_none() {
            return Err("Name the handler as module:function.".into());
        }
        Ok(())
    }

    pub fn parse(&self, words: Vec<String>) -> Result<Outcome, Problem> {
        let mut order = Vec::new();
        let mut flags = HashMap::new();
        for (index, item) in self.items.iter().enumerate() {
            for flag in &item.flags {
                order.push(flag.as_str());
                flags.insert(flag.as_str(), index);
            }
        }
        Parser {
            command: self,
            order,
            flags,
        }
        .run(words)
    }
}

impl<'a> Parser<'a> {
    fn switch(&self, word: &str) -> bool {
        let name = word.split('=').next().unwrap_or(word);
        if word.starts_with('/') {
            return self.flags.contains_key(name);
        }
        if !word.starts_with('-') || word == "-" || negative_number(word) {
            return false;
        }
        !word.contains(' ') || self.flags.contains_key(short(word)) || self.flags.contains_key(name)
    }

    fn resolve(&self, word: &Word) -> Result<Option<Match<'a>>, Problem> {
        let text = &word.text;
        let (name, attached) = match text.split_once('=') {
            Some((name, _)) => (name, Some(name.chars().count() + 1)),
            None => (text.as_str(), None),
        };
        let known = |flag: &str, attached| {
            let index = self.flags[flag];
            Some(Match {
                index,
                item: &self.command.items[index],
                flag: flag.to_string(),
                attached,
                clustered: false,
            })
        };
        if self.flags.contains_key(name) {
            return Ok(known(name, attached));
        }
        if (name.starts_with("--") || name == "-") && self.command.abbreviate {
            let matches: Vec<_> = self
                .order
                .iter()
                .copied()
                .filter(|flag| flag.starts_with(name))
                .collect();
            return match matches[..] {
                [] => Ok(None),
                [flag] => Ok(known(flag, attached)),
                _ => Err(Problem::Ambiguous(word.from(0), matches.join(", "))),
            };
        }
        let flag = short(name);
        Ok(if self.flags.contains_key(flag) {
            known(flag, Some(2)).map(|found| Match {
                clustered: true,
                ..found
            })
        } else {
            None
        })
    }

    fn run(self, words: Vec<String>) -> Result<Outcome, Problem> {
        let items = &self.command.items;
        let mut values: Vec<Vec<Bound>> = items.iter().map(|_| Vec::new()).collect();
        let mut exclusive: HashMap<&str, String> = HashMap::new();
        let mut extras = Vec::new();
        let mut pending = (0..items.len()).filter(|i| items[*i].flags.is_empty());
        let mut positional = pending.next();
        let mut stack: Vec<Word> = words
            .into_iter()
            .enumerate()
            .rev()
            .map(|(index, text)| Word {
                index,
                shift: 0,
                text,
            })
            .collect();
        while let Some(mut word) = stack.pop() {
            if word.text == "--" || !self.switch(&word.text) {
                let accepted = positional.is_some();
                let mut run = Vec::new();
                loop {
                    if word.text == "--" {
                        if !accepted {
                            run.push(word);
                        }
                        run.extend(stack.drain(..).rev());
                        break;
                    }
                    run.push(word);
                    match stack.last() {
                        Some(next) if next.text == "--" || !self.switch(&next.text) => {}
                        _ => break,
                    }
                    word = stack.pop().expect("checked above");
                }
                for word in run {
                    let Some(index) = positional else {
                        extras.push(word.from(0));
                        continue;
                    };
                    let item = &items[index];
                    values[index].push(item.convert(&item.name, &word, 0)?);
                    if !item.many {
                        positional = pending.next();
                    }
                }
                if positional.is_some_and(|index| !values[index].is_empty()) {
                    positional = None;
                }
                continue;
            }
            let Some(found) = self.resolve(&word)? else {
                extras.push(word.from(0));
                continue;
            };
            let Match {
                index,
                item,
                flag,
                attached,
                clustered,
            } = found;
            let label = item.label();
            let value = if item.kind == Scalar::Bool {
                if clustered {
                    let text = format!("-{}", tail(&word.text, 2));
                    stack.push(Word {
                        index: word.index,
                        shift: word.shift + 1,
                        text,
                    });
                } else if let Some(start) = attached {
                    return Err(Problem::Explicit(label, word.from(start)));
                }
                Bound::Bool(!item.negatives.contains(&flag))
            } else if let Some(start) = attached {
                item.convert(&label, &word, start)?
            } else if stack.last().is_some_and(|next| !self.switch(&next.text)) {
                let next = stack.pop().expect("checked above");
                item.convert(&label, &next, 0)?
            } else if let Some(value) = &item.implicit {
                if !item.choices.is_empty() && !item.choices.contains(value) {
                    return Err(item.refuse(&label, Bound::Declared(value.clone())));
                }
                Bound::Declared(value.clone())
            } else {
                return Err(Problem::Expected(label));
            };
            if index == 0 {
                return Ok(Outcome::Help);
            }
            if index == 1 && self.command.version.is_some() {
                return Ok(Outcome::Version);
            }
            if let Some(group) = &item.exclusive {
                let other = exclusive.entry(group).or_insert_with(|| label.clone());
                if *other != label {
                    return Err(Problem::Conflict(label, other.clone()));
                }
            }
            if !item.many && !values[index].is_empty() {
                if !self.command.repeat_last {
                    return Err(Problem::Repeated(label));
                }
                values[index].clear();
            }
            values[index].push(value);
        }
        let unmet = |positional: bool| {
            items
                .iter()
                .zip(&values)
                .filter(move |(item, given)| {
                    item.required && given.is_empty() && item.flags.is_empty() == positional
                })
                .map(move |(item, _)| {
                    if positional {
                        item.name.clone()
                    } else {
                        item.label()
                    }
                })
        };
        let missing: Vec<_> = unmet(false).chain(unmet(true)).collect();
        if !missing.is_empty() {
            return Err(Problem::Missing(missing.join(", ")));
        }
        if !extras.is_empty() {
            return Err(Problem::Unknown(extras));
        }
        Ok(Outcome::Values(
            values
                .into_iter()
                .enumerate()
                .filter(|(_, given)| !given.is_empty())
                .collect(),
        ))
    }
}

/// The first two characters, where a short flag would be.
fn short(word: &str) -> &str {
    word.char_indices()
        .nth(2)
        .map_or(word, |(at, _)| &word[..at])
}
