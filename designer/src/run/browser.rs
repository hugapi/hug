//! Opening this picker only lists local metadata. The app reviews and
//! authorizes any later selection of an executable module separately.
use super::{installation, nonce, Runner, Running, Surface, STALE, TTL};
use hug_source::{adaptive, library::Revision};
use serde_json::{json, Value};
use std::{
    path::{Path, PathBuf},
    time::Instant,
};

#[derive(PartialEq)]
struct Level {
    kind: &'static str,
    children: Vec<(String, &'static str, bool)>,
    revisions: Vec<Revision>,
    layout: Option<Vec<u8>>,
}

fn level(root: &Path, package: &str) -> Result<Level, String> {
    if root.canonicalize().as_deref().ok() != Some(root) || package.starts_with('-') {
        return Err(STALE.into());
    }
    let catalog = adaptive::browse(root, package).map_err(|_| STALE)?;
    let kind = match catalog.selected {
        None if package.is_empty() => "project",
        Some(m) if m.name == package && matches!(m.kind, "package" | "namespace") => m.kind,
        _ => {
            return Err("Select a project or package to browse, or run the module directly.".into())
        }
    };
    Ok(Level {
        kind,
        children: catalog
            .modules
            .into_iter()
            .map(|m| (m.name, m.kind, m.stub))
            .collect(),
        revisions: catalog.revisions,
        layout: crate::transaction::read_layout(root)?,
    })
}

pub(super) struct Approval {
    token: String,
    issued: Instant,
    root: PathBuf,
    package: String,
    surface: Surface,
    level: Level,
}

impl Approval {
    fn details(&self) -> Value {
        let name = if self.package.is_empty() {
            "Project"
        } else {
            &self.package
        };
        json!({
            "package":self.package, "name":name, "target":name,
            "kind":self.surface.kind(), "route":"/",
            "review":concat!(
                "Browse saved module names, signatures and public documentation locally. ",
                "Browsing imports no project code. Review a module separately before running it."
            )
        })
    }
}

impl Runner {
    pub(crate) fn browser_review(
        &mut self,
        root: &Path,
        package: String,
        surface: Surface,
    ) -> Result<Value, String> {
        self.reap()?;
        self.browser = None;
        self.review = None;
        self.module = None;
        self.example = None;
        self.interfaces = None;
        if self.running.is_some() {
            return Err("Stop the current application before browsing another scope.".into());
        }
        if !matches!(surface, Surface::FlutterNative | Surface::FlutterWeb) {
            return Err(STALE.into());
        }
        installation(&self.hug)?;
        let level = level(root, &package)?;
        let a = Approval {
            token: nonce()?,
            issued: Instant::now(),
            root: root.into(),
            package,
            surface,
            level,
        };
        let mut info = a.details();
        info["approval"] = json!(a.token);
        self.browser = Some(a);
        Ok(info)
    }

    pub(crate) fn browser_start(
        &mut self,
        root: &Path,
        package: &str,
        token: &str,
        trust: bool,
    ) -> Result<Value, String> {
        let a = self.browser.take().ok_or(STALE)?;
        self.reap()?;
        if !trust
            || token != a.token
            || a.root != root
            || package != a.package
            || self.running.is_some()
            || a.issued.elapsed() >= TTL
            || level(root, package)? != a.level
        {
            return Err(STALE.into());
        }
        let mut cmd = super::child_command(&self.hug, &a.root, false)?;
        super::flutter::picker(&mut cmd, a.surface == Surface::FlutterNative)?;
        if !a.package.is_empty() {
            cmd.args(["--package", &a.package]);
        }
        let run = Running::spawn(cmd, a.details(), a.surface.kind(), None)?;
        let details = run.details.clone();
        self.running = Some(run);
        Ok(details)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    #[test]
    fn picker_has_no_module_authority_and_rechecks_the_selected_level() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path().canonicalize().unwrap();
        let nested = root.join("pkg/nested");
        fs::create_dir_all(&nested).unwrap();
        fs::write(root.join("pkg/__init__.py"), "raise AssertionError()\n").unwrap();
        fs::write(nested.join("one.py"), "def example(n:int): return n\n").unwrap();
        assert_eq!(level(&root, "").unwrap().kind, "project");
        assert_eq!(level(&root, "pkg").unwrap().kind, "package");
        let before = level(&root, "pkg.nested").unwrap();
        fs::write(
            root.join("hug.layout.toml"),
            "[project]\nincluded_modules = []\n",
        )
        .unwrap();
        assert!(before != level(&root, "pkg.nested").unwrap());
        fs::remove_file(root.join("hug.layout.toml")).unwrap();
        assert!(before == level(&root, "pkg.nested").unwrap());
        for invalid in [
            "pkg.nested.one",
            "../pkg",
            "--package",
            "pkg/nested",
            "unknown",
            "pkg..nested",
        ] {
            assert!(level(&root, invalid).is_err(), "{invalid}");
        }
        fs::write(nested.join("two.py"), "raise RuntimeError()\n").unwrap();
        assert!(before != level(&root, "pkg.nested").unwrap());
    }
}
