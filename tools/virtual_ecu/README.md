# MAT OBD2 Virtual ECU Lab v0.1

Isolated software simulator, not a real Renault ECU or a hardware interface.
All fixtures are fictional and public-safe; do not commit VINs, proprietary
databases or unredacted capture logs.

## Run locally
```sh
python tools/virtual_ecu/elm_sim.py --scenario idle --port 35000
python -m unittest discover -s tools/virtual_ecu -v
```
The server binds exclusively to loopback (127.0.0.1). Commands use ASCII
and carriage return, responses end with the ELM prompt. Supported scenarios:
idle, driving, fault, no-data, bus-error. Values are fixed synthetic
snapshots, not an engine dynamics model. Unsupported requests are rejected;
there is no physical transport, no configuration write or actuator control.
Header framing and physical K-line timing are not implemented.

## Qualification roadmap
- Inject a TCP simulator transport into the future Android app, distinct
  from its production transport.
- Test UI using Android emulator and synthetic snapshots; qualify 16 KB
  native libraries separately.
- Build a replay profile from permitted, sanitized read-only captures.
- Add module-specific fixtures only after confirming definitions and rights.
- Exercise timeouts, truncated responses and reconnect behaviour.
- Physical Bluetooth and device-specific behaviour need independent
  qualification; passing this suite is not vehicle compatibility evidence.

CI runs the independent simulator suite on Windows and Linux.
