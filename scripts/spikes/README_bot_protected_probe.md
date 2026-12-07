# bot_protected_probe.py (R15 spike, throwaway)

Plan and decision rules: `docs/R15_BOT_PROTECTED_SPIKE.md` (sections "Spike" and "Exit and decision rules").

This is a throwaway probe. It must not touch the backend venv or the FastAPI/Starlette/mcp pins. It imports nothing from `backend/`. Keep its packages in a separate venv or container.

## Before the first run

`bot_protected_targets.json` has the default homepage and search URLs, and they are unverified. Check that they still resolve. Fill in `pdp` with one product page for a shoe each retailer stocks. An empty `pdp` is skipped.

## Run

Local venv (L0 to L3):

```
python3 -m venv /tmp/r15-venv && /tmp/r15-venv/bin/pip install requests curl_cffi
/tmp/r15-venv/bin/pip install "scrapling[fetchers]" && /tmp/r15-venv/bin/scrapling install
/tmp/r15-venv/bin/python scripts/spikes/bot_protected_probe.py --label home --out r15-home.json
```

Docker, L0 to L1 only (for Hetzner, without polluting the host):

```
docker run --rm -v "$PWD/scripts/spikes:/spike" -w /spike python:3.12-slim sh -c "pip install -q requests curl_cffi && python bot_protected_probe.py --label hetzner --no-l3 --out /spike/r15-hetzner.json"
```

L2: pass `--l2-cmd` with the sharp-search Docker invocation from its README. It must include `--no-fallbacks`, the URL goes where `{url}` is, and the HTML goes to stdout. The runner fills in the exact sharp-search command. The template is split with `shlex`, so no shell features. Example shape only:

```
--l2-cmd "docker run --rm <sharp-search image> --no-fallbacks {url}"
```

Other flags:
- `--only RETAILER` (repeatable) runs a subset.
- `--dry-run --label x` prints the plan and makes no network call.
- `--self-test` runs the offline asserts and needs no packages.

## Politeness

One pass only. There are 3 s sleeps, and at most 12 requests per retailer, robots.txt included. Do not loop the probe.

## Output

Each run prints the JSON to stdout and writes it to `--out` if given. A compact summary goes to stderr.

Paste both JSON files (Hetzner and home) back into the Claude session (T2). The verdict is written by a human. `verdict_hint` is only a hint.
