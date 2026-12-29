import argparse
from pathlib import Path

import graphql as g
import uvicorn

from hug import extensions
from hug.asgi import Application

from . import schema
from .server import Endpoint


def main(args, *, mode="graphql"):
    """Run hug graphql TARGET, schema TARGET, or diff BASE.graphql TARGET.
    Enable hug-graphql in [tool.hug.extensions].enabled. Use --preview,
    inspect TARGET or check TARGET for import-free declarations. Use
    --explicit for decorators only. --ide and --introspection are opt-in.
    Mount beside REST with hug serve --interface graphql FILE.py.
    """
    parser = argparse.ArgumentParser(prog=f"hug {mode}", description=main.__doc__)
    parser.add_argument("words", nargs="*")
    parser.add_argument("--explicit", action="store_true")
    parser.add_argument("--ide", action="store_true")
    parser.add_argument("--introspection", action="store_true")
    parser.add_argument("--port", type=int, default=8000)
    options = parser.parse_args(args)
    words = options.words
    if words and words[0] in ("schema", "diff"):
        mode = words.pop(0)
    if mode == "diff":
        if not words:
            parser.error("Provide a previous SDL file")
        try:
            old = g.build_schema(Path(words.pop(0)).read_text())
            g.assert_valid_schema(old)
        except (TypeError, g.GraphQLError) as error:
            raise ValueError(f"Invalid baseline schema: {error}") from None
    if len(words) > 1:
        parser.error("Select one file or project")
    target = Path(words[0] if words else ".")
    modules = []
    prefixes = []
    for path, parts, load in extensions.application_sources(target):
        modules.append(load())
        prefixes.append("".join(p + "_" for p in parts))
    try:
        built = schema(*modules, explicit=options.explicit, prefixes=prefixes)
    except (TypeError, g.GraphQLError) as error:
        raise ValueError(f"Check your public GraphQL declarations: {error}") from None
    if mode == "schema":
        print(g.print_schema(g.lexicographic_sort_schema(built)))
        return
    if mode == "diff":
        breaking = g.find_breaking_changes(old, built)
        for change in [*breaking, *g.find_dangerous_changes(old, built)]:
            print(change.type.name, change.description)
        for name, obj in built.type_map.items():
            previous = old.get_type(name)
            if g.is_object_type(obj) and g.is_object_type(previous):
                for field, declaration in obj.fields.items():
                    prior = previous.fields.get(field)
                    if (
                        prior
                        and declaration.deprecation_reason != prior.deprecation_reason
                    ):
                        state = (
                            "DEPRECATED"
                            if declaration.deprecation_reason is not None
                            else "DEPRECATION_REMOVED"
                        )
                        print(state, f"{name}.{field}")
        if g.print_schema(g.lexicographic_sort_schema(old)) != g.print_schema(
            g.lexicographic_sort_schema(built)
        ):
            print("Schema changed")
        return int(bool(breaking))
    endpoint = Endpoint(built, ide=options.ide, introspection=options.introspection)
    app = Application(
        extensions.http_application(target, modules),
        host=f"127.0.0.1:{options.port}",
        protocols={"/graphql": endpoint},
    )
    uvicorn.run(app, host="127.0.0.1", port=options.port, access_log=False)
