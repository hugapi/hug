//! Pin the inputs shipped to users. Never glob a contributor's working tree.
//! The installed-wheel test compares the entire output with `hug docs .`.
use super::{project, Files};
use std::path::Path;

macro_rules! sources {
    ($($path:literal),+ $(,)?) => {
        &[$(($path, include_str!(concat!("../../../../", $path)))),+]
    };
}

const MODULES: &[(&str, &str)] = sources![
    "examples/shipping/file.py",
    "examples/six_interfaces/app.py",
    "examples/express/file.py",
    "examples/timer/timer.py",
    "python/_hug_dev/docs.py",
];

const GUIDES: &[(&str, &str)] = sources![
    "docs/1.-first-steps.md",
    "docs/2.-message-board.md",
    "docs/accessibility.md",
    "docs/actions.md",
    "docs/adapt.md",
    "docs/alpha.md",
    "docs/application-authoring.md",
    "docs/application-openapi.md",
    "docs/application-sharing.md",
    "docs/asgi.md",
    "docs/async-workflows.md",
    "docs/author-suggestions.md",
    "docs/authored-app.md",
    "docs/authoring.md",
    "docs/browser-launch.md",
    "docs/change-review.md",
    "docs/commands.md",
    "docs/compatibility-report.md",
    "docs/connection-hints.md",
    "docs/connections.md",
    "docs/copy-component.md",
    "docs/deadlines.md",
    "docs/decisions/001-native-worker.md",
    "docs/designer.md",
    "docs/display-refresh.md",
    "docs/drain.md",
    "docs/editor.md",
    "docs/enums.md",
    "docs/example-authoring.md",
    "docs/explore-python.md",
    "docs/explorer-results.md",
    "docs/extensions.md",
    "docs/extract-section.md",
    "docs/file-input.md",
    "docs/first-class.md",
    "docs/first-minutes.md",
    "docs/fixtures.md",
    "docs/form-sections.md",
    "docs/form-success.md",
    "docs/guarded-layouts.md",
    "docs/guarded-readers.md",
    "docs/hope-reconciliation.md",
    "docs/hope-verification.md",
    "docs/http-inputs.md",
    "docs/http-quickstart.md",
    "docs/http-responses.md",
    "docs/http-uploads.md",
    "docs/input-errors.md",
    "docs/insert.md",
    "docs/installation.md",
    "docs/installed-aliases.md",
    "docs/invariants.md",
    "docs/level-zero.md",
    "docs/library-api.md",
    "docs/library-inspection.md",
    "docs/lifespan.md",
    "docs/linked-journal.md",
    "docs/managed-effects.md",
    "docs/managed.md",
    "docs/mcp-apps.md",
    "docs/mcp.md",
    "docs/movement.md",
    "docs/named-commands.md",
    "docs/nullable.md",
    "docs/objects.md",
    "docs/offline-trial.md",
    "docs/origins.md",
    "docs/output-formats.md",
    "docs/page-management.md",
    "docs/page-preview.md",
    "docs/placement-key.md",
    "docs/portable-persistence.md",
    "docs/presentation.md",
    "docs/product-compatibility.md",
    "docs/profile.md",
    "docs/project-discovery.md",
    "docs/proposals.md",
    "docs/providers.md",
    "docs/proxy.md",
    "docs/pydantic.md",
    "docs/real-applications.md",
    "docs/reconcile.md",
    "docs/records.md",
    "docs/reference-apps.md",
    "docs/related-records.md",
    "docs/remove.md",
    "docs/repair-batch.md",
    "docs/repair.md",
    "docs/repeated-forms.md",
    "docs/route-changes.md",
    "docs/routes.md",
    "docs/runtime-diff.md",
    "docs/save-example.md",
    "docs/scoped-readers.md",
    "docs/section-arguments.md",
    "docs/section-help.md",
    "docs/section-insertion.md",
    "docs/section-text.md",
    "docs/sections.md",
    "docs/shared-core.md",
    "docs/shared-repair.md",
    "docs/shipping-journey.md",
    "docs/shipping-site.md",
    "docs/signature-composition.md",
    "docs/signature-evolution.md",
    "docs/site-authoring.md",
    "docs/six-interfaces.md",
    "docs/standalone-runtimes.md",
    "docs/static-sites.md",
    "docs/stdlib-eligibility.md",
    "docs/stdlib-inputs.md",
    "docs/stdlib-measurement.md",
    "docs/streams.md",
    "docs/string-lists.md",
    "docs/stub-roundtrip.md",
    "docs/stubs.md",
    "docs/studio-compatibility.md",
    "docs/studio-trial.md",
    "docs/table-checks.md",
    "docs/table-filters.md",
    "docs/table-options.md",
    "docs/telemetry.md",
    "docs/temporal.md",
    "docs/terminal-acceptance.md",
    "docs/terminal-composition.md",
    "docs/terminal-explorer.md",
    "docs/terminal.md",
    "docs/troubleshooting.md",
    "docs/type-evidence.md",
    "docs/type-intelligence.md",
    "docs/type-stubs.md",
    "docs/typed-dict-inputs.md",
    "docs/ui-composition.md",
    "docs/unique-apps.md",
    "docs/unique.md",
    "docs/use.md",
    "docs/workshop-backup.md",
    "docs/workshop-progression.md",
    "docs/workshop-team.md",
];

// Only the manual may resolve these files without a project root.
pub(super) fn asset(path: &str) -> Option<&'static [u8]> {
    match path {
        "artwork/hug-3/banner.png" => Some(include_bytes!("../../../../artwork/hug-3/banner.png")),
        "artwork/hug-3/logo.png" => Some(include_bytes!("../../../../artwork/hug-3/logo.png")),
        "artwork/hug-3/icon.png" => Some(include_bytes!("../../../../artwork/hug-3/icon.png")),
        _ => None,
    }
}

pub(crate) fn build() -> Result<Files, String> {
    let mut pages = vec![project::home(include_str!("../../../../README.md").into())];
    for &(path, text) in GUIDES {
        let groups = path.rsplit_once('/').unwrap().0.split('/').skip(1);
        let groups = std::iter::once("Guides".into())
            .chain(groups.map(project::label))
            .collect();
        pages.push(project::guide(path, text.into(), groups));
    }
    for &(path, text) in MODULES {
        for symbol in hug_source::symbols_from_text(Path::new(path), text)? {
            pages.push(project::reference(Path::new(""), symbol)?);
        }
    }
    // No project root means a missing asset can never fall back to local files.
    super::render(None, "hug 3.0", pages)
}

#[test]
fn shipped_manual_resolves_every_internal_link() {
    // Check the actual embedded inputs in a normal workspace test, before
    // relying on the slower source archive and installed-wheel comparisons.
    build().expect("the embedded manual must build offline");
}
