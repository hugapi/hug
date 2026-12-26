//! Check the public import that a generated page will use. The catalog owns
//! origin checks. The collision inventory reads directory entries. Reopened
//! package bindings also require current, statically resolved source evidence.
use hug_author::{check_library_import, Workspace};
use hug_source::LayoutNode;
use std::{collections::BTreeMap, path::Path};

const UNSAFE: &str =
    "Choose a standalone project with ordinary, unlinked Python modules and packages.";
const LARGE: &str = "Choose a smaller project for the library import check.";

pub(crate) fn targets(
    file: &str,
    text: &str,
    files: &Workspace,
) -> Result<BTreeMap<String, Vec<LayoutNode>>, String> {
    fn collect(node: LayoutNode, names: &mut BTreeMap<String, Vec<LayoutNode>>) {
        if let Some(name) = &node.library_target {
            names.entry(name.clone()).or_default().push(node);
            return;
        }
        for child in node.children {
            collect(child, names);
        }
    }
    let catalog = hug_source::control_section_catalog(Path::new(file), text, files)?;
    let mut names = BTreeMap::new();
    for page in catalog.pages {
        collect(page.root, &mut names);
    }
    for guarded in catalog.guarded {
        collect(guarded.layout.root, &mut names);
    }
    Ok(names)
}

// An ordinary folder cannot stand in for a missing module. A projected
// library binding can refer to a package, provided the exact public name
// resolves here and both chains pass the same checks as the original save.
pub(crate) fn packages(
    root: &Path,
    file: &str,
    text: &str,
    files: &Workspace,
    mut missing: std::collections::BTreeSet<String>,
) -> Result<Vec<String>, String> {
    use hug_source::library;
    let mut revisions = vec![];
    let requested = missing.clone();
    for target in targets(file, text, files)?.into_keys() {
        let top = target.split('.').next().ok_or(UNSAFE)?;
        if !requested.contains(top) {
            continue;
        }
        let catalog = library::focused(root, &target)?;
        let call = catalog.callables.first().ok_or(UNSAFE)?;
        if !call.symbol.as_ref().is_some_and(|s| s.library_bindable) {
            return Err(UNSAFE.into());
        }
        let origin = call.origin.rsplit_once('.').ok_or(UNSAFE)?.0;
        check(root, root, files, file, &catalog.module, "project")?;
        if origin != catalog.module {
            check(root, root, files, file, origin, "project")?;
        }
        revisions.push(library::review(root, "project", &target, call, &catalog)?);
        missing.remove(top);
    }
    if !missing.is_empty() {
        return Err(UNSAFE.into());
    }
    Ok(revisions)
}

