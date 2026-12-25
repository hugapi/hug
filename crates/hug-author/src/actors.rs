//! Source-only chooser for identity providers in one module.
use crate::target::{Index, Role};
use hug_source::Symbol;
use std::{collections::BTreeMap, path::Path};

pub(super) fn looks_like_actor(symbol: &Symbol) -> bool {
    crate::identifier(&symbol.name)
        && symbol.fields.len() == 1
        && symbol.fields[0].name == "request"
        && !symbol.is_async
}

/// Return public provider names and one-based definition lines from this
/// buffer. The path labels the source only. No files are read. Review each
/// provider before use. A matching signature cannot establish trust.
pub fn actor_candidates(path: &Path, source: &str) -> Result<BTreeMap<String, usize>, String> {
    let mut symbols = hug_source::symbols_from_text(path, source).map_err(|_| {
        "Check the module syntax and public declarations before selecting a provider."
    })?;
    symbols.retain(looks_like_actor);
    if symbols.is_empty() {
        return Ok(BTreeMap::new());
    }
    let index = Index::read(source)
        .map_err(|_| "Review the module's registrations before selecting a provider.")?;
    Ok(symbols
        .into_iter()
        .filter(|s| index.validate(source, s, Role::Provider).is_ok())
        .map(|s| (s.name, s.line))
        .collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn chooser_agrees_with_individual_checks_and_preserves_definition_lines() {
        let path = Path::new("unsaved.py");
        let source = r#"import hug
raise RuntimeError("must not run")
def identify(request) -> str: return "first"
def staff(request) -> str: return "second"
def _private(request) -> str: return "hidden"
def stale(request) -> str: return "old"
if flag: stale = alternate
def registered(request) -> str: return "command"
saved = hug.cli()(function=registered)
def stream(request) -> str: yield "member"
async def background(request) -> str: return "later"
def ordinary(value: int): pass
"#;
        let batch = actor_candidates(path, source).unwrap();
        assert_eq!(
            batch,
            BTreeMap::from([("identify".into(), 3), ("staff".into(), 4)])
        );
        let singles = hug_source::symbols_from_text(path, source)
            .unwrap()
            .into_iter()
            .filter(|symbol| crate::actor_candidate(source, symbol))
            .map(|s| (s.name, s.line))
            .collect::<BTreeMap<_, _>>();
        assert_eq!(batch, singles);
    }

    #[test]
    fn conflicting_definitions_return_no_partial_list_or_source_text() {
        let source = "def private_canary(request) -> str: pass\n".repeat(2);
        let err = actor_candidates(Path::new("auth.py"), &source).unwrap_err();
        assert!(!err.contains("private_canary"));
    }
}
