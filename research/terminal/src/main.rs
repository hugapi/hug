// Pipe-only experiment. No tty, shell or application imports.
use ratatui::{backend::TestBackend, widgets::Paragraph, Terminal};
use serde_json::Value;
use std::io::{self, BufRead};

fn visit(node: &Value, labels: &mut Vec<String>) {
    if node["kind"] == "display" || node["kind"] == "button" {
        labels.push(node["label"].as_str().unwrap().to_owned());
    }
    for child in node["children"].as_array().unwrap() {
        visit(child, labels)
    }
}
fn lookup<'a>(node: &'a Value, shortcut: &str) -> Option<&'a Value> {
    if node["enabled"] == true
        && node["shortcuts"]
            .as_array()?
            .contains(&Value::from(shortcut))
    {
        return Some(&node["key"]);
    }
    node["children"]
        .as_array()?
        .iter()
        .find_map(|child| lookup(child, shortcut))
}

fn main() -> io::Result<()> {
    let mut term = Terminal::new(TestBackend::new(80, 24))?;
    let raw = std::env::args().nth(1).as_deref() == Some("raw");
    for line in io::stdin().lock().lines() {
        let request: Value = serde_json::from_str(&line?)?;
        let root = &request["root"];
        let mut labels = vec![];
        visit(&root["tree"], &mut labels);
        if raw {
            let mut cells = [' '; 1920];
            for (row, label) in labels.iter().take(24).enumerate() {
                for (x, c) in label.chars().take(80).enumerate() {
                    cells[row * 80 + x] = c;
                }
            }
            std::hint::black_box(cells);
        } else {
            term.draw(|frame| {
                frame.render_widget(Paragraph::new(labels.join("\n")), frame.area())
            })?;
        }
        let key = lookup(&root["tree"], request["shortcut"].as_str().unwrap()).unwrap();
        let event = serde_json::json!({"action":"change","id":key,"payload":{},"revision":root["revision"],"session":root["session"]});
        println!("{event}");
    }
    Ok(())
}
