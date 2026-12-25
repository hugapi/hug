# What survives a saturated worker's idle period?

[Earlier overload runs](overload.md) kept every ticket in two Python lists
and returned both lists after each round. A growing response and app state
make it hard to interpret changes in resident memory. The [retention
driver](retention.py) keeps the response bounded and varies which tickets
remain reachable in the application.

## Reproduce

Use Linux with readable `/proc/PID/status`, `smaps_rollup`, `fd` and `task`
for child processes. Install a release wheel into a dedicated virtual
environment. Run from the checkout containing the benchmark helpers.
A smoke check takes about ten seconds. The default pair takes roughly
two and a half minutes.

```sh
python -I benchmarks/retention.py --rounds 1 --tail 1 --growing-first > smoke.json
python -I benchmarks/retention.py > retention.json
gzip -n -c retention.json > retention.json.gz
```

The two arms run sequentially, each with a fresh unprofiled `hug dev`
worker. Pass `--growing-first` to reverse the order. Change `--rounds`,
`--rate`, `--idle` or `--tail` for longer trials. Idle and tail are seconds.

- Both workers record the same started and committed ticket numbers. Each
  audit returns only the latest round's entries. The driver checks the
  exact sorted lists, both history lengths and the worker PID.
- The bounded worker clears both lists at audit time. The growing worker
  retains both lists and advances a read offset. The `list_bytes` field
  measures the two Python list containers with `sys.getsizeof`. It excludes
  integer objects, allocator overhead outside the containers and all other
  state.
- After a two-second quote and stylesheet warmup, each round holds all
  16 synchronous callbacks on private loopback gates. The client schedules
  150 requests over one second using the [overload scheduler](overload.py).
  Excess writes and quotes must get the explicit 503 refusal. Every CSS
  read must succeed. A dropped or incorrect response aborts the trial.
- `full` samples the worker after the probes, before opening the gates.
  `drained` follows 16 successful writes, a fresh successful quote and the
  audit. `idle` follows one second without traffic. The final `quiet` array
  samples once per second for ten more seconds. No forced garbage
  collection or allocator trimming occurs.
- After the last quiet snapshot, `after_quiet` checks the same worker
  again. A new start or commit fails the run, even if all earlier
  responses were correct. This request is outside the memory samples.

## Disconnect during a write

Use `--disconnect N` to close 0 through 15 of the 16 held HTTP connections
after all callbacks have started, before offering any excess work. At least
one client stays connected to check delivery after release. The default
keeps all 16 connected.

```sh
python -IB benchmarks/retention.py --rounds 2 --tail 1 --rate 3 --disconnect 8 --growing-first
HUG_TEST_RETENTION=1 python -IB -m unittest discover -s tests -p test_retention_benchmark.py
```

Each round reports `held` separately from the overload probes. Count all
16 writes in the denominator. A disconnected client has an unknown outcome
and never retries. Only the remaining clients can confirm success by HTTP.
The application audit waits up to two seconds for detached callbacks to
finish and checks the exact started and committed ticket lists. Every
ticket must appear once in each list. A write refused during saturation
has a negative ticket and must never appear. Both lists stay in the report.

The two-round Linux check on Hug 3.0.0a2, protocol 16, verified 32 writes
in each arm, with 16 replies per arm and 16 outcomes confirmed only by
the application audit. Both arms served all asset probes, refused all
excess Python calls and returned a correct quote after each drain. Both
final audits found no late work. This low-rate check exercises recovery.
It does not measure capacity, prove a memory bound or tell us exactly
when the server observed a closed connection.

## Interpreting memory

Use `rss_kib` from Linux smaps rollup for resident memory at each sample.
`private_kib` sums private clean and dirty pages. `anonymous_kib` tracks
anonymous pages. All three include the interpreter and the runtime. The
load driver and reload supervisor run in separate processes. The report
also includes open descriptor and thread counts, plus the kernel's
`VmRSS` and `VmHWM` readings in KiB. Treat those counters as approximate.
A short-lived peak between snapshots can be missed.

Compare later idle samples within each worker before comparing workers.
The warmup has yet to create all the callback threads. A bounded history
removes one source of growth. A rising RSS alone cannot identify a Python
or Rust leak, distinguish allocator caches from live objects, or establish
a production memory bound.

