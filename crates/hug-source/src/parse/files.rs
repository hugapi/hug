//! A standalone file chooser requires explicit, source-visible limits.
use super::{aliases::Aliases, checks::member, typing_name};
use crate::FileMetadata;
use ruff_python_ast::{Expr, Number};

impl FileMetadata {
    pub const MAX_BYTES: u64 = 49_152;

    pub fn valid_mime(mime: &str) -> bool {
        mime.len() <= 127
            && mime.split_once('/').is_some_and(|(kind, subtype)| {
                [kind, subtype].iter().all(|part| {
                    !part.is_empty()
                        && part
                            .bytes()
                            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit())
                })
            })
    }
}

pub(super) fn hinted(expr: &Expr) -> bool {
    let Expr::Subscript(sub) = expr else {
        return false;
    };
    if typing_name(&sub.value) != Some("Annotated") {
        return false;
    }
    matches!(sub.slice.as_ref(), Expr::Tuple(tuple) if tuple.elts.iter().skip(1).any(|e| matches!(e, Expr::Call(c) if member(c) == Some("File"))))
}

pub(super) fn metadata(expr: &Expr, aliases: &Aliases<'_>) -> Option<FileMetadata> {
    let Expr::Subscript(sub) = expr else {
        return None;
    };
    if typing_name(&sub.value)? != "Annotated" || !aliases.trusted_file(&sub.value) {
        return None;
    }
    let Expr::Tuple(tuple) = sub.slice.as_ref() else {
        return None;
    };
    let (base, call) = match tuple.elts.as_slice() {
        [Expr::Name(base), Expr::Call(call)]
        | [Expr::Name(base), Expr::Call(call), Expr::StringLiteral(_)]
        | [Expr::Name(base), Expr::StringLiteral(_), Expr::Call(call)] => (base, call),
        _ => return None,
    };
    if base.id != "bytes" || member(call)? != "File" || !call.arguments.args.is_empty() {
        return None;
    }
    let mut max_bytes = None;
    let mut accept = None;
    for kw in &call.arguments.keywords {
        match (kw.arg.as_deref()?, &kw.value) {
            ("max_bytes", Expr::NumberLiteral(value)) if max_bytes.is_none() => {
                let Number::Int(n) = &value.value else {
                    return None;
                };
                let n = n.as_u16()?;
                if !(1..=FileMetadata::MAX_BYTES).contains(&u64::from(n)) {
                    return None;
                }
                max_bytes = Some(usize::from(n));
            }
            ("accept", Expr::NoneLiteral(_)) if accept.is_none() => accept = Some(None),
            ("accept", Expr::StringLiteral(value)) if accept.is_none() => {
                let mime = value.value.to_str();
                if !FileMetadata::valid_mime(mime) {
                    return None;
                }
                accept = Some(Some(mime.to_owned()));
            }
            _ => return None,
        }
    }
    Some(FileMetadata {
        max_bytes: max_bytes?,
        accept: accept.flatten(),
    })
}

pub(super) fn display(file: &FileMetadata) -> String {
    let accept = file
        .accept
        .as_ref()
        .map(|s| format!(", accept={s:?}"))
        .unwrap_or_default();
    format!(
        "Annotated[bytes, hug.File(max_bytes={}{accept})]",
        file.max_bytes
    )
}

/// Match the runtime's eligibility check after resolving all sibling inputs.
pub(super) fn restrict(fields: &mut [crate::StaticField], registered: bool) {
    let count = fields.iter().filter(|f| f.file.is_some()).count();
    if count == 0 {
        return;
    }
    let reason = if registered {
        "Use hug.File only on an unregistered function with hug ui."
    } else if count > 1
        || fields.iter().any(|f| {
            matches!(
                f.control,
                Some("repeatable_text" | "nullable_repeatable_text" | "repeatable_record")
            )
        })
    {
        "Use one required file without list inputs in a standalone UI."
    } else if fields.iter().any(|f| f.name.contains('.')) {
        "Use one required file without record inputs in a standalone UI."
    } else {
        return;
    };
    for field in fields.iter_mut().filter(|f| f.file.is_some()) {
        field.control = None;
        field.reason = reason.into();
    }
}
