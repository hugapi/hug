//! Standalone Markdown from the static command report. Source text is data,
//! including when the document is later rendered by a third-party reader.
use serde_json::Value;
use std::fmt::Write;

fn line(text: &str) -> String {
    text.split('\x0c')
        .next()
        .unwrap_or_default()
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .replace(
            |c: char| {
                c.is_control() || matches!(c, '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
            },
            "",
        )
}

fn plain(text: &str) -> String {
    let mut out = String::new();
    for c in text.chars() {
        if "\\`*_[]#!|~".contains(c) {
            out.push('\\');
        }
        out.push(c);
    }
    super::docs::escape(&out)
}

// Only emit fixed spans. No links, supplied CSS or raw HTML, even in Rich mode.
fn prose(text: &str, rich: bool) -> String {
    let text = line(text);
    if !rich || !text.contains('[') {
        return plain(&text);
    }
    let mut out = String::new();
    let mut stack = Vec::new();
    for part in text.split_inclusive(']') {
        let Some((before, tag)) = part.strip_suffix(']').and_then(|s| s.rsplit_once('[')) else {
            out.push_str(&plain(part));
            continue;
        };
        out.push_str(&plain(before));
        let style = match tag {
            "bold" => "font-weight: bold",
            "red" => "color: #800000; text-decoration-color: #800000",
            "green" => "color: #008000; text-decoration-color: #008000",
            "bold red" | "red bold" => {
                "color: #800000; text-decoration-color: #800000; font-weight: bold"
            }
            _ => {
                if !stack.is_empty()
                    && (tag == "/" || tag.strip_prefix('/') == stack.last().copied())
                {
                    stack.pop();
                    out.push_str("</span>");
                } else {
                    out.push_str(&plain(&format!("[{tag}]")));
                }
                continue;
            }
        };
        stack.push(tag);
        write!(out, "<span style=\"{style}\">").unwrap();
    }
    if stack.is_empty() {
        out
    } else {
        plain(&text)
    }
}

fn label(value: &Value) -> String {
    line(value.as_str().unwrap_or_default()).replace('`', "�")
}

fn annotation(field: &Value) -> String {
    let Some(default) = field.get("default") else {
        return "[required]".into();
    };
    if field["hide_input"] == true {
        return String::new();
    }
    // The source reader redacts sensitive values. Never serialize arbitrary
    // JSON or infer a display label from a string default.
    let display = if let Some(text) = field["default_label"].as_str() {
        plain(&line(text))
    } else if let Some(yes) = default.as_bool() {
        field[if yes { "flag" } else { "negative" }]
            .as_str()
            .map(|flag| plain(line(flag).trim_start_matches('-')))
            .unwrap_or_else(|| yes.to_string())
    } else if default.is_number() {
        default.to_string()
    } else {
        return String::new();
    };
    format!("[default: {display}]")
}

fn parameter(field: &Value, rich: bool) -> String {
    let mut name = if field["positional"] == true {
        label(&field["name"])
    } else {
        let mut flags = Vec::new();
        for key in ["flag", "short", "negative", "negative_short", "null"] {
            // Explicit boolean spellings replace the generated null flag.
            if key == "null" && field["type"] == "bool" && !items(&field["names"]).is_empty() {
                continue;
            }
            if field[key].is_string() {
                flags.push(label(&field[key]));
            }
        }
        flags.extend(items(&field["aliases"]).iter().map(label));
        flags.join(" / ")
    };
    if field["positional"] == true || field["type"] != "bool" && field["count"] != true {
        write!(name, " <{}>", label(&field["type"])).unwrap();
    }
    let help = field["help"].as_str().unwrap_or_default();
    let help = match help {
        "{default}" => "",
        text => text.strip_suffix(" {default}").unwrap_or(text),
    };
    let description = [prose(help, rich), annotation(field)]
        .into_iter()
        .filter(|s| !s.is_empty())
        .collect::<Vec<_>>()
        .join("  ");
    bullet(&name, &description)
}

fn bullet(name: &str, description: &str) -> String {
    if description.is_empty() {
        format!("* `{name}`")
    } else {
        format!("* `{name}`: {description}")
    }
}

fn items(value: &Value) -> &[Value] {
    value.as_array().map(Vec::as_slice).unwrap_or_default()
}

fn section(
    report: &Value,
    node: &Value,
    group: bool,
    command: &str,
    title: Option<&str>,
    depth: usize,
    blocks: &mut Vec<String>,
) {
    if node["hidden"] == true {
        return;
    }
    let rich = node["markup"] == "rich";
    let heading = title
        .map(|t| prose(t, false))
        .unwrap_or_else(|| format!("`{command}`"));
    blocks.push(format!("{} {heading}", "#".repeat(depth.min(6))));
    if let Some(help) = node["help"].as_str() {
        blocks.push(prose(help, rich));
    }
    if let Some(text) = node["return_description"].as_str() {
        blocks.push(format!("Returns: {}", plain(text)));
    }
    let mut usage = format!("$ {command} [OPTIONS]");
    if group {
        usage.push_str(" COMMAND [ARGS]...");
    }
    let mut arguments = Vec::new();
    let mut options = Vec::new();
    for field in items(&node["parameters"])
        .iter()
        .filter(|p| p["hidden"] != true)
    {
        if field["positional"] == true {
            let key = label(&field["name"]);
            if field.get("default").is_some() {
                write!(usage, " [{key}]").unwrap();
            } else {
                write!(usage, " {{{key}}}").unwrap();
            }
            arguments.push(parameter(field, rich));
        } else {
            options.push(parameter(field, rich));
        }
    }
    blocks.push(format!("**Usage**:\n\n```console\n{usage}\n```"));
    if !arguments.is_empty() {
        blocks.push(format!("**Arguments**:\n\n{}", arguments.join("\n")));
    }
    if group || node["help_option"] != false {
        options.push("* `--help`: Show this message and exit.".to_owned());
    }
    if !options.is_empty() {
        blocks.push(format!("**Options**:\n\n{}", options.join("\n")));
    }
    if let Some(epilog) = node["epilog"].as_str() {
        blocks.push(prose(epilog, rich));
    }
    if !group {
        return;
    }

    // Traverse only direct children, so hiding a group hides its whole subtree.
    let mut children = Vec::new();
    let mut listing = Vec::new();
    for key in ["commands", "groups"] {
        for child in items(&report[key]) {
            let path = child["name"].as_str().unwrap_or_default();
            let (parent, leaf) = path.rsplit_once(' ').unwrap_or(("", path));
            if leaf.is_empty() || parent != node["name"] || child["hidden"] == true {
                continue;
            }
            let name = line(leaf).replace('`', "�");
            listing.push(bullet(
                &name,
                &prose(
                    child["help"].as_str().unwrap_or_default(),
                    child["markup"] == "rich",
                ),
            ));
            children.push((child, key == "groups", format!("{command} {name}")));
        }
    }
    if !listing.is_empty() {
        blocks.push(format!("**Commands**:\n\n{}", listing.join("\n")));
    }
    for (child, group, path) in children {
        section(report, child, group, &path, None, depth + 1, blocks);
    }
}

pub(super) fn render(report: &Value, name: &str, title: Option<&str>) -> String {
    let standalone = report["standalone"] == true;
    let root = if standalone {
        &report["commands"][0]
    } else {
        items(&report["groups"])
            .iter()
            .find(|g| g["name"] == "")
            .unwrap_or(&Value::Null)
    };
    let mut blocks = Vec::new();
    section(report, root, !standalone, name, title, 1, &mut blocks);
    blocks.retain(|s| !s.is_empty());
    format!("{}\n", blocks.join("\n\n"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn help_option_can_be_disabled_without_hiding_group_help() {
        let report = json!({
            "groups": [{"name": ""}],
            "commands": [{"name": "quiet", "help_option": false}]
        });
        let text = render(&report, "app", None);
        let (root, leaf) = text.split_once("## `app quiet`").unwrap();
        assert!(root.contains("`--help`"));
        assert!(!leaf.contains("`--help`"));
        assert!(!leaf.contains("**Options**"));
    }

    #[test]
    fn groups_keep_the_command_path_and_omit_hidden_subtrees() {
        let report = json!({
            "groups": [{"name":"","help":"Demo App","epilog":"The end"}, {"name":"sub"}, {"name":"private","hidden":true}],
            "commands": [{"name":"sub hi","help":"Say Hi","parameters":[
                {"name":"user","positional":true,"type":"str","default":{"hidden":true},"default_label":"World"},
                {"name":"token","hidden":true,"default_label":"secret"}
            ]}, {"name":"private leak"}, {"name":"invisible","hidden":true}]
        });
        let text = render(&report, "multiapp", Some("Awesome CLI"));
        assert!(text.starts_with("# Awesome CLI\n\nDemo App\n\n"));
        assert!(text.contains("The end\n\n**Commands**:\n\n* `sub`\n\n## `multiapp sub`"));
        assert!(text.contains("### `multiapp sub hi`\n\nSay Hi"));
        assert!(text.contains("$ multiapp sub hi [OPTIONS] [user]"));
        assert!(text.contains("* `user <str>`: [default: World]"));
        for excluded in ["private", "leak", "invisible", "secret", "token"] {
            assert!(!text.contains(excluded));
        }
    }

    #[test]
    fn only_standalone_commands_are_flat() {
        let mut report = json!({"groups":[{"name":""}], "commands":[{"name":"hello","markup":"rich","help":"Say [bold red]hello[/bold red].","parameters":[
            {"name":"user_1","positional":true,"type":"str","help":"The [bold]cool[/bold] name"},
            {"name":"force","flag":"--force","negative":"--no-force","type":"bool","default":false}
        ]}]});
        assert!(render(&report, "demo", None).contains("## `demo hello`"));
        report["standalone"] = json!(true);
        let text = render(&report, "hello", None);
        assert!(text.contains("Say <span style=\"color: #800000; text-decoration-color: #800000; font-weight: bold\">hello</span>."));
        assert!(text.contains("$ hello [OPTIONS] {user_1}"));
        assert!(text.contains("The <span style=\"font-weight: bold\">cool</span> name  [required]"));
        assert!(text.contains("* `--force / --no-force`: [default: no-force]"));
        assert!(!text.contains("hello hello"));
    }

    #[test]
    fn explicit_boolean_flags_and_default_tokens_match_live_help() {
        let mut field = json!({
            "flag":"--accept", "names":["--accept"], "negative":"--reject",
            "type":"bool", "null":"--null-accept", "default":null,
            "help":"Use location{default}"
        });
        assert_eq!(
            parameter(&field, false),
            "* `--accept / --reject`: Use location{default}"
        );
        field["names"] = json!([]);
        field["help"] = json!("Use location {default}");
        assert_eq!(
            parameter(&field, false),
            "* `--accept / --reject / --null-accept`: Use location"
        );
    }

    #[test]
    fn source_cannot_insert_html_links_or_extra_sections() {
        let report = json!({"standalone":true,"commands":[{"markup":"rich",
            "help":"[red]<script>[/red]\n![img](url)\n# injected\u{c}private",
            "parameters":[{"flag":"--city","default":"secret","type":"str"},
                {"flag":"--key","hide_input":true,"default_label":"secret","default":12}]
        }]});
        let text = render(&report, "hello", Some("<img>"));
        let mut html = String::new();
        pulldown_cmark::html::push_html(&mut html, pulldown_cmark::Parser::new(&text));
        for forbidden in [
            "<script>",
            "<img",
            "<a ",
            "private",
            "secret",
            "[default:",
            "<h1>injected",
        ] {
            assert!(!html.contains(forbidden), "{html}");
        }
        assert!(html.contains("&lt;script&gt;"));
        assert!(!prose("[red]unclosed", true).contains("<span"));
        assert!(!prose("[bold]text[/bold]", false).contains("<span"));
    }
}
