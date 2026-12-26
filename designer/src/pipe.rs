//! Private child of the native editor. No greeting or listener. The parent
//! owns both ends and closes stdin to stop the session and any trusted run.
use crate::{run::Runner, Action, Workspace, BODY_LIMIT, INVALID_REQUEST};
use serde_json::{json, Value};
use std::{
    io::{self, BufRead, BufWriter, Read, Write},
    sync::Mutex,
};

const TOO_LONG: &str = "The hug studio request exceeds 256 KiB. Reduce the edit and try again.";

pub(super) fn serve(project: &Workspace, runner: &Mutex<Runner>) -> io::Result<()> {
    let mut input = io::stdin().lock();
    let mut output = BufWriter::new(io::stdout().lock());
    let mut line = Vec::new();
    loop {
        line.clear();
        // Allow either LF or CRLF outside the same byte limit as HTTP.
        let n = input
            .by_ref()
            .take((BODY_LIMIT + 2) as u64)
            .read_until(b'\n', &mut line)?;
        if n == 0 {
            return Ok(());
        }
        let reply = match line.strip_suffix(b"\n") {
            Some(bytes) => {
                let body = bytes.strip_suffix(b"\r").unwrap_or(bytes);
                dispatch(project, runner, body)
            }
            None if n > BODY_LIMIT => {
                // Discard the rest without storing it or treating it as an op.
                input.skip_until(b'\n')?;
                json!({"ok":false, "error":TOO_LONG})
            }
            // A closed pipe can leave a syntactically valid but unframed save.
            None => json!({"ok":false, "error":INVALID_REQUEST}),
        };
        serde_json::to_writer(&mut output, &reply)?;
        output.write_all(b"\n")?;
        output.flush()?;
    }
}

fn dispatch(project: &Workspace, runner: &Mutex<Runner>, body: &[u8]) -> Value {
    if body.len() > BODY_LIMIT {
        return json!({"ok":false, "error":TOO_LONG});
    }
    let Some(action) = std::str::from_utf8(body)
        .ok()
        .and_then(|text| serde_json::from_str::<Action>(text).ok())
    else {
        return json!({"ok":false, "error":INVALID_REQUEST});
    };
    match project.handle(action, runner) {
        Ok(mut result) => {
            if let Some(object) = result.as_object_mut() {
                object.remove("html");
                if let Some(pages) = object.get_mut("affected").and_then(Value::as_array_mut) {
                    for page in pages.iter_mut().filter_map(Value::as_object_mut) {
                        page.remove("html");
                    }
                }
            }
            // Move the static document into the envelope without copying it.
            let mut reply = json!({"ok":true});
            reply["result"] = result;
            reply
        }
        Err(message) => json!({"ok":false, "error":message}),
    }
}
