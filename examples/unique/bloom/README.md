# Bloom

Build the site as described in the parent directory. Pick a care date,
then add a plant with a small personal JPEG or PNG. Check the date on
reopen. These are on-screen reminders in local browser storage. Photos can
include metadata. Use only fictional data on a private origin.

The [pressed Monstera photograph](https://commons.wikimedia.org/wiki/File:Dried_Monstera_Deliciosa_Leaf.jpg)
is distributed under CC0.

The Flutter build displays the bundled study and stores rescheduled care
dates on the device. Tap Reschedule or Cared for, then reopen. Photo upload
is available in the browser. Neither host requests notification permission.

## Plan a care visit

The separate visit planner checks how many full minutes you have to water.
It never reads the album or stores appointments. Run from a copy of Bloom
with Hug, Starlette and Uvicorn installed.

```sh
hug inspect visit.py:care_visit --surface
python -I visit_design.py
hug build visit --platform web --output visit-site
python -I visit.py
```

Open http://127.0.0.1:8735/ and choose 29 February 2028. Leave Start time
blank for 09:30. Under Finish by mode choose Enter value and enter 10:30
on the same date. Check window should show 60 minutes. Try finishing
before the start to see Python reject the window. Times are local wall
times. The calculation ignores daylight saving changes.

The first command produces an inert form. The design script connects it
to the same function through a route, adds the heading and applies the
garden palette. Run `hug design --web visit/surface.json` to change a label
or spacing. Rebuilding the design keeps Studio edits in the sidecar.

To test the native client on the same Linux machine, keep the service
running and use a separate shell in this directory.

```sh
hug build visit --platform linux --output visit-linux \
  --trusted-action http://127.0.0.1:8735/api/visit
```

The client bundles Flutter. The Python service is a separate process.
The loopback address is for a local demonstration only.
