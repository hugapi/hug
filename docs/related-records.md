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
`"project": related[session.project].record.title` for the title.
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
