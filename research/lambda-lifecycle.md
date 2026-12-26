# Direct Lambda invocation and lifecycle evidence

## Why this path

The first private deployment is one on-demand Lambda event function.
The Python handler fits the [managed runtime ZIP model](https://docs.aws.amazon.com/lambda/latest/dg/python-package.html).
The [synchronous Invoke API](https://docs.aws.amazon.com/lambda/latest/api/API_Invoke.html)
supports a local UI without an HTTP publication decision. A dedicated web
server, always-running compute instance or workflow engine would add
infrastructure to the single-call trial.

The SDK creates no stack, staging bucket or persistent local deployment
database. An authorized reviewer can recover the deployed version map
from another machine using the same function name and AWS identity.
For managed fleets, [CloudFormation](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-lambda-function.html)
offers stack ownership, and [AWS SAM](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/sam-resource-function.html)
can expand event sources and deployment preferences into stack resources.
Those remain candidates for multi-resource applications. This trial uses
direct Lambda APIs to keep a small ZIP upload, explicit role and one
alias individually inspectable. It requires operators to serialize writes.

## IAM checklist

Use a dedicated sandbox, a trusted profile and stable short-lived session.
The [AWS service authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awslambda.html)
lists resource types and condition keys. Restrict the following permissions
to the designated function, qualified versions and alias where supported.
Keep developer invocation distinct from deployment administration.

| Action | Permissions and behavior |
| --- | --- |
| Offline plan or build | No AWS SDK or identity required. |
| Identity | [STS GetCallerIdentity](https://docs.aws.amazon.com/STS/latest/APIReference/API_GetCallerIdentity.html) confirms the account before Lambda requests. |
| Describe and invoke | `lambda:GetAlias` on `:live` and `lambda:InvokeFunction` on the designated `:live` alias and authorized numbered version. A developer who can describe via Invoke can also submit. |
| Review and status | Lambda actions GetFunctionConfiguration, ListTags, ListFunctionUrlConfigs, ListEventSourceMappings, ListAliases, ListVersionsByFunction and GetPolicy. ListEventSourceMappings requires a resource wildcard even though the call filters by the selected function ARN. |
| Create | Lambda CreateFunction, [TagResource](https://docs.aws.amazon.com/lambda/latest/dg/configuration-tags.html), PublishVersion and CreateAlias, plus [iam:PassRole](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_use_passrole.html) scoped to the exact existing role and Lambda service. The role trusts Lambda. |
| Code update | Lambda UpdateFunctionCode, PublishVersion and UpdateAlias, plus review access. |
| Rollback | Lambda UpdateAlias and review access. |
| Remove | Lambda DeleteFunction and review access. |

These are the actions used by the SDK trial. Verify actual policy effects,
permission boundaries, organization controls and existing IAM grants in
the chosen account. A tag marks management intent. It cannot authenticate
an operator or stop a different AWS administrator. Never share the trial
role with unrelated applications. Use zero application permissions for
the greeting unless explicitly testing additional services.

## Decision and failure boundaries

- Offline packages include the complete selected source file and any
  requested dependencies. The [package evidence](lambda-package.md)
  covers the compatibility screen and emulator.
- An online plan includes the caller ARN, account, profile, region, name,
  role, runtime options, hashes, inventory and observed version and alias
  revisions. Applying a reviewed SHA-256 rebuilds the package and rechecks
  the plan. A new caller session ARN can require fresh approval. This digest
  detects change. It confers no IAM permission. In CI pass a separately
  reviewed digest to the same command in the same environment. Never
  automatically approve the command's own freshly printed output.
- An existing function must carry the exact ownership tag, supported
  runtime settings and matching operation description. Unrecognized
  aliases, traffic splitting, resource policies, URLs, detected event
  mappings, environment variables, layers and VPC attachments are refused.
  This checks a subset of possible AWS state. Other principals, trust
  policy changes, external triggers, runtime patches, account defaults,
  log retention and billing remain separate review items.
- [Code updates](https://docs.aws.amazon.com/lambda/latest/api/API_UpdateFunctionCode.html)
  use the observed revision. [Publication](https://docs.aws.amazon.com/lambda/latest/api/API_PublishVersion.html)
  matches the current revision and reviewed package SHA-256. The SDK waits
  for availability before moving [the alias](https://docs.aws.amazon.com/lambda/latest/api/API_UpdateAlias.html)
  with its revision. A first alias is created only after a published
  version is active. The alias description remembers the previous version.
  Repeated rollback toggles between the last two selections.
- An interrupted update can leave different code at `$LATEST` or a
  published version without an alias. Recheck status before replanning.
  Existing clients must target `live`. A matching published version can
  be reused. New code and alias changes are separate operations. There
  is no distributed lock. In particular [DeleteFunction](https://docs.aws.amazon.com/lambda/latest/api/API_DeleteFunction.html)
  has no revision precondition and removes all versions and aliases.
  Avoid concurrent deployment administration, including external operators.
  Inspect failed or pending states through AWS before manual cleanup.
- Explicit SDK [configuration](https://docs.aws.amazon.com/botocore/latest/reference/config.html)
  sets a five-second connection timeout, 30-second read timeout and one
  total attempt for Lambda API requests. Waiters poll read-only status
  up to 45 times per stage. Identity provider timing is separate. Losing
  the connection does not cancel execution. A Lambda function error,
  malformed reply, transport failure or server error can leave effects
  unknown. No local fallback or automatic replay occurs. Application-level
  validation and failure envelopes remain distinct from AWS transport
  failures. This is no exactly-once guarantee.

## Version selection after the trial

Discovery uses `:live` and records the positive integer returned in the
[ExecutedVersion header](https://docs.aws.amazon.com/lambda/latest/api/API_Invoke.html).
Each subsequent submission checks [GetAlias](https://docs.aws.amazon.com/lambda/latest/api/API_GetAlias.html)
for the same number and refuses weighted routing. Invocation specifies
that number, so a concurrent alias move cannot redirect the submission.
A different reply version leaves the outcome unknown. A move after the
preflight can still allow the previous version to execute. Alias changes
are not revocation. Remove old IAM grants explicitly. Avoid deleting and
recreating the same function name while clients are connected, since
version numbers can be reused across separate functions.

This client change followed the live trial. Only SDK model fixtures have
checked the new call sequence and the extra IAM requirements. The earlier
alias-only invocation path does not establish AWS verification of pinning.

## Cost and size

The prototype fixes memory at 256 MiB and timeout at ten seconds.
At the [AWS Lambda pricing example](https://aws.amazon.com/lambda/pricing/)
of USD 0.20 per million requests and USD 0.0000166667 per GB-second,
100 requests with ten billed seconds each would be about USD 0.00419
before separate costs or discounts. This arithmetic is neither an account
quote nor a spending cap. Initialization, region, duration, service calls,
data transfer, storage, logging, retention and taxes can affect charges.
A contract description also counts as a request. Hug sets no log retention.
Do not print sensitive data. [AWS quotas](https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html)
include 50 MB ZIP for direct upload and 250 MB expanded. Hug limits
requests and responses to 64 KiB. Published versions consume code storage.

## Offline verification · 26 December 2026

```sh
python -IB -m unittest discover -s tests -p test_aws.py -v
```

The [lifecycle tests](../tests/test_aws.py) use synthetic identity,
botocore model validation and Stubber fixtures with network disabled.
CPython 3.12, boto3 and botocore 1.45.8 and awscrt 0.38.3 were used for
the SDK-enabled checks. Fifteen tests passed, including a simulated
read timeout at the SDK HTTP send boundary. Exactly one Lambda request
was attempted despite an environment retry setting of six. Coverage includes create, unchanged deploy,
replacement, rollback, removal, unpublished alias recovery, drift, denial,
account mismatch, guarded updates and lost replies. No AWS account was
used by this test suite. Package execution and any separately authorized
AWS trials require their own evidence.

The beta's [staging command](../tools/beta/stage.py) optionally accepts
`--aws-sdk WHEELHOUSE`. The [launcher](../tools/beta/launcher.py) still
requires the original four-wheel receipt. Only an exact additional
eight-wheel SDK manifest is accepted. An isolated installation of the
previous core and Studio pair verified the SDK extension, dependency
checks and return to an SDK-free slot. Six malformed receipts were
rejected in the development check.
