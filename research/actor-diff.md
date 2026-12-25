# Reviewing actor declarations offline

An application can replace an account check with a connection provider
without changing the number of providers. The [installed
regression](../tests/test_actor_diff.py) replaces a denying actor provider
with a resource provider on `GET /items`. The count stays at one while the
same request changes from 403 to 200. Strict comparison reports
`actor_removed` and exits 1.

## Evidence captured

Each version 1 runtime binding now includes a boolean `actor` beside
`providers`. It records whether that particular registration supplies a
provider for the reserved actor parameter. A private parameter with a default
and no provider does not count. A mixed registration can have two providers
and one actor binding.

The exporter uses the registry after checking the handler's signature. It
does not invoke providers or handlers. Importing the application still runs
module code, so export each trusted revision separately. The actor field
contains no private parameter names, provider identifiers, bodies, defaults,
request data or runtime identity.

```sh
# Run each export from the corresponding revision.
hug inspect --runtime app.py --json > before.json
hug inspect --runtime app.py --json > after.json
hug diff --strict --json before.json after.json
```

## Reading the comparison

| Evidence for a matching registration | Result requiring review |
| --- | --- |
| Same count, actor binding added or removed | `actor_added` or `actor_removed` |
| Count changed | `providers_added` or `providers_removed`. The message also describes the actor change. |
| Same positive count, same declaration | `providers_unknown`. Check behavior in the application. |
| Legacy positive count without an actor field | The declaration is unknown. Re-export the original revision. Strict review also flags removal of such a registration. |

An older snapshot reporting zero providers unambiguously has no provider
binding. An explicit null, a non-boolean declaration or an actor with zero
providers is invalid and exits 2. Source-only comparison is unchanged.

Changing one actor provider to another can still produce identical snapshots.
The [expense example](../tests/test_review_diff.py) exercises that case.
Providers may return an identity without enforcing a permission, and a
handler can enforce access without a provider. Check the actual refusal
and success paths on each revision. Snapshot evidence cannot prove that
access, account scoping or write authorization stayed equivalent.
