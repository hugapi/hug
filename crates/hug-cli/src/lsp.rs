//! Import-free checks for unsaved buffers. The protocol adapter is opt-in.
use std::io::{self, Read};
use std::path::Path;

const MAX_BYTES: usize = 16 * 1024 * 1024;

pub fn check_stdin(path: &Path) -> Result<Vec<hug_source::Diagnostic>, String> {
    let mut text = String::new();
    io::stdin()
        .lock()
        .take(MAX_BYTES as u64 + 1)
        .read_to_string(&mut text)
        .map_err(|_| "Cannot read standard input. Send UTF-8 Python source.")?;
    if text.len() > MAX_BYTES {
        return Err("Editor input exceeds the 16 MiB limit.".into());
    }
    Ok(hug_source::check_text(path, &text))
}

#[cfg(feature = "experimental-lsp")]
pub use protocol::run;

#[cfg(feature = "experimental-lsp")]
mod protocol {
    use super::MAX_BYTES;
    use hug_source::{analyze_editor, Diagnostic, FieldHover, Span};
    use serde_json::{json, Value};
    use std::collections::BTreeMap;
    use std::io::{self, BufRead, Read, Write};

    fn receive(input: &mut impl BufRead) -> io::Result<Option<Vec<u8>>> {
        let mut headers = input.take(8192);
        let mut length = None;
        loop {
            let mut line = String::new();
            if headers.read_line(&mut line)? == 0 && headers.limit() == 8192 {
                return Ok(None);
            }
            if line == "\r\n" {
                break;
            }
            let Some((name, value)) = line.split_once(':') else {
                return Err(io::Error::other("Invalid LSP header"));
            };
            if name.eq_ignore_ascii_case("Content-Length") {
                let size = value.trim().parse::<usize>().ok();
                if length.is_some() || !matches!(size, Some(1..=MAX_BYTES)) {
                    return Err(io::Error::other("Invalid LSP content length"));
                }
                length = size;
            }
        }
        let mut bytes = vec![0; length.ok_or_else(|| io::Error::other("Missing Content-Length"))?];
        input.read_exact(&mut bytes)?;
        Ok(Some(bytes))
    }

    fn send(output: &mut impl Write, value: Value) -> io::Result<()> {
        let bytes = value.to_string();
        write!(output, "Content-Length: {}\r\n\r\n{bytes}", bytes.len())?;
        output.flush()
    }

    fn error(id: &Value, code: i32, message: &str) -> Value {
        json!({"jsonrpc":"2.0","id":id,"error":{"code":code,"message":message}})
    }

    fn range(lines: &[&str], span: &Span) -> Value {
        // CLI spans use one-based Unicode scalar columns. LSP's default
        // positions count UTF-16 code units from zero (including emoji).
        let position = |line: usize, column: usize| {
            let character = lines[line - 1]
                .chars()
                .take(column - 1)
                .map(char::len_utf16)
                .sum::<usize>();
            json!({"line":line-1,"character":character})
        };
        json!({"start":position(span.line, span.column),"end":position(span.end_line,span.end_column)})
    }

    fn diagnostics(uri: &str, text: &str, findings: Vec<Diagnostic>) -> Vec<Value> {
        if findings.is_empty() {
            return Vec::new();
        }
        let lines: Vec<_> = text.split('\n').collect();
        findings
            .into_iter()
            .map(|d| {
                let mut entry = json!({
                    "range": range(&lines, &d.span), "code":d.code, "source":"hug",
                    "severity": if d.severity=="error" {1} else {2},
                    "message":format!("{}\n{}",d.reason,d.correction),
                    "data":{"evidence":d.evidence,"correction":d.correction},
                });
                if let Some(other) = d.related {
                    entry["relatedInformation"] = json!([{
                        "location":{"uri":uri,"range":range(&lines,&other)},
                        "message":"Related declaration"
                    }]);
                }
                entry
            })
            .collect()
    }

    struct Hover {
        line: usize,
        start: usize,
        end: usize,
        description: String,
    }

    struct Document {
        version: i64,
        fields: Vec<Hover>,
    }

    // Advance through the buffer once. Recounting from the beginning of a
    // long signature for every parameter would be quadratic.
    fn fields(text: &str, declarations: Vec<FieldHover>) -> Vec<Hover> {
        let mut line = 0;
        let mut column = 0;
        let mut offset = 0;
        declarations
            .into_iter()
            .map(|field| {
                for c in text[offset..field.span.start].chars() {
                    if c == '\n' {
                        line += 1;
                        column = 0;
                    } else {
                        column += c.len_utf16();
                    }
                }
                let start = column;
                column += text[field.span.clone()].encode_utf16().count();
                offset = field.span.end;
                let control = field.control.unwrap_or("unresolved");
                let required = if field.required { "required" } else { "optional" };
                let description = format!(
                    "{} — {control} ({required}, {})\n{}\nInferred from source. Runtime behavior unverified.",
                    field.name, field.binding, field.reason
                );
                Hover { line, start, end: column, description }
            })
            .collect()
    }

