//! Explicit interpreter inventory. The result is never used for target selection.
use serde_json::json;
use std::{path::Path, process::Command, time::Duration};

const USAGE: &str = "Use hug library --builtins --trust-interpreter [--json] only after checking the selected interpreter. This runs Python.";
const FAILED: &str =
    "Cannot read built-in module names. Check HUG_PYTHON and use an isolated CPython interpreter.";
const TIMEOUT: &str =
    "Built-in inventory timed out after 3 seconds. Check interpreter startup and shutdown.";

// No project input, application imports, site configuration or JSON dependency.
// Frame the list so stray launcher output cannot become module names.
const PROBE: &str = r#"import sys
if sys.implementation.name != "cpython" or not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode) or "site" in sys.modules:
    sys.exit(2)
names = sorted(n for n in sys.builtin_module_names if n.isascii() and n.isidentifier() and not n.startswith("_"))
version = ".".join(map(str, sys.version_info[:3]))
sys.stdout.buffer.write(("hug-builtins-1\0" + version + "\0" + "\n".join(names) + "\0").encode("ascii"))
"#;

pub(super) fn run(args: impl Iterator<Item = String>) -> Result<u8, String> {
    let (mut trust, mut json) = (false, false);
    for arg in args {
        match arg.as_str() {
            "--trust-interpreter" if !trust => trust = true,
            "--json" if !json => json = true,
            _ => return Err(USAGE.into()),
        }
    }
    if !trust {
        return Err(USAGE.into());
    }
    let python = crate::interpreter()?;
    if !python.is_absolute() || !python.is_file() {
        return Err("Set HUG_PYTHON to the absolute path of a trusted Python executable.".into());
    }
    #[cfg(windows)]
    if !python
        .extension()
        .and_then(|s| s.to_str())
        .is_some_and(|ext| ext.eq_ignore_ascii_case("exe"))
    {
        return Err("Select a trusted python.exe for built-in inventory.".into());
    }

    let dir = tempfile::tempdir().map_err(|_| FAILED)?;
    let mut command = Command::new(&python);
    command
        .current_dir(dir.path())
        .env_clear()
        .args(["-I", "-S", "-B", "-c", PROBE]);
    #[cfg(windows)]
    if let Some(root) = std::env::var_os("SystemRoot") {
        command.env("SystemRoot", root);
    }
    let bytes = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .map_err(|_| FAILED)?
        .block_on(super::inspect::collect(
            command,
            Duration::from_secs(3),
            TIMEOUT,
        ))
        .map_err(|reason| if reason == TIMEOUT { TIMEOUT } else { FAILED })?;
    let result = describe(&python, &bytes, json)?;
    super::write_output(&mut std::io::stdout().lock(), format_args!("{result}"))
}

fn describe(python: &Path, bytes: &[u8], json: bool) -> Result<String, &'static str> {
    let python = python.to_str().ok_or(FAILED)?;
    let (version, list) = std::str::from_utf8(bytes)
        .ok()
        .and_then(|s| s.strip_prefix("hug-builtins-1\0"))
        .and_then(|s| s.strip_suffix('\0'))
        .and_then(|s| s.split_once('\0'))
        .ok_or(FAILED)?;
    if version.split('.').count() != 3
        || !version
            .split('.')
            .all(|n| n.parse::<u16>().is_ok_and(|v| v.to_string() == n))
    {
        return Err(FAILED);
    }
    let modules: Vec<_> = list.split('\n').take(1025).collect();
    if modules.len() > 1024
        || !modules.contains(&"sys")
        || modules.windows(2).any(|pair| pair[0] >= pair[1])
        || modules.iter().any(|s| {
            !s.starts_with(|c: char| c.is_ascii_alphabetic())
                || !s.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_')
        })
    {
        return Err(FAILED);
    }
    if json {
        return Ok(json!({
            "version":1, "kind":"builtin", "interpreter":python,
            "implementation":"cpython", "python":version, "modules":modules
        })
        .to_string());
    }
    Ok(format!(
        "Built-in modules · CPython {version} · {}\nNames only. Functions and signatures are unchecked.\n{}",
        python.escape_debug(),
        modules.join("\n")
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reject_chatter_and_invalid_names_without_printing_them() {
        let check = |s: &str| describe(Path::new("python"), s.as_bytes(), true);
        let valid = "hug-builtins-1\0".to_owned() + "3.14.0\0math\nsys\0";
        assert!(check(&valid).is_ok());
        for bad in [
            format!("private{valid}"),
            format!("{valid}private"),
            valid.replace("3.14.0", "3.14.extra"),
            valid.replace("math", "_private"),
            valid.replace("math", "math.sqrt"),
            valid.replace("math", "math\r"),
            valid.replace("math", "math\nmath"),
            valid.replace("sys", "time"),
        ] {
            assert_eq!(check(&bad), Err(FAILED));
        }
    }
}
