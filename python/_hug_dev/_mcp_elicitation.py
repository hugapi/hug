"""Build form schemas and validate replies before exposing user choices."""

from dataclasses import dataclass, is_dataclass
from enum import Enum
from typing import Annotated, Generic, Literal, TypeVar, get_args, get_origin

from pydantic import AfterValidator, BaseModel, Field, TypeAdapter, create_model
from typing_extensions import is_typeddict

T = TypeVar("T")


@dataclass(frozen=True)
class AcceptedElicitation(Generic[T]):
    data: T
    action: Literal["accept"] = "accept"


def _choices(spec, multiple):
    if get_origin(spec) is Literal:
        values = list(get_args(spec))
    elif isinstance(spec, type) and issubclass(spec, Enum):
        values = [member.value for member in spec]
    elif isinstance(spec, (list, dict)):
        values = list(spec)
    else:
        raise TypeError("Expected string choices, Literal or an enum")
    if not values or not all(isinstance(value, str) for value in values):
        raise ValueError("Choices must be nonempty and contain only strings")
    if len(set(values)) != len(values):
        raise ValueError("Duplicate choices are ambiguous")
    if isinstance(spec, dict):
        options = []
        for value, label in spec.items():
            if (
                not isinstance(label, dict)
                or set(label) != {"title"}
                or not isinstance(label["title"], str)
            ):
                raise ValueError("Each choice requires a string title")
            options.append({"const": value, "title": label["title"]})
        schema = {"anyOf" if multiple else "oneOf": options}
    else:
        schema = {"type": "string", "enum": values}

    def decode(value):
        if value not in values:
            raise ValueError("Invalid choice")
        return (
            spec(value) if isinstance(spec, type) and issubclass(spec, Enum) else value
        )

    if multiple:
        return list[str], {"items": schema}, lambda items: [decode(v) for v in items]
    return str, schema, decode


def _structured_form(spec):
    """Inline enum references and represent optional fields by omission."""
    adapter = TypeAdapter(spec)
    schema = adapter.json_schema()
    definitions = schema.pop("$defs", {})
    if schema.get("type") != "object" or "properties" not in schema:
        raise TypeError("Expected a flat form")

    def inline_enum(prop):
        if "$ref" not in prop:
            return
        ref = prop.pop("$ref")
        definition = definitions.get(ref.removeprefix("#/$defs/"), {})
        if (
            not ref.startswith("#/$defs/")
            or "enum" not in definition
            or definition.get("type") != "string"
        ):
            raise TypeError("Expected a string enum, not a nested form")
        prop.update(type="string", enum=definition["enum"])
        if "title" in definition:
            prop.setdefault("title", definition["title"])

    for name, prop in schema["properties"].items():
        if "anyOf" in prop:
            variants = prop.pop("anyOf")
            if (
                name in schema.get("required", [])
                or len(variants) != 2
                or {"type": "null"} not in variants
            ):
                raise TypeError(
                    "Only optional form fields may include the union type 'null'"
                )
            prop.update(next(v for v in variants if v != {"type": "null"}))
            if prop.get("default") is None:
                prop.pop("default", None)
        inline_enum(prop)
        if prop.get("type") == "array":
            item = prop.get("items", {})
            inline_enum(item)
            if item.get("writeOnly") or item.get("format") == "password":
                raise TypeError("Forms cannot ask for secrets")
        if prop.get("type") not in {"integer", "number", "string", "boolean"} and not (
            prop.get("type") == "array"
            and prop.get("items", {}).get("type") == "string"
        ):
            raise TypeError("Expected a primitive field or a list of strings")
        if prop.get("writeOnly") or prop.get("format") == "password":
            raise TypeError("Forms cannot ask for secrets")
    return schema, adapter.validate_python


class _FormError(TypeError):
    """Public form configuration errors. Never include application data."""


def form(spec, title, description):
    """Return the flat SDK form and a decoder for accept replies."""
    if spec is None:
        raise _FormError("Elicitation requires a response_type. Use str for text.")
    if (
        is_typeddict(spec)
        or is_dataclass(spec)
        or isinstance(spec, type)
        and issubclass(spec, BaseModel)
    ):
        if title is not None or description is not None:
            raise _FormError(
                "Set titles and descriptions on the individual fields. Use response_title and response_description only for a single value."
            )
        return _structured_form(spec)

    if spec in (str, int, bool, float, list[str]):
        field_type, extra, decode = spec, {}, None
    elif get_origin(spec) is list and get_args(spec):
        field_type, extra, decode = _choices(get_args(spec)[0], True)
    elif (
        isinstance(spec, list) and len(spec) == 1 and isinstance(spec[0], (list, dict))
    ):
        field_type, extra, decode = _choices(spec[0], True)
    else:
        field_type, extra, decode = _choices(spec, False)
    field = Field(title=title, description=description, json_schema_extra=extra)
    if decode is not None:
        field_type = Annotated[field_type, AfterValidator(decode)]
    model = create_model("Response", value=(field_type, field))

    def validate(content):
        return model.model_validate(content).value

    schema = model.model_json_schema()
    # A generated wrapper is not a user-facing form name. Titled choices
    # already carry their own labels unless the caller supplied a group title.
    schema.pop("title", None)
    if title is None and ("oneOf" in extra or "items" in extra):
        schema["properties"]["value"].pop("title", None)
    return schema, validate
