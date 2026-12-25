# Explain a reusable display section

Describe where a [section](sections.md) belongs and what someone should
supply when placing it. Keep the guidance in the helper's docstring.

```python
import hug


def pickup(*, location: str):
    """Show the pickup point.

    Designer: Place below a reservation confirmation.
    Designer.location: Enter the public name of the pickup desk.
    """
    return hug.column(hug.heading("Pickup", level=2), hug.text(location))


@hug.page("/")
def home():
    return hug.column(hug.heading("Reservations"), pickup(location="East desk"))
```

The page displays **East desk**. The two help lines stay out of the
rendered page, the inert preview and the serialized section catalog.
**Public docstrings can appear in generated documentation.** Keep all
notes non-sensitive, including lines the editor ignores.

## Read the hints

An integration such as hug designer can use
`section.designer_help()` and `section.parameter_help("location")` on a
[section catalog](sections.md#inspect-without-executing-python) entry.
These Rust methods return borrowed text or `None`. Display it as plain
text. No helper runs during inspection.

- Use exactly `Designer: ` or `Designer.location: `, replacing `location`
  with a declared public [display argument](section-arguments.md).
  The names are case-sensitive. Indent with spaces.
- Write one plain line per hint, up to 240 Unicode characters. Avoid
  markup, control characters and tabs. Ordinary punctuation such as
  `field_name` or a single asterisk for a required field is fine.
  A following line never extends a hint.
- A duplicate key suppresses that hint. The ordinary docstring summary
  never fills in a missing hint.