pub(crate) fn check(
    root: &Path,
    source_root: &Path,
    files: &Workspace,
    path: &str,
    module: &str,
    kind: &str,
) -> Result<Workspace, String> {
    if !root.is_absolute() || !root.symlink_metadata().is_ok_and(|m| m.is_dir()) {
        return Err(UNSAFE.into());
    }
    // Keep visited Windows directories open without delete sharing.
    #[cfg(windows)]
    let mut pins = vec![pin(root)?];
    let mut directory = root.canonicalize().map_err(|_| UNSAFE)?;
    if kind == "project" && source_root != root && source_root != directory {
        return Err(
            "Choose a module in this project so the saved import works without studio.".into(),
        );
    }

    let entry = path.strip_suffix(".py").ok_or(UNSAFE)?;
    let mut inventory = Workspace::new();
    let mut prefix = String::new();
    let mut remaining = 32_768usize;
    // The shared selector admits fewer than 32 components. Visit the final
    // directory too, since the public import may itself be a package.
    let mut parts = module.split('.').take(31);
    loop {
        let part = parts.next();
        let needed = |stem: &str| {
            stem.eq_ignore_ascii_case("__init__")
                || (prefix.is_empty()
                    && (stem.eq_ignore_ascii_case(entry) || stem.eq_ignore_ascii_case("hug")))
                || part.is_some_and(|component| stem.eq_ignore_ascii_case(component))
        };
        let mut child = None;
        for (name, folder) in entries(&directory, &mut remaining, needed)? {
            if folder {
                if name.contains('.') {
                    return Err(UNSAFE.into());
                }
                // The shared checker expects relative file names. An inert
                // child key also represents empty namespace directories.
                inventory.insert(format!("{prefix}{name}/.directory"), String::new());
                if kind == "project" && part == Some(&name) {
                    child = Some(name);
                }
            } else {
                inventory.insert(format!("{prefix}{name}"), String::new());
            }
        }
        let Some(name) = child else { break };
        // Only descend via an observed ordinary directory with exact spelling.
        directory.push(&name);
        #[cfg(windows)]
        pins.push(pin(&directory)?);
        prefix.push_str(&name);
        prefix.push('/');
    }

    // Workspace names can add a future conflict, but cannot prove that a
    // missing source or package initializer still exists on disk.
    if kind == "project" {
        check_library_import(&inventory, path, module, kind)?;
    }
    let mut proposed = Workspace::new();
    for key in files.keys() {
        if proposed
            .insert(key.replace('\\', "/"), String::new())
            .is_some()
        {
            return Err(UNSAFE.into());
        }
    }
    // The planner rechecks package resolution. Add only missing Python
    // names from this chain, never directory markers, stub files or data.
    let mut checked = files.clone();
    for key in inventory.keys() {
        if key.contains('/') && key.ends_with(".py") && !proposed.contains_key(key) {
            checked.insert(key.clone(), String::new());
        }
    }
    inventory.append(&mut proposed);
    if inventory.keys().any(|key| {
        !key.contains('/')
            && key.contains('.')
            && provider(key).is_some_and(|stem| stem.eq_ignore_ascii_case("__init__"))
    }) {
        return Err(UNSAFE.into());
    }
    // The generated page imports hug as well as the selected function.
    check_library_import(&inventory, path, "hug", "installed")?;
    check_library_import(&inventory, path, module, kind)?;
    Ok(checked)
}

#[cfg(windows)]
fn pin(path: &Path) -> Result<std::fs::File, String> {
    use std::os::windows::fs::{MetadataExt, OpenOptionsExt};
    let handle = std::fs::File::options()
        .read(true)
        .share_mode(3)
        .custom_flags(0x0200_0000 | 0x0020_0000)
        .open(path)
        .map_err(|_| UNSAFE)?;
    let meta = handle.metadata().map_err(|_| UNSAFE)?;
    if !meta.is_dir() || meta.file_attributes() & 0x400 != 0 {
        return Err(UNSAFE.into());
    }
    Ok(handle)
}

// Ignore unrelated data files, including a similarly named README or image.
fn provider(name: &str) -> Option<&str> {
    let Some((stem, suffix)) = name.split_once('.') else {
        return Some(name);
    };
    (suffix.eq_ignore_ascii_case("py")
        || suffix.eq_ignore_ascii_case("pyi")
        || suffix.rsplit('.').next().is_some_and(|ext| {
            ["so", "pyd", "pyc"]
                .iter()
                .any(|suffix| ext.eq_ignore_ascii_case(suffix))
        }))
    .then_some(stem)
}

