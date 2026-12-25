//! The native pipe selects this backend. Requests cannot supply flags,
//! executable names, environment values, or a different application path.
use super::{pages, Snapshot, STALE};
use std::{env, path::Path, process::Command};

pub(super) const FAILED: &str = "The native application exited with an error. Check hug[native], the local display and the saved application's imports and components. Review any effects before running it again.";
const ROOT: &str = "Native page runs require a single verified component page at /. Choose that page or run the other route from hug design --web.";

// hug ui --native FILE.py selects the root page, never an arbitrary route.
// A request for any other selection must not silently run that root instead.
pub(super) fn sign_in(source: &Path, name: &str, snapshot: &Snapshot) -> Result<bool, String> {
    let bytes = snapshot.source_bytes()?;
    let text = std::str::from_utf8(&bytes).map_err(|_| STALE)?;
    let claims = hug_author::routes::inspect("application", text).map_err(|_| ROOT)?;
    let mut roots = claims.iter().filter(|r| r.path == "/");
    let root = roots.next().filter(|r| r.name == name).ok_or(ROOT)?;
    if roots.next().is_some() {
        return Err(ROOT.into());
    }
    let opened = pages::describe(source, name, snapshot)?.ok_or(ROOT)?;
    let guarded = opened.get("actor").is_some();
    if root.provider_declared != Some(guarded)
        || opened["page"]["root"]["kind"] == "opaque"
        || opened["page"]["route"] != "/"
    {
        return Err(ROOT.into());
    }
    Ok(guarded)
}

#[cfg(target_os = "linux")]
fn local_x11(display: &str) -> bool {
    let digits = |s: &str| !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit());
    let Some(number) = display.strip_prefix(':') else {
        return false;
    };
    match number.split_once('.') {
        Some((server, screen)) => digits(server) && digits(screen),
        None => digits(number),
    }
}

/// Preserve the local display only. Never inherit Qt plugin paths, platform
/// arguments, Python settings, the parent PATH or the whole environment.
pub(super) fn display(cmd: &mut Command) -> Result<(), String> {
    let platform = env::var("QT_QPA_PLATFORM").unwrap_or_default();
    if platform == "offscreen" {
        cmd.env("QT_QPA_PLATFORM", "offscreen");
        return Ok(());
    }
    #[cfg(target_os = "linux")]
    {
        let wayland = env::var("WAYLAND_DISPLAY").unwrap_or_default();
        let runtime = env::var_os("XDG_RUNTIME_DIR").unwrap_or_default();
        let x11 = env::var("DISPLAY").unwrap_or_default();
        if platform != "xcb"
            && Path::new(&runtime).is_absolute()
            && Path::new(&wayland).file_name() == Some(wayland.as_ref())
        {
            cmd.env("QT_QPA_PLATFORM", "wayland")
                .env("WAYLAND_DISPLAY", wayland)
                .env("XDG_RUNTIME_DIR", runtime);
        } else if platform != "wayland" && local_x11(&x11) {
            cmd.env("QT_QPA_PLATFORM", "xcb").env("DISPLAY", x11);
            if let Some(auth) = env::var_os("XAUTHORITY").filter(|p| Path::new(p).is_absolute()) {
                cmd.env("XAUTHORITY", auth);
            }
        } else {
            return Err(
                "No local Qt display is available. Reopen hug studio in a desktop session.".into(),
            );
        }
    }
    Ok(())
}

#[cfg(all(test, target_os = "linux"))]
mod tests {
    #[test]
    fn only_local_x11_servers_are_accepted() {
        for name in [":0", ":19.1"] {
            assert!(super::local_x11(name));
        }
        for name in [
            "",
            ":",
            "host:0",
            "127.0.0.1:0",
            ":1.",
            ":1.0.0",
            ":0;other",
        ] {
            assert!(!super::local_x11(name));
        }
    }
}
