use super::*;
use crate::{editor::Action, run::Runner};
use std::{fs, os::unix::fs::symlink, sync::Mutex};
use tempfile::tempdir;

const PAGE: &str = r#"import hug
from pathlib import Path
Path("imported").touch()
hug.assets("/gallery", directory="private-mount/art")

@hug.page("/")
def home():
    return hug.column(hug.heading("Workshop"), hug.image("/gallery/photos/plan.png", alt="Floor plan"))
"#;

fn fixture() -> Vec<u8> {
    STANDARD.decode("iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAAAAABX3VL4AAAADklEQVR4nGNg+M/EwAAABAgBAveh/HQAAAAASUVORK5CYII=").unwrap()
}

#[test]
fn only_saved_page_and_exact_image_node_admitted() {
    let tmp = tempdir().unwrap();
    let root = tmp.path().canonicalize().unwrap();
    let module = root.join("app.py");
    fs::write(&module, PAGE).unwrap();
    let project = Project::one(&module, "home").unwrap();
    let runner = Mutex::new(Runner::new(Path::new("no-runner")));
    let opened = project.open_target(0).unwrap();
    assert!(!opened.to_string().contains("private-mount"));
    let revision = opened["revision"].as_str().unwrap();
    let preview = |target, path| {
        project.handle(
            Action::ImagePreview {
                target,
                path,
                revision: revision.into(),
            },
            &runner,
        )
    };
    assert_eq!(preview(0, vec![1]).unwrap_err(), FILE);
    let assets = root.join("private-mount/art/photos");
    fs::create_dir_all(&assets).unwrap();
    let png = assets.join("plan.png");
    fs::write(&png, fixture()).unwrap();
    let response = preview(0, vec![1]).unwrap();
    assert_eq!(response, thumbnail(&fixture()).unwrap());
    assert_eq!(response["width"], 2);
    assert_eq!(response["height"], 2);
    assert_eq!(response.as_object().unwrap().len(), 3);
    assert!(preview(1, vec![1]).is_err());
    for wrong in [vec![], vec![0], vec![1, 0], vec![2]] {
        assert!(preview(0, wrong).is_err());
    }
    for extra in [
        json!({"file":"protected.png"}),
        json!({"mount":"private"}),
        json!({"path":"photos/plan.png"}),
    ] {
        let mut action = json!({"op":"image_preview","target":0,"revision":revision,"path":[1]});
        action
            .as_object_mut()
            .unwrap()
            .extend(extra.as_object().unwrap().clone());
        assert!(crate::decode_action(action.to_string().as_bytes()).is_none());
    }
    let marker = root.join(".guibuilder-1234567890abcdef1234567890abcdef.tmp");
    fs::write(&marker, "").unwrap();
    assert_eq!(
        preview(0, vec![1]).unwrap_err(),
        crate::transaction::RECOVERY
    );
    fs::remove_file(&marker).unwrap();
    fs::write(&module, PAGE.replace("private-mount", "no-longer-the-same")).unwrap();
    assert_eq!(preview(0, vec![1]).unwrap_err(), CHANGED);
    fs::write(&module, PAGE).unwrap();
    fs::write(&png, b"not a PNG").unwrap();
    assert_eq!(preview(0, vec![1]).unwrap_err(), INVALID);
    assert_eq!(fs::read_to_string(&module).unwrap(), PAGE);
    assert!(!root.join("imported").exists());
}

#[test]
fn guarded_page_keeps_provider_and_nested_source_scope() {
    let tmp = tempdir().unwrap();
    let root = tmp.path().canonicalize().unwrap();
    let folder = root.join("nested");
    let assets = folder.join("private-mount/art/photos");
    fs::create_dir_all(&assets).unwrap();
    fs::write(assets.join("plan.png"), fixture()).unwrap();
    let module = folder.join("app.py");
    let auth = folder.join("auth.py");
    let guarded = PAGE.replace("@hug.page(\"/\")\ndef home():",
            "from auth import identify\n@hug.page(\"/\", provide={\"_actor\": identify})\ndef home(*, _actor):");
    fs::write(&module, guarded).unwrap();
    fs::write(
        &auth,
        "def identify(request) -> str:\n    raise PermissionError\n",
    )
    .unwrap();
    let project = Project::discover(&root).unwrap();
    let id = project
        .targets
        .lock()
        .unwrap()
        .iter()
        .position(|t| t.name == "home")
        .unwrap();
    let doc = project.open_target(id).unwrap();
    assert_eq!(doc["actor"]["name"], "identify");
    let revision = doc["revision"].as_str().unwrap();
    assert!(project.image_preview(id, revision, &[1]).is_ok());
    fs::write(
        &auth,
        "def identify(request) -> str:\n    raise ValueError\n",
    )
    .unwrap();
    assert_eq!(
        project.image_preview(id, revision, &[1]).unwrap_err(),
        CHANGED
    );
}