    fn hover(documents: &BTreeMap<String, Document>, id: &Value, params: &Value) -> Value {
        let position = &params["position"];
        let coordinate = |key: &str| {
            position[key]
                .as_u64()
                .filter(|n| *n <= i32::MAX as u64)
                .map(|n| n as usize)
        };
        let (Some(uri), Some(line), Some(character)) = (
            params["textDocument"]["uri"].as_str(),
            coordinate("line"),
            coordinate("character"),
        ) else {
            return error(
                id,
                -32602,
                "Expected a document URI and a nonnegative UTF-16 position",
            );
        };
        let result = documents.get(uri).and_then(|doc| {
            let i = doc.fields.partition_point(|f| (f.line, f.end) <= (line, character));
            let field = doc.fields.get(i)?;
            if field.line != line || character < field.start {
                return None;
            }
            Some(json!({
                "contents":{"kind":"plaintext", "value":field.description},
                "range":{"start":{"line":line,"character":field.start},"end":{"line":line,"character":field.end}}
            }))
        });
        json!({"jsonrpc":"2.0","id":id,"result":result})
    }

    // Full synchronization replaces all derived state at once. Keep only
    // source-safe display facts for the latest version of each open document.
    fn update(
        documents: &mut BTreeMap<String, Document>,
        method: &str,
        params: &Value,
    ) -> Option<Value> {
        let doc = &params["textDocument"];
        let uri = doc["uri"].as_str()?;
        let publish = |params| {
            Some(
                json!({"jsonrpc":"2.0","method":"textDocument/publishDiagnostics","params":params}),
            )
        };
        if method == "textDocument/didClose" {
            documents.remove(uri)?;
            return publish(json!({"uri":uri,"diagnostics":[]}));
        }
        let version = doc["version"].as_i64()?;
        if documents
            .get(uri)
            .is_some_and(|last| last.version >= version)
        {
            return None;
        }
        let text = match method {
            "textDocument/didOpen" if doc["languageId"] == "python" => doc["text"].as_str()?,
            "textDocument/didChange" if documents.contains_key(uri) => {
                let last = params["contentChanges"].as_array()?.last()?;
                if last.get("range").is_some() {
                    return None;
                }
                last["text"].as_str()?
            }
            _ => return None,
        };
        let analysis = analyze_editor(text);
        let findings = diagnostics(uri, &analysis.text, analysis.diagnostics);
        documents.insert(
            uri.into(),
            Document {
                version,
                fields: fields(&analysis.text, analysis.fields),
            },
        );
        publish(json!({"uri":uri,"version":version,"diagnostics":findings}))
    }

    fn serve(mut input: impl BufRead, mut output: impl Write) -> io::Result<u8> {
        let mut documents = BTreeMap::new();
        let mut initialized = false;
        let mut shutdown = false;
        while let Some(frame) = receive(&mut input)? {
            let Ok(msg) = serde_json::from_slice::<Value>(&frame) else {
                send(&mut output, error(&Value::Null, -32700, "Parse error"))?;
                continue;
            };
            let id = &msg["id"];
            let Some(method) = msg["method"].as_str().filter(|_| msg["jsonrpc"] == "2.0") else {
                send(&mut output, error(&Value::Null, -32600, "Invalid request"))?;
                continue;
            };
            if method == "exit" {
                return Ok(u8::from(!shutdown));
            }
            if msg.get("id").is_none() {
                if initialized && !shutdown {
                    if let Some(reply) = update(&mut documents, method, &msg["params"]) {
                        send(&mut output, reply)?;
                    }
                }
                continue;
            }
            let response = match method {
                "initialize" if !initialized => {
                    initialized = true;
                    json!({"jsonrpc":"2.0","id":id,"result":{"capabilities":{
                        "positionEncoding":"utf-16","hoverProvider":true,"textDocumentSync":{"openClose":true,"change":1}
                    }}})
                }
                _ if !initialized => error(id, -32002, "Server not initialized"),
                _ if shutdown || method == "initialize" => error(id, -32600, "Invalid request"),
                "textDocument/hover" => hover(&documents, id, &msg["params"]),
                "shutdown" => {
                    shutdown = true;
                    json!({"jsonrpc":"2.0","id":id,"result":null})
                }
                _ => error(id, -32601, "Method not found"),
            };
            send(&mut output, response)?;
        }
        Ok(u8::from(!shutdown))
    }

    pub fn run(mut args: impl Iterator<Item = String>) -> Result<u8, String> {
        match (args.next().as_deref(), args.next()) {
            (None, None) => {
                serve(io::stdin().lock(), io::stdout().lock()).map_err(|e| e.to_string())
            }
            (Some("-h" | "--help"), None) => {
                println!("Usage: hug lsp\nExperimental source diagnostics and parameter hover over stdin/stdout. Use full Python documents.");
                Ok(0)
            }
            _ => Err("Usage: hug lsp".into()),
        }
    }
}
