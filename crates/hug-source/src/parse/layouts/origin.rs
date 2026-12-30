use std::collections::BTreeMap;

// The boot interpreter and Hug itself can populate sys.modules before the
// project directory reaches sys.path. This covers startup dependencies,
// not every standard-library module or every possible environment.
fn reserved(stem: &str) -> bool {
    const BOOTSTRAP: &[&str] = &[
        "abc",
        "atexit",
        "builtins",
        "codecs",
        "encodings",
        "errno",
        "faulthandler",
        "gc",
        "genericpath",
        "io",
        "itertools",
        "marshal",
        "nt",
        "ntpath",
        "os",
        "posix",
        "posixpath",
        "pwd",
        "runpy",
        "site",
        "stat",
        "sys",
        "time",
        "winreg",
        "zipimport",
    ];
    const WORKER: &[&str] = &[
        "annotationlib",
        "ast",
        "asyncio",
        "collections",
        "contextlib",
        "contextvars",
        "copy",
        "dataclasses",
        "datetime",
        "decimal",
        "enum",
        "functools",
        "hug",
        "importlib",
        "inspect",
        "json",
        "math",
        "operator",
        "pathlib",
        "threading",
        "types",
        "typing",
        "uuid",
        "weakref",
    ];
    BOOTSTRAP
        .iter()
        .chain(WORKER)
        .any(|name| name.eq_ignore_ascii_case(stem))
}

/// A native extension or package initializer can win over a sibling .py.
/// Compare case-insensitively to avoid planning host-dependent identities.
pub fn ambiguous_module(files: &BTreeMap<String, String>, stem: &str) -> bool {
    ambiguous_in(files, "", stem)
}

pub(super) fn ambiguous_in(files: &BTreeMap<String, String>, dir: &str, stem: &str) -> bool {
    if reserved(stem) {
        return true;
    }
    let expected = format!("{stem}.py");
    files
        .keys()
        .filter_map(|key| key.strip_prefix(dir))
        .any(|key| {
            if key == expected {
                return false;
            }
            let (module, file) = match key.split_once(['/', '\\']) {
                Some((dir, file)) if !file.contains(['/', '\\']) => (dir, file),
                Some(_) => return false,
                None => ("", key),
            };
            let Some((base, suffix)) = file.split_once('.') else {
                return false;
            };
            let native = suffix.rsplit('.').next().is_some_and(|ext| {
                ext.eq_ignore_ascii_case("so") || ext.eq_ignore_ascii_case("pyd")
            });
            if module.is_empty() {
                base.eq_ignore_ascii_case(stem) && (suffix.eq_ignore_ascii_case("py") || native)
            } else {
                module.eq_ignore_ascii_case(stem)
                    && base.eq_ignore_ascii_case("__init__")
                    && (suffix.eq_ignore_ascii_case("py")
                        || suffix.eq_ignore_ascii_case("pyc")
                        || native)
            }
        })
}
