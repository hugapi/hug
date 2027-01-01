"""Explicit searchable record IDs. Discovery never opens a collection."""

from dataclasses import dataclass, field

from hug._errors import InputError

from ._record import _read
from ._sensitive import _hide_default


@dataclass(frozen=True, slots=True, eq=False)
class Reference:
    """Use Annotated[int, hug.Reference(projects, label="title")] for a saved ID.

    Set owner to the collection field that must match the trusted _actor.
    Omitting owner deliberately shares this lookup with all form users.
    Set archived to a boolean field to retire choices without erasing history.
    Direct Python calls bypass interface checks. Use resolve() there.
    """

    collection: object = field(repr=False)
    label: str = field(kw_only=True)
    owner: str | None = field(default=None, kw_only=True)
    archived: str | None = field(default=None, kw_only=True)

    def __post_init__(self):
        from .store import _Collection

        kinds = [_Collection]
        try:
            from ._linked import Collection
        except ImportError:  # Shared documents are part of hug-dev.
            pass
        else:
            kinds.append(Collection)
        if not isinstance(self.collection, tuple(kinds)):
            raise TypeError("Reference requires a hug.store collection.")
        fields = self.collection._fields
        if (
            type(self.label) is not str
            or self.label.startswith("_")
            or _hide_default(self.label)
            or fields.get(self.label) is not str
            or self.label in self.collection._optional
        ):
            raise ValueError("Choose a public, non-null text field for the label.")
        if self.owner is not None and (
            type(self.owner) is not str or fields.get(self.owner) not in (str, int)
        ):
            raise ValueError("Choose a text or integer field for the record owner.")

        if self.archived is not None and (
            type(self.archived) is not str
            or fields.get(self.archived) is not bool
            or self.archived in self.collection._optional
        ):
            raise ValueError("Choose a non-null boolean field for archived.")

    def _scope(self, actor):
        active = {} if self.archived is None else {self.archived: False}
        if self.owner is None:
            return active
        if type(actor) is not self.collection._fields[self.owner]:
            raise PermissionError
        return {**active, self.owner: actor}

    def resolve(self, identifier: int, *, actor=None):
        """Read a current snapshot. Missing and out-of-scope IDs look identical."""
        from .store import Conflict

        where = self._scope(actor)
        if type(identifier) is not int or not 0 < identifier < 2**63:
            raise Conflict
        item = self.collection.get(identifier)
        if any(
            _read(item.record, k, "record reference") != v for k, v in where.items()
        ):
            raise Conflict
        return item

    def validate(self, name, identifier, actor):
        from .store import Conflict

        try:
            self.resolve(identifier, actor=actor)
        except Conflict:
            raise InputError(
                name, "Choose an available record and try again."
            ) from None
        return identifier

    def search(self, query="", *, actor=None, cursor=None):
        """Return only the explicitly selected public label and stable ID."""
        if type(query) is not str or len(query) > 100 or not query.isprintable():
            raise ValueError("Use up to 100 printable characters.")
        return self.collection.snapshots(
            cursor, 20, where=self._scope(actor), contains={self.label: query}
        ).map(
            lambda item: {
                "id": str(item.id),
                "label": _read(item.record, self.label, "record reference")[:256],
            }
        )


class InputFields(list):
    """Keep collection access out of serializable field descriptions."""

    def __init__(self, fields, references, record_checks=()):
        super().__init__(fields)
        self.references = references
        self.record_checks = record_checks
