# MAT OBD2 Virtual ECU Lab v0.6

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
- Physical Bluetooth and device-specific behaviour need independent
  qualification; passing this suite is not vehicle compatibility evidence.

CI runs the independent simulator suite on Windows and Linux.

## Fault injection v0.2

The `--wire-fault` option supports delay, fragment, truncate, disconnect,
malformed, oversize and none. Faults affect only the synthetic read commands.
`--delay-seconds` selects a bounded synthetic delay.

The reference Python client in `lab_client.py` is restricted to loopback
and an explicit synthetic read allowlist. It validates handshake, prompt,
ASCII, response size, service/PID prefix and expected lengths. On a
transport/protocol failure it closes the connection; reconnect is explicit.
Tests exercise short/long delays, recovery, fragmented replies, EOF,
malformed/oversize payloads, rejection of unsupported commands and 200
consecutive synthetic reads. No Android application or physical ECU is
connected by these tests.

## Stability qualification v0.3

The suite now includes eight concurrent independent clients (3,200 read
requests), 100 connect/read/close cycles, 20 truncated-reply recovery
cycles and 200 isolated reads against two simultaneous synthetic profiles.
These are bounded regression tests on every CI platform, not a long-duration
soak or physical ECU qualification. The tests use no vehicle interfaces.

## Normalized replay v0.4

Use `python tools/virtual_ecu/elm_sim.py --replay /local/path/fixture.json`.
Example of a fictional fixture:

```json
{"version":1,"samples":[{"command":"010C","response":"41 0C 0C 80"},{"command":"010C","response":"41 0C 25 80"},{"command":"010D","response":"41 0D 00"}]}
```

Only the five existing synthetic read requests are permitted. Input is
limited to 256 KiB and 4096 samples; unknown keys, duplicate keys, arbitrary
text, malformed hex, and invalid service/PID/length are rejected. The format
is a normalized payload, not a raw ELM, PyRen or Torque log format.
Samples are replayed in order per PID, not globally in timestamp order.
Each new TCP connection gets an independent cursor, and exhaustion returns
NO DATA without falling back to fictional engine readings. AT resets change
formatting, not the replay position. Never publish raw logs, VINs or
unlicensed database material; structural validation does not certify anonymity.

## Local pair importer v0.5

Run `python tools/virtual_ecu/import_pairs.py /local/input.tsv /local/replay.json`.
The input is UTF-8 TSV with exactly two fields per line: a reviewed read
request and its single normalized response payload (no address, timestamps,
echo or prompt). Example synthetic input, with a literal tab separator:

```text
010C	41 0C 0C 80
010D	41 0D 00
```

The importer normalizes hexadecimal case and spacing, filters unsupported
requests and invalid responses, checks replay bounds, and prints aggregate
counts only. It refuses to overwrite an existing file. This is not a
parser for native PyClip/PyRen/Torque logs; a verified raw-log adapter is
still required. The output must be manually reviewed before sharing.

## In-process preview integration v0.6

The offline Android preview can create synthetic reports from five virtual ECU scenarios, through the same report/view pipeline as imported JSON. No network or Bluetooth permission is introduced. Host tests qualify report generation and storage rejection, not Android rendering or runtime.
