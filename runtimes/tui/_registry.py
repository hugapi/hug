"""Component-only registration. No project discovery or automatic routes."""


def ui(*args, **kwargs):
    raise TypeError(
        "Use ui.page for terminal components or install full hug for project registration."
    )


def _register(kind, path, *, component):
    if kind != "page" or not path.startswith("/"):
        raise ValueError("Use a fixed /page path.")
    factory, _ = component

    def decorate(view):
        if hasattr(view, "__hug_state__"):
            raise ValueError("Use one state factory per view.")
        view.__hug_state__ = factory
        return view

    return decorate
