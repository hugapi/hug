use hug_source::library::roots;
use std::fs;
use tempfile::tempdir;

#[test]
fn standard_installed_and_compiled_roots_are_deduced_without_execution() {
    let tmp = tempdir().unwrap();
    let base = tmp.path().join("prefix");
    let standard = base.join("lib64/python3.13");
    let sites = base.join("lib/python3.13/site-packages");
    fs::create_dir_all(standard.join("lib-dynload")).unwrap();
    fs::create_dir_all(&sites).unwrap();
    fs::create_dir_all(base.join("bin")).unwrap();
    fs::write(standard.join("os.py"), "raise AssertionError()").unwrap();
    fs::write(sites.join("hook.pth"), "import unexpected").unwrap();
    let bin = base.join("bin/python3.13");
    fs::write(&bin, "not executable").unwrap();
    let all = roots(&bin).unwrap();
    assert_eq!(
        all.iter().map(|r| r.kind).collect::<Vec<_>>(),
        ["standard", "compiled", "installed"]
    );
    assert_eq!(all[0].path, standard.canonicalize().unwrap());
    let env = tmp.path().join("project");
    let local = env.join("lib/python3.13/site-packages");
    fs::create_dir_all(&local).unwrap();
    fs::create_dir_all(env.join("bin")).unwrap();
    let python = env.join("bin/python");
    #[cfg(unix)]
    std::os::unix::fs::symlink(&bin, &python).unwrap();
    #[cfg(not(unix))]
    fs::copy(&bin, &python).unwrap();
    let cfg = env.join("pyvenv.cfg");
    for (include, expected) in [("false", 3), ("true", 4)] {
        fs::write(
            &cfg,
            format!(
                "home = {}\nversion = 3.13.3\ninclude-system-site-packages = {include}\n",
                base.join("bin").display()
            ),
        )
        .unwrap();
        let all = roots(&python).unwrap();
        assert_eq!(all.len(), expected);
        assert_eq!(all[2].path, local.canonicalize().unwrap());
    }
    fs::write(&cfg, "home = ../relative\nversion=3.13\n").unwrap();
    assert!(roots(&python).is_err());
}

#[test]
fn windows_style_venv_uses_base_lib_and_dlls_but_local_dependencies() {
    let tmp = tempdir().unwrap();
    let base = tmp.path().join("Python315");
    fs::create_dir_all(base.join("Lib/site-packages")).unwrap();
    fs::create_dir_all(base.join("DLLs")).unwrap();
    fs::write(base.join("Lib/os.py"), "").unwrap();
    let env = tmp.path().join("env");
    fs::create_dir_all(env.join("Lib/site-packages")).unwrap();
    fs::create_dir_all(env.join("Scripts")).unwrap();
    let python = env.join("Scripts/python.exe");
    fs::write(&python, "not executable").unwrap();
    fs::write(
        env.join("pyvenv.cfg"),
        format!(
            "home = {}\ninclude-system-site-packages = false\n",
            base.display()
        ),
    )
    .unwrap();
    let dirs = roots(&python).unwrap();
    assert_eq!(dirs.len(), 3);
    assert_eq!(dirs[0].path, base.join("Lib").canonicalize().unwrap());
    assert_eq!(dirs[1].path, base.join("DLLs").canonicalize().unwrap());
    assert_eq!(
        dirs[2].path,
        env.join("Lib/site-packages").canonicalize().unwrap()
    );
}
