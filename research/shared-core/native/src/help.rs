//! Grouped help. Line breaks follow Python's textwrap exactly.
use crate::command::{Command, Item, Scalar, Usage};

fn len(text: &str) -> usize {
    text.chars().count()
}

fn space(c: char) -> bool {
    matches!(c, '\t' | '\n' | '\x0b' | '\x0c' | '\r' | ' ')
}

fn word(c: char) -> bool {
    c.is_alphanumeric() || c == '_'
}

/// What may touch a dash: textwrap's word punctuation.
fn joins(c: char) -> bool {
    word(c) || matches!(c, '!' | '"' | '\'' | '&' | '.' | ',' | '?')
}

fn letter(c: char) -> bool {
    c.is_alphabetic() || c == '_'
}

/// Split where a line may break: at spaces, after a hyphen inside a word, and
/// around a dash of two or more hyphens.
fn chunks(text: &[char]) -> Vec<String> {
    let at = |i: usize| text.get(i).copied();
    let before = |i: usize, back: usize| i.checked_sub(back).and_then(at);
    let dash = |i: usize| {
        let run = text[i.min(text.len())..]
            .iter()
            .take_while(|c| **c == '-')
            .count();
        (run >= 2 && at(i + run).is_some_and(word) && before(i, 1).is_some_and(joins))
            .then_some(run)
    };
    let mut found = Vec::new();
    let mut start = 0;
    while start < text.len() {
        let end = if space(text[start]) {
            start + text[start..].iter().take_while(|c| space(**c)).count()
        } else if let Some(run) = dash(start) {
            start + run
        } else {
            let mut end = start + 1;
            loop {
                match at(end) {
                    None => break end,
                    Some(c) if space(c) => break end,
                    Some('-') => {
                        let letters = |back| before(end, back).is_some_and(letter);
                        let pair = letters(1) && letters(2);
                        let single = letters(1) && before(end, 2) == Some('-') && letters(3);
                        let next = at(end + 1).is_some_and(letter)
                            && (at(end + 2).is_some_and(letter)
                                || at(end + 2) == Some('-') && at(end + 3).is_some_and(letter));
                        if (pair || single) && next {
                            break end + 1;
                        }
                        if dash(end).is_some() {
                            break end;
                        }
                    }
                    Some(_) => {}
                }
                end += 1;
            }
        };
        found.push(text[start..end].iter().collect());
        start = end;
    }
    found
}

pub fn wrap(text: &str, width: usize) -> Vec<String> {
    let mut plain = Vec::new();
    for c in text.chars() {
        match c {
            '\t' => {
                let column = plain.iter().rev().take_while(|c| **c != '\n').count();
                plain.extend(std::iter::repeat_n(' ', 8 - column % 8));
            }
            c => plain.push(c),
        }
    }
    for c in &mut plain {
        if space(*c) {
            *c = ' ';
        }
    }
    let mut rest = chunks(&plain);
    rest.reverse();
    let blank = |chunk: &String| chunk.chars().all(char::is_whitespace);
    let mut lines: Vec<String> = Vec::new();
    while !rest.is_empty() {
        let mut line: Vec<String> = Vec::new();
        let mut used = 0;
        if !lines.is_empty() && rest.last().is_some_and(blank) {
            rest.pop();
        }
        while let Some(chunk) = rest.pop_if(|chunk| used + len(chunk) <= width) {
            used += len(&chunk);
            line.push(chunk);
        }
        if let Some(chunk) = rest.last_mut().filter(|chunk| len(chunk) > width) {
            // With no room left this adds an empty piece, and so keeps the space
            // before it. Python does the same.
            let left = width - used;
            let letters: Vec<char> = chunk.chars().collect();
            let hyphen = letters[..left].iter().rposition(|c| *c == '-');
            let end = hyphen
                .filter(|h| *h > 0 && letters[..*h].iter().any(|c| *c != '-'))
                .map_or(left, |h| h + 1);
            line.push(letters[..end].iter().collect());
            *chunk = letters[end..].iter().collect();
        }
        if line.last().is_some_and(blank) {
            line.pop();
        }
        if !line.is_empty() {
            lines.push(line.concat());
        }
    }
    lines
}

