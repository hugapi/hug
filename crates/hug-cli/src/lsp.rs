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
    use hug_source::{
        analyze_editor, analyze_editor_workspace, Diagnostic, FieldHover, ResetTarget, Span,
    };
    use serde_json::{json, Value};
    use std::collections::{BTreeMap, BTreeSet};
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

    #[derive(Clone, Copy)]
    struct Site {
        line: usize,
        start: usize,
        end: usize,
    }

    impl Site {
        fn range(&self) -> Value {
            json!({"start":{"line":self.line,"character":self.start},"end":{"line":self.line,"character":self.end}})
        }
    }

    struct Hover {
        site: Site,
        name: String,
        description: String,
    }

    struct Document {
        version: i64,
        dependencies: BTreeSet<String>,
        fields: Vec<Hover>,
        resets: Vec<(Site, ResetTarget)>,
    }

    // Record leaves share their owning parameter's site.
    fn positions(text: &str) -> impl FnMut(std::ops::Range<usize>) -> Site + '_ {
        let (mut line, mut column, mut offset) = (0, 0, 0);
        let mut previous = None;
        move |span| {
            if let Some((ref last, site)) = previous {
                if *last == span {
                    return site;
                }
            }
            for c in text[offset..span.start].chars() {
                if c == '\n' {
                    line += 1;
                    column = 0;
                } else {
                    column += c.len_utf16();
                }
            }
            let start = column;
            column += text[span.clone()].encode_utf16().count();
            offset = span.end;
            let site = Site {
                line,
                start,
                end: column,
            };
            previous = Some((span, site));
            site
        }
    }

    fn fields(text: &str, declarations: Vec<FieldHover>) -> Vec<Hover> {
        let mut locate = positions(text);
        declarations.into_iter().map(|field| {
            if let Some((root, _)) = field.name.split_once('.') {
                let description = format!("{root} — required record. Use dotted fields for individual controls.\nInferred from source. Runtime behavior unverified.");
                return Hover { site: locate(field.span), name: field.name, description };
            }
            let control = field.control.unwrap_or("unresolved");
            let required = if field.required { "required" } else { "optional" };
            let description = format!(
                "{} — {control} ({required}, {})\n{}\nInferred from source. Runtime behavior unverified.",
                field.name, field.binding, field.reason
            );
            Hover { site: locate(field.span), name: field.name, description }
        }).collect()
    }

    impl Document {
        fn query(
            &self,
            method: &str,
            uri: &str,
            line: usize,
            character: usize,
            workspace: &Workspace,
            documents: &BTreeMap<String, Document>,
        ) -> Option<Value> {
            let at = (line, character);
            if method == "textDocument/hover" {
                let i = self
                    .fields
                    .partition_point(|f| (f.site.line, f.site.end) <= at);
                let field = self.fields.get(i)?;
                if field.site.line != line || character < field.site.start {
                    return None;
                }
                return Some(json!({
                    "contents":{"kind":"plaintext","value":field.description},
                    "range":field.site.range()
                }));
            }
            // The cursor may be at the end of a name, including inside "".
            let i = self
                .resets
                .partition_point(|(site, _)| (site.line, site.end) < at);
            let (site, target) = self.resets.get(i)?;
            if site.line != line || character < site.start {
                return None;
            }
            let destination;
            let (uri, declarations) = if let Some(name) = &target.sibling {
                destination = format!("{}{name}", workspace.prefix.as_ref()?);
                (destination.as_str(), &documents.get(&destination)?.fields)
            } else {
                (uri, &self.fields)
            };
            if method == "textDocument/definition" {
                let declaration = declarations.get(target.selected?)?;
                return Some(json!({"uri":uri, "range":declaration.site.range()}));
            }
            let taken: std::collections::BTreeSet<_> = self
                .resets
                .iter()
                .filter(|(_, r)| r.group == target.group)
                .filter_map(|(_, r)| r.selected)
                .collect();
            declarations.get(target.fields.clone())?;
            Some(Value::Array(target.fields.clone().filter(|n| !taken.contains(n)).map(|n| {
                let name = &declarations[n].name;
                json!({"label":name,"kind":5,"detail":"Public parameter inferred from source",
                    "textEdit":{"range":site.range(),"newText":name}})
            }).collect()))
        }
    }

    fn query(
        workspace: &Workspace,
        documents: &BTreeMap<String, Document>,
        method: &str,
        id: &Value,
        params: &Value,
    ) -> Value {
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
        let result = documents
            .get(uri)
            .and_then(|doc| doc.query(method, uri, line, character, workspace, documents));
        json!({"jsonrpc":"2.0","id":id,"result":result})
    }

    // Only the opt-in overlay retains source. URIs are opaque identifiers:
    // never resolve them against the filesystem or process working directory.
    #[derive(Default)]
    struct Workspace {
        prefix: Option<String>,
        buffers: BTreeMap<String, String>,
    }

    impl Workspace {
        fn initialize(&mut self, params: &Value) {
            if params["initializationOptions"]["hug"]["openSiblings"] == true {
                if let Some(root) = params["rootUri"].as_str().filter(|s| {
                    s.starts_with("file:///") && s.len() <= 4096 && !s.contains(['?', '#', '\\'])
                }) {
                    self.prefix = Some(format!("{}/", root.strip_suffix('/').unwrap_or(root)));
                }
            }
        }

        fn name<'a>(&self, uri: &'a str) -> Option<std::borrow::Cow<'a, str>> {
            let raw = uri.strip_prefix(self.prefix.as_deref()?)?;
            if raw.len() > 1024 {
                return None;
            }
            let name = percent_encoding::percent_decode_str(raw)
                .decode_utf8()
                .ok()?;
            let stem = name
                .strip_suffix("/__init__.py")
                .or_else(|| name.strip_suffix(".py"))?;
            (!stem.is_empty()
                && stem.len() <= 255
                && stem.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_'))
            .then_some(name)
        }

        fn snapshot(&self) -> BTreeMap<&str, &str> {
            let mut files = BTreeMap::new();
            let mut blocked = BTreeSet::new();
            for (uri, text) in &self.buffers {
                let Some(name) = self.name(uri) else { continue };
                if let Some(package) = name.strip_suffix("/__init__.py") {
                    blocked.insert(format!("{package}.py"));
                } else if let std::borrow::Cow::Borrowed(name) = name {
                    files.insert(name, text.as_str());
                } else {
                    // Never choose between two spellings of the same URI.
                    blocked.insert(name.into_owned());
                }
            }
            if blocked.contains("__init__.py") {
                return BTreeMap::new();
            }
            files.retain(|name, _| !blocked.contains(*name));
            files
        }

        fn analyze(&self, uri: &str, version: i64, text: &str) -> (Document, Value) {
            let analysis = match self.name(uri).filter(|n| !n.contains('/')) {
                Some(std::borrow::Cow::Borrowed(name)) if self.buffers.contains_key(uri) => {
                    let files = self.snapshot();
                    if files.contains_key(name) {
                        analyze_editor_workspace(std::path::Path::new(name), text, &files)
                    } else {
                        analyze_editor(text)
                    }
                }
                _ => analyze_editor(text),
            };
            let mut locate = positions(&analysis.text);
            let findings = diagnostics(uri, &analysis.text, analysis.diagnostics);
            let doc = Document {
                version,
                dependencies: analysis.dependencies,
                fields: fields(&analysis.text, analysis.fields),
                resets: analysis
                    .reset_targets
                    .into_iter()
                    .map(|target| (locate(target.span.clone()), target))
                    .collect(),
            };
            (
                doc,
                publish(json!({"uri":uri,"version":version,"diagnostics":findings})),
            )
        }
    }

    fn publish(params: Value) -> Value {
        json!({"jsonrpc":"2.0","method":"textDocument/publishDiagnostics","params":params})
    }

    fn update(
        workspace: &mut Workspace,
        documents: &mut BTreeMap<String, Document>,
        method: &str,
        params: &Value,
    ) -> Option<Vec<Value>> {
        let doc = &params["textDocument"];
        let uri = doc["uri"].as_str()?;
        let change = if method == "textDocument/didClose" {
            documents.remove(uri)?;
            None
        } else {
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
            Some((version, text))
        };

        let mut affected = Vec::new();
        let mut replies = Vec::new();
        if let Some(name) = workspace.name(uri) {
            workspace.buffers.remove(uri);
            if let Some((_, text)) = change {
                let size: usize = workspace.buffers.values().map(String::len).sum();
                if workspace.buffers.len() >= 64 || size + text.len() > MAX_BYTES {
                    // Drop all links rather than infer from a partial project.
                    workspace.prefix = None;
                    replies.push(json!({"jsonrpc":"2.0","method":"window/showMessage","params":{
                        "type":2, "message":"Hug disabled sibling links for this session. Open up to 64 modules and 16 MiB of Python."}}));
                } else {
                    workspace.buffers.insert(uri.into(), text.into());
                }
            }
            let target = name.strip_suffix("/__init__.py").map(|m| format!("{m}.py"));
            for key in workspace.buffers.keys() {
                let Some(other) = documents.get(key) else {
                    continue;
                };
                let target = target.as_deref().unwrap_or(&name);
                if key != uri
                    && (workspace.prefix.is_none()
                        || name == "__init__.py"
                        || key.rsplit('/').next() == Some(target)
                        || other.dependencies.contains(target))
                {
                    affected.push((key.clone(), other.version));
                }
            }
        }
        if let Some((version, text)) = change {
            let (doc, reply) = workspace.analyze(uri, version, text);
            documents.insert(uri.into(), doc);
            replies.push(reply);
        } else {
            replies.push(publish(json!({"uri":uri,"diagnostics":[]})));
        }
        for (key, version) in affected {
            let Some(text) = workspace.buffers.get(&key) else {
                continue;
            };
            let (doc, reply) = workspace.analyze(&key, version, text);
            documents.insert(key, doc);
            replies.push(reply);
        }
        if workspace.prefix.is_none() {
            workspace.buffers.clear();
        }
        Some(replies)
    }

    fn serve(mut input: impl BufRead, mut output: impl Write) -> io::Result<u8> {
        let mut workspace = Workspace::default();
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
                    if let Some(replies) =
                        update(&mut workspace, &mut documents, method, &msg["params"])
                    {
                        for reply in replies {
                            send(&mut output, reply)?;
                        }
                    }
                }
                continue;
            }
            let response = match method {
                "initialize" if !initialized => {
                    initialized = true;
                    workspace.initialize(&msg["params"]);
                    json!({"jsonrpc":"2.0","id":id,"result":{"capabilities":{
                        "positionEncoding":"utf-16","hoverProvider":true,"completionProvider":{},"definitionProvider":true,"textDocumentSync":{"openClose":true,"change":1}
                    }}})
                }
                _ if !initialized => error(id, -32002, "Server not initialized"),
                _ if shutdown || method == "initialize" => error(id, -32600, "Invalid request"),
                "textDocument/hover" | "textDocument/definition" | "textDocument/completion" => {
                    query(&workspace, &documents, method, id, &msg["params"])
                }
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
                println!("Usage: hug lsp\nExperimental diagnostics, parameter hover and form target navigation over stdin/stdout. Use full Python documents.");
                Ok(0)
            }
            _ => Err("Usage: hug lsp".into()),
        }
    }
}
