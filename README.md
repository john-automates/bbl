# bbl

Agent-facing CLI for [Bambu Studio](https://github.com/bambulab/BambuStudio) and Bambu Lab printers.

It wraps the official Studio binary for slicing (same engine as the desktop app) and talks to a printer on LAN: MQTT `:8883`, FTPS `:990`, camera `:322` / `:6000`.

The official Studio CLI slices and writes files. It does **not** talk to a printer. Device commands are a second stack.

## Install

Python 3.11+ and a Bambu Studio 2.8.x install (Linux AppImage, macOS app, or Windows exe).

```bash
pip install git+https://github.com/john-automates/bbl.git
bbl --help
bbl studio which
```

Point at Studio if it is not on `PATH`. On macOS, `bbl` also searches `/Applications/BambuStudio.app`:

```bash
export BBL_STUDIO=/path/to/bambu-studio          # AppImage, AppRun, or BambuStudio.exe
export BBL_PROFILES_ROOT=/path/to/resources/profiles
# macOS (optional; auto-detected):
#   export BBL_STUDIO="/Applications/BambuStudio.app/Contents/MacOS/BambuStudio"
#   export BBL_PROFILES_ROOT="/Applications/BambuStudio.app/Contents/Resources/profiles"
# Headless Linux slicing needs xvfb:
#   sudo apt install xvfb
```


## Agent workflow

```bash
bbl doctor
bbl project create --from body.stl --from art.stl \
  --printer "Bambu Lab H2C 0.4 nozzle" \
  --process "0.20mm Standard @BBL H2C" \
  --filament "Bambu PLA Basic @BBL H2C" \
  --filament "Bambu PLA Basic @BBL H2C" \
  --filament-ids 3,2 \
  --assemble 0,1 \
  --preview plate.png \
  -o project.3mf

bbl slice project.3mf -o out.gcode.3mf
bbl estimate out.gcode.3mf
bbl device summary
bbl device match out.gcode.3mf
bbl device ready out.gcode.3mf
bbl device print start out.gcode.3mf --use-ams --ams-mapping 3,1 --confirm
bbl device watch --until done
```

`--json` adds a one-line `summary` and a `next` list of suggested commands. See [SKILL.md](SKILL.md) for printer/slice rules. CAD skills (design-for-FDM, OpenSCAD, fits, quality gate) live under [`.cursor/skills/`](.cursor/skills/).

Process → Global (layer height, walls, infill, seam, brim, …) is first-class:

```bash
bbl --json config keys --group quality
bbl --json config show project.3mf --group quality
bbl --json config set project.3mf layer_height=0.16 wall_loops=3 seam_position=rear
```

`config set` / `bbl set` bake into the 3MF so Studio and `bbl slice` see the same values. Any PrintConfig key is allowed, including ones not in the grouped list.

Quality loop (mesh → settings → slice → inspect → recover):

```bash
bbl --json check project.3mf --watertight
bbl --json mesh assert body.stl --bbox 160,120,100 --min-feature 0.28
bbl --json inspect project.gcode.3mf
bbl --json advise project.3mf --defect stringing
bbl --json project objects project.3mf
bbl --json device print skip 2 --confirm
bbl --json device speed silent --confirm
```

`print start` refuses unless `device ready` would pass. Override only with `--force`.

## Device writes

`--confirm` / `--yes` is required for anything that moves the machine. `--dry-run` prints the MQTT/FTPS op and exits 0.

The printer must be **LAN Only + Developer Mode**. Without Developer Mode, ACS silently drops writes. A successful status read does not prove control works. Cloud-mode third-party start/pause is not supported.

P1 / A1 historically allow one local MQTT client — close Studio first.

Never log or commit access codes. `bbl device add` writes `~/.config/bbl/printers.toml` with mode `0600`.

## Settings

System JSON under `resources/profiles/BBL/{machine,filament,process}/` is **deltas**. `--load-settings` needs a flattened full config. `bbl` walks `inherits` + `include` (child wins) and then shells out to official Studio.

Any PrintConfig key can be set (`process.layer_height`, `filament[0].nozzle_temperature`, `enable_support`, …). `--datadir` is not passed (unsupported). `post_process` is rejected.

## Commands

See [COMMANDS.md](COMMANDS.md).

```
bbl version | doctor | studio which
bbl presets list|show|flatten
bbl catalog | catalog get KEY
bbl project create|info|preview
bbl config keys|show|get|set
bbl check | mesh assert | inspect | advise
bbl set | get | slice | estimate
bbl device discover|add|ls|summary|ready|match|status|watch|ams|info|hms|speed
bbl device files ls|push
bbl device print start|pause|resume|stop|skip
bbl device camera snap
bbl project objects
```

## Environment

| Variable | Role |
|---|---|
| `BBL_STUDIO` / `BAMBU_STUDIO` | Official binary |
| `BBL_PROFILES_ROOT` / `BAMBU_PROFILES_ROOT` | `resources/profiles` (contains `BBL/machine`) |
| `BAMBU_IP` / `BAMBU_HOST` | Printer LAN IP |
| `BAMBU_SERIAL` | Device serial |
| `BAMBU_ACCESS_CODE` | 8-digit LAN access code (never logged) |
| `BAMBU_PRINTER` | Named profile in `~/.config/bbl/printers.toml` |
| `BAMBU_MODEL` | Optional (`p1s`, `x1c`, …) |
| `BBL_NO_XVFB=1` | Do not wrap with `xvfb-run` |
| `BBL_CONFIG_DIR` | Override `~/.config/bbl` |

## License

MIT. Bambu Studio itself is AGPL-3.0 and is **not** bundled; you must install it separately.
