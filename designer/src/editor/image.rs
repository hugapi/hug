//! The client selects an image node in a saved page. Only the reviewed page
//! source determines what to read. No files are consulted to populate the UI.
use super::{pages, provider, Project, Snapshot, Target};
use base64::{engine::general_purpose::STANDARD, Engine};
use hug_core::route;
use rustix::fs::{open, openat, statat, AtFlags, FileType, Mode, OFlags};
use serde_json::{json, Value};
use std::{
    fs::{File, Metadata},
    io::{self, Cursor, Read},
    os::unix::fs::MetadataExt,
    path::{Component, Path, PathBuf},
    sync::Arc,
};

const CHANGED: &str =
    "The page or its dependencies changed. Reopen the page to preview its saved image.";
const SELECT: &str =
    "Choose a saved PNG under a single literal hug.assets mount in this page's module.";
const FILE: &str =
    "Choose a readable local PNG within the project, without hidden folders or links.";
const INVALID: &str = "Choose a valid, still PNG up to 1 MiB and 4,194,304 pixels, at most 8,192 pixels on each side.";
const MAX_BYTES: u64 = 1024 * 1024;
const MAX_PIXELS: u32 = 4 * 1024 * 1024;
const MAX_SIDE: u32 = 384;

impl Project {
    pub(super) fn image_preview(
        &self,
        id: usize,
        revision: &str,
        path: &[usize],
    ) -> Result<Value, String> {
        let target = self.target(id)?;
        let file = selected(&target, revision, path)?;
        let (reader, before) = approved(&self.root, &file).map_err(|_| FILE)?;
        if before.len() > MAX_BYTES {
            return Err(INVALID.into());
        }
        let mut bytes = Vec::new();
        reader
            .take(MAX_BYTES + 1)
            .read_to_end(&mut bytes)
            .map_err(|_| FILE)?;
        if bytes.len() as u64 != before.len() {
            return Err(FILE.into());
        }
        let image = thumbnail(&bytes).ok_or(INVALID)?;
        // Reject an outstanding read if the user rescanned, changed the page
        // or replaced the selected asset while the thumbnail was decoding.
        let current = self.target(id)?;
        if !Arc::ptr_eq(&target, &current)
            || pages::revision(&current.source, &Snapshot::read(&current.source)?)? != revision
        {
            return Err(CHANGED.into());
        }
        let (_, after) = approved(&self.root, &file).map_err(|_| FILE)?;
        let stamp = |m: &Metadata| {
            (
                m.dev(),
                m.ino(),
                m.len(),
                m.ctime(),
                m.ctime_nsec(),
                m.mtime(),
                m.mtime_nsec(),
            )
        };
        if stamp(&before) != stamp(&after) {
            return Err(FILE.into());
        }
        Ok(image)
    }
}

fn selected(target: &Target, revision: &str, path: &[usize]) -> Result<PathBuf, String> {
    if !target.surfaces.contains(&"page") {
        return Err(SELECT.into());
    }
    let source = &target.source;
    let (current, files) =
        pages::workspace(source, &Snapshot::read(source)?).map_err(|_| CHANGED)?;
    if revision != current {
        return Err(CHANGED.into());
    }
    let module = source.file_name().and_then(|n| n.to_str()).ok_or(SELECT)?;
    let name = &target.name;
    let text = &files[module];
    let (symbols, _) = hug_source::adaptive::module_from_text(source, text).map_err(|_| SELECT)?;
    if !symbols
        .iter()
        .any(|s| s.name == *name && s.public && s.authored_surfaces.contains(&"page"))
    {
        return Err(SELECT.into());
    }
    let catalog =
        hug_source::control_section_catalog(Path::new(module), text, &files).map_err(|_| SELECT)?;
    let page = if provider(&files, module, name)
        .map_err(|_| SELECT)?
        .is_some()
    {
        catalog
            .guarded
            .iter()
            .map(|p| &p.layout)
            .find(|p| &p.name == name)
    } else {
        catalog.pages.iter().find(|p| &p.name == name)
    }
    .ok_or(SELECT)?;
    if !page.route.as_deref().is_some_and(hug_source::literal_route) {
        return Err(SELECT.into());
    }
    let mut node = &page.root;
    for index in path {
        node = node.children.get(*index).ok_or(SELECT)?;
    }
    let url = &node.properties.get("path").ok_or(SELECT)?.value;
    if node.kind != "image"
        || !node.properties.contains_key("alt")
        || !route::image_path(url)
        || !url.to_ascii_lowercase().ends_with(".png")
    {
        return Err(SELECT.into());
    }
    let mounts = hug_author::asset_mounts(&files, module).map_err(|_| SELECT)?;
    let (prefix, directory) = mounts
        .iter()
        .find(|(prefix, _)| route::touches_mount(url, prefix))
        .ok_or(SELECT)?;
    let relative = url
        .strip_prefix(prefix)
        .and_then(|p| p.strip_prefix('/'))
        .ok_or(SELECT)?;
    Ok(source
        .parent()
        .ok_or(SELECT)?
        .join(directory)
        .join(relative))
}

