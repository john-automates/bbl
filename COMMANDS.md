# bbl commands

Global: `--json` (stdout = one JSON object), `--verbose` / `-v` (stderr).

## version / studio

| Command | Flags | Notes |
|---|---|---|
| `bbl version` | | bbl + official `BambuStudio-…` banner |
| `bbl doctor` | `--no-device` `--timeout` | Studio, profiles, ffmpeg, printers.toml, SSDP, MQTT, write mode |
| `bbl studio which` | | Resolved binary + profiles root |
| `bbl studio --help-raw` | | Official `--help` passthrough |

## presets / catalog

| Command | Flags | Notes |
|---|---|---|
| `bbl presets list` | `--type printer\|filament\|process` `--machine NAME` `--all` | Instantiable leaves by default |
| `bbl presets show NAME` | `--type` `--machine` `--raw` | Flattened full JSON |
| `bbl presets flatten FILE.json` | `-o out.json` | inherits+include resolver |
| `bbl catalog` | `--type process\|machine\|filament` | Union of keys from flattened defaults |
| `bbl catalog get KEY` | | One key: applies_to, default, source |

## project / settings / slice

| Command | Flags | Notes |
|---|---|---|
| `bbl project create` | `--from MODEL` (repeat) `--printer --process --filament` (repeat) `--filament-ids` `--assemble 0,1` `--preview plate.png` `-o project.3mf` | Multi-STL + optional fuse + plate PNG |
| `bbl project info PROJECT` | | Official `--info` + 3MF metadata |
| `bbl project preview PROJECT` | `-o plate.png --plate 1` | Extract Studio plate thumbnail |
| `bbl set PROJECT KEY=VALUE…` | | Sidecar + bake into 3MF `project_settings` |
| `bbl get PROJECT KEY` | | Sidecar, then 3MF, then flattened presets |
| `bbl config keys` | `--group quality\|strength\|speed\|support\|others` | Process → Global schema + enums |
| `bbl config show PROJECT` | `--group` | Live values from the 3MF |
| `bbl config get PROJECT KEY` | | One key + group + choices |
| `bbl config set PROJECT KEY=VALUE…` | | Same bake as `bbl set` |
| `bbl check PATH` | `--watertight --bbox W,D,H --bbox-tol --min-feature --max-volumes` | Mesh + settings-vs-geometry; exit 2 if blocking |
| `bbl mesh assert PATH` | `--watertight --bbox --min-feature --max-volumes` | CAD regression asserts |
| `bbl inspect PROJECT` | | Layers / time / grams / sanity; exit 2 if not sliced |
| `bbl advise [PROJECT]` | `--defect --hms` | Suggested `config set` assignments |
| `bbl project objects PROJECT` | | Plate object ids for `print skip` |
| `bbl slice PROJECT` | `--plate 0` `-o out.gcode.3mf` `--timeout 600` | Isolated cwd, xvfb, official `--slice` |
| `bbl estimate PROJECT` | | `slice_info` / result.json; errors if not sliced |

Dotted keys: `process.layer_height`, `filament[0].nozzle_temperature`, `printer.nozzle_diameter`, or bare `enable_support`.

## device

Identity on every command except `discover`: `--ip --serial --access-code --name --model --timeout --dry-run --confirm/--yes`.

Env: `BAMBU_IP`, `BAMBU_SERIAL`, `BAMBU_ACCESS_CODE`, `BAMBU_PRINTER`, `BAMBU_MODEL`.

| Command | Flags | Notes |
|---|---|---|
| `bbl device discover` | `--timeout` | SSDP 1990/2021, no access code |
| `bbl device add` | `--ip --serial --access-code --name --model` | `~/.config/bbl/printers.toml` mode 0600 |
| `bbl device ls` | | Saved profiles (code redacted) |
| `bbl device status` | identity | MQTT `pushall` + `get_version` (raw) |
| `bbl device summary` | identity | Compact job/AMS/HMS/write-capability for agents |
| `bbl device ready [PROJECT]` | `--skip-ams` | Preflight; exit 2 if not safe to start. Humidity HMS is advisory. |
| `bbl device match PROJECT` | | Map 3MF filaments onto AMS slots |
| `bbl device watch` | `--follow` `--count N` `--until done\|error\|idle` `--until-timeout` | Stream, or wait for a terminal state |
| `bbl device ams` | | Slots / humidity / remain |
| `bbl device info` | | Modules + camera proto guess |
| `bbl device hms` | `--clear` | `hms[]` + `print_error`; `--clear` sends `clean_print_error` |
| `bbl device speed PROFILE` | `silent\|standard\|sport\|ludicrous` | MQTT `print_speed` (write needs `--confirm`) |
| `bbl device lights [on\|off\|status]` | `--node chamber_light` | `ledctrl` (write needs `--confirm`) |
| `bbl device gcode "G28"` | `--force` | `gcode_line`; refuses M109/M190 |
| `bbl device files ls` | `--path /cache` | FTPS NLST/LIST |
| `bbl device files push LOCAL` | `--dest /cache/name.gcode.3mf` | FTPS STOR |
| `bbl device print start FILE` | `--plate 1 --use-ams --ams-mapping 0 --timelapse --no-bed-level --no-flow-cali --no-vibration-cali --no-layer-inspect --dest --confirm --force` | Preflight then upload + `project_file` |
| `bbl device print skip IDS` | `--confirm` | MQTT `skip_objects`; ids from `project objects` |
| `bbl device print pause\|resume\|stop` | `--confirm` | QoS 1 |
| `bbl device camera snap` | `-o snap.jpg --mode jpeg\|rtsps` | :6000 JPEG or ffmpeg RTSPS :322 |

Writes need **LAN Only + Developer Mode**. `--dry-run` prints the payload and does not connect.
