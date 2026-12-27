//! Verify existing mount declarations. Never enumerate a directory or open an image.
use crate::{routes, site, Workspace};
use hug_core::route;
use ruff_python_ast::{Expr, Stmt};
use std::collections::BTreeSet;

const MOUNT: &str =
    "Use a direct hug.assets call after import hug with a literal prefix and relative directory.";

pub(super) fn validate(path: &str, alt: &str) -> Result<(), String> {
    if !route::image_path(path) {
        return Err(
            "Choose a local PNG, JPEG, GIF or WebP path under an existing asset mount.".into(),
        );
    }
    if !alt.is_empty() && !hug_source::valid_link_label(alt) {
        return Err(
            "Use a printable text alternative or an empty string for a decorative image.".into(),
        );
    }
    Ok(())
}

/// Verified prefixes in source order. File existence and contents are unknown.
pub fn asset_prefixes(files: &Workspace, path: &str) -> Result<Vec<String>, String> {
    Ok(asset_mounts(files, path)?
        .into_iter()
        .map(|(prefix, _)| prefix)
        .collect())
}

/// Trusted tooling only. Retain the literal source-relative directories on
/// the host. No filesystem access or authorization to serve files is implied.
pub fn asset_mounts(files: &Workspace, path: &str) -> Result<Vec<(String, String)>, String> {
    let text = site::source(files, path)?;
    let parsed = ruff_python_parser::parse_module(text).map_err(|_| "Check application syntax.")?;
    let body = &parsed.syntax().body;
    let claims = routes::inspect_body(path, text, body)?;
    let mut imported = false;
    let mut mounts = Vec::new();
    for stmt in body {
        if let Stmt::Import(i) = stmt {
            imported |= i
                .names
                .iter()
                .any(|a| a.name.as_str() == "hug" && a.asname.is_none());
        }
        let Stmt::Expr(e) = stmt else { continue };
        let Expr::Call(call) = e.value.as_ref() else {
            continue;
        };
        if routes::member(call) != Some("assets") {
            continue;
        }
        let args = &call.arguments;
        let Some(Expr::StringLiteral(prefix)) = args.find_argument_value("prefix", 0) else {
            return Err(MOUNT.into());
        };
        let Some(Expr::StringLiteral(directory)) = args.find_keyword("directory").map(|k| &k.value)
        else {
            return Err(MOUNT.into());
        };
        if !imported
            || args.args.len() + args.keywords.len() != 2
            || prefix.value.is_implicit_concatenated()
            || directory.value.is_implicit_concatenated()
            || directory.value.to_str().split('/').any(|part| {
                part.is_empty()
                    || part.starts_with('.')
                    || part.contains([':', '\\'])
                    || part.chars().any(char::is_control)
            })
        {
            return Err(MOUNT.into());
        }
        mounts.push((prefix.value.to_string(), directory.value.to_string()));
    }
    if mounts.len() != claims.iter().filter(|c| c.asset_prefix).count()
        || (!mounts.is_empty() && !hug_source::stable_binding(text, "hug"))
    {
        return Err(MOUNT.into());
    }
    for (prefix, _) in &mounts {
        // One claim is the mount itself. A second would make the owner ambiguous.
        if claims
            .iter()
            .filter(|c| route::touches_mount(&c.path, prefix))
            .count()
            != 1
        {
            return Err(
                "Separate overlapping page routes and asset mounts before adding images.".into(),
            );
        }
    }
    Ok(mounts)
}

pub(super) fn review(
    files: &Workspace,
    path: &str,
    images: BTreeSet<(&str, bool)>,
    effects: &mut Vec<String>,
) -> Result<(), String> {
    let prefixes = asset_prefixes(files, path)?;
    for (image, decorative) in images {
        let prefix = prefixes
            .iter()
            .find(|p| image != p.as_str() && route::touches_mount(image, p))
            .ok_or(
                "Choose an image under an existing hug.assets prefix in this application file.",
            )?;
        let purpose = if decorative {
            "a decorative image"
        } else {
            "an image with a text alternative"
        };
        effects.push(format!("Show {image} as {purpose}. The page guard does not protect the asset mount {prefix}. Check file existence and access."));
    }
    Ok(())
}
