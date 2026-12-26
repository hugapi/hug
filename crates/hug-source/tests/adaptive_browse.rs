use hug_source::{
    adaptive::{browse, has_many},
    library,
};
use std::{fs, path::Path};
use tempfile::tempdir;

fn write(root: &Path, path: &str, source: &str) {
    let path = root.join(path);
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(path, source).unwrap();
}

const SOURCE: &str = "raise RuntimeError()\ndef price(weight: int): return weight\n";

#[test]
fn exclusions_follow_aliases_across_packages_only_in_project_mode() {
    for name in ["build", "dist", "node_modules", "environment"] {
        let dir = tempdir().unwrap();
        let root = dir.path();
        if name == "environment" {
            write(root, "tools/environment/pyvenv.cfg", "");
        }
        write(root, &format!("tools/{name}/rates.py"), SOURCE);
        write(root, "tools/local.py", SOURCE);
        write(
            root,
            "tools/__init__.py",
            &format!(
                "from .{name}.rates import price as cached\n\
             from .local import price as current\n\
             __all__ = ['cached', 'current']\n"
            ),
        );
        write(
            root,
            "api.py",
            "from tools import cached as old, current as new\n__all__ = ['old', 'new']\n",
        );
        let hidden = format!("tools.{name}.rates");
        assert!(browse(root, &hidden).is_err());
        let tools = browse(root, "tools").unwrap();
        assert_eq!(tools.modules.len(), 1);
        assert_eq!(tools.modules[0].name, "tools.local");
        let api = browse(root, "api").unwrap();
        assert_eq!(api.callables.len(), 1);
        assert_eq!(api.callables[0].name, "new");
        assert_eq!(api.callables[0].origin, "tools.local.price");
        assert_eq!(api.revisions.len(), 3);
        assert!(!api.warnings.is_empty());
        let library = library::browse(root, "api").unwrap();
        assert_eq!(library.callables.len(), 2);
        assert!(library
            .callables
            .iter()
            .any(|call| call.name == "old" && call.origin == format!("{hidden}.price")));
    }
}

#[test]
fn excluded_or_ambiguous_packages_never_resolve_to_an_adjacent_file() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    write(root, "build.py", SOURCE);
    assert_eq!(browse(root, "build").unwrap().callables.len(), 1);
    write(root, "build/__init__.py", SOURCE);
    write(root, "prices.py", SOURCE);
    write(root, "prices/__init__.py", SOURCE);
    write(
        root,
        "api.py",
        "from prices import price as quote\n\
             from build import price as charge\n\
             __all__ = ['quote','charge']\n",
    );
    let index = browse(root, "").unwrap();
    assert!(index.modules.iter().all(|m| m.name != "build"));
    assert!(index
        .modules
        .iter()
        .any(|m| m.name == "prices" && m.kind == "ambiguous"));
    for name in ["prices", "build"] {
        assert!(browse(root, name).is_err());
        assert!(library::browse(root, name).is_err());
    }
    assert!(browse(root, "api").unwrap().callables.is_empty());
}

#[test]
fn threshold_counts_python_files_before_parsing_not_public_functions() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    for path in [
        "dist/tools.py",
        "pkg/build/file.py",
        "env/pyvenv.cfg",
        "env/app.py",
        "node_modules/tools.py",
        ".hidden.py",
        "types.pyi",
    ] {
        write(root, path, SOURCE);
    }
    assert!(!has_many(root, 0).unwrap());
    for (count, path) in [
        "file.py",
        "pkg/__init__.py",
        "pkg/_helper.py",
        "pkg/broken.py",
    ]
    .into_iter()
    .enumerate()
    {
        write(root, path, "def broken(");
        assert!(has_many(root, count).unwrap());
        assert!(!has_many(root, count + 1).unwrap());
    }
    assert!(!has_many(root, usize::MAX).unwrap());
    assert!(has_many(&root.join("file.py"), 0).is_err());
}

#[cfg(unix)]
#[test]
fn linked_entries_and_package_initializers_do_not_supply_exports() {
    use std::os::unix::fs::symlink;
    let dir = tempdir().unwrap();
    let other = tempdir().unwrap();
    let root = dir.path();
    let target = other.path().join("rates.py");
    write(other.path(), "rates.py", SOURCE);
    symlink(&target, root.join("rates.py")).unwrap();
    symlink(other.path(), root.join("linked")).unwrap();
    fs::create_dir(root.join("pkg")).unwrap();
    symlink(&target, root.join("pkg/__init__.py")).unwrap();
    assert!(!has_many(root, 0).unwrap());
    assert!(has_many(&root.join("linked"), 0).is_err());
    assert!(browse(&root.join("linked"), "").is_err());
    for name in ["linked", "linked.rates", "rates", "pkg"] {
        assert!(browse(root, name).is_err());
    }
    write(
        root,
        "api.py",
        "from linked.rates import price as a\n\
             from rates import price as b\n\
             from pkg import price as c\n\
             __all__=['a','b','c']\n",
    );
    let catalog = browse(root, "api").unwrap();
    assert!(catalog.callables.is_empty());
    assert_eq!(catalog.revisions.len(), 1);
}

#[cfg(unix)]
#[test]
fn linked_environment_marker_excludes_the_directory_even_if_broken() {
    use std::os::unix::fs::symlink;
    let dir = tempdir().unwrap();
    let root = dir.path();
    write(root, "env/rates.py", SOURCE);
    let marker = root.join("env/pyvenv.cfg");
    symlink("missing", &marker).unwrap();
    assert!(browse(root, "env.rates").is_err());
    assert!(!has_many(root, 0).unwrap());
    assert!(hug_source::discover(root).unwrap().is_empty());
}

#[test]
fn authored_groups_stay_with_the_local_definition() {
    use hug_source::adaptive::surfaces;
    let dir = tempdir().unwrap();
    let root = dir.path();
    write(
        root,
        "desk/__init__.py",
        r#"import hug
raise RuntimeError("never import")
@hug.get("/secret", provide=identify)
@hug.post("/other")
def quote(weight: float, *, _actor): return weight
shipping = quote
def publish(text: str): return text
hug.stream("/events")(publish)
def undecorated(): pass
"#,
    );
    let desk = browse(root, "desk").unwrap();
    let groups = |name: &str| surfaces(desk.callables.iter().find(|f| f.name == name).unwrap());
    assert_eq!(groups("quote"), ["get", "post"]);
    assert_eq!(groups("publish"), ["stream"]);
    assert!(groups("shipping").is_empty());
    assert!(groups("undecorated").is_empty());
    write(root, "public.py", "from desk import quote as estimate\n");
    let exports = browse(root, "public").unwrap();
    assert!(surfaces(&exports.callables[0]).is_empty());
}
