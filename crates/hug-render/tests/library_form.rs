#![cfg(feature = "preview")]

use hug_render::preview::page;
use hug_source::pages_from_text;
use std::path::Path;

#[test]
fn binding_preview_marks_its_inputs_as_declarations_not_a_live_signature() {
    let source = "import hug
from absent_package import price
estimate = hug.library.bind(price, weight=float)
@hug.page('/')
def home(): return hug.form(estimate)
";
    let preview = |text| page(&pages_from_text(Path::new("app.py"), text).unwrap()[0]);
    let html = preview(source);
    assert!(html.contains("Declared inputs for <code>absent_package.price</code>"));
    assert!(html.contains("Check the installed signature before running."));
    assert!(html.contains("<li>Weight</li>"));
    assert!(!html.contains("<form") && !html.contains("<input") && !html.contains("<script"));
    let ordinary = preview(&source.replace(
        "estimate = hug.library.bind(price, weight=float)",
        "def estimate(weight: float): pass",
    ));
    assert!(!ordinary.contains("Declared inputs"));
}
