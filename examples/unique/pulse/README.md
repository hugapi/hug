# Pulse

Use a Unix host with getloadavg. Build site and run app.py on loopback
port 8732. Watch one-minute system load sampled every second. Stop the
server and restart it to exercise bounded reconnect. Pulse uses `scale="adaptive"`. The ceiling starts at five and doubles
to fit the last 60 samples. The label shows the current scale.
Other feeds default to the original 0–100 percentage scale. Charts
start at zero. The numerical readout includes negative values.

## Linux and Android clients

The same public surface and service work on Flutter. Build the web site
first because the example mounts it alongside the API. From a disposable
copy of this directory, run the following commands with Hug installed.

```sh
hug build . --platform web --output site
hug build . --platform linux --output desktop --trusted-feed http://127.0.0.1:8732/api/sample
python -I app.py
```

Launch the Linux bundle named in desktop/build.json or install the tarball
into a private prefix. The URL grants this application permission to make
repeated GET requests while the monitor is visible. A form grant does not
enable polling. Use only a reviewed public JSON endpoint. The sample must
contain a finite number named `value` and may include a positive integer
`cpus`. Other fields are ignored. The client keeps the last 60 readings
in memory. Only bar heights are clipped. Pause cancels polling. Resume
requests the next value immediately. The application stops and offers
manual retry on denied access, rate limits (HTTP 429) or invalid data.
Wait for the service limit to clear before retrying. Transient failures
use two, four and then eight seconds between attempts. Native clients
request uncompressed JSON and bypass proxies for loopback. Interrupted
handshakes can reconnect. Certificate errors stop automatic polling.

For Android, use `--platform android --android-arch android-x64` for an
x86-64 emulator. A loopback URL there refers to the guest. In an isolated
test lab, map guest port 8732 to the test service only. For a real remote
monitor use an approved HTTPS endpoint and a matching host configuration.
The sample Unix service exposes local load information and is intentionally
loopback only. No server or credentials are bundled.