// Open from the filesystem root so even a replaced ancestor of the project
// cannot turn the next component into a symlink traversal.
fn approved(root: &Path, file: &Path) -> io::Result<(File, Metadata)> {
    let denied = io::ErrorKind::PermissionDenied;
    let relative = file.strip_prefix(root).map_err(|_| denied)?;
    if !root.is_absolute()
        || relative.components().any(
            |c| !matches!(c, Component::Normal(name) if !name.as_encoded_bytes().starts_with(b".")),
        )
    {
        return Err(denied.into());
    }
    let flags = OFlags::RDONLY | OFlags::NOFOLLOW | OFlags::CLOEXEC | OFlags::NONBLOCK;
    let mut parent = open("/", flags | OFlags::DIRECTORY, Mode::empty())?;
    for part in file.parent().ok_or(denied)?.components().skip(1) {
        let Component::Normal(part) = part else {
            return Err(denied.into());
        };
        parent = openat(parent, part, flags | OFlags::DIRECTORY, Mode::empty())?;
    }
    let leaf = file.file_name().ok_or(denied)?;
    let status = statat(&parent, leaf, AtFlags::SYMLINK_NOFOLLOW)?;
    if FileType::from_raw_mode(status.st_mode) != FileType::RegularFile || status.st_nlink != 1 {
        return Err(denied.into());
    }
    let file = File::from(openat(
        &parent,
        leaf,
        flags | OFlags::NOCTTY,
        Mode::empty(),
    )?);
    let meta = file.metadata()?;
    if !meta.is_file() || meta.nlink() != 1 {
        return Err(denied.into());
    }
    Ok((file, meta))
}

// Match the Flutter application's still-image envelope. The decoder checks
// structure, checksums and pixel data. Never send metadata or file bytes.
fn thumbnail(bytes: &[u8]) -> Option<Value> {
    if bytes.len() as u64 > MAX_BYTES {
        return None;
    }
    let mut chunks = bytes.strip_prefix(b"\x89PNG\r\n\x1a\n")?;
    for _ in 0..4096 {
        let len = u32::from_be_bytes(chunks.get(..4)?.try_into().ok()?) as usize;
        let kind = chunks.get(4..8)?;
        chunks = chunks.get(len.checked_add(12)?..)?;
        match kind {
            b"acTL" | b"fcTL" | b"fdAT" => return None,
            b"IEND" if len == 0 && chunks.is_empty() => break,
            b"IEND" => return None,
            _ if chunks.is_empty() => return None,
            _ => (),
        }
    }
    if !chunks.is_empty() {
        return None;
    }
    let mut options = png::DecodeOptions::default();
    options.set_ignore_iccp_chunk(true);
    options.set_ignore_text_chunk(true);
    options.set_ignore_checksums(false);
    options.set_skip_ancillary_crc_failures(false);
    let mut decoder = png::Decoder::new_with_options(Cursor::new(bytes), options);
    decoder.set_limits(png::Limits {
        bytes: 4 * 1024 * 1024,
    });
    decoder.set_transformations(png::Transformations::normalize_to_color8());
    let info = decoder.read_header_info().ok()?;
    let (w, h) = (info.width, info.height);
    if w.max(h) > 8192 || !(1..=MAX_PIXELS).contains(&w.checked_mul(h)?) {
        return None;
    }
    let mut reader = decoder.read_info().ok()?;
    let size = reader.output_buffer_size()?;
    if size > MAX_PIXELS as usize * 4 {
        return None;
    }
    let mut pixels = vec![0; size];
    let output = reader.next_frame(&mut pixels).ok()?;
    reader.finish().ok()?;
    if output.bit_depth != png::BitDepth::Eight || (output.width, output.height) != (w, h) {
        return None;
    }
    let scale = w.max(h).max(MAX_SIDE);
    let width = (w * MAX_SIDE / scale).max(1);
    let height = (h * MAX_SIDE / scale).max(1);
    let channels = output.color_type.samples();
    // RawImage expects premultiplied RGBA. Limit output to 768 KiB base64.
    let mut rgba = Vec::with_capacity((width * height * 4) as usize);
    for y in 0..height {
        for x in 0..width {
            let offset = (y * h / height * w + x * w / width) as usize * channels;
            let (r, g, b, a) = match *pixels.get(offset..offset + channels)? {
                [gray] => (gray, gray, gray, 255),
                [gray, a] => (gray, gray, gray, a),
                [r, g, b] => (r, g, b, 255),
                [r, g, b, a] => (r, g, b, a),
                _ => return None,
            };
            let premultiply = |c: u8| ((c as u16 * a as u16 + 127) / 255) as u8;
            rgba.extend([premultiply(r), premultiply(g), premultiply(b), a]);
        }
    }
    Some(json!({"width":width, "height":height, "rgba":STANDARD.encode(rgba)}))
}

#[cfg(test)]
mod tests;
