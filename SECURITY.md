# Security policy

Hug 3 is pre-release software for trusted local development. Keep sensitive
inputs and production workloads out of this checkout. Static discovery
parses source. Executing a function imports the selected file and its
dependencies with your user privileges. It does not provide a sandbox.

Use the [Tidelift security contact](https://tidelift.com/security) from
the Hug project for private vulnerability reports. Do not include secrets,
credentials or customer data in public issues.

Keep the [Unix proxy trial](docs/proxy.md) on loopback. Its worker trusts
the proxy and its operating-system account. Use a dedicated hostname,
trusted socket directory and explicit proxy access policy. Application
authors remain responsible for permissions on every operation and for
what they write to logs. Never expose the development server as an upstream.
