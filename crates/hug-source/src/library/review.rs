//! Deterministic freshness hints. A caller must still authorize the origin
//! and explicitly trust any import. These values authenticate nothing.
use super::{files, Callable, Catalog};
use std::path::Path;

// FNV-1a with length-prefixed fields, stable across compiler versions and
// independent of platform word size. This is deliberately not a secret.
pub(super) fn fingerprint(parts: &[&[u8]]) -> String {
    let mut value = 0xcbf29ce484222325_u64;
    for part in parts {
        for byte in (part.len() as u64).to_le_bytes().iter().chain(part.iter()) {
            value = (value ^ u64::from(*byte)).wrapping_mul(0x100000001b3);
        }
    }
    format!("{value:016x}")
}

/// Compare the result with a freshly browsed selection before displaying
/// or importing a previously reviewed function. No source is executed.
/// The caller owns the selected search root and its classification.
pub fn review(
    root: &Path,
    kind: &str,
    target: &str,
    call: &Callable,
    catalog: &Catalog,
) -> Result<String, String> {
    let invalid = "Choose a public function from the current library catalog.";
    files::validate(target)?;
    files::validate(&call.origin)?;
    let mut matches = catalog.callables.iter().filter(|c| c.name == call.name);
    let selected = matches.next().ok_or(invalid)?;
    if !root.is_absolute()
        || !root.is_dir()
        || !matches!(kind, "project" | "installed" | "stdlib")
        || catalog
            .selected
            .as_ref()
            .is_none_or(|m| m.name != catalog.module)
        || target.rsplit_once('.') != Some((catalog.module.as_str(), call.name.as_str()))
        || matches.next().is_some()
        || selected.origin != call.origin
        || selected.evidence != call.evidence
        || selected.signature != call.signature
        || selected.stub_signature != call.stub_signature
        || selected.overloads != call.overloads
    {
        return Err(invalid.into());
    }
    // Canonicalize both plain and verbatim Windows spellings. Keep the
    // absolute path out of the serialized catalog and diagnostics.
    let root = root.canonicalize().map_err(|_| invalid)?;
    let description = serde_json::to_vec(&(
        kind,
        target,
        &catalog.selected,
        &catalog.revisions,
        selected,
    ))
    .map_err(|_| invalid)?;
    Ok(fingerprint(&[
        b"hug-library-v1",
        root.as_os_str().as_encoded_bytes(),
        &description,
    ]))
}
