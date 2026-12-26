# Deploy one private Lambda function

**Experimental.** Building and reviewing a ZIP offline need no credentials.
A live plan reads the selected AWS account. Applying it changes infrastructure.
Invoking code can cost money and can have application effects. Use a disposable
development account with explicit permission. See the [verification
record](research/lambda-lifecycle.md) for the scope of the SDK checks.

## Offline first

Put this in `file.py` in a fresh directory on Linux x86-64 with the compatible
Hug wheel installed. Keep only code you intend to send in this source file.

```python
def greeting(name: str):
    return f"Hello {name}"
```

```sh
hug inspect greeting
hug run greeting Timothy
hug deploy greeting --aws
hug deploy greeting --aws --build greeting.zip
python -Im zipfile -l greeting.zip
```

The third command shows the **offline** plan. It makes no account request.
The fourth creates a new file and refuses to overwrite it. Use an unused
filename for each build. The ZIP contains the whole selected Python file,
the operation description, a fixed Lambda entry point, Hug runtime files
and any explicitly included files. Keep the ZIP private. Inspect the file
list and contents, including dependencies, for secrets and private data.
A source file can contain credentials even when its filename looks safe.

For a local helper, add `--module words.py` to each deployment command.
For trusted compatible dependencies, repeat `--wheel PATH` for **each**
wheel and its dependencies. The packager does not resolve dependencies,
install from the network or transfer an environment. See the
[packaging checks](research/lambda-package.md). Keep SQLite data local.
Lambda temporary storage cannot provide durable shared persistence.

## Choose the destination

Use the AWS-enabled beta or a compatible environment with `boto3[crt]`
installed. Use a trusted named AWS profile with short-lived credentials,
including a configured role or IAM Identity Center session. A profile can
run local credential helpers. Sign in separately if needed. Keep secrets
out of project files, shell arguments and output.

The next commands use Bash. Substitute your authorized account, profile,
region, unused function name and existing role ARN. Define these values
once for the exercise. The default function name is `hug-greeting`.

```bash
destination=(--aws --account 123456789012 --profile sandbox --region us-west-2 --function hug-greeting)
role=arn:aws:iam::123456789012:role/hug-greeting-trial
```

Hug checks the account with [STS GetCallerIdentity](https://docs.aws.amazon.com/STS/latest/APIReference/API_GetCallerIdentity.html).
The prototype supports commercial AWS regions known to the local SDK.
It uses the existing role in this account, without modifying IAM. Review
its [Lambda trust and permissions](https://docs.aws.amazon.com/lambda/latest/dg/lambda-intro-execution-role.html)
before approval. A pure greeting needs no application service permissions.
Use a dedicated least-privilege role. Any AWS service permissions on that
role are available to the deployed application and its dependencies.

## Review, deploy and interact

With permission for account reads, run these separately.

```bash
hug status greeting "${destination[@]}"
hug deploy greeting "${destination[@]}" --role "$role" --plan
```

Check the caller, account, region, name, action, role, runtime, code hash,
inventory, existing versions and target. Compare the artifact SHA-256 with
the offline plan. Online deployment rebuilds from the current source.
An existing unrelated name is refused. Use a new name if necessary.
Keep the same module and wheel selections throughout.

Only after approval, copy the 64-character `approval` value from this
specific plan into the following command in place of `REVIEWED_DIGEST`.

```bash
hug deploy greeting "${destination[@]}" --role "$role" --approve REVIEWED_DIGEST
hug status greeting "${destination[@]}"
```

This creates or updates one on-demand Python 3.12 x86-64 ZIP function,
publishes a numbered version and directs the `live` alias to it. Memory
is 256 MiB and timeout is 10 seconds. Hug grants no new invocation rights.
**Existing IAM permissions still apply**. It creates no API Gateway,
Function URL, event source, database or networking stack. Private
invocation limits inbound access. The code can still make outbound calls.

With separate authorization to invoke, try one command at a time.

```bash
hug inspect greeting "${destination[@]}"
hug run greeting Timothy "${destination[@]}"
hug ui greeting "${destination[@]}"
hug web greeting "${destination[@]}"
```

The desktop and browser stay local. The client discovers through `live`
and reads the [executed version](https://docs.aws.amazon.com/lambda/latest/api/API_Invoke.html).
Before submitting, it checks [GetAlias](https://docs.aws.amazon.com/lambda/latest/api/API_GetAlias.html)
and calls that exact numbered version. Allow `lambda:GetAlias` for `live`
and `lambda:InvokeFunction` on `live` and the intended numbered version.
Revisit numbered permissions after an update. Moving an alias does not
revoke direct IAM access to the old version. This pinning change followed
the cloud trial and has only been tested with SDK fixtures.

A remote description request also
invokes Lambda and can incur charges. See [execution](EXECUTION.md) for
the contract check, source-free mode and renderer limits. AWS developer
credentials stay on the client host. Never put them in an end-user app.

## Change, recover and remove

1. Plan the same deployment again to check for `unchanged`. A different
   ZIP hash can also mean that the framework or a dependency changed.
2. Change the greeting. Run the deployment plan again, inspect the changes
   and use a **new** approved digest. Reopen clients after changes.
3. Try the following plans individually. Applying either requires repeating
   that command with `--approve REVIEWED_DIGEST` for its own reviewed plan.

```bash
hug rollback greeting "${destination[@]}"
hug undeploy greeting "${destination[@]}"
```

Rollback switches the alias back to its previous published version. It
leaves `$LATEST`, files and persistent data unchanged. Restore matching
local source before trying the old contract. Removal permanently deletes
the function, its alias and **every version**. The existing execution
role, logs and application data remain. Check `hug status` for a null
state after removal. Inspect and clean up any separately provisioned
resources under their own authorization.

If the response is lost, **check state before retrying**. A write may
have succeeded. For an interrupted deployment, inspect status, check
the current and published hashes and review a fresh plan. An already
published version with matching bytes can be selected without another
upload. For failed or pending functions or unexpected settings, check
the AWS console before making another change. Serialize deployments.
AWS offers revision guards on code and alias updates, while deletion
has no equivalent guard. See the [limits and IAM checklist](research/lambda-lifecycle.md).