#[test]
fn rejects_unsupported_mounted_paths_and_stale_ownership() {
    let tmp = tempdir().unwrap();
    let root = tmp.path().canonicalize().unwrap();
    let module = root.join("app.py");
    fs::write(&module, PAGE).unwrap();
    let project = Project::one(&module, "home").unwrap();
    for text in [
        PAGE.replace("/gallery/photos/plan.png", "/gallery.jpg/plan.png"),
        PAGE.replace("/gallery/photos/plan.png", "/gallery/../plan.png"),
        PAGE.replace("/gallery/photos/plan.png", "/gallery/.data/plan.png"),
        PAGE.replace(
            "/gallery/photos/plan.png",
            "https://invalid.example/plan.png",
        ),
        PAGE.replace("plan.png", "plan.jpg"),
        PAGE.replace("\"/gallery/photos/plan.png\"", "file"),
        PAGE.replace("directory=\"private-mount/art\"", "directory=source"),
        PAGE.replace("directory=\"private-mount/art\"", "directory=\"../secret\""),
        PAGE.replace(
            "@hug.page",
            "hug.assets(\"/gallery/photos\", directory=\"elsewhere\")\n@hug.page",
        ),
        PAGE.replace("import hug", "import hug\n__all__ = []"),
    ] {
        fs::write(&module, &text).unwrap();
        let rev = pages::revision(&module, &Snapshot::read(&module).unwrap()).unwrap();
        let err = project.image_preview(0, &rev, &[1]).unwrap_err();
        assert_eq!(err, SELECT, "{text}");
    }
}

#[test]
fn never_follows_mount_directory_or_image_links_and_checks_bounds() {
    let tmp = tempdir().unwrap();
    let base = tmp.path().canonicalize().unwrap();
    let root = base.join("project");
    fs::create_dir(&root).unwrap();
    let outside = base.join("outside.png");
    fs::write(&outside, fixture()).unwrap();
    assert!(approved(&root, &outside).is_err());
    let dir = root.join("mounted");
    symlink(&base, &dir).unwrap();
    assert!(approved(&root, &dir.join("outside.png")).is_err());
    let image = root.join("file.png");
    symlink(&outside, &image).unwrap();
    assert!(approved(&root, &image).is_err());
    fs::remove_file(&image).unwrap();
    fs::hard_link(&outside, &image).unwrap();
    assert!(approved(&root, &image).is_err());
    fs::remove_file(&image).unwrap();
    let hidden = root.join(".hidden");
    fs::create_dir(&hidden).unwrap();
    fs::write(hidden.join("ok.png"), fixture()).unwrap();
    assert!(approved(&root, &hidden.join("ok.png")).is_err());
    rustix::fs::mkfifoat(rustix::fs::CWD, &image, Mode::RUSR).unwrap();
    assert!(approved(&root, &image).is_err());
    assert!(approved(&root, &root.join("..").join("outside.png")).is_err());
    let module = root.join("app.py");
    fs::write(
        &module,
        PAGE.replace("private-mount/art", "pics")
            .replace("photos/plan", "large"),
    )
    .unwrap();
    fs::create_dir(root.join("pics")).unwrap();
    File::create(root.join("pics/large.png"))
        .unwrap()
        .set_len(MAX_BYTES + 1)
        .unwrap();
    let project = Project::one(&module, "home").unwrap();
    let doc = project.open_target(0).unwrap();
    assert_eq!(
        project
            .image_preview(0, doc["revision"].as_str().unwrap(), &[1])
            .unwrap_err(),
        INVALID
    );
}

fn sample(width: u32, height: u32) -> Vec<u8> {
    let mut out = vec![];
    {
        let mut encoder = png::Encoder::new(&mut out, width, height);
        encoder.set_color(png::ColorType::Rgba);
        encoder
            .add_text_chunk("Title".into(), "private-canary".into())
            .unwrap();
        let mut writer = encoder.write_header().unwrap();
        writer
            .write_image_data(&[200, 100, 44, 128].repeat((width * height) as usize))
            .unwrap();
    }
    out
}

#[test]
fn thumbnail_strips_metadata_and_bounds_pixels_and_wire_bytes() {
    let response = thumbnail(&sample(512, 512)).unwrap();
    assert_eq!(response["width"], 384);
    assert_eq!(response["height"], 384);
    let payload = response["rgba"].as_str().unwrap();
    assert_eq!(payload.len(), 768 * 1024);
    assert_eq!(
        STANDARD.decode(payload).unwrap(),
        [100, 50, 22, 128].repeat(384 * 384)
    );
    assert!(thumbnail(&sample(8193, 1)).is_none());
    let bytes = fixture();
    for n in 0..bytes.len() {
        assert!(thumbnail(&bytes[..n]).is_none());
    }
    let mut invalid = bytes.clone();
    invalid[41] ^= 1;
    assert!(thumbnail(&invalid).is_none());
    assert!(thumbnail(&[&bytes[..], b"trailing"].concat()).is_none());
    for chunk in [b"acTL", b"fcTL", b"fdAT"] {
        let mut animated = bytes.clone();
        animated.splice(33..33, [&[0; 4][..], &chunk[..], &[0; 4]].concat());
        assert!(thumbnail(&animated).is_none());
    }
}
