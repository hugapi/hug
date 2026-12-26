# Rehearse one scheduled workshop reminder

From this directory with the compatible Linux x86-64 Hug wheel installed,
run each command separately.

```sh
hug run checklist Saw
python -IB rehearse.py
```

The entire application is [file.py](file.py). Its reminder is printed.
The CLI also shows `null` for the implicit Python return value.
The [offline rehearsal](rehearse.py)
builds a fresh Lambda ZIP from this trusted file. Each simulated delivery
runs its packaged Python handler and Rust extension in a fresh process.
No AWS credentials, network calls, timers, IAM changes or external services
are involved. This exercises handler behavior locally. It does not test
AWS delivery or timing.

Think of a weekday inventory reminder scheduled for 09:00 in the
workshop's local time. The output shows a **target fragment** for an
[EventBridge Scheduler Lambda target](https://docs.aws.amazon.com/scheduler/latest/UserGuide/managing-targets-templated.html).
Its [Input](https://docs.aws.amazon.com/scheduler/latest/APIReference/API_Target.html)
is a JSON string encoding the fixed operation request. It contains only
fictional data. The ARN is illustrative. There is no execution role or
complete schedule in this example.

- The rehearsal gets the operation ID from simulated version 7 and pins
  the target ARN to that same numbered version. Moving an alias changes
  neither. Regenerate and review both the input and target after updates.
  The ID checks compatibility. It grants no permission.
- Delivery prints one reminder. A duplicate prints it again. An unknown
  station produces a field error. Sending version 7's input to version 8
  is refused. Neither failure prints a reminder.
- [Scheduler invokes Lambda asynchronously](https://docs.aws.amazon.com/lambda/latest/dg/with-eventbridge-scheduler.html).
  The rehearsal displays replies that a real schedule would not read.
  A returned Hug error is an ordinary Lambda return, so it does not
  trigger an automatic Lambda failure retry. Application outcomes need
  separate monitoring. Capturing printed output in AWS also requires
  logging permissions.
- Before any real deployment, review a dedicated Scheduler role limited
  to invoking the selected version. Separately review Scheduler delivery
  failures and [Lambda asynchronous retries](https://docs.aws.amazon.com/lambda/latest/dg/invocation-async-error-handling.html),
  dead-letter destinations, alerting and cleanup. Duplicate delivery is
  possible. A fixed input cannot distinguish two intended occurrences.
  Consequential work needs an occurrence-specific key and a durable
  idempotency design. Never rely on schedule order or exactly-once effects.
