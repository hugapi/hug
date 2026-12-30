# Cost of a working change

Each row includes failures. Guide is part of input. Exposure is the sum of batch latencies experienced by these requests in seconds. It counts concurrent time repeatedly. Verification is summed sandbox time. Files counts changed snapshots of app.py. Lines counts additions plus removals. A dash means no finite cost. See [protocol](README.md) and [records](runs.jsonl).

Only 2/120 edits started from a passing snapshot. 68/120 returned unchanged source. This is primarily a failed recovery exercise. The floor effect prevents distinguishing maintenance costs.

## Nursery pilot

|Stack|Pass|Rate|In|Out|Guide|Tokens/pass|Files|Lines|Exposure|Verification|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|FastAPI + argparse|0/3|0.0%|498|736|0|—|3|58|206.7|19.1|
|Plain Hug|0/3|0.0%|423|492|0|—|3|42|206.7|1.1|
|Guided Hug|2/3|66.7%|519|254|99|386.5|3|20|206.7|5.2|

## Build

|Stack|Pass|Rate|In|Out|Guide|Tokens/pass|Files|Lines|Exposure|Verification|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|FastAPI + argparse|0/4|0.0%|638|815|0|—|4|65|431.5|10.4|
|Plain Hug|0/4|0.0%|538|525|0|—|4|39|431.5|1.0|
|Guided Hug|2/4|50.0%|666|441|132|553.5|4|36|431.5|7.3|

## Maintenance

|Stack|Pass|Rate|In|Out|Guide|Tokens/pass|Files|Lines|Exposure|Verification|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|FastAPI + argparse|0/40|0.0%|15,188|8,778|0|—|16|106|4488.8|103.2|
|Plain Hug|0/40|0.0%|12,605|6,124|0|—|18|96|4488.8|9.2|
|Guided Hug|0/40|0.0%|14,244|6,683|1,320|—|18|144|4488.8|8.9|

## Edit 2

|Stack|Pass|Rate|In|Out|Guide|Tokens/pass|Files|Lines|Exposure|Verification|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|FastAPI + argparse|0/4|0.0%|1,193|784|0|—|2|12|306.7|10.4|
|Plain Hug|0/4|0.0%|969|374|0|—|1|2|306.7|1.0|
|Guided Hug|0/4|0.0%|1,061|575|132|—|2|18|306.7|1.0|

## Handoff · edit 3

|Stack|Pass|Rate|In|Out|Guide|Tokens/pass|Files|Lines|Exposure|Verification|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|FastAPI + argparse|0/4|0.0%|1,277|651|0|—|2|9|268.0|10.4|
|Plain Hug|0/4|0.0%|1,042|612|0|—|3|22|268.0|1.0|
|Guided Hug|0/4|0.0%|1,214|728|132|—|2|24|268.0|0.9|

## Edit 5

|Stack|Pass|Rate|In|Out|Guide|Tokens/pass|Files|Lines|Exposure|Verification|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|FastAPI + argparse|0/4|0.0%|1,444|970|0|—|2|16|972.1|10.4|
|Plain Hug|0/4|0.0%|1,242|752|0|—|1|3|972.1|0.9|
|Guided Hug|0/4|0.0%|1,396|677|132|—|2|25|972.1|0.9|

## Repair · edit 10

|Stack|Pass|Rate|In|Out|Guide|Tokens/pass|Files|Lines|Exposure|Verification|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|FastAPI + argparse|0/4|0.0%|1,890|1,024|0|—|1|3|477.5|10.4|
|Plain Hug|0/4|0.0%|1,660|681|0|—|2|14|477.5|0.9|
|Guided Hug|0/4|0.0%|1,772|730|132|—|0|0|477.5|0.9|

## Museum edits

|Stack|Pass|Rate|In|Out|Guide|Tokens/pass|Files|Lines|Exposure|Verification|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|FastAPI + argparse|0/20|0.0%|7,124|4,114|0|—|7|53|2244.4|96.1|
|Plain Hug|0/20|0.0%|5,827|2,820|0|—|7|46|2244.4|4.6|
|Guided Hug|0/20|0.0%|7,213|3,656|660|—|8|69|2244.4|4.5|

## Storage edits

|Stack|Pass|Rate|In|Out|Guide|Tokens/pass|Files|Lines|Exposure|Verification|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|FastAPI + argparse|0/20|0.0%|8,064|4,664|0|—|9|53|2244.4|7.1|
|Plain Hug|0/20|0.0%|6,778|3,304|0|—|11|50|2244.4|4.6|
|Guided Hug|0/20|0.0%|7,031|3,027|660|—|10|75|2244.4|4.5|

## Editor 0.5B after creation

|Stack|Pass|Rate|In|Out|Guide|Tokens/pass|Files|Lines|Exposure|Verification|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|FastAPI + argparse|0/20|0.0%|7,591|4,228|0|—|5|32|1915.6|28.8|
|Plain Hug|0/20|0.0%|6,289|2,470|0|—|4|16|1915.6|4.6|
|Guided Hug|0/20|0.0%|6,705|2,433|660|—|4|23|1915.6|4.6|

## Editor 1.5B after creation

|Stack|Pass|Rate|In|Out|Guide|Tokens/pass|Files|Lines|Exposure|Verification|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|FastAPI + argparse|0/20|0.0%|7,597|4,550|0|—|11|74|2573.2|74.4|
|Plain Hug|0/20|0.0%|6,316|3,654|0|—|14|80|2573.2|4.6|
|Guided Hug|0/20|0.0%|7,539|4,250|660|—|14|121|2573.2|4.3|

## First failing gate across the broader trial

- FastAPI + argparse had 38 cli error, 6 cli value. 25 of 44 used the entire output allowance.
- Plain Hug had 44 cli error. 3 of 44 used the entire output allowance.
- Guided Hug had 41 cli error, 1 cli value, 2 pass. 5 of 44 used the entire output allowance.

## Sensitivity to a single trajectory

Maintenance has four dependent sequences of ten edits in each arm. Dropping each sequence in turn gives these descriptive ranges. They are not confidence intervals.

- FastAPI + argparse passed [0, 0, 0, 0] of ten in museum then storage, smaller builder first. Leave-one-out success spans 0.0% to 0.0%.
- Plain Hug passed [0, 0, 0, 0] of ten in museum then storage, smaller builder first. Leave-one-out success spans 0.0% to 0.0%.
- Guided Hug passed [0, 0, 0, 0] of ten in museum then storage, smaller builder first. Leave-one-out success spans 0.0% to 0.0%.