fn label(item: &Item) -> String {
    if item.flags.is_empty() {
        return item.name.clone();
    }
    if item.kind == Scalar::Bool {
        return item.flags.join(", ");
    }
    let mut value = item.name.to_uppercase();
    if !item.choices.is_empty() {
        let choices: Vec<_> = item
            .choices
            .iter()
            .map(|c| c.as_str().map_or_else(|| c.to_string(), Into::into))
            .collect();
        value = format!("{{{}}}", choices.join(","));
    }
    if item.implicit.is_some() {
        value = format!("[{value}]");
    }
    let named: Vec<_> = item
        .flags
        .iter()
        .map(|flag| format!("{flag} {value}"))
        .collect();
    named.join(", ")
}

fn sections(command: &Command) -> Vec<(&str, Vec<&Item>)> {
    let mut found: Vec<(&str, Vec<&Item>)> = Vec::new();
    for item in &command.items {
        match found.iter_mut().find(|(title, _)| *title == item.section) {
            Some((_, items)) => items.push(item),
            None => found.push((&item.section, vec![item])),
        }
    }
    let first = command.items.iter().find(|item| item.flags.is_empty());
    if let Some(first) = first.filter(|i| Some(&i.name) == command.leading.as_ref()) {
        if let Some(at) = found.iter().position(|(title, _)| *title == first.section) {
            found[..=at].rotate_right(1);
        }
    }
    found
}

pub fn page_width(columns: usize) -> usize {
    columns.saturating_sub(2).max(32)
}

pub fn usage(command: &Command, prog: &str, width: usize) -> String {
    match &command.usage {
        Some(Usage::Text(text)) if !text.is_empty() => {
            return format!("usage: {}", text.trim_end());
        }
        Some(Usage::Parts(parts)) if !parts.is_empty() => {
            let prefix = format!("usage: {prog} ");
            let mut line = prefix.trim_end().to_string();
            for part in parts {
                let used = len(line.rsplit('\n').next().unwrap_or(&line));
                if used + len(part) + 1 > width {
                    line.push('\n');
                    line.push_str(&" ".repeat(len(&prefix)));
                } else {
                    line.push(' ');
                }
                line.push_str(part);
            }
            return line;
        }
        _ => {}
    }
    let mut line = format!("usage: {prog} [options]");
    for item in command.items.iter().filter(|item| item.flags.is_empty()) {
        let name = &item.name;
        line.push(' ');
        line.push_str(&match (item.many, item.required) {
            (true, true) => format!("{name} [{name} ...]"),
            (true, false) => format!("[{name} ...]"),
            _ => name.clone(),
        });
    }
    line
}

pub fn render(command: &Command, prog: &str, columns: usize) -> String {
    let width = page_width(columns);
    let mut blocks = vec![usage(command, prog, width)];
    if !command.description.is_empty() {
        blocks.push(wrap(&command.description, width).join("\n"));
    }
    let widest = command.items.iter().map(|i| len(&label(i))).max();
    let column = (widest.unwrap_or(0) + 4).min(24).min(width - 20);
    for (title, items) in sections(command) {
        let mut lines = vec![format!("{title}:")];
        for item in items {
            let mut line = format!("  {}", label(item));
            let help = item.help.split_whitespace().collect::<Vec<_>>().join(" ");
            let mut details = wrap(&help, width - column).into_iter();
            if len(&line) + 2 <= column {
                if let Some(first) = details.next() {
                    line.push_str(&" ".repeat(column - len(&line)));
                    line.push_str(&first);
                }
            }
            lines.push(line);
            lines.extend(details.map(|line| " ".repeat(column) + &line));
        }
        blocks.push(lines.join("\n"));
    }
    blocks.join("\n\n")
}
