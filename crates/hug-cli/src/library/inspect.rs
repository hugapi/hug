//! Collect exactly one bounded receipt from a trusted, short-lived interpreter.
use hug_source::library::inspection::validate;
#[cfg(test)]
use serde_json::Value;
use std::{
    io::Read,
    process::{Child, Command, Stdio},
    thread,
    time::Duration,
};

const LIMIT: usize = 64 * 1024;
const TIMEOUT: Duration = Duration::from_secs(10);
const STALLED: &str = "Library inspection timed out after 10 seconds. Check for blocking code during import or interpreter shutdown before retrying.";
const UNAVAILABLE: &str = "Cannot inspect this function. Check the selected interpreter, origin, registrations and live signature.";
const OVERSIZE: &str = "Library inspection exceeded 64 KiB. Check interpreter startup output or choose a smaller function.";

pub(crate) async fn signature(
    path: &std::path::Path,
    target: &str,
    origin: &str,
    kind: &str,
) -> Result<hug_source::library::inspection::Receipt, String> {
    let mut command = crate::command(
        &crate::interpreter()?,
        "library-inspect",
        path,
        target,
        None,
    )?;
    command.env(
        "HUG_INTERNAL_LIBRARY",
        serde_json::json!({"kind":kind,"origin":origin}).to_string(),
    );
    let bytes = collect(command, TIMEOUT, STALLED).await?;
    Ok(validate(&bytes, target, origin, kind)?)
}

pub(super) fn run(
    path: &std::path::Path,
    target: &str,
    origin: &str,
    kind: &str,
    json: bool,
) -> Result<u8, String> {
    let data = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .map_err(|_| UNAVAILABLE)?
        .block_on(signature(path, target, origin, kind))?;
    let mut out = std::io::stdout().lock();
    if json {
        let text = serde_json::to_string(&data).map_err(|_| UNAVAILABLE)?;
        return super::write_output(&mut out, format_args!("{text}"));
    }
    let mut lines = vec![format!("{target}  ({kind}, {origin})")];
    for f in data.fields {
        let ty = f.annotation.as_str().unwrap_or("unknown");
        let required = if f.required { "required" } else { "optional" };
        lines.push(format!("  {} · {ty} · {} · {required}", f.name, f.binding));
    }
    super::write_output(&mut out, format_args!("{}", lines.join("\n")))
}

struct Worker(Child);
impl Drop for Worker {
    fn drop(&mut self) {
        super::worker::stop(&mut self.0);
    }
}

pub(super) async fn collect(
    mut command: Command,
    timeout: Duration,
    stalled: &'static str,
) -> Result<Vec<u8>, &'static str> {
    super::worker::isolate(&mut command);
    let stopping = crate::preview::shutdown().map_err(|_| UNAVAILABLE)?;
    let mut child = Worker(
        command
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|_| "Cannot start the trusted interpreter. Check HUG_PYTHON.")?,
    );
    tokio::select! {
        _ = stopping => Err(UNAVAILABLE),
        result = tokio::time::timeout(timeout, read(&mut child.0)) => result.unwrap_or(Err(stalled)),
    }
}

async fn read(child: &mut Child) -> Result<Vec<u8>, &'static str> {
    let stdout = child.stdout.take().ok_or(UNAVAILABLE)?;
    let (send, receive) = tokio::sync::oneshot::channel();
    thread::Builder::new()
        .spawn(move || {
            let mut bytes = vec![];
            let result = stdout
                .take((LIMIT + 1) as u64)
                .read_to_end(&mut bytes)
                .map(|_| bytes);
            let _ = send.send(result);
        })
        .map_err(|_| UNAVAILABLE)?;
    let bytes = match receive.await {
        Ok(Ok(bytes)) if bytes.len() <= LIMIT => bytes,
        Ok(Ok(_)) => return Err(OVERSIZE),
        _ => return Err(UNAVAILABLE),
    };
    // Closing the receipt descriptor can precede atexit or a non-daemon
    // thread blocking interpreter shutdown. Require a clean exit as well.
    loop {
        match child.try_wait() {
            Ok(Some(status)) if status.success() => return Ok(bytes),
            Ok(None) => tokio::time::sleep(Duration::from_millis(2)).await,
            _ => return Err(UNAVAILABLE),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[cfg(unix)]
    fn collect(command: Command, timeout: Duration) -> Result<Vec<u8>, &'static str> {
        tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()
            .unwrap()
            .block_on(super::collect(command, timeout, STALLED))
    }

    #[test]
    fn receipt_requires_exact_public_fields_and_the_selected_origin() {
        let field =
            json!({"name":"x","binding":"positional_only","required":true,"annotation":null});
        let data = json!({"version":1,"status":"inspected","target":"math.sqrt","kind":"stdlib","origin":"math.sqrt","fields":[field]});
        let check = |v: &Value| {
            validate(
                &serde_json::to_vec(v).unwrap(),
                "math.sqrt",
                "math.sqrt",
                "stdlib",
            )
            .is_ok()
        };
        assert!(check(&data));
        for (key, value) in [
            ("target", json!("math.floor")),
            ("origin", json!("other.sqrt")),
            ("kind", json!("project")),
            ("other", json!("private-canary")),
            ("fields", json!([field, field])),
            ("fields", json!(vec![&field; 33])),
        ] {
            let mut changed = data.clone();
            changed[key] = value;
            assert!(!check(&changed), "{key}");
        }
        for (key, value) in [
            ("name", json!("api_key")),
            ("name", json!("x\ny")),
            ("name", json!("_private")),
            ("binding", json!("var_keyword")),
            ("default", json!("private-canary")),
            ("required", json!(1)),
            ("annotation", json!("private-canary")),
        ] {
            let mut changed = data.clone();
            changed["fields"][0][key] = value;
            assert!(!check(&changed), "{key}");
        }
    }

    #[cfg(unix)]
    #[test]
    fn bound_bytes_and_wait_for_clean_shutdown_even_after_eof() {
        let collect_script = |script| {
            let mut cmd = Command::new("/bin/sh");
            cmd.args(["-c", script]);
            collect(cmd, Duration::from_secs(1))
        };
        assert_eq!(collect_script("printf '%65536s' x").unwrap().len(), LIMIT);
        assert_eq!(collect_script("printf '%65537s' x"), Err(OVERSIZE));
        assert_eq!(
            collect_script("echo private-canary; exit 1"),
            Err(UNAVAILABLE)
        );
        assert_eq!(
            collect_script("echo complete; exec 1>&-; exec /bin/sleep 30"),
            Err(STALLED)
        );
    }

    #[cfg(unix)]
    #[test]
    fn stalled_import_cannot_keep_the_cli_waiting() {
        let python = std::path::Path::new("/usr/bin/python3");
        if !python.is_file() {
            return;
        }
        let folder = tempfile::tempdir().unwrap();
        std::fs::write(folder.path().join("slow.py"), "import time\ntime.sleep(30)").unwrap();
        let mut cmd = Command::new(python);
        cmd.current_dir(folder.path()).args([
            "-IB",
            "-c",
            "import sys; sys.path.insert(0,'.'); import slow",
        ]);
        assert_eq!(collect(cmd, Duration::from_millis(250)), Err(STALLED));
    }
}
