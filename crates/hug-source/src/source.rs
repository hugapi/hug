//! Read a source file using its Python encoding cookie without evaluating it.

use std::fs;
use std::path::Path;

pub(super) fn cookie(bytes: &[u8]) -> Option<String> {
    for line in bytes.split(|&c| c == b'\n').take(2) {
        let line = line.trim_ascii_start();
        if line.is_empty() {
            continue;
        }
        if !line.starts_with(b"#") {
            break;
        }
        let line = String::from_utf8_lossy(line);
        for (index, _) in line.match_indices("coding") {
            let suffix = &line[index + "coding".len()..];
            if let Some(value) = suffix.strip_prefix([':', '=']) {
                let name = value
                    .trim_start()
                    .split(|c: char| !(c.is_ascii_alphanumeric() || "_-.".contains(c)))
                    .next()?;
                if !name.is_empty() {
                    return Some(name.to_ascii_lowercase().replace('_', "-"));
                }
            }
        }
    }
    None
}

pub(super) fn read(path: &Path) -> Result<String, String> {
    let bytes = fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
    decode(path, bytes)
}

pub(super) fn decode(path: &Path, bytes: Vec<u8>) -> Result<String, String> {
    let raw = bytes.strip_prefix(b"\xef\xbb\xbf").unwrap_or(&bytes);
    let encoding = cookie(raw).unwrap_or_else(|| "utf-8".to_string());
    let invalid = || {
        format!(
            "{}: invalid or unsupported Python encoding {encoding:?}",
            path.display()
        )
    };
    let text = match encoding.as_str() {
        "utf8" | "utf-8" | "utf-8-sig" => {
            std::str::from_utf8(raw).map_err(|_| invalid())?.to_owned()
        }
        _ if raw.len() != bytes.len() => return Err(invalid()),
        "ascii" | "us-ascii" if raw.is_ascii() => {
            String::from_utf8(bytes).map_err(|_| invalid())?
        }
        "ascii" | "us-ascii" => return Err(invalid()),
        "latin-1" | "latin1" | "iso-8859-1" => raw.iter().copied().map(char::from).collect(),
        _ => encoding_rs::Encoding::for_label(encoding.as_bytes())
            .filter(|codec| codec.is_ascii_compatible())
            .and_then(|codec| codec.decode_without_bom_handling_and_without_replacement(raw))
            .ok_or_else(invalid)?
            .into_owned(),
    };
    Ok(if text.contains('\r') {
        text.replace("\r\n", "\n").replace('\r', "\n")
    } else {
        text
    })
}
