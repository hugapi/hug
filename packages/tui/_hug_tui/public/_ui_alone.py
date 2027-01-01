"""Pages without hug-dev. There is a terminal, and no route to register them for."""


def ui(*args, **settings):
    raise ImportError(
        "hug.ui() for a function needs hug-dev. Install it with: pip install "
        '"hug[dev]". In a terminal use hug.ui.page or hug.tui.form.',
        name="_hug_dev",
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
