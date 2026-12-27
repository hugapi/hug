//! Application-wide presentation for composed pages. Never infer navigation.
use crate::Escape;
use serde::{Deserialize, Serialize};
use std::{collections::BTreeSet, fmt::Write};

#[derive(Clone, Debug, Default, Deserialize, Serialize, PartialEq, Eq)]
#[serde(default, deny_unknown_fields)]
pub struct Site {
    pub navigation: Vec<(String, String)>,
    pub accent: Option<String>,
    pub font: Option<String>,
    pub spacing: Option<String>,
}

/// Shared, validated CSS. A request cannot supply arbitrary style text.
#[derive(Clone)]
pub struct PreparedSite {
    pub(crate) css: String,
    pub(crate) site: Site,
}

impl Site {
    pub fn prepare(self) -> Result<PreparedSite, String> {
        self.validate()?;
        Ok(PreparedSite {
            css: self.styles(),
            site: self,
        })
    }

    pub fn validate(&self) -> Result<(), String> {
        let mut paths = BTreeSet::new();
        let mut labels = BTreeSet::new();
        for (label, path) in &self.navigation {
            // HTML collapses ordinary spaces. Compare labels as displayed.
            let words = label.split_whitespace().collect::<Vec<_>>();
            if !crate::settings::printable(label)
                || !label
                    .chars()
                    .any(|ch| !ch.is_whitespace() && ch.escape_debug().count() == 1)
                || !labels.insert(words)
                || !paths.insert(path)
            {
                return Err("Use distinct, nonempty navigation labels and destinations.".into());
            }
            if !path.starts_with('/')
                || path.contains("//")
                || path.split('/').any(|part| matches!(part, "." | ".."))
                || !path
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"_./-".contains(&b))
            {
                return Err("Choose a local page path such as /archive for each link.".into());
            }
        }
        if let Some(color) = &self.accent {
            let rgb = color
                .strip_prefix('#')
                .filter(|s| s.len() == 6 && s.bytes().all(|b| b.is_ascii_hexdigit()))
                .and_then(|s| u32::from_str_radix(s, 16).ok())
                .ok_or("Use a six-digit accent such as #225e98.")?;
            // Text on the result surface and paper, white button text, focus
            // on the error panel. Never round a failing contrast ratio up.
            let ink = luminance(rgb);
            if [0xffffff, 0xe9f3fd, 0xeaf1f7]
                .iter()
                .any(|&bg| contrast(ink, luminance(bg)) < 4.5)
                || contrast(ink, luminance(0xfff3f1)) < 3.0
            {
                return Err(
                    "Choose a darker accent for readable links and buttons. Try #225e98.".into(),
                );
            }
        }
        if !matches!(
            self.font.as_deref(),
            None | Some("system" | "serif" | "serif-headings" | "mono")
        ) {
            return Err("Choose system, serif, serif-headings or mono for the site font.".into());
        }
        if !matches!(
            self.spacing.as_deref(),
            None | Some("compact" | "comfortable" | "spacious")
        ) {
            return Err("Choose compact, comfortable or spacious spacing.".into());
        }
        Ok(())
    }

    pub(crate) fn styles(&self) -> String {
        let mut css = String::new();
        if let Some(color) = &self.accent {
            write!(css, ".hug.composed{{--hug-accent:{color}}}").unwrap();
        }
        css.push_str(match self.font.as_deref() {
            Some("serif") => ".hug.composed{--hug-font:ui-serif,Georgia,serif}",
            Some("serif-headings") => {
                ".hug.composed :is(h1,h2,h3,h4,h5,h6){font-family:ui-serif,Georgia,serif}"
            }
            Some("mono") => ".hug.composed{--hug-font:ui-monospace,monospace}",
            _ => "",
        });
        css.push_str(match self.spacing.as_deref() {
            Some("compact") => ".hug.composed{--hug-space:clamp(.875rem,3vw,1.5rem)}.composed :is(.row,.column){gap:1rem}",
            Some("spacious") => ".hug.composed{--hug-space:clamp(1rem,6vw,3.5rem)}.composed :is(.row,.column){gap:2rem}",
            _ => "",
        });
        if !self.navigation.is_empty() {
            css.push_str(".hug .site-links{padding-bottom:1rem;margin-bottom:1.5rem;border-bottom:1px solid #d2e1ef;align-items:baseline;gap:.25rem 1.25rem}.hug .site-links :first-child{margin-right:0}.hug .site-links span{font-weight:625;color:var(--hug-accent);padding-block:.65rem}.hug .site-links [aria-current]{font-weight:750;text-decoration:underline;text-underline-offset:.35em}");
        }
        css
    }

    pub(crate) fn links(&self, current: &str, inert: bool) -> String {
        if self.navigation.is_empty() {
            return String::new();
        }
        let mut html = String::from(r#"<nav class="site-links" aria-label="Main">"#);
        for (label, path) in &self.navigation {
            let active = if current == path {
                r#" aria-current="page""#
            } else {
                ""
            };
            if inert {
                write!(html, "<span{active}>{}</span>", Escape(label)).unwrap();
            } else {
                write!(
                    html,
                    r#"<a href="{}"{active}>{}</a>"#,
                    Escape(path),
                    Escape(label)
                )
                .unwrap();
            }
        }
        html.push_str("</nav>");
        html
    }
}

fn luminance(rgb: u32) -> f64 {
    let linear = |v: u32| {
        let s = f64::from(v & 255) / 255.;
        if s <= 0.04045 {
            s / 12.92
        } else {
            ((s + 0.055) / 1.055).powf(2.4)
        }
    };
    0.2126 * linear(rgb >> 16) + 0.7152 * linear(rgb >> 8) + 0.0722 * linear(rgb)
}

fn contrast(a: f64, b: f64) -> f64 {
    (a.max(b) + 0.05) / (a.min(b) + 0.05)
}
