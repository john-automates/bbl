"""typer CLI: bbl. JSON is first-class via global --json."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

import typer

from bbl import __version__
from bbl.output import STATE, emit, fail, log, remember_secret, vlog

app = typer.Typer(
    name="bbl",
    add_completion=False,
    no_args_is_help=True,
    help="Agent-facing CLI for Bambu Studio + Bambu printers.",
)

studio_app = typer.Typer(add_completion=False, no_args_is_help=False, invoke_without_command=True)
presets_app = typer.Typer(add_completion=False, no_args_is_help=True)
catalog_app = typer.Typer(add_completion=False, no_args_is_help=False, invoke_without_command=True)
project_app = typer.Typer(add_completion=False, no_args_is_help=True)
config_app = typer.Typer(add_completion=False, no_args_is_help=True)
mesh_app = typer.Typer(add_completion=False, no_args_is_help=True)
device_app = typer.Typer(add_completion=False, no_args_is_help=True)
files_app = typer.Typer(add_completion=False, no_args_is_help=True)
print_app = typer.Typer(add_completion=False, no_args_is_help=True)

app.add_typer(studio_app, name="studio", help="Official Bambu Studio binary.")
app.add_typer(presets_app, name="presets", help="System/user preset list and flatten.")
app.add_typer(catalog_app, name="catalog", help="PrintConfig keys from flattened defaults.")
app.add_typer(project_app, name="project", help="Create and inspect 3MF projects.")
app.add_typer(config_app, name="config", help="Process → Global and any PrintConfig key.")
app.add_typer(mesh_app, name="mesh", help="Mesh quality asserts for CAD regressions.")
app.add_typer(device_app, name="device", help="LAN MQTT/FTPS/camera (LAN Only + Developer Mode).")
device_app.add_typer(files_app, name="files", help="FTPS :990 file list/push/pull.")
device_app.add_typer(print_app, name="print", help="Start/pause/resume/stop a print.")


@app.callback()
def _root(
    json_out: bool = typer.Option(False, "--json", help="Emit a single JSON object on stdout."),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Log details to stderr."),
) -> None:
    STATE.json_mode = json_out
    STATE.verbose = verbose


def _kind(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    from bbl.presets import KIND_ALIASES

    key = value.lower()
    if key not in KIND_ALIASES:
        raise typer.BadParameter("type must be printer|machine|filament|process")
    return KIND_ALIASES[key]


# ----- top-level -----

@app.command("version")
def cmd_version() -> None:
    """Show bbl and official Studio versions."""
    studio_ver = None
    binary = None
    try:
        from bbl.studio import resolve_studio, studio_help_raw

        binary = str(resolve_studio())
        help_txt = studio_help_raw()
        for line in help_txt.splitlines():
            if line.startswith("BambuStudio-"):
                studio_ver = line.split(":")[0].strip()
                break
    except Exception as exc:  # noqa: BLE001
        studio_ver = f"unavailable ({exc})"
    emit(
        {"ok": True, "bbl": __version__, "studio": studio_ver, "binary": binary},
        f"bbl {__version__}\nstudio {studio_ver or '?'}\nbinary {binary or '?'}",
    )


@app.command("doctor")
def cmd_doctor(
    no_device: bool = typer.Option(False, "--no-device", help="Skip SSDP/MQTT probes."),
    timeout: float = typer.Option(4.0, "--timeout"),
) -> None:
    """Find Studio, profiles, ffmpeg, saved printers, and probe the LAN."""
    from bbl.inspect import run_doctor

    rec = run_doctor(try_device=not no_device, timeout=timeout)
    lines = [f"{'ok' if c['ok'] else 'FAIL':4} {c['name']:14} {c['detail']}" for c in rec["checks"]]
    emit(rec, "\n".join(lines) + f"\n{rec['summary']}", summary=rec["summary"], next_cmds=rec.get("next"))


@studio_app.callback(invoke_without_command=True)
def studio_root(
    ctx: typer.Context,
    help_raw: bool = typer.Option(False, "--help-raw", help="Pass through official --help."),
) -> None:
    if help_raw:
        from bbl.studio import studio_help_raw

        text = studio_help_raw()
        emit({"ok": True, "help": text}, text)
        raise typer.Exit(0)
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())
        raise typer.Exit(0)


@studio_app.command("which")
def studio_which() -> None:
    """Resolve the official bambu-studio binary."""
    from bbl.studio import resolve_profiles_root, resolve_studio

    try:
        binary = resolve_studio()
        profiles = resolve_profiles_root()
    except FileNotFoundError as exc:
        fail(str(exc))
    emit(
        {"ok": True, "binary": str(binary), "profiles": str(profiles)},
        f"{binary}\nprofiles: {profiles}",
    )


# ----- presets -----

@presets_app.command("list")
def presets_list(
    type_: Optional[str] = typer.Option(None, "--type", help="printer|filament|process"),
    machine: Optional[str] = typer.Option(None, "--machine", help="Filter by compatible printer."),
    all_presets: bool = typer.Option(False, "--all", help="Include abstract fdm_* parents."),
) -> None:
    from bbl.presets import build_index, list_presets

    kind = _kind(type_)
    idx = build_index()
    rows = list_presets(idx, kind=kind, machine=machine, include_abstract=all_presets)  # type: ignore[arg-type]
    lines = [f"{r['type']:10} {r['name']}" for r in rows]
    emit({"ok": True, "count": len(rows), "presets": rows}, "\n".join(lines) or "(none)")


@presets_app.command("show")
def presets_show(
    name: str = typer.Argument(..., help="Preset name (resolved, then flattened)."),
    type_: Optional[str] = typer.Option(None, "--type"),
    machine: Optional[str] = typer.Option(None, "--machine"),
    raw: bool = typer.Option(False, "--raw", help="Do not prepare_for_cli rewrite."),
) -> None:
    from bbl.presets import build_index, flatten_name, prepare_for_cli, resolve_preset

    idx = build_index()
    kind = _kind(type_)
    try:
        rec = resolve_preset(name, idx, kind=kind, machine=machine)  # type: ignore[arg-type]
        flat = flatten_name(rec.name, idx)
        if not raw and rec.kind:
            flat = prepare_for_cli(flat, rec.kind, rec.name, machine_leaf=machine, index=idx)
    except ValueError as exc:
        fail(str(exc))
    emit(
        {"ok": True, "name": rec.name, "type": rec.kind, "path": str(rec.path), "preset": flat},
        json.dumps(flat, indent=2, ensure_ascii=False),
    )


@presets_app.command("flatten")
def presets_flatten(
    file: Path = typer.Argument(..., exists=True, readable=True),
    output: Optional[Path] = typer.Option(None, "-o", "--output"),
) -> None:
    from bbl.presets import build_index, flatten_file, prepare_for_cli, write_json

    idx = build_index()
    try:
        flat = flatten_file(file, idx)
        kind = flat.get("type") if flat.get("type") in ("machine", "filament", "process") else None
        if kind:
            flat = prepare_for_cli(flat, kind, str(flat.get("name") or file.stem), index=idx)
    except ValueError as exc:
        fail(str(exc))
    if output:
        write_json(output, flat)
    emit(
        {"ok": True, "name": flat.get("name"), "keys": len(flat), "preset": flat, "output": str(output) if output else None},
        json.dumps(flat, indent=2, ensure_ascii=False),
    )


# ----- catalog -----

@catalog_app.callback(invoke_without_command=True)
def catalog_root(
    ctx: typer.Context,
    type_: Optional[str] = typer.Option(None, "--type", help="process|machine|filament"),
) -> None:
    if ctx.invoked_subcommand is not None:
        return
    from bbl.catalog import build_catalog

    kind = _kind(type_)
    cat = build_catalog(kind=kind)  # type: ignore[arg-type]
    rows = sorted(cat.values(), key=lambda r: r["key"])
    lines = [f"{r['key']:40} {','.join(r['applies_to']):20} default={r['default']!r}"[:160] for r in rows]
    emit({"ok": True, "count": len(rows), "keys": rows}, "\n".join(lines))
    raise typer.Exit(0)


@catalog_app.command("get")
def catalog_get(key: str = typer.Argument(...)) -> None:
    from bbl.catalog import get_key

    rec = get_key(key)
    if not rec:
        fail(f"unknown catalog key: {key}", key=key)
    emit({"ok": True, "key": rec}, f"{rec['key']}\napplies_to: {', '.join(rec['applies_to'])}\ndefault: {rec['default']!r}\nsource: {rec['source_preset']}")


# ----- project -----

def _split_csv_ints(raw: str) -> list[int]:
    return [int(x) for x in raw.split(",") if x.strip() != ""]


@project_app.command("create")
def project_create(
    models: list[Path] = typer.Option(..., "--from", help="Input STL/3MF/OBJ. Repeat for several parts."),
    printer: str = typer.Option(..., "--printer", help='e.g. "Bambu Lab P1S 0.4 nozzle"'),
    process: str = typer.Option(..., "--process"),
    filaments: list[str] = typer.Option(..., "--filament", help="Repeat or comma-separate for multi-color."),
    output: Path = typer.Option(..., "-o", "--output"),
    filament_ids: Optional[str] = typer.Option(None, "--filament-ids", help="1-based Studio ids, e.g. 3,2,1"),
    assemble: Optional[list[str]] = typer.Option(None, "--assemble", help="0-based model indices to fuse, e.g. 0,1"),
    preview: Optional[Path] = typer.Option(None, "--preview", help="Write plate PNG if Studio produced one."),
) -> None:
    from bbl.agent import next_after_create
    from bbl.project import create_project

    fila: list[str] = []
    for item in filaments:
        fila.extend([x.strip() for x in item.split(",") if x.strip()])
    groups = [_split_csv_ints(g) for g in (assemble or [])] or None
    ids = _split_csv_ints(filament_ids) if filament_ids else None
    try:
        result = create_project(
            models,
            printer=printer,
            process=process,
            filament=fila,
            output=output,
            filament_ids=ids,
            assemble=groups,
            preview=preview,
        )
    except (FileNotFoundError, ValueError) as exc:
        fail(str(exc))
    if not result.get("ok") or not result.get("output"):
        fail(
            result.get("message") or "project create failed",
            code=result.get("returncode") or 1,
            cli_code=result.get("cli_code"),
            studio=result,
        )
    emit(
        {
            "ok": True,
            "output": result["output"],
            "models": result.get("models"),
            "resolved": result.get("resolved"),
            "elapsed_s": result.get("elapsed_s"),
            "assemble": result.get("assemble"),
            "preview": result.get("preview"),
        },
        f"wrote {result['output']}\n"
        f"machine={result['resolved']['machine']}\n"
        f"process={result['resolved']['process']}\n"
        f"filament={', '.join(result['resolved']['filaments'])}",
        summary=f"created {result['output']}",
        next_cmds=next_after_create(result["output"]),
    )


@project_app.command("preview")
def project_preview(
    project: Path = typer.Argument(..., exists=True),
    output: Path = typer.Option(..., "-o", "--output"),
    plate: int = typer.Option(1, "--plate"),
) -> None:
    from bbl.threemf import extract_plate_preview

    try:
        rec = extract_plate_preview(project, output, plate=plate)
    except FileNotFoundError as exc:
        fail(str(exc))
    emit(rec, f"wrote {rec['output']} from {rec['source']}", summary=f"preview {rec['output']}")


@project_app.command("info")
def project_info_cmd(project: Path = typer.Argument(..., exists=True)) -> None:
    from bbl.project import project_info

    info = project_info(project)
    side = info.get("sidecar") or {}
    meta = info.get("metadata") or {}
    human = (
        f"{info['project']}\n"
        f"machine: {side.get('machine')}\n"
        f"process: {side.get('process')}\n"
        f"filaments: {side.get('filaments')}\n"
        f"sliced: {meta.get('sliced')}  gcode: {meta.get('gcode_files')}\n"
        f"overrides: {side.get('overrides')}"
    )
    stdout = ((info.get("studio_info") or {}).get("stdout") or "").strip()
    if stdout:
        human += "\n\n--info--\n" + stdout
    emit({"ok": True, **info}, human)


@app.command("set")
def cmd_set(
    project: Path = typer.Argument(..., exists=True),
    assignments: list[str] = typer.Argument(..., help="KEY=VALUE (dotted Studio keys ok)"),
) -> None:
    from bbl.project import set_keys

    try:
        rec = set_keys(project, assignments)
    except (FileNotFoundError, ValueError) as exc:
        fail(str(exc))
    for w in rec.get("warnings") or []:
        log("warning: " + w)
    from bbl.agent import next_after_set

    emit(
        rec,
        "set " + " ".join(assignments) + f"\nsidecar {rec['sidecar']}" + ("\nbaked into 3mf" if rec.get("baked") else ""),
        summary=f"set {len(assignments)} key(s) on {project.name}",
        next_cmds=next_after_set(str(project)),
    )


@app.command("get")
def cmd_get(
    project: Path = typer.Argument(..., exists=True),
    key: str = typer.Argument(...),
) -> None:
    from bbl.project import get_key

    try:
        rec = get_key(project, key)
    except (FileNotFoundError, ValueError) as exc:
        fail(str(exc))
    if not rec.get("ok"):
        fail(rec.get("error") or "not found", key=key)
    emit(rec, f"{rec['key']} = {rec['value']!r}  ({rec.get('source')})")


@config_app.command("keys")
def config_keys(
    group: Optional[str] = typer.Option(None, "--group", help="quality|strength|speed|support|others"),
) -> None:
    """List Process → Global keys the agent can set, with enums."""
    from bbl.settings import PROCESS_GROUPS, schema

    try:
        rows = schema(group=group)
    except ValueError as exc:
        fail(str(exc))
    lines = [f"{r['group']:10} {r['key']:40} {','.join(r.get('choices') or [])}" for r in rows]
    emit(
        {"ok": True, "groups": list(PROCESS_GROUPS), "count": len(rows), "keys": rows},
        "\n".join(lines),
        summary=f"{len(rows)} process keys",
        next_cmds=["bbl --json config show PROJECT.3mf --group quality"],
    )


@config_app.command("show")
def config_show(
    project: Path = typer.Argument(..., exists=True),
    group: Optional[str] = typer.Option(None, "--group", help="quality|strength|speed|support|others"),
) -> None:
    """Current Process → Global values from the 3MF (what Studio will slice)."""
    from bbl.settings import show_process

    try:
        rec = show_process(project, group=group)
    except ValueError as exc:
        fail(str(exc))
    lines = []
    for row in rec["settings"]:
        mark = " " if row["present"] else "?"
        lines.append(f"{mark} {row['group']:10} {row['key']:36} {row['value']!r}")
    emit(rec, "\n".join(lines), summary=f"{rec['count']} keys ({group or 'all groups'})", next_cmds=[f"bbl --json config set {project} layer_height=0.2"])


@config_app.command("get")
def config_get(
    project: Path = typer.Argument(..., exists=True),
    key: str = typer.Argument(...),
) -> None:
    from bbl.keys import parse_dotted
    from bbl.project import get_key
    from bbl.settings import ENUMS, group_for

    try:
        rec = get_key(project, key)
    except (FileNotFoundError, ValueError) as exc:
        fail(str(exc))
    if not rec.get("ok"):
        fail(rec.get("error") or "not found", key=key)
    _, _, bare = parse_dotted(key)
    rec["group"] = group_for(bare)
    if bare in ENUMS:
        rec["choices"] = ENUMS[bare]
    emit(rec, f"{rec['key']} = {rec['value']!r}  ({rec.get('source')})", summary=f"{rec['key']}={rec['value']!r}")


@config_app.command("set")
def config_set(
    project: Path = typer.Argument(..., exists=True),
    assignments: list[str] = typer.Argument(..., help="KEY=VALUE — any PrintConfig key, e.g. layer_height=0.16"),
) -> None:
    """Set keys and bake them into the 3MF so Studio and `bbl slice` both see them."""
    from bbl.agent import next_after_set
    from bbl.project import set_keys

    try:
        rec = set_keys(project, assignments)
    except (FileNotFoundError, ValueError) as exc:
        fail(str(exc))
    for w in rec.get("warnings") or []:
        log("warning: " + w)
    emit(
        rec,
        "set " + " ".join(assignments) + ("\nbaked into 3mf" if rec.get("baked") else ""),
        summary=f"set {len(assignments)} key(s)",
        next_cmds=next_after_set(str(project)),
    )


@app.command("check")
def cmd_check(
    path: Path = typer.Argument(..., exists=True, help="STL or 3MF"),
    watertight: bool = typer.Option(False, "--watertight", help="Fail if the mesh is open"),
    bbox: Optional[str] = typer.Option(None, "--bbox", help="Expected W,D,H mm"),
    bbox_tol: float = typer.Option(0.8, "--bbox-tol"),
    min_feature: Optional[float] = typer.Option(None, "--min-feature", help="Fail if thinnest feature is smaller"),
    max_volumes: Optional[int] = typer.Option(None, "--max-volumes"),
) -> None:
    """Quality gate: mesh + settings-vs-geometry. Exit 2 if blocking."""
    from bbl.agent import next_after_check
    from bbl.quality import check_path

    try:
        rec = check_path(
            path,
            watertight=watertight,
            bbox=bbox,
            bbox_tol=bbox_tol,
            min_feature=min_feature,
            max_volumes=max_volumes,
        )
    except (FileNotFoundError, ValueError) as exc:
        fail(str(exc))
    lines = [f"score {rec['score']}  {'PASS' if rec['ok'] else 'FAIL'}"]
    for iss in rec.get("issues") or []:
        lines.append(f"{iss.get('severity', '?'):8} {iss.get('text')}")
    emit(
        rec,
        "\n".join(lines),
        summary=f"check {'ok' if rec['ok'] else 'failed'} score={rec['score']}",
        next_cmds=next_after_check(str(path), rec["ok"]),
    )
    if rec.get("blocking") or not rec.get("ok"):
        raise SystemExit(2)


@mesh_app.command("assert")
def mesh_assert(
    path: Path = typer.Argument(..., exists=True),
    watertight: bool = typer.Option(True, "--watertight/--no-watertight"),
    bbox: Optional[str] = typer.Option(None, "--bbox", help="Expected W,D,H mm"),
    bbox_tol: float = typer.Option(0.8, "--bbox-tol"),
    min_feature: Optional[float] = typer.Option(None, "--min-feature"),
    max_volumes: Optional[int] = typer.Option(1, "--max-volumes"),
) -> None:
    """CAD regression asserts (bbox, watertight, volume count)."""
    from bbl.quality import check_path

    rec = check_path(
        path,
        watertight=watertight,
        bbox=bbox,
        bbox_tol=bbox_tol,
        min_feature=min_feature,
        max_volumes=max_volumes,
    )
    emit(rec, rec.get("summary") or f"assert {'ok' if rec['ok'] else 'failed'}", summary=f"assert score={rec['score']}")
    if rec.get("asserts") or rec.get("blocking"):
        fail("mesh assert failed: " + "; ".join(rec.get("asserts") or ["blocking issues"]), code=2, **rec)


@app.command("inspect")
def cmd_inspect(project: Path = typer.Argument(..., exists=True)) -> None:
    """Slice/gcode verdict: layers, time, grams, sanity warnings."""
    from bbl.agent import next_after_inspect
    from bbl.gcodeinfo import inspect_project

    rec = inspect_project(project)
    g = rec.get("gcode") or {}
    est = rec.get("estimate") or {}
    human = (
        f"sliced={rec.get('sliced')} layers={g.get('layers')} z={g.get('max_z_mm')} "
        f"time={est.get('prediction')} g={est.get('weight')}"
    )
    if rec.get("warnings"):
        human += "\n" + "\n".join(rec["warnings"])
    emit(rec, human, summary=human, next_cmds=next_after_inspect(str(project), bool(rec.get("ok"))))
    if not rec.get("ok"):
        raise SystemExit(2)


@app.command("advise")
def cmd_advise(
    project: Optional[Path] = typer.Argument(None),
    defect: Optional[str] = typer.Option(None, "--defect", help="stringing|warping|spaghetti|first-layer|…"),
    hms: Optional[str] = typer.Option(None, "--hms", help="HMS id or text"),
) -> None:
    """Turn mesh/HMS/defect text into config set assignments."""
    from bbl.advise import advise
    from bbl.quality import check_path

    issues = []
    if project and project.is_file() and project.suffix.lower() in {".stl", ".3mf"}:
        try:
            issues = check_path(project).get("issues") or []
        except (FileNotFoundError, ValueError):
            issues = []
    rec = advise(issues=issues, defect=defect, extra=[hms] if hms else None)
    if project:
        rec["project"] = str(project)
        if rec.get("assignments"):
            rec["apply"] = f"bbl --json config set {project} " + " ".join(rec["assignments"])
    lines = [h["text"] for h in rec.get("hits") or []] or ["no matching advice"]
    if rec.get("assignments"):
        lines.append("set " + " ".join(rec["assignments"]))
    nxt = list(rec.get("next") or [])
    if rec.get("apply"):
        nxt = [rec["apply"], *nxt]
    emit(rec, "\n".join(lines), summary=rec.get("summary"), next_cmds=nxt)


@project_app.command("objects")
def project_objects(project: Path = typer.Argument(..., exists=True)) -> None:
    """List plate object ids for `device print skip`."""
    from bbl.threemf import list_plate_objects

    try:
        rec = list_plate_objects(project)
    except (FileNotFoundError, ValueError) as exc:
        fail(str(exc))
    lines = [f"{o.get('id')}  {o.get('name')}" for o in rec.get("objects") or []]
    emit(
        rec,
        "\n".join(lines) or "(no objects)",
        summary=f"{len(rec.get('objects') or [])} object(s)",
        next_cmds=[f"bbl --json device print skip IDS --confirm"],
    )


@app.command("slice")
def cmd_slice(
    project: Path = typer.Argument(..., exists=True),
    plate: int = typer.Option(0, "--plate", help="0=all plates, i=plate i"),
    output: Optional[Path] = typer.Option(None, "-o", "--output"),
    timeout: float = typer.Option(600.0, "--timeout"),
) -> None:
    from bbl.project import slice_project

    try:
        result = slice_project(project, plate=plate, output=output, timeout=timeout)
    except FileNotFoundError as exc:
        fail(str(exc))
    if not result.get("ok"):
        err = (result.get("stderr") or "") + (result.get("message") or "")
        extra = {}
        if "No valid nozzle" in err or "nozzle count" in err.lower():
            extra["hint"] = (
                "Official Studio CLI rejected the H2 nozzle map. Settings are baked; "
                "slice in Bambu Studio GUI or retry after a Studio update. Do not print this 3MF."
            )
        fail(
            result.get("message") or "slice failed",
            code=result.get("returncode") or 1,
            cli_code=result.get("cli_code"),
            result=result.get("result"),
            stdout_tail=(result.get("stdout") or "")[-2000:],
            stderr_tail=(result.get("stderr") or "")[-2000:],
            **extra,
        )
    est = result.get("estimate") or {}
    from bbl.agent import next_after_slice

    outp = result.get("output") or str(project)
    emit(
        {
            "ok": True,
            "output": result.get("output"),
            "elapsed_s": result.get("elapsed_s"),
            "resolved": result.get("resolved"),
            "overrides": result.get("overrides"),
            "estimate": est,
            "result": result.get("result"),
        },
        f"sliced {result.get('output')}\nelapsed {result.get('elapsed_s')}s\nestimate {est}",
        summary=f"sliced {outp}",
        next_cmds=next_after_slice(outp),
    )


@app.command("estimate")
def cmd_estimate(project: Path = typer.Argument(..., exists=True)) -> None:
    from bbl.project import estimate_project

    rec = estimate_project(project)
    if rec.get("needs_slice"):
        fail(rec.get("error") or "needs slice first", code=2, **rec)
    emit(rec, f"prediction={rec.get('prediction')} weight={rec.get('weight')}\nplates: {rec.get('plates')}")


# ----- device identity on the group -----

@device_app.callback()
def _device_opts(
    ctx: typer.Context,
    ip: Optional[str] = typer.Option(None, "--ip", envvar="BAMBU_IP"),
    serial: Optional[str] = typer.Option(None, "--serial", envvar="BAMBU_SERIAL"),
    access_code: Optional[str] = typer.Option(None, "--access-code", envvar="BAMBU_ACCESS_CODE"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model", envvar="BAMBU_MODEL"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    timeout: float = typer.Option(8.0, "--timeout"),
) -> None:
    remember_secret(access_code)
    ctx.obj = {
        "ip": ip,
        "serial": serial,
        "access_code": access_code,
        "name": name,
        "model": model,
        "dry_run": dry_run,
        "confirm": confirm,
        "timeout": timeout,
    }



def _merge_ident(
    ctx: typer.Context,
    *,
    ip: Optional[str] = None,
    serial: Optional[str] = None,
    access_code: Optional[str] = None,
    name: Optional[str] = None,
    model: Optional[str] = None,
    dry_run: bool = False,
    confirm: bool = False,
    timeout: Optional[float] = None,
) -> None:
    parent = _flags(ctx)
    remember_secret(access_code or parent.get("access_code"))
    ctx.obj = {
        "ip": ip or parent.get("ip"),
        "serial": serial or parent.get("serial"),
        "access_code": access_code or parent.get("access_code"),
        "name": name or parent.get("name"),
        "model": model or parent.get("model"),
        "dry_run": bool(dry_run or parent.get("dry_run")),
        "confirm": bool(confirm or parent.get("confirm")),
        "timeout": timeout if timeout is not None else parent.get("timeout") or 8.0,
    }


def _ident(ctx: typer.Context):
    from bbl.config import resolve_identity

    o = _flags(ctx)
    try:
        return resolve_identity(
            ip=o.get("ip"),
            serial=o.get("serial"),
            access_code=o.get("access_code"),
            name=o.get("name"),
            model=o.get("model"),
        )
    except ValueError as exc:
        fail(str(exc))


def _publish_write(ctx: typer.Context, payload: dict, label: str) -> None:
    from bbl.device import MqttSession, require_confirm

    flags = _flags(ctx)
    if flags.get("dry_run"):
        emit({"ok": True, "dry_run": True, "payload": payload}, json.dumps(payload, indent=2))
        return
    require_confirm(bool(flags.get("confirm")), label)
    ident = _ident(ctx)
    sess = MqttSession(ident, timeout=float(flags.get("timeout") or 8))
    try:
        sess.connect()
        sess.publish(payload)
        emit({"ok": True, "payload": payload}, label, summary=label)
    except Exception as exc:  # noqa: BLE001
        fail(f"{label} failed: {exc}")
    finally:
        sess.close()


def _flags(ctx: typer.Context) -> dict:
    cur: typer.Context | None = ctx
    while cur is not None:
        if isinstance(cur.obj, dict) and cur.obj:
            return cur.obj
        cur = cur.parent
    return {}


@device_app.command("discover")
def device_discover(
    timeout: float = typer.Option(3.0, "--timeout"),
) -> None:
    from bbl.device import discover

    printers = discover(timeout=timeout)
    if not printers:
        emit(
            {"ok": True, "printers": [], "message": "No Bambu printers on SSDP UDP 1990/2021 (timeout). Same LAN required; access code is not in SSDP."},
            "No Bambu printers discovered via SSDP (UDP 1990/2021) before timeout.\n"
            "They must share this LAN. Access code is not advertised — use --access-code or `bbl device add`.",
        )
        return
    lines = [f"{p.get('ip'):15} {p.get('serial'):16} {p.get('model'):12} {p.get('name')}  bind={p.get('bind')} connect={p.get('connect')}" for p in printers]
    emit({"ok": True, "printers": printers}, "\n".join(lines))


@device_app.command("add")
def device_add(
    ctx: typer.Context,
    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: str = typer.Option(..., "--name"),
    model: Optional[str] = typer.Option(None, "--model"),
) -> None:
    from bbl.config import PrinterProfile, save_printer

    o = ctx.obj or {}
    ip_f = ip or o.get("ip")
    serial_f = serial or o.get("serial")
    code_f = access_code or o.get("access_code")
    if not ip_f or not serial_f or not code_f:
        fail("device add requires --ip --serial --access-code --name")
    remember_secret(code_f)
    path = save_printer(PrinterProfile(name=name, ip=ip_f, serial=serial_f, access_code=code_f, model=model or ""))
    emit({"ok": True, "path": str(path), "name": name, "ip": ip_f, "serial": serial_f}, f"saved {name} -> {path} (mode 0600)")


@device_app.command("ls")
def device_ls() -> None:
    from bbl.config import load_printers

    printers = {n: p.redacted() for n, p in load_printers().items()}
    lines = [f"{n:12} {p['ip']:15} {p['serial']}" for n, p in printers.items()]
    emit({"ok": True, "printers": printers}, "\n".join(lines) or "(no saved printers)")


def _discover_for(ident) -> dict | None:
    try:
        from bbl.device import discover
        from bbl.inspect import find_discover_for_serial

        found = discover(timeout=2.0)
        return find_discover_for_serial(ident.serial, found)
    except Exception:  # noqa: BLE001
        return None


@device_app.command("summary")
def device_summary(
    ctx: typer.Context,
    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    """Compact machine state for agents: job, AMS, HMS text, write capability."""
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    from bbl.agent import next_after_summary
    from bbl.device import mqtt_snapshot
    from bbl.inspect import build_summary

    flags = _flags(ctx)
    if flags.get("dry_run"):
        emit({"ok": True, "dry_run": True, "op": "summary"}, "dry-run: device summary")
        return
    ident = _ident(ctx)
    try:
        snap = mqtt_snapshot(ident, timeout=float(flags.get("timeout") or 8))
    except Exception as exc:  # noqa: BLE001
        fail(f"summary failed: {exc}")
    rec = build_summary(
        snap.get("print") or {},
        snap.get("version"),
        discover=_discover_for(ident),
        model=ident.model,
    )
    rec["printer"] = ident.redacted()
    lines = [
        rec["summary"],
        f"bed {rec.get('bed_c')}/{rec.get('bed_target_c')}C  nozzle {rec.get('nozzle_c')}/{rec.get('nozzle_target_c')}C",
        rec.get("write_note") or "",
    ]
    for h in rec.get("hms") or []:
        lines.append(f"HMS {h['id']}: {h['text']}")
    emit(rec, "\n".join(x for x in lines if x), summary=rec["summary"], next_cmds=next_after_summary(rec.get("state") or ""))


@device_app.command("ready")
def device_ready(
    ctx: typer.Context,
    project: Optional[Path] = typer.Argument(None, help="Sliced .gcode.3mf to check against AMS."),
    skip_ams: bool = typer.Option(False, "--skip-ams"),
    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    """Preflight: idle, HMS, write mode, AMS match, sliced project."""
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    from bbl.agent import next_after_ready
    from bbl.device import mqtt_snapshot
    from bbl.inspect import assess_ready

    flags = _flags(ctx)
    if flags.get("dry_run"):
        emit({"ok": True, "dry_run": True, "op": "ready"}, "dry-run: device ready")
        return
    ident = _ident(ctx)
    try:
        snap = mqtt_snapshot(ident, timeout=float(flags.get("timeout") or 8))
    except Exception as exc:  # noqa: BLE001
        fail(f"ready failed: {exc}")
    rec = assess_ready(
        snap.get("print") or {},
        project=project,
        version=snap.get("version"),
        discover=_discover_for(ident),
        model=ident.model,
        skip_ams=skip_ams,
    )
    rec["printer"] = ident.redacted()
    human = rec["summary"]
    if rec.get("reasons"):
        human += "\n" + "\n".join(f"- {r}" for r in rec["reasons"])
    emit(rec, human, summary=rec["summary"], next_cmds=next_after_ready(bool(rec.get("ready")), str(project) if project else None))
    if not rec.get("ready"):
        raise typer.Exit(2)


@device_app.command("match")
def device_match(
    ctx: typer.Context,
    project: Path = typer.Argument(..., exists=True),
    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    """Map project filaments onto AMS slots by color and type."""
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    from bbl.device import mqtt_snapshot
    from bbl.inspect import match_ams

    flags = _flags(ctx)
    if flags.get("dry_run"):
        emit({"ok": True, "dry_run": True, "op": "ams match"}, "dry-run: ams match")
        return
    ident = _ident(ctx)
    try:
        snap = mqtt_snapshot(ident, timeout=float(flags.get("timeout") or 8))
    except Exception as exc:  # noqa: BLE001
        fail(f"match failed: {exc}")
    rec = match_ams(snap.get("print") or {}, project)
    rec["printer"] = ident.redacted()
    nxt = []
    if rec.get("ok") and rec.get("ams_mapping_flag"):
        nxt = [f"bbl --json device print start {project} --use-ams --ams-mapping {rec['ams_mapping_flag']} --confirm"]
    else:
        nxt = ["bbl --json device ams", "bbl --json device summary"]
    emit(rec, rec["summary"] + ("\n" + "\n".join(rec.get("warnings") or []) if rec.get("warnings") else ""), summary=rec["summary"], next_cmds=nxt)


@device_app.command("status")
def device_status(
    ctx: typer.Context,
    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    from bbl.device import fmt_status, mqtt_snapshot, payload_get_version, payload_pushall

    flags = _flags(ctx)
    if flags.get("dry_run"):
        emit(
            {"ok": True, "dry_run": True, "ops": [payload_pushall(), payload_get_version()]},
            json.dumps({"pushall": payload_pushall(), "get_version": payload_get_version()}, indent=2),
        )
        return
    ident = _ident(ctx)
    try:
        snap = mqtt_snapshot(ident, timeout=float(flags.get("timeout") or 8))
    except Exception as exc:  # noqa: BLE001
        fail(f"mqtt status failed: {exc}")
    emit({"ok": True, "printer": ident.redacted(), **snap}, fmt_status(snap.get("print") or {}, snap.get("version")))


@device_app.command("watch")
def device_watch(
    ctx: typer.Context,
    follow: bool = typer.Option(False, "--follow", help="Keep streaming until interrupted."),
    count: int = typer.Option(3, "--count", help="Reports to print before exit (unless --follow)."),
    until: Optional[str] = typer.Option(None, "--until", help="done|error|idle — exit when reached."),
    until_timeout: float = typer.Option(0.0, "--until-timeout", help="Seconds to wait for --until (0=forever)."),

    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    from bbl.device import MqttSession, fmt_status, payload_pushall, payload_start_push

    flags = _flags(ctx)
    if flags.get("dry_run"):
        emit({"ok": True, "dry_run": True, "op": "subscribe device/{serial}/report"}, "dry-run: subscribe report topic")
        return
    ident = _ident(ctx)
    goal = (until or "").lower().strip()
    if goal and goal not in ("done", "error", "idle"):
        fail("--until must be done|error|idle")
    import time

    from bbl.inspect import build_summary

    sess = MqttSession(ident, timeout=float(flags.get("timeout") or 8))
    reached = None
    try:
        sess.connect()
        sess.publish(payload_start_push())
        sess.publish(payload_pushall("1"))
        seen = 0
        last_len = 0
        deadline = time.time() + until_timeout if until_timeout else None
        while True:
            if len(sess.reports) > last_len:
                for rec in sess.reports[last_len:]:
                    if STATE.json_mode and not goal:
                        emit({"ok": True, "report": rec}, None)
                    else:
                        pr = rec.get("print") or {}
                        if (not STATE.json_mode) and (pr.get("command") == "push_status" or pr.get("gcode_state")):
                            typer.echo(fmt_status(pr if pr.get("gcode_state") else sess.state))
                            typer.echo("---")
                    seen += 1
                last_len = len(sess.reports)
                if goal:
                    summ = build_summary(sess.state or {}, sess.version, model=ident.model)
                    st = (summ.get("state") or "").upper()
                    if goal == "done" and st in ("FINISH", "FAILED"):
                        reached = st
                        break
                    if goal == "idle" and st in ("IDLE", "FINISH"):
                        reached = st
                        break
                    if goal == "error" and (summ.get("print_error") not in (0, None, "0") or st == "FAILED"):
                        reached = "error"
                        break
                elif not follow and seen >= count:
                    break
            if not goal and not follow and seen >= count:
                break
            if deadline and time.time() > deadline:
                fail("watch --until timed out", code=3, until=goal)
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    except Exception as exc:  # noqa: BLE001
        fail(f"watch failed: {exc}")
    finally:
        sess.close()
    if goal:
        final = build_summary(sess.state or {}, sess.version, model=ident.model)
        emit(
            {"ok": True, "until": goal, "reached": reached, "reports": seen, **final},
            f"until {goal} -> {reached or final.get('state')} ({seen} reports)",
            summary=final.get("summary"),
            next_cmds=["bbl --json device summary"],
        )
        if reached == "error" or (final.get("state") or "").upper() == "FAILED":
            raise typer.Exit(2)
        return
    if not STATE.json_mode:
        emit({"ok": True, "reports": seen}, f"received {seen} reports")


@device_app.command("ams")
def device_ams(
    ctx: typer.Context,
    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    from bbl.device import fmt_ams, mqtt_snapshot

    flags = _flags(ctx)
    if flags.get("dry_run"):
        emit({"ok": True, "dry_run": True, "op": "pushall -> ams"}, "dry-run: MQTT pushall, print ams.*")
        return
    ident = _ident(ctx)
    try:
        snap = mqtt_snapshot(ident, timeout=float(flags.get("timeout") or 8))
    except Exception as exc:  # noqa: BLE001
        fail(f"ams failed: {exc}")
    emit({"ok": True, "ams": (snap.get("print") or {}).get("ams"), "vt_tray": (snap.get("print") or {}).get("vt_tray")}, fmt_ams(snap.get("print") or {}))


@device_app.command("info")
def device_info(
    ctx: typer.Context,
    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    from bbl.device import guess_camera_mode, mqtt_snapshot

    flags = _flags(ctx)
    ident = _ident(ctx) if not flags.get("dry_run") else None
    if flags.get("dry_run"):
        emit({"ok": True, "dry_run": True, "op": "get_version + pushall"}, "dry-run: info.get_version")
        return
    assert ident is not None
    try:
        snap = mqtt_snapshot(ident, timeout=float(flags.get("timeout") or 8))
    except Exception as exc:  # noqa: BLE001
        fail(f"info failed: {exc}")
    model = ident.model or ((snap.get("print") or {}).get("device") or {})
    emit(
        {
            "ok": True,
            "printer": ident.redacted(),
            "version": snap.get("version"),
            "camera": guess_camera_mode(ident.model),
            "print_error": (snap.get("print") or {}).get("print_error"),
            "fun": (snap.get("print") or {}).get("fun"),
        },
        json.dumps({"version": snap.get("version"), "camera": guess_camera_mode(ident.model)}, indent=2),
    )


@device_app.command("hms")
def device_hms(
    ctx: typer.Context,
    clear: bool = typer.Option(False, "--clear", help="Send clean_print_error (needs --confirm)"),
    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    if clear:
        from bbl.device import payload_clean_print_error

        _publish_write(ctx, payload_clean_print_error(), "hms clear")
        return
    from bbl.device import fmt_hms, mqtt_snapshot

    flags = _flags(ctx)
    if flags.get("dry_run"):
        emit({"ok": True, "dry_run": True, "op": "read hms[] + print_error"}, "dry-run: hms from push_status")
        return
    ident = _ident(ctx)
    try:
        snap = mqtt_snapshot(ident, timeout=float(flags.get("timeout") or 8))
    except Exception as exc:  # noqa: BLE001
        fail(f"hms failed: {exc}")
    pr = snap.get("print") or {}
    from bbl.hms import decode_list

    decoded = decode_list(pr.get("hms") or [])
    emit(
        {"ok": True, "hms": decoded, "print_error": pr.get("print_error", 0)},
        fmt_hms(pr),
        summary=f"{len(decoded)} HMS alert(s)" if decoded else "no HMS alerts",
        next_cmds=["bbl --json device summary"],
    )


@device_app.command("lights")
def device_lights(
    ctx: typer.Context,
    action: Optional[str] = typer.Argument(None, help="on|off|status"),
    node: str = typer.Option("chamber_light", "--node"),

    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    from bbl.device import mqtt_snapshot, payload_ledctrl, live_or_dry

    flags = _flags(ctx)
    act = (action or "status").lower()
    if act not in ("on", "off", "status"):
        fail("lights action must be on|off|status")
    if act == "status" or flags.get("dry_run") and act == "status":
        if flags.get("dry_run"):
            emit({"ok": True, "dry_run": True, "op": "read lights_report"}, "dry-run: lights_report")
            return
        ident = _ident(ctx)
        snap = mqtt_snapshot(ident, timeout=float(flags.get("timeout") or 8))
        lights = (snap.get("print") or {}).get("lights_report") or []
        emit({"ok": True, "lights": lights}, json.dumps(lights, indent=2))
        return
    payload = payload_ledctrl(act, node=node)
    if flags.get("dry_run"):
        emit({"ok": True, "dry_run": True, "payload": payload}, json.dumps(payload, indent=2))
        return
    from bbl.device import require_confirm, MqttSession

    require_confirm(bool(flags.get("confirm")), f"lights {act}")
    ident = _ident(ctx)
    sess = MqttSession(ident, timeout=float(flags.get("timeout") or 8))
    try:
        sess.connect()
        sess.publish(payload)
        emit({"ok": True, "payload": payload}, f"lights {node} {act}")
    except Exception as exc:  # noqa: BLE001
        fail(f"lights failed: {exc}")
    finally:
        sess.close()


@device_app.command("gcode")
def device_gcode(
    ctx: typer.Context,
    gcode: str = typer.Argument(..., help='e.g. "G28"'),
    force: bool = typer.Option(False, "--force"),

    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    from bbl.device import BLOCKING_GCODE, MqttSession, payload_gcode_line, require_confirm

    flags = _flags(ctx)
    head = gcode.strip().split()[0].upper() if gcode.strip() else ""
    if head in BLOCKING_GCODE and not force:
        fail(f"{head} is blocking (M109/M190); refused. Use --force if you really mean it.")
    payload = payload_gcode_line(gcode)
    if flags.get("dry_run"):
        emit({"ok": True, "dry_run": True, "payload": payload}, json.dumps(payload, indent=2))
        return
    require_confirm(bool(flags.get("confirm")), "gcode")
    ident = _ident(ctx)
    sess = MqttSession(ident, timeout=float(flags.get("timeout") or 8))
    try:
        sess.connect()
        sess.publish(payload)
        emit({"ok": True, "payload": payload}, f"sent gcode {gcode!r}")
    except Exception as exc:  # noqa: BLE001
        fail(f"gcode failed: {exc}")
    finally:
        sess.close()


camera_app = typer.Typer(add_completion=False, no_args_is_help=True)
device_app.add_typer(camera_app, name="camera")


@camera_app.command("snap")
def device_camera_snap(
    ctx: typer.Context,
    output: Path = typer.Option(Path("snap.jpg"), "-o", "--output"),
    mode: Optional[str] = typer.Option(None, "--mode", help="jpeg|rtsps (default: guess from --model)"),

    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    from bbl.device import guess_camera_mode, snap_jpeg_6000, snap_rtsps

    flags = _flags(ctx)
    ident = None
    try:
        ident = _ident(ctx)
    except SystemExit:
        if flags.get("dry_run"):
            ident = None
        else:
            raise
    m = mode or guess_camera_mode((ident.model if ident else flags.get("model")) or "")
    if flags.get("dry_run"):
        emit(
            {"ok": True, "dry_run": True, "mode": m, "output": str(output)},
            f"dry-run: camera {m} -> {output}",
        )
        return
    assert ident is not None
    try:
        if m == "rtsps":
            snap_rtsps(ident.ip, ident.access_code, output)
        else:
            data = snap_jpeg_6000(ident.ip, ident.access_code)
            output.write_bytes(data)
    except Exception as exc:  # noqa: BLE001
        fail(f"camera snap failed: {exc}")
    emit({"ok": True, "output": str(output), "bytes": output.stat().st_size, "mode": m}, f"wrote {output} ({output.stat().st_size} bytes)")


@files_app.command("ls")
def files_ls(
    ctx: typer.Context,
    path: str = typer.Option("/cache", "--path"),

    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    from bbl.device import ImplicitFTP_TLS, MQTT_USER

    flags = _flags(ctx)
    if flags.get("dry_run"):
        emit({"ok": True, "dry_run": True, "op": "FTPS NLST/LIST", "path": path}, f"dry-run: FTPS LIST {path}")
        return
    ident = _ident(ctx)
    try:
        ftp = ImplicitFTP_TLS(ident.ip, MQTT_USER, ident.access_code, timeout=float(flags.get("timeout") or 15))
        try:
            names = ftp.nlst(path)
            listing = ftp.retrlines(path)
        finally:
            ftp.close()
    except Exception as exc:  # noqa: BLE001
        fail(f"ftps ls failed: {exc}")
    emit({"ok": True, "path": path, "names": names, "listing": listing}, "\n".join(listing or names) or "(empty)")


@files_app.command("push")
def files_push(
    ctx: typer.Context,
    local: Path = typer.Argument(..., exists=True, readable=True),
    dest: Optional[str] = typer.Option(None, "--dest", help="Remote path, default /cache/<name>"),

    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    from bbl.device import ImplicitFTP_TLS, MQTT_USER

    flags = _flags(ctx)
    remote = dest or f"/cache/{local.name}"
    if flags.get("dry_run"):
        emit({"ok": True, "dry_run": True, "op": "FTPS STOR", "local": str(local), "dest": remote}, f"dry-run: STOR {local} -> {remote}")
        return
    ident = _ident(ctx)
    try:
        ftp = ImplicitFTP_TLS(ident.ip, MQTT_USER, ident.access_code)
        try:
            ftp.stor(local, remote)
        finally:
            ftp.close()
    except Exception as exc:  # noqa: BLE001
        fail(f"ftps push failed: {exc}")
    emit({"ok": True, "dest": remote}, f"uploaded {local} -> {remote}")


@print_app.command("start")
def print_start(
    ctx: typer.Context,
    file: Path = typer.Argument(..., help="Local .gcode.3mf (uploaded) or remote name"),
    plate: int = typer.Option(1, "--plate"),
    use_ams: bool = typer.Option(False, "--use-ams"),
    ams_mapping: str = typer.Option("0", "--ams-mapping", help="Comma list, e.g. 0 or 0,1,-1"),
    timelapse: bool = typer.Option(False, "--timelapse"),
    no_bed_level: bool = typer.Option(False, "--no-bed-level"),
    no_flow_cali: bool = typer.Option(False, "--no-flow-cali"),
    no_vibration_cali: bool = typer.Option(False, "--no-vibration-cali"),
    no_layer_inspect: bool = typer.Option(False, "--no-layer-inspect"),
    dest: Optional[str] = typer.Option(None, "--dest"),
    force: bool = typer.Option(False, "--force", help="Skip device ready preflight."),

    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    from bbl.device import (
        ImplicitFTP_TLS,
        MQTT_USER,
        MqttSession,
        payload_project_file,
        require_confirm,
    )

    flags = _flags(ctx)
    mapping = [int(x) for x in ams_mapping.split(",") if x != ""]
    remote_name = dest or file.name
    ident_model = (flags.get("model") or "")
    payload = payload_project_file(
        remote_name,
        plate=plate,
        use_ams=use_ams,
        ams_mapping=mapping,
        timelapse=timelapse,
        bed_leveling=not no_bed_level,
        flow_cali=not no_flow_cali,
        vibration_cali=not no_vibration_cali,
        layer_inspect=not no_layer_inspect,
        model=ident_model,
    )
    if flags.get("dry_run"):
        extra = {"upload": str(file) if file.is_file() else None, "dest": remote_name}
        emit({"ok": True, "dry_run": True, "payload": payload, **extra}, json.dumps({"upload": extra, "payload": payload}, indent=2))
        return
    require_confirm(bool(flags.get("confirm")), "print start")
    ident = _ident(ctx)
    if file.is_file() and not force and not flags.get("dry_run"):
        from bbl.device import mqtt_snapshot as _snap
        from bbl.inspect import assess_ready

        try:
            pre = assess_ready(
                (_snap(ident, timeout=float(flags.get("timeout") or 8)).get("print") or {}),
                project=file,
                discover=_discover_for(ident),
                model=ident.model,
            )
        except Exception as exc:  # noqa: BLE001
            fail(f"preflight failed: {exc}")
        if not pre.get("ready"):
            fail(
                pre.get("summary") or "printer not ready",
                code=2,
                reasons=pre.get("reasons"),
                ams_match=pre.get("ams_match"),
                next=["bbl --json device ready " + str(file), "bbl --json device match " + str(file)],
            )
    payload = payload_project_file(
        remote_name,
        plate=plate,
        use_ams=use_ams,
        ams_mapping=mapping,
        timelapse=timelapse,
        bed_leveling=not no_bed_level,
        flow_cali=not no_flow_cali,
        vibration_cali=not no_vibration_cali,
        layer_inspect=not no_layer_inspect,
        model=ident.model or ident_model,
    )
    try:
        if file.is_file():
            ftp = ImplicitFTP_TLS(ident.ip, MQTT_USER, ident.access_code)
            try:
                ftp.stor(file, remote_name if remote_name.startswith("/") else "/" + remote_name)
            finally:
                ftp.close()
        sess = MqttSession(ident, timeout=float(flags.get("timeout") or 8))
        sess.connect()
        try:
            sess.publish(payload)
        finally:
            sess.close()
    except Exception as exc:  # noqa: BLE001
        fail(f"print start failed: {exc}")
    emit({"ok": True, "payload": payload, "uploaded": file.is_file()}, f"project_file sent for {remote_name} plate {plate}")


def _print_ctrl(ctx: typer.Context, action: str) -> None:
    from bbl.device import MqttSession, payload_pause, payload_resume, payload_stop, require_confirm

    flags = _flags(ctx)
    payload = {"pause": payload_pause, "resume": payload_resume, "stop": payload_stop}[action]()
    if flags.get("dry_run"):
        emit({"ok": True, "dry_run": True, "payload": payload}, json.dumps(payload, indent=2))
        return
    require_confirm(bool(flags.get("confirm")), f"print {action}")
    ident = _ident(ctx)
    sess = MqttSession(ident, timeout=float(flags.get("timeout") or 8))
    try:
        sess.connect()
        sess.publish(payload, qos=1)
        emit({"ok": True, "payload": payload}, f"print {action}")
    except Exception as exc:  # noqa: BLE001
        fail(f"print {action} failed: {exc}")
    finally:
        sess.close()


@print_app.command("skip")
def print_skip(
    ctx: typer.Context,
    ids: str = typer.Argument(..., help="Comma-separated object ids from `project objects`"),
    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    from bbl.device import payload_skip_objects

    obj_ids = _split_csv_ints(ids)
    if not obj_ids:
        fail("expected object ids, e.g. 2,3")
    _publish_write(ctx, payload_skip_objects(obj_ids), f"skip objects {obj_ids}")


@device_app.command("speed")
def device_speed(
    ctx: typer.Context,
    profile: str = typer.Argument(..., help="silent|standard|sport|ludicrous"),
    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    from bbl.device import SPEED_PROFILE, payload_print_speed

    key = profile.lower()
    if key not in SPEED_PROFILE:
        fail("speed must be silent|standard|sport|ludicrous")
    _publish_write(ctx, payload_print_speed(key), f"speed {key}")


@print_app.command("pause")
def print_pause(
    ctx: typer.Context,
    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    _print_ctrl(ctx, "pause")


@print_app.command("resume")
def print_resume(
    ctx: typer.Context,
    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    _print_ctrl(ctx, "resume")


@print_app.command("stop")
def print_stop(
    ctx: typer.Context,
    ip: Optional[str] = typer.Option(None, "--ip"),
    serial: Optional[str] = typer.Option(None, "--serial"),
    access_code: Optional[str] = typer.Option(None, "--access-code"),
    name: Optional[str] = typer.Option(None, "--name", "-n"),
    model: Optional[str] = typer.Option(None, "--model"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    confirm: bool = typer.Option(False, "--confirm", "--yes"),
    ident_timeout: Optional[float] = typer.Option(None, "--timeout"),
) -> None:
    _merge_ident(ctx, ip=ip, serial=serial, access_code=access_code, name=name, model=model, dry_run=dry_run, confirm=confirm, timeout=ident_timeout)
    _print_ctrl(ctx, "stop")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
