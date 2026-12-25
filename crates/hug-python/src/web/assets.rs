//! Serve only named website assets. Never join an untrusted URL to the app path.
use super::Origin;
use axum::{
    extract::{Path, Request, State},
    http::StatusCode,
    middleware::{self, Next},
    response::{IntoResponse, Response},
    routing::get,
    Router,
};
use pyo3::{exceptions::PyValueError, prelude::*, types::PyBytes};
use std::{
    fs::{self, File},
    io::{self, Read},
    path::PathBuf,
    sync::Arc,
};
use tokio::sync::Semaphore;

const MAX_BYTES: u64 = 8 * 1024 * 1024;

pub(super) fn overlaps(prefix: &str, path: &str) -> bool {
    path.strip_prefix(prefix)
        .is_some_and(|rest| rest.is_empty() || rest.starts_with('/'))
}

fn safe_segment(value: &str) -> bool {
    !value.is_empty()
        && !value.starts_with('.')
        && !value.ends_with(['.', ' '])
        && value
            .chars()
            .all(|c| c.is_alphanumeric() || "-_. ".contains(c))
}

fn mime(name: &str) -> Option<&'static str> {
    Some(
        match name.rsplit_once('.')?.1.to_ascii_lowercase().as_str() {
            "css" => "text/css; charset=utf-8",
            "js" | "mjs" => "text/javascript; charset=utf-8",
            "png" => "image/png",
            "jpg" | "jpeg" => "image/jpeg",
            "gif" => "image/gif",
            "webp" => "image/webp",
            "ico" => "image/x-icon",
            "svg" => "image/svg+xml",
            "woff" => "font/woff",
            "woff2" => "font/woff2",
            _ => return None,
        },
    )
}

#[cfg(unix)]
pub(super) struct Directory(File);

#[cfg(unix)]
impl Directory {
    fn new(root: PathBuf) -> io::Result<Self> {
        use rustix::fs::{open, Mode, OFlags};
        let flags = OFlags::RDONLY | OFlags::DIRECTORY | OFlags::NOFOLLOW | OFlags::CLOEXEC;
        Ok(Self(open(root, flags, Mode::empty())?.into()))
    }

    // Keep a descriptor to the approved directory and walk relative to each
    // opened directory. A replaced path cannot turn the next open into a
    // symlink traversal. NONBLOCK keeps a FIFO from stalling a worker.
    fn file(&self, name: &str) -> io::Result<File> {
        use rustix::fs::{openat, Mode, OFlags};
        use std::os::unix::fs::MetadataExt;
        let flags = OFlags::RDONLY | OFlags::NOFOLLOW | OFlags::CLOEXEC | OFlags::NONBLOCK;
        let mut path = name.rsplit('/');
        let leaf = path.next().unwrap();
        let mut dir = None;
        for part in path.rev() {
            let parent = dir.as_ref().unwrap_or(&self.0);
            dir = Some(File::from(openat(
                parent,
                part,
                flags | OFlags::DIRECTORY,
                Mode::empty(),
            )?));
        }
        let file = File::from(openat(
            dir.as_ref().unwrap_or(&self.0),
            leaf,
            flags,
            Mode::empty(),
        )?);
        if file.metadata()?.nlink() != 1 {
            return Err(io::ErrorKind::PermissionDenied.into());
        }
        Ok(file)
    }
}

#[cfg(not(unix))]
pub(super) struct Directory(PathBuf);

#[cfg(not(unix))]
impl Directory {
    fn check_path(path: &std::path::Path) -> io::Result<()> {
        let metadata = path.symlink_metadata()?;
        if metadata.is_symlink() {
            return Err(io::ErrorKind::PermissionDenied.into());
        }
        #[cfg(windows)]
        {
            // Directory junctions are reparse points but not symlinks.
            use std::os::windows::fs::MetadataExt;
            const REPARSE_POINT: u32 = 0x400;
            if metadata.file_attributes() & REPARSE_POINT != 0 {
                return Err(io::ErrorKind::PermissionDenied.into());
            }
        }
        Ok(())
    }

    fn new(root: PathBuf) -> io::Result<Self> {
        for parent in root.ancestors() {
            Self::check_path(parent)?;
        }
        Ok(Self(root.canonicalize()?))
    }

    fn file(&self, name: &str) -> io::Result<File> {
        let mut path = self.0.clone();
        for part in name.split('/') {
            path.push(part);
            Self::check_path(&path)?;
        }
        if !path.canonicalize()?.starts_with(&self.0) || !path.is_file() {
            return Err(io::ErrorKind::PermissionDenied.into());
        }
        File::open(path)
    }
}

impl Directory {
    fn read(&self, name: &str) -> Result<Vec<u8>, StatusCode> {
        let file = self.file(name).map_err(|_| StatusCode::NOT_FOUND)?;
        let metadata = file.metadata().map_err(|_| StatusCode::NOT_FOUND)?;
        if !metadata.is_file() {
            return Err(StatusCode::NOT_FOUND);
        }
        if metadata.len() > MAX_BYTES {
            return Err(StatusCode::PAYLOAD_TOO_LARGE);
        }
        let mut bytes = Vec::new();
        file.take(MAX_BYTES + 1)
            .read_to_end(&mut bytes)
            .map_err(|_| StatusCode::NOT_FOUND)?;
        if bytes.len() as u64 > MAX_BYTES {
            return Err(StatusCode::PAYLOAD_TOO_LARGE);
        }
        Ok(bytes)
    }
}

