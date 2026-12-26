//! Resolve local links against source paths before rewriting for file:// use.
use super::{escape, project, url, Files, Page};
use pulldown_cmark::{html, Event, Options, Parser, Tag, TagEnd};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    path::Path,
};

pub(super) struct Links<'a> {
    root: Option<&'a Path>,
    routes: BTreeMap<&'a str, &'a str>,
    anchors: BTreeSet<(String, String)>,
    fragments: Vec<((String, String), String)>,
}

fn local(source: &str, path: &str) -> Option<String> {
    let mut parts: Vec<_> = source.split('/').collect();
    parts.pop();
    if path.starts_with('/') {
        parts.clear();
    }
    for segment in path.split('/') {
        match segment {
            "" | "." => {}
            ".." => {
                parts.pop()?;
            }
            _ => parts.push(segment),
        }
    }
    Some(parts.join("/").replace("%20", " "))
}

impl<'a> Links<'a> {
    pub(super) fn new(root: Option<&'a Path>, routes: BTreeMap<&'a str, &'a str>) -> Self {
        Self {
            root,
            routes,
            anchors: BTreeSet::new(),
            fragments: vec![],
        }
    }

    pub(super) fn validate(self) -> Result<(), String> {
        for (key, location) in self.fragments {
            if !self.anchors.contains(&key) {
                return Err(format!(
                    "{location}: missing heading #{} in {}",
                    key.1, key.0
                ));
            }
        }
        Ok(())
    }

    fn rewrite(
        &mut self,
        page: &Page,
        prefix: &str,
        location: &str,
        raw: &str,
        image: bool,
        files: &mut Files,
    ) -> Result<String, String> {
        let invalid = || {
            format!("{location}: unsafe or unsupported link. Use a local page, local image or HTTPS link.")
        };
        let raw = raw.trim();
        if raw.starts_with("//") || raw.contains('\\') || raw.chars().any(char::is_control) {
            return Err(invalid());
        }
        if raw.contains(':') {
            if !image
                && ["https://", "http://", "mailto:"]
                    .iter()
                    .any(|scheme| raw.to_ascii_lowercase().starts_with(scheme))
            {
                return Ok(raw.to_owned());
            }
            return Err(invalid());
        }
        let (path, anchor) = raw.split_once('#').unwrap_or((raw, ""));
        let path = if path.is_empty() {
            page.source.clone()
        } else {
            local(&page.source, path).ok_or_else(invalid)?
        };
        if !image {
            if let Some(&target) = self.routes.get(path.as_str()) {
                let mut href = format!("{prefix}{}", url(target));
                if !anchor.is_empty() {
                    self.fragments
                        .push(((target.to_owned(), anchor.to_owned()), location.to_owned()));
                    href.push('#');
                    href.push_str(anchor);
                }
                return Ok(href);
            }
        }
        let missing = || {
            format!("{location}: broken local link to {path:?}. Include the guide or a local raster image.")
        };
        if !matches!(
            Path::new(&path).extension().and_then(|s| s.to_str()),
            Some("png" | "jpg" | "jpeg" | "gif" | "webp")
        ) || !anchor.is_empty()
            || !project::safe_path(&path)
        {
            return Err(missing());
        }
        let output = format!("_hug/assets/{path}");
        if !files.contains_key(&output) {
            let bytes = match self.root {
                Some(root) => {
                    if !project::present(root, &path)? || !root.join(&path).is_file() {
                        return Err(missing());
                    }
                    fs::read(root.join(&path)).map_err(|_| missing())?
                }
                None => super::manual::asset(&path).ok_or_else(missing)?.to_vec(),
            };
            files.insert(output.clone(), bytes);
        }
        Ok(format!("{prefix}{}", url(&output)))
    }

    pub(super) fn render(
        &mut self,
        page: &Page,
        prefix: &str,
        files: &mut Files,
    ) -> Result<(String, String), String> {
        let mut events = vec![];
        let mut text = String::new();
        let mut heading = None;
        let mut heading_text = String::new();
        for (mut event, range) in Parser::new_ext(
            &page.markdown,
            Options::ENABLE_TABLES | Options::ENABLE_STRIKETHROUGH,
        )
        .into_offset_iter()
        {
            match &mut event {
                Event::Html(raw) | Event::InlineHtml(raw) => event = Event::Text(raw.clone()),
                Event::Start(Tag::Heading { .. }) => {
                    heading = Some(events.len());
                    heading_text.clear();
                }
                Event::End(TagEnd::Heading(_)) => {
                    let base = heading_text
                        .to_lowercase()
                        .chars()
                        .filter(|c| c.is_alphanumeric() || "-_ ".contains(*c))
                        .collect::<String>()
                        .replace(' ', "-");
                    let mut id = base.clone();
                    let mut n = 0;
                    while !self.anchors.insert((page.output.clone(), id.clone())) {
                        n += 1;
                        id = format!("{base}-{n}");
                    }
                    if let Some(Event::Start(Tag::Heading { id: anchor, .. })) =
                        heading.take().and_then(|i| events.get_mut(i))
                    {
                        *anchor = Some(id.into());
                    }
                }
                Event::Start(tag @ (Tag::Link { .. } | Tag::Image { .. })) => {
                    let image = matches!(tag, Tag::Image { .. });
                    let (Tag::Image { dest_url, .. } | Tag::Link { dest_url, .. }) = tag else {
                        unreachable!()
                    };
                    let line = 1 + page.markdown[..range.start].matches('\n').count();
                    let location = format!("{}:{line}", page.source);
                    *dest_url = self
                        .rewrite(page, prefix, &location, dest_url, image, files)?
                        .into();
                }
                Event::Text(value) | Event::Code(value) => {
                    if heading.is_some() {
                        heading_text.push_str(value);
                    }
                    text.push_str(value);
                    text.push(' ');
                }
                _ => {}
            }
            events.push(event);
        }
        let mut output = String::new();
        if !page.reference.is_empty() || !page.markdown.trim_start().starts_with("# ") {
            output = format!("<h1>{}</h1>", escape(&page.title));
        }
        html::push_html(&mut output, events.into_iter());
        Ok((
            output,
            text.split_whitespace().collect::<Vec<_>>().join(" "),
        ))
    }
}