fn entries(
    directory: &Path,
    remaining: &mut usize,
    needed: impl Fn(&str) -> bool,
) -> Result<Vec<(String, bool)>, String> {
    // Pin each level on Unix and inspect names relative to its descriptor.
    #[cfg(unix)]
    use rustix::fs::{openat, statat, AtFlags, Dir, FileType, Mode, OFlags};
    #[cfg(unix)]
    use std::{ffi::OsStr, fs::File, os::unix::ffi::OsStrExt};

    #[cfg(unix)]
    let mut handle = File::open("/").map_err(|_| UNSAFE)?;
    #[cfg(unix)]
    for part in directory.iter().skip(1) {
        let flags = OFlags::RDONLY | OFlags::CLOEXEC | OFlags::DIRECTORY | OFlags::NOFOLLOW;
        handle = openat(&handle, part, flags, Mode::empty())
            .map_err(|_| UNSAFE)?
            .into();
    }
    #[cfg(unix)]
    let names = Dir::read_from(&handle)
        .map_err(|_| UNSAFE)?
        .map(|item| item.map(|e| OsStr::from_bytes(e.file_name().to_bytes()).to_owned()));

    #[cfg(not(unix))]
    let names = {
        if directory.canonicalize().as_deref().ok() != Some(directory) {
            return Err(UNSAFE.into());
        }
        std::fs::read_dir(directory)
            .map_err(|_| UNSAFE)?
            .map(|item| item.map(|e| e.file_name()))
    };

    let mut result = Vec::new();
    for name in names {
        let name = name.map_err(|_| UNSAFE)?;
        if name == "." || name == ".." {
            continue;
        }
        *remaining = remaining.checked_sub(1).ok_or(LARGE)?;
        let text = name.to_string_lossy();
        if !provider(&text).is_some_and(&needed) {
            continue;
        }
        #[cfg(unix)]
        let folder = {
            let meta = statat(&handle, &name, AtFlags::SYMLINK_NOFOLLOW).map_err(|_| UNSAFE)?;
            match FileType::from_raw_mode(meta.st_mode) {
                FileType::Directory => true,
                FileType::RegularFile if meta.st_nlink == 1 => false,
                _ => return Err(UNSAFE.into()),
            }
        };
        #[cfg(not(unix))]
        let folder = {
            let meta = directory
                .join(&name)
                .symlink_metadata()
                .map_err(|_| UNSAFE)?;
            #[cfg(windows)]
            {
                use std::os::windows::fs::MetadataExt;
                if meta.file_attributes() & 0x400 != 0 {
                    return Err(UNSAFE.into());
                }
            }
            if !meta.is_dir() && !meta.is_file() {
                return Err(UNSAFE.into());
            }
            meta.is_dir()
        };
        result.push((text.into_owned(), folder));
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use tempfile::tempdir;

    fn nested(root: &Path) {
        fs::create_dir_all(root.join("parcel/rates")).unwrap();
        for path in [
            "parcel/__init__.py",
            "parcel/rates/__init__.py",
            "parcel/rates/box.py",
            "parcel/rates/box.pyi",
        ] {
            // Import checks need only names. These are not even Python text.
            fs::write(root.join(path), [0xff]).unwrap();
        }
    }

    fn local(root: &Path, module: &str) -> Result<Workspace, String> {
        check(root, root, &Workspace::new(), "app.py", module, "project")
    }

    #[test]
    fn project_sources_must_resolve_here_at_every_level() {
        let dir = tempdir().unwrap();
        let root = dir.path();
        nested(root);
        fs::write(root.join("app.py"), "").unwrap();
        for module in ["parcel", "parcel.rates", "parcel.rates.box"] {
            local(root, module).unwrap();
        }
        let files = Workspace::from([
            ("app.py".into(), String::new()),
            (r"parcel\rates\box.py".into(), String::new()),
        ]);
        let module = "parcel.rates.box";
        let valid = |source: &Path| check(root, source, &files, "app.py", module, "project");
        let checked = valid(root).unwrap();
        check_library_import(&checked, "app.py", module, "project").unwrap();
        let mut duplicate = files.clone();
        duplicate.insert("parcel/rates/box.py".into(), String::new());
        assert!(check(root, root, &duplicate, "app.py", module, "project").is_err());
        assert!(valid(&root.join("elsewhere")).is_err());
        assert!(local(root, "parcel.Rates.box").is_err());
        assert!(local(root, "parcel..box").is_err());
        fs::remove_file(root.join("parcel/rates/box.py")).unwrap();
        assert!(
            valid(root).is_err(),
            "a stale workspace cannot replace a missing source"
        );
        fs::remove_file(root.join("parcel/rates/__init__.py")).unwrap();
        assert!(local(root, "parcel.rates").is_err());
    }

    #[test]
    fn reexports_supply_only_the_missing_nested_python_names_to_the_planner() {
        let dir = tempdir().unwrap();
        let root = dir.path();
        nested(root);
        fs::write(root.join("parcel/rates/unused.py"), "").unwrap();
        let files = Workspace::from([
            ("app.py".into(), "import hug".into()),
            (
                "parcel/__init__.py".into(),
                "from .rates.box import quote".into(),
            ),
        ]);
        let exported = check(root, root, &files, "app.py", "parcel", "project").unwrap();
        assert_eq!(exported, files);
        let module = "parcel.rates.box";
        let checked = check(root, root, &exported, "app.py", module, "project").unwrap();
        for name in ["parcel", module] {
            check_library_import(&checked, "app.py", name, "project").unwrap();
        }
        let mut expected = files;
        expected.insert("parcel/rates/__init__.py".into(), String::new());
        expected.insert("parcel/rates/box.py".into(), String::new());
        assert_eq!(checked, expected);
    }

    #[test]
    fn competing_providers_including_empty_directories_block_a_recheck() {
        for name in [
            "parcel.py",
            "PARCEL.pyi",
            "parcel.abi3.so",
            "parcel/__init__.pyc",
            "parcel/RATES.py",
            "parcel/rates/__init__.pyd",
            "parcel/rates/BOX.cpython-315.so",
            "parcel/rates/box.pyc",
            "app.cp315-win_amd64.pyd",
            "APP.py",
            "hug.pyc",
            "HuG.py",
            "__INIT__.py",
        ] {
            let dir = tempdir().unwrap();
            let root = dir.path();
            nested(root);
            let review = || local(root, "parcel.rates.box");
            review().unwrap();
            fs::write(root.join(name), "").unwrap();
            assert!(review().is_err(), "{name}");
        }
        for name in ["parcel/rates/box", "app", "HUG"] {
            let dir = tempdir().unwrap();
            nested(dir.path());
            fs::create_dir(dir.path().join(name)).unwrap();
            assert!(local(dir.path(), "parcel.rates.box").is_err(), "{name}");
        }
    }

    #[test]
    fn external_modules_consider_project_names_and_proposed_changes_only() {
        let dir = tempdir().unwrap();
        let root = dir.path();
        fs::create_dir(root.join("docs")).unwrap();
        fs::write(root.join("docs/parcel.py"), "").unwrap();
        fs::write(root.join("parcel.md"), "").unwrap();
        let external = |files: &Workspace| {
            check(
                root,
                Path::new("unread"),
                files,
                "app.py",
                "parcel.tools",
                "installed",
            )
        };
        external(&Workspace::new()).unwrap();
        for key in [
            "parcel.py",
            "ParCel/a.py",
            "hug.pyd",
            "APP.py",
            "__init__.py",
        ] {
            assert!(
                external(&Workspace::from([(key.into(), String::new())])).is_err(),
                "{key}"
            );
        }
        fs::create_dir(root.join("PARCEL")).unwrap();
        assert!(external(&Workspace::new()).is_err());
        fs::write(root.join("calendar.abi3.pyd"), "").unwrap();
        assert!(check(
            root,
            root,
            &Workspace::new(),
            "app.py",
            "calendar",
            "stdlib"
        )
        .is_err());
    }

    #[cfg(unix)]
    #[test]
    fn reject_related_links_without_following_unrelated_ones() {
        use std::os::unix::fs::symlink;
        let dir = tempdir().unwrap();
        let root = dir.path();
        nested(root);
        symlink(root, root.join("loop")).unwrap();
        symlink("missing", root.join("parcel/notes.py")).unwrap();
        let module = "parcel.rates.box";
        local(root, module).unwrap();
        let original = root.join("parcel/rates/box.py");
        fs::hard_link(&original, root.join("alias")).unwrap();
        assert!(local(root, module).is_err());
        fs::remove_file(&original).unwrap();
        symlink(root.join("alias"), &original).unwrap();
        assert!(local(root, module).is_err());
        assert!(local(&root.join("loop"), module).is_err());
        let other = tempdir().unwrap();
        symlink(root.join("parcel"), other.path().join("parcel")).unwrap();
        assert!(local(other.path(), module).is_err());
        symlink("missing", root.join("calendar")).unwrap();
        assert!(check(
            root,
            root,
            &Workspace::new(),
            "app.py",
            "calendar",
            "stdlib"
        )
        .is_err());
    }
}
