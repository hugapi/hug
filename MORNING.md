# Try one function in two places

Start a fresh shell with `~/Projects/hug-beta/start`. Type `hug-execution`
to see this page again. `hug-morning` opens the earlier workshop. These
five experiments work offline. Use the same beta launcher in both terminals.

## 1. Read the whole app

```bash
cd "$HUG_BETA_HOME/projects/execution/greeting"
cat file.py
hug run greeting Timothy
```

```python
def greeting(name: str):
    return f"Hello {name}"
```

## 2. Give a worker the shipping function

In that first terminal, compare the local price with the next experiment.
Leave the last command running. The directory is private to your OS user.

```bash
cd ../shipping
cat file.py
hug run quote_shipping 10 --international
hug serve quote_shipping --socket quote.sock
```

## 3. Change clients while the worker stays put

Start the beta in a second terminal. Compare both results with **45.0**.
The execution line identifies the worker. Inspect its source digest and
try a named example. The example submits a real request.

```bash
cd "$HUG_BETA_HOME/projects/execution/shipping"
hug inspect quote_shipping --on quote.sock
hug run quote_shipping 10 --international --on quote.sock
hug test quote_shipping --example International --on quote.sock
```

Run these individually. Close each window or stop its server with Ctrl+C
before continuing. Try a negative weight, then 10 with International checked.

```bash
hug ui quote_shipping --on quote.sock
hug web quote_shipping --on quote.sock
hug web --flutter quote_shipping --on quote.sock
```

Omit `--on quote.sock` to execute locally. Destination choices last one command.

## 4. Leave the implementation behind

```bash
cd ../client
hug ui quote_shipping --remote-only --on ../shipping/quote.sock
```

This directory starts empty. You explicitly trust the worker's description
and skip the local source comparison. Stop the worker with Ctrl+C in the
first terminal and submit again. Expect failure. Check state before
retrying any write. Restart the worker and reopen the form to reconnect.

## 5. Inspect a Lambda package without an account

```bash
cd ../scheduled
python -IB rehearse.py
cd ../greeting
hug deploy greeting --aws --build greeting.zip
python -Im zipfile -l greeting.zip
hug execution
```

The reminder simulates delivery. No timer is installed. Use a fresh ZIP
name each time. The whole selected source file ships. Review every file.

## When you have separate AWS approval

Read `cat ../DEPLOYMENT.md` from greeting for exact Bash configuration,
IAM checks and cleanup. Define the destination array and role there first.
The plan reads your account. Only run approved steps individually.

```bash
hug deploy greeting "${destination[@]}" --role "$role" --plan
hug deploy greeting "${destination[@]}" --role "$role" --approve REVIEWED_DIGEST
hug inspect greeting "${destination[@]}"
hug ui greeting "${destination[@]}"
hug status greeting "${destination[@]}"
hug rollback greeting "${destination[@]}"
hug undeploy greeting "${destination[@]}"
```

Edit and repeat plan and approval to update. Rollback needs a previous
version. Rollback and removal above only plan changes. Each needs its own
reviewed `--approve` digest. IAM controls private invocation. Lambda runs
with your existing role. No public endpoint is added. Discovery and calls
may cost money. Audit, logs and data transfer may cost extra.

The authorized trial used shipping on real Lambda through CLI, Qt, browser
and Flutter web. We verified update, rollback and deletion including the
temporary role. That authorization is spent. The final version-pinning
change has SDK test coverage only. No deployment is running for you.
Read `../EXECUTION.md` for limits including single operations, trusted
clients, state and failure handling. No hosted end-user sign-in is included.

## Versions and recovery

Hug 3.0.0a2 ce4d314b2ea992426bad6447e0715efbd557e8e0 with Studio
0.1.0a1 c04b15d5156fefac12e8dbae516bbcaf9aa4be37, protocol 28,
flutter-2d5062306556acc5. From a normal terminal check
`~/Projects/hug-beta/start status`. To restore the previous workshop core
82936ec905f0b330097d6b54dcc67f00bd040887 and flutter-9968c57e0db4113b
use `~/Projects/hug-beta/start rollback`. Use `~/Projects/hug-beta/start update`
to return to the staged pair. Open a new shell after either operation.
Project files and databases stay in place.