fn content_type(name: &str) -> Option<&'static str> {
    name.split('/')
        .all(safe_segment)
        .then(|| mime(name))
        .flatten()
}

struct Assets {
    origin: Origin,
    directory: Directory,
    capacity: Arc<Semaphore>,
}

async fn protect(State(site): State<Arc<Assets>>, request: Request, next: Next) -> Response {
    if !site.origin.accepts(request.headers()) {
        return StatusCode::FORBIDDEN.into_response();
    }
    next.run(request).await
}

async fn serve(
    State(site): State<Arc<Assets>>,
    Path(name): Path<String>,
) -> Result<Response, StatusCode> {
    // Axum has already percent-decoded the path. Reject every empty segment,
    // dot name, backslash and drive separator before touching the filesystem.
    let content_type = content_type(&name).ok_or(StatusCode::NOT_FOUND)?;
    let permit = site
        .capacity
        .clone()
        .try_acquire_owned()
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    let bytes = tokio::task::spawn_blocking(move || {
        let _permit = permit;
        site.directory.read(&name)
    })
    .await
    .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)??;
    Ok((
        [
            ("content-type", content_type),
            ("cache-control", "no-store"),
            ("x-content-type-options", "nosniff"),
            ("cross-origin-resource-policy", "same-origin"),
            (
                "content-security-policy",
                "default-src 'none'; sandbox; frame-ancestors 'none'; base-uri 'none'",
            ),
        ],
        bytes,
    )
        .into_response())
}

pub(super) fn open_mounts<'a>(
    mounts: Vec<(String, PathBuf)>,
    routes: impl Iterator<Item = &'a str> + Clone,
) -> io::Result<Vec<(String, Directory)>> {
    let mut opened: Vec<(String, Directory)> = Vec::with_capacity(mounts.len());
    for (prefix, root) in mounts {
        if routes
            .clone()
            .any(|path| hug_core::route::touches_mount(path, &prefix))
            || opened
                .iter()
                .any(|(path, _)| overlaps(&prefix, path) || overlaps(path, &prefix))
        {
            return Err(io::Error::other(format!(
                "Overlapping asset mount {prefix}"
            )));
        }
        if !prefix
            .strip_prefix('/')
            .is_some_and(|s| s.is_ascii() && !s.contains(' ') && s.split('/').all(safe_segment))
        {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "Use a literal asset prefix such as /assets without a trailing slash.",
            ));
        }
        if !root.is_absolute() || !fs::symlink_metadata(&root)?.is_dir() || root.parent().is_none()
        {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "Expected a named asset directory.",
            ));
        }
        opened.push((prefix, Directory::new(root)?));
    }
    Ok(opened)
}

pub(super) fn mount(router: Router, origin: &Origin, prefix: &str, directory: Directory) -> Router {
    let site = Arc::new(Assets {
        origin: origin.clone(),
        directory,
        capacity: Arc::new(Semaphore::new(16)),
    });
    let endpoint = get(serve)
        .layer(middleware::from_fn_with_state(site.clone(), protect))
        .with_state(site);
    router.route(&format!("{prefix}/{{*name}}"), endpoint)
}

/// Pin the same approved directories as the web server without starting one.
#[pyclass(frozen)]
pub(crate) struct DesktopImages(Vec<(String, Directory)>);

#[pyfunction]
pub(crate) fn desktop_images(
    mounts: Vec<(String, PathBuf)>,
    routes: Vec<String>,
) -> PyResult<DesktopImages> {
    open_mounts(mounts, routes.iter().map(String::as_str))
        .map(DesktopImages)
        .map_err(|_| PyValueError::new_err("Use distinct local hug.assets directories and routes."))
}

impl DesktopImages {
    fn resolve<'a>(&self, path: &'a str) -> PyResult<(&Directory, &'a str)> {
        if hug_core::route::image_path(path) {
            for (prefix, directory) in &self.0 {
                if let Some(name) = path.strip_prefix(prefix).and_then(|s| s.strip_prefix('/')) {
                    if content_type(name).is_some() {
                        return Ok((directory, name));
                    }
                }
            }
        }
        Err(PyValueError::new_err(
            "hug.image: use a local PNG, JPEG, GIF or WebP under an explicit hug.assets mount.",
        ))
    }
}

#[pymethods]
impl DesktopImages {
    fn check(&self, path: &str) -> PyResult<()> {
        self.resolve(path).map(|_| ())
    }

    fn read<'py>(&self, py: Python<'py>, path: &str) -> PyResult<Option<Bound<'py, PyBytes>>> {
        let (directory, name) = self.resolve(path)?;
        Ok(py
            .detach(|| directory.read(name))
            .ok()
            .map(|bytes| PyBytes::new(py, &bytes)))
    }
}
