//! Deterministic proposals and Python source. No installation, imports or file writes.
#![forbid(unsafe_code)]

mod copy_component;
mod images;
mod links;
pub use copy_component::copy_component;
pub use images::{asset_mounts, asset_prefixes};
pub use links::{review_section_media, set_image, set_link};
mod move_component;
mod placement_key;
mod repair_section;
mod repeat;
mod row_edit;
pub use hug_source::RowEdit;
pub use row_edit::set_row_edit;
pub mod routes;
mod section;
mod section_text;
pub use repair_section::repair_form_section;
pub use section_text::{parameterize_section, set_section_text};
mod site;
pub use hug_render::Site;
pub use move_component::move_component;
pub use placement_key::set_component_key;
pub use repeat::insert_repeated_component;
pub use section::{
    insert_form_section, insert_section, insert_section_with_args, insert_table_section,
    set_form_section_argument, set_section_argument, set_table_section_argument,
};
pub use site::{existing_site, inspect_site, set_site, site_for_repair, site_routes, SiteRoute};
pub mod stubs;
pub mod suggest;
mod table_options;
pub use table_options::set_table_options;

/// The first generator accepts a portable subset of public Python names.
fn identifier(name: &str) -> bool {
    name.as_bytes().first().is_some_and(u8::is_ascii_alphabetic)
        && name.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
        && !matches!(
            name,
            "False"
                | "None"
                | "True"
                | "and"
                | "as"
                | "assert"
                | "async"
                | "await"
                | "break"
                | "class"
                | "continue"
                | "def"
                | "del"
                | "elif"
                | "else"
                | "except"
                | "finally"
                | "for"
                | "from"
                | "global"
                | "if"
                | "import"
                | "in"
                | "is"
                | "lambda"
                | "nonlocal"
                | "not"
                | "or"
                | "pass"
                | "raise"
                | "return"
                | "try"
                | "while"
                | "with"
                | "yield"
        )
}

fn quoted(value: &str) -> String {
    serde_json::to_string(value).expect("strings serialize to quoted literals")
}

mod entry;
mod library_origin;
mod origin;
mod page;
pub use library_origin::check_library_import;
pub use page::{
    attach_page, attach_with_actor, check_library_binding, check_library_inputs, insert_component,
    insert_inspected_library, insert_library, plan, plan_inspected_library, plan_library,
    plan_with_actor, Component, Intent, LibraryForm, Proposal, Target, Workspace,
};
mod change_route;
mod target;
pub use change_route::change_route;
pub use target::actor_candidate;

mod connect;
pub use connect::{connect, connect_with_actor, set_table_events};

mod manage;
pub use manage::{duplicate_page, page_references, remove_page, rename_page, PageReference};

mod reconcile;
pub use reconcile::{reconcile, Impact, ImpactKind, Report};

mod propose;
pub use propose::{propose, Batch};

mod repair;
pub use repair::{repair_field, repair_fields, FieldRepair};

mod hints;
pub use hints::{connection_hints, ConnectionHint};

mod remove;
pub use remove::remove_component;

mod actors;
pub use actors::actor_candidates;

mod form_success;
pub use form_success::{set_form_success, set_success_destination};

mod extract_section;
pub use extract_section::extract_section;

mod table_filters;
pub use table_filters::set_table_filters;
