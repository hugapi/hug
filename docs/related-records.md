# Read related titles for one page

In the [team workshop](workshop-team.md), each session stores a project ID.
Five sessions might involve just two projects. Fetch the titles together
after selecting the sessions visible on this page.

```python
def recent(
    cursor=None,
    limit=5,
    *,
    show: Literal["Everyone", "Started by me"] = "Everyone",
    _actor,
):
    where = {"started_by": _actor} if show == "Started by me" else {}
    page = sessions.snapshots(cursor, limit, where=where)
    related = projects.get_many(item.record.project for item in page.items)
    return page.map(lambda item: _row(item, related))
```

In `_row(item, related)`, use
`project=related[session.project].record.title` for the title.
The page keeps its existing cursor. Repeated sessions stay in their original
order and use the same title for a given project. For five sessions, the
installed SQLite test measured one project payload query versus five
individual lookups. The query for sessions is separate.

## Scope each read

The team example deliberately shares all projects. In an app with private
projects, first restrict the sessions in the reader. Also filter related
projects using the trusted identity and your own ownership field.

```python
related = projects.get_many(
    (item.record.project for item in page.items),
    where={"_owner": _actor},
)
```

A form's choice filter does not apply to direct storage reads. Omitting
`where` leaves the lookup unrestricted within the collection. If any ID
is missing, deleted, belongs to another collection or falls outside the
filter, the whole read raises `hug.store.Conflict`. Show a generic
refresh or access message. Never retry without the filter.

- Supply at most 100 positive integer IDs, counting repeats. Empty input
  returns an empty dictionary. Each distinct ID appears once in first
  request order. A value has `.record`, `.id` and `.revision` just like
  `get`.
- Each call reads a fresh snapshot unless it joins an explicit transaction.
  Separate session and project reads can see intervening commits. The
  mapping is local to this read. Discard it on refresh or identity change.
- A correction still needs the observed revision and a new authorization
  check. Reading a title grants no permission to edit the project.

## Display selected fields from a snapshot

A simple correction table often needs a few stored fields plus the revision
the person actually saw. Use `item.row` inside `Page.map` to keep the same
cursor and copy only those fields. For the practice journal, a reader can
format the local time while keeping the stored timestamp intact.

```python
def recent(cursor=None, limit=5):
    page = sessions.snapshots(cursor, limit)
    return page.map(
        lambda item: item.row(
            "activity", "minutes", "note",
            with_revision=True,
            time=item.record.recorded.astimezone().strftime("%b %d %H:%M"),
        )
    )
```

Each name selects one declared field. Keyword arguments supply the actual
values for computed columns. For example, the team workshop can use the
already authorized project lookup above and choose its status label in
ordinary Python.

```python
def _local_time(value):
    return value.astimezone().strftime("%b %d %H:%M %Z") if value else "—"


def _row(item, related):
    session = item.record
    return item.row(
        "task",
        "started_by",
        "edited_by",
        "note",
        with_revision=True,
        project=related[session.project].record.title,
        status="Done" if session.completed else "Running",
        started=_local_time(session.started),
        completed=_local_time(session.completed),
    )
```

- `with_revision=True` adds `entry` and `revision`. Both stay out by default.
  If the record itself declares fields with those names you can select them
  directly with the flag off. A column may appear only once.
- Supply at least one field or computed value. Choose public, nonsensitive
  identifiers. Private names, credential-like names and unknown stored
  fields are rejected. A new field on the dataclass stays out until selected.
- Values must be plain text, signed 64-bit integers, finite floats, booleans
  or `None`. Format times or select a specific related value yourself.
  The projection never invokes a callable or fetches another record.
  Any expressions you supply as arguments run in Python before the call.
- A fresh dictionary is returned. A column label cannot establish that its
  contents are safe. Review computed values for disclosure, restrict the
  read to the viewer, and check access and revision again on each edit.
