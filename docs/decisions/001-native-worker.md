# ADR 001 · Keep live Python calls inside a native worker

Use a native launcher and a Rust extension in the project interpreter.
The launcher can inspect Python without loading it. A live tool uses the
project interpreter and imports the selected module deliberately. In-process
calls keep native extensions and arbitrary objects in their home interpreter.

A Python console script would pay interpreter startup on every static
operation. Embedding another interpreter would complicate environment
selection. A proxy and per-request IPC would add serialization to tiny calls.

Costs include two artifacts, wheel size, version coordination and worker
shutdown behavior. Measure these under HOPE 321. Reject a mismatched
worker before importing a target. Keep worker startup separate from user
stdout so scripts can pipe a result without removing a banner.
