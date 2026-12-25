//! Deterministic proposals and Python source. No installation, imports or file writes.
#![forbid(unsafe_code)]

pub mod routes;
pub mod stubs;
pub mod suggest;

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
mod page;
pub use page::{attach_page, plan, Component, Intent, Proposal, Target, Workspace};
mod change_route;
mod target;
pub use change_route::change_route;

mod connect;
pub use connect::connect;

mod manage;
pub use manage::{duplicate_page, remove_page};
