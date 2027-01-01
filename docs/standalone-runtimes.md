# Shipping one interface

An application installs the core and only the parts that it uses:

| You ship | Install | Guide |
| --- | --- | --- |
| A command | `hug[cli]` | [Commands](shared-core.md) |
| An API | `hug[http]` | [Offer functions over HTTP](shared-core.md#offer-functions-over-http) |
| Tools for AI clients | `hug[mcp]` | [Offer functions as tools](shared-core.md#offer-functions-as-tools-to-ai-clients) |
| A form or page in a terminal | `hug[tui]` | [Show functions in a terminal](shared-core.md#show-functions-in-a-terminal) |
| Records in SQLite | `hug[storage]` | [Keep records](shared-core.md#keep-records) |
| Anything else | `hug[dev]` | Everything, with the `hug` tool and the native server |

The packages `hug_core`, `hug_http`, `hug_mcp` and `hug_tui` of earlier builds are
gone. Code always says `import hug`. The comparison of those
builds stays as a record in `research/standalone-runtimes.md`.
