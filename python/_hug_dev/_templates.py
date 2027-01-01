"""Optional trusted application templates. No template names from requests."""

from pathlib import Path

from ._projection import compile_result


class _TemplateDependencyError(ValueError):
    """The optional template engine could not be imported."""


def renderer(module, name, function, annotation, await_result):
    try:
        from jinja2 import BaseLoader, Environment, StrictUndefined, TemplateNotFound
    except ImportError:
        raise _TemplateDependencyError(
            "Install the hug[templates] extra to render templates."
        ) from None
    import inspect

    root = Path(module).parent / "templates"

    class LocalTemplates(BaseLoader):
        def get_source(self, environment, template):
            path = root
            if root.is_symlink():
                raise TemplateNotFound(template)
            for part in template.split("/"):
                if not part or part.startswith(".") or "\\" in part or ":" in part:
                    raise TemplateNotFound(template)
                path = path / part
                if path.is_symlink():
                    raise TemplateNotFound(template)
            if not path.is_file():
                raise TemplateNotFound(template)
            return path.read_text(encoding="utf-8"), str(path), None

    env = Environment(
        loader=LocalTemplates(),
        undefined=StrictUndefined,
        autoescape=True,
        cache_size=0,
    )
    project = compile_result(annotation)

    def render(**kwargs):
        data = function(**kwargs)
        if inspect.isawaitable(data):
            data = await_result(data)
        if type(data) is not dict:
            raise ValueError("A template page must return a dictionary")
        return env.get_template(name).render(project(data))

    return render
