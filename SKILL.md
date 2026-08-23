---
name: bbl
description: >-
  Drive Bambu Studio slicing and Bambu Lab printers from an agent.
  Use when the user wants to slice a 3MF, check printer/AMS state, match
  filaments, preflight, start/watch a print, or set up the bbl CLI.
---

# bbl — agent skill

Always pass `--json`. Never print or log `BAMBU_ACCESS_CODE` or `access_code`.

## Loop

```
bbl doctor
bbl project create --from a.stl [--from b.stl] --printer ... --process ... --filament ... -o p.3mf
bbl --json check p.3mf --watertight
bbl --json config keys --group quality
bbl --json config set p.3mf layer_height=0.2 wall_loops=3 seam_position=rear
bbl slice p.3mf -o p.gcode.3mf
bbl --json inspect p.gcode.3mf
bbl estimate p.gcode.3mf
bbl device summary
bbl device match p.gcode.3mf
bbl device ready p.gcode.3mf
bbl device print start p.gcode.3mf --use-ams --ams-mapping … --confirm
bbl device watch --until done
```

If `check` exits 2, run `bbl --json advise p.3mf` and apply its `assignments`. If a print fails, snap + HMS then advise:

```
bbl --json device camera snap -o snap.jpg
bbl --json device hms
bbl --json advise p.3mf --defect spaghetti
bbl --json project objects p.3mf
bbl --json device print skip 2 --confirm
```

Every JSON object may include `summary` (one line) and `next` (suggested commands). Follow `next` unless the user asked for something else.

## Rules

- `device print start` runs preflight first. If it exits 2, read `reasons` and `ams_match`. Do not `--force` unless the user explicitly wants to override. AMS humidity codes (`0700_*_0002_0025`) are advisory and do not fail ready.
- Writes (`print start|pause|resume|stop`, `gcode`, `lights on/off`) need `--confirm` and **LAN Only + Developer Mode**. Cloud mode reads work; starts are often dropped.
- `--ams-mapping` is 0-based AMS slot indexes from `device match`. `-1` means no slot.
- Multi-color parts that must print as one object: `project create --from body.stl --from art.stl --filament red --filament yellow --assemble 0,1`.
- Process → Global: `config keys` / `config show --group quality|strength|speed|support|others` / `config set KEY=VALUE`. Sets bake into the 3MF. Use `filament[0].key=value` for per-filament keys. Enums are on each key as `choices`. Unknown keys are still set.
- Quality gate: `check` (mesh + settings vs geometry, exit 2 if blocking). CAD regressions: `mesh assert --watertight --bbox W,D,H --min-feature 0.28 --max-volumes 1`. After slice: `inspect`. Defect → knobs: `advise --defect … --hms …`.
- Live recover: `device print skip IDS` (ids from `project objects`), `device speed silent|standard|sport|ludicrous`, `device hms --clear`. All writes need `--confirm`.
- H2C CLI slice may still fail with `No valid nozzle found` (Studio 02.08). Settings are baked; do not print an unsliced 3MF. Slice in the Studio GUI if CLI exits that error.
- If `doctor` says Studio is missing, look for `/Applications/BambuStudio.app` or set `BBL_STUDIO` / `BBL_PROFILES_ROOT`.
- H2C / X1 camera snap needs `ffmpeg` on PATH (`--mode rtsps`).
- Do not start a print while `state` is RUNNING or PAUSE.

## CAD (design printable models)

When the user wants a new part, not just a slice: read `.cursor/skills/build-3d-models/SKILL.md` and follow that loop. Sibling skills cover FDM rules, OpenSCAD, fits, the mesh gate, and Fusion (only if asked).

```
design (orientation + walls + clearance)
→ openscad export (already bed-oriented)
→ bbl --json check / mesh assert
→ bbl project create / config set
→ slice / inspect / print
```

## Identity

Prefer a saved profile: `bbl device add --ip --serial --access-code --name h2c --model h2c` then `BAMBU_PRINTER=h2c`.