## One paired run on Linux

The [recorded pair](results/linux-retention.json.gz) used the defaults,
bounded first, on a shared Ryzen AI Max+ 395 host with CPython 3.12.16.
It predates the disconnect option and the final quiet-period audit.
The installed Hug 3.0.0a2 wheel had SHA-256
`b3ec3e28c249ff6bfeac2557461e00e06ad81fcd51f11605f8a69563567358eb`.
The report includes the executable, extension, package, fixture and driver
hashes. An earlier trial was discarded when a helper changed during the
run. This pair used a frozen copy of the helpers.

Each worker completed exactly 480 held writes. It refused 1,500 excess
writes and 1,500 quotes, served all 1,500 scheduled CSS reads and answered
all 30 recovery quotes. The final application audit held zero tickets in
the bounded arm and 480 in each growing list. Combined list container
sizes were 112 and 8,432 bytes respectively.

| Worker | Idle RSS round 1 | Round 10 | Round 20 | Round 30 | End of quiet period | Highest observed VmHWM |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Bounded | 18,880 | 19,172 | 19,296 | 19,308 | 19,372 | 19,372 |
| Growing | 18,900 | 19,220 | 19,376 | 19,428 | 19,492 | 19,492 |

All memory figures in the table are KiB. With bounded history the first
through last idle samples rose 428 KiB, including just 12 KiB from rounds
20 to 30. The growing worker rose 528 KiB, including 52 KiB over the
same final interval. Both workers had 44 open descriptors while full and
12 after every drain. Thread counts fell from 18 to one by the end of the
quiet period, when RSS had risen another 64 KiB in each arm. Anonymous
memory stayed at the last round's idle level during that period.

Clearing the lists did not eliminate the initial increase. One pair cannot
attribute the remaining difference to ticket storage. Repeat with reversed
order and more rounds before drawing conclusions about sustained growth.

## Reversed pairs with disconnected clients

Two further pairs used a protocol 16 Linux development wheel built at
`659740ae` (SHA-256
`1f3b1ea5f067d43e34283d8f285351737ed2213ac30ac54c4bb16e1e04d317b4`)
and the driver at `63c6d528`. The driver and worker shared CPUs 8–11.
Run both orders on an otherwise unchanged installation.

```sh
taskset -c 8-11 python -IB benchmarks/retention.py --disconnect 8 --rounds 60 --tail 15 --growing-first > growing.json
taskset -c 8-11 python -IB benchmarks/retention.py --disconnect 8 --rounds 60 --tail 15 > bounded.json
python -IB benchmarks/verify_retention.py growing.json bounded.json
```

[Growing first](results/linux-retention-disconnected-growing.json.gz) and
[bounded first](results/linux-retention-disconnected-bounded.json.gz)
each used two fresh workers. Idle and quiet RSS below are in KiB from
`smaps_rollup`. Each row follows one worker.

| Order | History | Round 1 | 30 | 50 | 60 | After 15 quiet seconds |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| First pair | Growing | 19,548 | 20,088 | 20,116 | 20,120 | 20,184 |
| First pair | Bounded | 19,436 | 19,928 | 19,992 | 20,000 | 20,064 |
| Second pair | Bounded | 19,564 | 20,056 | 20,000 | 20,000 | 20,064 |
| Second pair | Growing | 19,612 | 20,104 | 20,188 | 20,200 | 20,264 |

All 240 drains returned to 12 descriptors. Each final quiet sample had
one thread. Final list storage was 112 bytes for cleared lists and 15,664
bytes for growing lists. Even the bounded workers grew 436–564 KiB from
the first to last idle sample. Two pairs cannot separate allocator and
application effects or establish a long-term memory bound.

The fixture recorded exactly one start and commit for each of 3,840 held
tickets. Only 1,920 clients received confirmation. The other 1,920 had
already disconnected. Each worker's final audit contained no late entries.
All 12,000 excess writes and 12,000 quotes received 503. All 12,000 CSS
requests succeeded. These in-memory records describe one process per arm.
A client losing its connection cannot infer whether a write committed.
Do not replay a consequential operation on the strength of a lost reply.
