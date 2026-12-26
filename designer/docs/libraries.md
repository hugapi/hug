# Inspect a Python library

Start in a scratch directory with matching protocol 28 builds of hug and
hug studio. Use a local module, an installed package in the selected Python
environment or a module from the standard library.

| Explore | Desktop | Browser |
| --- | --- | --- |
| A function | `hug design calendar.isleap` | `hug design --web calendar.isleap` |
| A module | `hug design colorsys` | `hug design --web colorsys` |
| A local library | `hug design --library legacy` | `hug design --web --library legacy` |

The ordinary project editor takes precedence when a local target also
resolves as an editable function. Use `hug design --library legacy.total`
to inspect the callable instead. To select a particular directory, pass
`--library-root DIRECTORY` at launch. Review the selected root in the
terminal before opening the editor.

Search this module by name, signature or documentation. Choose a function
to see its public inputs and defining module. For a re-export, check both
the name you selected and the implementation origin. Open a submodule to
read its contents. Use the parent action on desktop or a breadcrumb in
the browser to move back up. Refresh after another editor changes source.

Try `calendar.isleap` and inspect the evidence for an integer year.
A declared annotation, a type stub, a literal default and a suggestion
can disagree. A suggestion explains why a type might fit. It grants no
access and changes no application rules. Compiled functions such as
`math.sqrt` may have no readable signature. Without a matching stub,
studio labels the member unverified.

Browsing reads source and stubs without importing the selected package.
Studio cannot discover every dynamically generated or registered callable
this way. A library session cannot edit a dependency or select a different
search root from the browser. Review code and imports before any trusted
run. A module import alone can start work or change data.
