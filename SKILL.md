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
bbl --json config keys --group quality
bbl --json config set p.3mf layer_height=0.2 wall_loops=3 seam_position=rear
bbl slice p.3mf -o p.gcode.3mf
bbl estimate p.gcode.3mf
bbl device summary
bbl device match p.gcode.3mf
bbl device ready p.gcode.3mf
bbl device print start p.gcode.3mf --use-ams --ams-mapping … --confirm
bbl device watch --until done
```

Every JSON object may include `summary` (one line) and `next` (suggested commands). Follow `next` unless the user asked for something else.

## Rules

- `device print start` runs preflight first. If it exits 2, read `reasons` and `ams_match`. Do not `--force` unless the user explicitly wants to override. AMS humidity codes (`0700_*_0002_0025`) are advisory and do not fail ready.
- Writes (`print start|pause|resume|stop`, `gcode`, `lights on/off`) need `--confirm` and **LAN Only + Developer Mode**. Cloud mode reads work; starts are often dropped.
- `--ams-mapping` is 0-based AMS slot indexes from `device match`. `-1` means no slot.
- Multi-color parts that must print as one object: `project create --from body.stl --from art.stl --filament red --filament yellow --assemble 0,1`.
- Process → Global: `config keys` / `config show --group quality|strength|speed|support|others` / `config set KEY=VALUE`. Sets bake into the 3MF. Use `filament[0].key=value` for per-filament keys. Enums are on each key as `choices`. Unknown keys are still set.
- If `doctor` says Studio is missing, look for `/Applications/BambuStudio.app` or set `BBL_STUDIO` / `BBL_PROFILES_ROOT`.
- H2C / X1 camera snap needs `ffmpeg` on PATH (`--mode rtsps`).
- Do not start a print while `state` is RUNNING or PAUSE.

## Identity

Prefer a saved profile: `bbl device add --ip --serial --access-code --name h2c --model h2c` then `BAMBU_PRINTER=h2c`.
