"""Agent-readable printer summary, AMS match, preflight, and doctor."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from bbl.hms import decode_list, severity
from bbl.studio import resolve_profiles_root, resolve_studio

IDLE_STATES = {"IDLE", "FINISH", "FAILED", ""}
BUSY_STATES = {"RUNNING", "PAUSE", "PREPARE", "SLICING"}


def _hex_to_rgb(value: str) -> tuple[int, int, int] | None:
    h = (value or "").strip().lstrip("#")
    if len(h) >= 8:
        h = h[:6]
    if len(h) != 6:
        return None
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return None


def color_distance(a: str, b: str) -> float:
    ra, rb = _hex_to_rgb(a), _hex_to_rgb(b)
    if not ra or not rb:
        return 999.0
    return ((ra[0] - rb[0]) ** 2 + (ra[1] - rb[1]) ** 2 + (ra[2] - rb[2]) ** 2) ** 0.5


def color_name(hex_color: str) -> str:
    rgb = _hex_to_rgb(hex_color)
    if not rgb:
        return hex_color or "-"
    palette = {
        "black": (0, 0, 0),
        "white": (255, 255, 255),
        "red": (193, 46, 31),
        "green": (0, 174, 66),
        "yellow": (255, 255, 0),
        "navy": (10, 41, 137),
        "blue": (0, 80, 200),
        "coral": (249, 93, 115),
        "orange": (230, 100, 20),
        "gray": (91, 101, 121),
        "teal": (0, 177, 183),
    }
    name, best = "color", 1e9
    for label, target in palette.items():
        d = sum((rgb[i] - target[i]) ** 2 for i in range(3)) ** 0.5
        if d < best:
            name, best = label, d
    return name


def parse_ams_trays(print_state: dict[str, Any]) -> list[dict[str, Any]]:
    ams = print_state.get("ams") or {}
    trays: list[dict[str, Any]] = []
    for unit in ams.get("ams") or []:
        if not isinstance(unit, dict):
            continue
        unit_id = int(unit.get("id") or 0)
        for tray in unit.get("tray") or []:
            if not isinstance(tray, dict):
                continue
            slot = int(tray.get("id") or 0)
            remain = tray.get("remain")
            try:
                remain_n = int(remain) if remain is not None else None
            except (TypeError, ValueError):
                remain_n = None
            weight = 0.0
            try:
                weight = float(tray.get("tray_weight") or 0)
            except (TypeError, ValueError):
                weight = 0.0
            grams = None
            if remain_n is not None and remain_n >= 0 and weight > 0:
                grams = round(weight * remain_n / 100.0, 1)
            color = str(tray.get("tray_color") or "")
            trays.append(
                {
                    "ams_id": unit_id,
                    "slot": slot,
                    "index": unit_id * 4 + slot,
                    "type": tray.get("tray_type") or "",
                    "brand": tray.get("tray_sub_brands") or "",
                    "color": color,
                    "color_name": color_name(color),
                    "remain_pct": remain_n,
                    "remain_g": grams,
                    "idx": tray.get("tray_info_idx") or "",
                    "humidity": unit.get("humidity_raw") or unit.get("humidity"),
                    "temp": unit.get("temp"),
                }
            )
    return trays


def parse_project_filaments(project: Path | None) -> list[dict[str, Any]]:
    if project is None or not Path(project).is_file():
        return []
    from bbl.project import load_sidecar, read_3mf_metadata

    path = Path(project)
    side = load_sidecar(path)
    names = list(side.get("filaments") or [])
    colors: list[str] = []
    types: list[str] = []
    grams: list[float | None] = []
    meta = read_3mf_metadata(path)
    ps = meta.get("project_settings") or {}
    raw_colors = ps.get("filament_colour") or ps.get("filament_color") or []
    if isinstance(raw_colors, str):
        raw_colors = [c for c in raw_colors.split(",") if c]
    if isinstance(raw_colors, list):
        colors = [str(c) for c in raw_colors]
    raw_types = ps.get("filament_type") or []
    if isinstance(raw_types, str):
        raw_types = [raw_types]
    if isinstance(raw_types, list):
        types = [str(t) for t in raw_types]
    plates = (meta.get("slice_info") or {}).get("plates") or []
    if plates:
        for fil in plates[0].get("filaments") or []:
            used = fil.get("used_g") or fil.get("weight")
            try:
                grams.append(float(used) if used is not None else None)
            except (TypeError, ValueError):
                grams.append(None)
    n = max(len(names), len(colors), len(types), 1 if names or colors else 0)
    out = []
    for i in range(n):
        out.append(
            {
                "index": i,
                "name": names[i] if i < len(names) else "",
                "color": colors[i] if i < len(colors) else "",
                "type": types[i] if i < len(types) else "",
                "used_g": grams[i] if i < len(grams) else None,
            }
        )
    return out


def match_ams(
    print_state: dict[str, Any],
    project: Path | None = None,
    *,
    max_color_distance: float = 90.0,
) -> dict[str, Any]:
    trays = parse_ams_trays(print_state)
    filaments = parse_project_filaments(project)
    used: set[int] = set()
    mapping: list[int] = []
    pairs: list[dict[str, Any]] = []
    warnings: list[str] = []
    ok = True

    if not filaments:
        warnings.append("no project filaments found; pass a sliced 3mf or sidecar")
        ok = False

    for fil in filaments:
        best = None
        best_d = 1e9
        for tray in trays:
            if tray["index"] in used:
                continue
            ftype = (fil.get("type") or "").upper()
            ttype = (tray.get("type") or "").upper()
            if ftype and ttype and ftype != ttype and ftype not in ttype and ttype not in ftype:
                continue
            d = color_distance(fil.get("color") or "", tray.get("color") or "")
            # If project has no color, prefer remaining type match / first free
            if not fil.get("color"):
                d = 40.0
            if d < best_d:
                best, best_d = tray, d
        if best is None or best_d > max_color_distance:
            mapping.append(-1)
            ok = False
            warnings.append(
                f"filament {fil['index']} ({fil.get('color_name', color_name(fil.get('color') or ''))} "
                f"{fil.get('type') or fil.get('name') or '?'}) has no AMS slot"
            )
            pairs.append({"filament": fil, "slot": None, "distance": None})
            continue
        used.add(best["index"])
        mapping.append(best["index"])
        need = fil.get("used_g")
        if need and best.get("remain_g") is not None and best["remain_g"] < float(need) * 1.1:
            ok = False
            warnings.append(
                f"slot {best['index']} has {best['remain_g']}g; project wants ~{need}g"
            )
        pairs.append({"filament": fil, "slot": best, "distance": round(best_d, 1)})

    ams_line = ", ".join(
        f"{t['index']}:{t['color_name']} {t['type']} {t.get('remain_pct')}%" for t in trays
    ) or "no AMS trays"
    return {
        "ok": ok,
        "mapping": mapping,
        "ams_mapping_flag": ",".join(str(x) for x in mapping) if mapping else "",
        "pairs": pairs,
        "trays": trays,
        "filaments": filaments,
        "warnings": warnings,
        "summary": (
            f"AMS match {'ok' if ok else 'failed'}: mapping={mapping or '-'} ({ams_line})"
        ),
    }


def build_summary(
    print_state: dict[str, Any],
    version: dict[str, Any] | None = None,
    *,
    discover: dict[str, Any] | None = None,
    model: str = "",
) -> dict[str, Any]:
    from bbl.device import STG_CUR

    state = str(print_state.get("gcode_state") or "UNKNOWN")
    stg = print_state.get("stg_cur")
    hms = decode_list(print_state.get("hms") or [])
    err = print_state.get("print_error") or 0
    trays = parse_ams_trays(print_state)
    ota = None
    if version and version.get("module"):
        ota = next((m for m in version["module"] if m.get("name") == "ota"), None)
    product = (ota or {}).get("product_name") or model or "?"
    fw = (ota or {}).get("sw_ver") or ""
    connect = (discover or {}).get("connect") or ""
    bind = (discover or {}).get("bind") or ""
    can_write = connect.lower() in ("lan", "lan-only", "lan_only") or False
    if connect.lower() == "cloud":
        can_write = False
    write_note = (
        "writes likely dropped (printer is in cloud mode; enable LAN Only + Developer Mode)"
        if connect.lower() == "cloud"
        else ("LAN mode" if can_write else "write capability unknown; prefer LAN Only + Developer Mode")
    )
    job = print_state.get("subtask_name") or print_state.get("gcode_file") or "-"
    pct = print_state.get("mc_percent")
    remain = print_state.get("mc_remaining_time")
    layer = f"{print_state.get('layer_num', '?')}/{print_state.get('total_layer_num', '?')}"
    sev = severity(err, hms)
    blocking_hms = [h for h in hms if not h.get("advisory")]
    safe = state.upper() in IDLE_STATES and sev != "error" and not blocking_hms
    ams_txt = ", ".join(f"{t['index']}:{t['color_name']}" for t in trays) or "none"
    summary = (
        f"{product} {state} {pct if pct is not None else '?'}% layer {layer} "
        f"job={job} ams=[{ams_txt}] hms={len(hms)} write={('yes' if can_write else 'no')}"
    )
    return {
        "ok": True,
        "state": state,
        "stage": STG_CUR.get(stg, stg),
        "progress_pct": pct,
        "remaining_min": remain,
        "layer": print_state.get("layer_num"),
        "layers": print_state.get("total_layer_num"),
        "job": job,
        "bed_c": print_state.get("bed_temper"),
        "bed_target_c": print_state.get("bed_target_temper"),
        "nozzle_c": print_state.get("nozzle_temper"),
        "nozzle_target_c": print_state.get("nozzle_target_temper"),
        "wifi": print_state.get("wifi_signal"),
        "print_error": err,
        "hms": hms,
        "severity": sev,
        "ams": trays,
        "tray_now": (print_state.get("ams") or {}).get("tray_now"),
        "firmware": fw,
        "product": product,
        "connect": connect,
        "bind": bind,
        "can_write": can_write,
        "write_note": write_note,
        "safe_to_start": safe,
        "summary": summary,
    }


def assess_ready(
    print_state: dict[str, Any],
    *,
    project: Path | None = None,
    version: dict[str, Any] | None = None,
    discover: dict[str, Any] | None = None,
    model: str = "",
    skip_ams: bool = False,
) -> dict[str, Any]:
    summary = build_summary(print_state, version, discover=discover, model=model)
    reasons: list[str] = []
    ready = True
    state = (summary.get("state") or "").upper()
    if state in BUSY_STATES:
        ready = False
        reasons.append(f"printer is {state} ({summary.get('job')})")
    if summary.get("print_error") not in (0, None, "0"):
        ready = False
        reasons.append(f"print_error={summary.get('print_error')}")
    blocking_hms = [h for h in (summary.get("hms") or []) if not h.get("advisory")]
    advisory_hms = [h for h in (summary.get("hms") or []) if h.get("advisory")]
    if blocking_hms:
        ready = False
        reasons.append("HMS alerts: " + "; ".join(h["text"] for h in blocking_hms))
    elif advisory_hms:
        reasons.append("advisory HMS (not blocking): " + "; ".join(h["text"] for h in advisory_hms))
    if summary.get("can_write") is False and (discover or {}).get("connect"):
        ready = False
        reasons.append(summary["write_note"])

    match = None
    if project and not skip_ams:
        match = match_ams(print_state, project)
        if not match.get("ok"):
            ready = False
            reasons.extend(match.get("warnings") or ["AMS mapping failed"])

    if project:
        from bbl.project import estimate_project, read_3mf_metadata

        meta = read_3mf_metadata(Path(project))
        if not meta.get("sliced"):
            ready = False
            reasons.append("project is not sliced; run `bbl slice` first")
        est = estimate_project(Path(project))
        if est.get("needs_slice"):
            ready = False
            if "not sliced" not in " ".join(reasons):
                reasons.append(est.get("error") or "needs slice")

    summary_line = "ready" if ready else "not ready: " + (reasons[0] if reasons else "unknown")
    return {
        "ok": True,
        "ready": ready,
        "reasons": reasons,
        "summary": summary_line,
        "device": summary,
        "ams_match": match,
        "project": str(project) if project else None,
    }


def run_doctor(*, try_device: bool = True, timeout: float = 4.0) -> dict[str, Any]:
    from bbl.config import PRINTERS_TOML, load_printers
    from bbl.device import discover

    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str, **extra: Any) -> None:
        checks.append({"name": name, "ok": ok, "detail": detail, **extra})

    binary = None
    try:
        binary = resolve_studio()
        add("studio", True, str(binary), path=str(binary))
    except FileNotFoundError as exc:
        add("studio", False, str(exc))

    try:
        profiles = resolve_profiles_root()
        add("profiles", True, str(profiles), path=str(profiles))
    except FileNotFoundError as exc:
        add("profiles", False, str(exc))

    ffmpeg = shutil.which("ffmpeg")
    add("ffmpeg", bool(ffmpeg), ffmpeg or "missing (needed for H2/X1 RTSPS camera snap)")

    printers = load_printers()
    add(
        "printers.toml",
        bool(printers),
        f"{len(printers)} profile(s) at {PRINTERS_TOML}" if printers else f"no profiles in {PRINTERS_TOML}",
        path=str(PRINTERS_TOML),
        names=list(printers),
    )

    found: list[dict[str, str]] = []
    if try_device:
        try:
            found = discover(timeout=timeout)
        except Exception as exc:  # noqa: BLE001
            add("discover", False, str(exc))
        else:
            add(
                "discover",
                bool(found),
                ", ".join(f"{p.get('name')} {p.get('ip')} connect={p.get('connect')}" for p in found)
                or "no printers on SSDP",
                printers=found,
            )

    mqtt_ok = False
    if try_device and printers:
        try:
            from bbl.config import resolve_identity
            from bbl.device import mqtt_snapshot

            ident = resolve_identity()
            snap = mqtt_snapshot(ident, timeout=max(timeout, 6.0))
            mqtt_ok = bool(snap.get("ok"))
            add("mqtt", mqtt_ok, f"gcode_state={(snap.get('print') or {}).get('gcode_state')}")
        except Exception as exc:  # noqa: BLE001
            add("mqtt", False, str(exc))

    if try_device:
        write_ok = any((p.get("connect") or "").lower() in ("lan", "lan-only") for p in found)
        add(
            "writes",
            write_ok,
            "LAN Only seen on SSDP" if write_ok else "cloud/unknown — start/pause may be silently dropped",
        )

    failed = [c["name"] for c in checks if not c["ok"]]
    ok = "studio" not in failed  # studio is the hard requirement for slicing
    summary = "doctor ok" if not failed else "doctor issues: " + ", ".join(failed)
    if mqtt_ok or (printers and not try_device):
        nxt = ["bbl --json device summary"]
    elif printers:
        nxt = ["bbl --json device summary"]
    else:
        nxt = ["export BBL_STUDIO=...", "bbl device add --ip --serial --access-code --name"]
    return {
        "ok": ok,
        "summary": summary,
        "checks": checks,
        "failed": failed,
        "next": nxt,
    }


def find_discover_for_serial(serial: str, discovered: list[dict[str, str]]) -> dict[str, str] | None:
    if not discovered:
        return None
    if serial:
        for rec in discovered:
            if serial in str(rec.get("serial") or ""):
                return rec
        return None
    return discovered[0]
