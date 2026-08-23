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

Point at Studio if it is not on `PATH`:

```bash
export BBL_STUDIO=/path/to/bambu-studio          # AppImage, AppRun, or BambuStudio.exe
export BBL_PROFILES_ROOT=/path/to/resources/profiles
# Headless Linux slicing needs xvfb:
#   sudo apt install xvfb
```


## Agent workflow

```bash
bbl project create --from model.stl \
  --printer "Bambu Lab P1S 0.4 nozzle" \
  --process "0.20mm Standard @BBL P1S" \
  --filament "Bambu PLA Basic @BBL P1S" \
  -o project.3mf

bbl set project.3mf process.layer_height=0.16 enable_support=0
bbl slice project.3mf -o out.gcode.3mf
bbl estimate out.gcode.3mf

# Printer: LAN Only + Developer Mode, then IP + serial + 8-digit access code
bbl device add --ip 192.168.1.50 --serial 01P00A000000000 --access-code YOURCODE --name p1s
bbl device print start out.gcode.3mf --plate 1 --use-ams --ams-mapping 0 --confirm
```

Pass `--json` on any command for a single JSON object on stdout (logs go to stderr).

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
bbl version | studio which | studio --help-raw
bbl presets list|show|flatten
bbl catalog | catalog get KEY
bbl project create|info
bbl set | get | slice | estimate
bbl device discover|add|ls|status|watch|ams|info|hms|lights|gcode
bbl device files ls|push
bbl device print start|pause|resume|stop
bbl device camera snap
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
