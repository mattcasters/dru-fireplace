# dru-fireplace

Local web UI for a DRU / Honeywell fireplace behind a **BRDG-03EM01** Ethernet gateway.
It talks **Modbus TCP** on port 502. No DRU app, no cloud.

The official Honeywell “Remote Access DFGT” spec is written for third-party apps.
This one is meant for a phone browser on the house LAN.

## What it controls

- On / off (ignition asks you to confirm you are at the fire)
- Second burner
- Flame height 0–100%
- Wave (living flame) on/off
- Patterns: **straight**, **zig-zag**, **eco**, plus interval

## Run on Synology Portainer

The NAS (`10.0.0.130`) must be able to reach the gateway (`10.0.0.145:502`).

1. Copy this repo onto the NAS (Git or a shared folder).
2. Portainer → **Stacks** → **Add stack**.
3. Web editor: paste `docker-compose.yml`, or use a compose path to the clone.
4. If you build on the NAS, set the stack to that folder so `build: .` works.
   Alternatively build on this machine, `docker save dru-fireplace:latest | gzip > dru-fireplace.tar.gz`,
   then in Portainer **Images → Import**.
5. Deploy. Open **http://10.0.0.130:8090** from a phone on the LAN.

Environment (compose defaults are already set):

| Variable | Default | Meaning |
|---|---|---|
| `MODBUS_HOST` | `10.0.0.145` | Honeywell gateway |
| `MODBUS_PORT` | `502` | Modbus TCP |
| `FIREPLACE_UNIT` | `2` | Bound fireplace (unit 1 is the gateway) |
| `LISTEN_PORT` | `8090` | HTTP inside the container |

If the UI stays **Offline** from the NAS, the container cannot route to `.145`.
Use `network_mode: host` in compose and remove the `ports:` block, then browse
`http://10.0.0.130:8090` still.

## Run locally

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --host 0.0.0.0 --port 8090
```

```bash
docker compose up --build
```

Tests (no fireplace required):

```bash
pytest -q
```

## Safety

- Ignition is LAN-only and needs a confirm tap.
- Reset is manual and only sent if the gateway says it is allowed.
- Writes are rate-limited (868 MHz duty cycle).
- Do not publish port 8090 on the internet. Modbus is unencrypted.

## Protocol notes

Gateway: `10.0.0.145:502`. Unit **1** = BRDG, unit **2** = DFGT.
Holding registers use the 4xxxx numbers as PDU addresses (`40203`, not `202`).
One TCP session at a time — this app opens, talks, and closes.
