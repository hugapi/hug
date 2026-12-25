//! Static, file://-friendly documentation shell. Guides and references
//! share the generator's sanitized HTML and one site-relative search index.

use super::escape;

pub(super) const CSS: &str = include_str!("theme.css");
pub(super) const JS: &str = include_str!("search.js");

pub(super) fn page(project: &str, title: &str, prefix: &str, nav: &str, content: &str) -> String {
    let project = escape(project);
    let title = escape(title);
    let prefix = escape(prefix);
    // Both Markdown and the generated reference emit bare pre tags. At
    // this point all user-authored HTML is escaped, including literal tags.
    let content = content.replace(
        "<pre>",
        r#"<pre tabindex="0" role="group" aria-label="Code example">"#,
    );
    format!(
        r##"<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · {project}</title>
<link rel="stylesheet" href="{prefix}_hug/theme.css">
<script defer src="{prefix}_hug/index.js"></script>
<script defer src="{prefix}_hug/search.js"></script>
</head>
<body>
<a class="skip" href="#hug-content">Skip to content</a>
<header class="mast">
  <div class="wrap">
    <a class="project" href="{prefix}index.html">
      <svg aria-hidden="true" viewBox="0 0 48 42" width="42" height="38" fill="none">
        <circle cx="10" cy="12" r="9" fill="#13665b"/><circle cx="38" cy="12" r="9" fill="#13665b"/>
        <circle cx="10" cy="12" r="5" fill="#cef1de"/><circle cx="38" cy="12" r="5" fill="#cef1de"/>
        <path fill="#5ba999" d="M7 23C7 10 14 4 24 4s17 6 17 19v9H7z"/>
        <circle cx="16" cy="16" r="1.7" fill="#102f33"/><circle cx="32" cy="16" r="1.7" fill="#102f33"/>
        <ellipse cx="24" cy="19" rx="4" ry="5" fill="#102f33"/>
        <path d="M24 29Q15 23 4 23v13q11 0 20 5 9-5 20-5V23q-11 0-20 6Z" fill="#eea047"/>
        <path d="M24 29v12" stroke="#a55528" stroke-width="2"/>
      </svg>
      <span>{project}</span>
    </a>
    <div id="hug-search" role="search" data-prefix="{prefix}" hidden>
      <label for="hug-query">
        <svg aria-hidden="true" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2">
          <circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/>
        </svg>
        <input id="hug-query" type="search" placeholder="Search docs" aria-label="Search docs" autocomplete="off" aria-controls="hug-matches" aria-keyshortcuts="/">
        <kbd aria-hidden="true">/</kbd>
      </label>
      <div class="matches" hidden>
        <p role="status"></p>
        <ul id="hug-matches"></ul>
      </div>
    </div>
  </div>
</header>
<div class="wrap layout">
  <details class="contents" open>
    <summary>Contents</summary>
    <nav aria-label="Documentation">{nav}</nav>
  </details>
  <main id="hug-content" tabindex="-1">{content}</main>
</div>
</body>
</html>
"##
    )
}
