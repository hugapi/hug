"""A custom element of a page. Its host binds it, and metadata runs nothing."""

from dataclasses import dataclass

TARGETS = {
    "web",
    "flutter",
    "android",
    "ios",
    "linux",
    "windows",
    "macos",
    "tui",
    "cli",
    "asgi",
    "mcp",
}


@dataclass(frozen=True)
class Extension:
    name: str
    targets: tuple[str, ...]
    schema: dict[str, str]
    fallback: str
    trust: str = "application"
    version: int = 1
    change: dict[str, str] | None = None

    def __post_init__(self):
        if (
            self.version != 1
            or self.trust != "application"
            or not self.name
            or not self.targets
            or set(self.targets) - TARGETS
            or not self.fallback
        ):
            raise ValueError(
                "Declare target, fallback and application trust at version 1"
            )
        if (set(self.schema.values()) | set((self.change or {}).values())) - {
            "str",
            "int",
            "bool",
            "float",
        }:
            raise ValueError("Use scalar inputs")

    def render(self, target, props, *, bindings, allowed):
        if self.schema != {k: type(v).__name__ for k, v in props.items()}:
            raise ValueError(f"Invalid public fields for {self.name}")
        key = (self.name, target)
        if target not in self.targets or key not in bindings or key not in allowed:
            if target in {"asgi", "mcp"}:
                raise PermissionError("Capability disabled")
            return self.fallback
        return bindings[key](**props)

    def widget(self, **props):
        """Describe a custom element without loading the host implementation."""
        try:
            from .surface import node
        except ModuleNotFoundError:
            raise NotImplementedError(
                "Use ui.custom in the terminal. Web elements need hug-dev."
            ) from None

        if "-" not in self.name:
            raise ValueError("Choose a custom element name")
        self.render("web", props, bindings={}, allowed=set())
        return node(
            "extension",
            tag=self.name,
            props=props,
            schema=self.schema,
            trust=self.trust,
            targets=list(self.targets),
            fallback=self.fallback,
        )
