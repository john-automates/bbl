"""Inspect sliced 3MF gcode + slice_info for an agent verdict."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any

from bbl.project import estimate_project, read_3mf_metadata

_LAYER_RE = re.compile(r"^;?(?:LAYER_CHANGE|;LAYER:|; layer )", re.I)
_LAYER_N_RE = re.compile(r";LAYER:(\d+)", re.I)
_Z_RE = re.compile(r"^G1\s+.*Z([0-9.]+)", re.I)
_E_RE = re.compile(r"\sE(-?[0-9.]+)")
_TIME_RE = re.compile(r";(?:estimated printing time|PRINT_TIME|TIME:)\s*[:=]?\s*(.+)", re.I)
_SUPPORT_RE = re.compile(r";(?:SUPPORT|support)", re.I)


def _parse_gcode(text: str) -> dict[str, Any]:
    layers = 0
    last_layer = None
    max_z = 0.0
    extrusion = 0.0
    last_e = 0.0
    relative_e = False
    support_hits = 0
    first_layer_moves = 0
    in_first = True
    time_hint = None
    for line in text.splitlines():
        if line.startswith("M83"):
            relative_e = True
        elif line.startswith("M82"):
            relative_e = False
        if _LAYER_RE.search(line):
            layers += 1
            m = _LAYER_N_RE.search(line)
            if m:
                last_layer = int(m.group(1))
            in_first = layers <= 1
        zm = _Z_RE.search(line)
        if zm:
            max_z = max(max_z, float(zm.group(1)))
        if _SUPPORT_RE.search(line):
            support_hits += 1
        tm = _TIME_RE.search(line)
        if tm and not time_hint:
            time_hint = tm.group(1).strip()
        if line.startswith("G1") or line.startswith("G0"):
            em = _E_RE.search(line)
            if em:
                e = float(em.group(1))
                if relative_e:
                    extrusion += max(0.0, e)
                else:
                    if e >= last_e:
                        extrusion += e - last_e
                    last_e = e
            if in_first and ("X" in line or "Y" in line):
                first_layer_moves += 1
    return {
        "layers": last_layer + 1 if last_layer is not None else layers,
        "max_z_mm": round(max_z, 3),
        "extrusion_mm": round(extrusion, 2),
        "support_mentions": support_hits,
        "first_layer_moves": first_layer_moves,
        "time_hint": time_hint,
    }


def inspect_project(project: Path) -> dict[str, Any]:
    project = Path(project)
    meta = read_3mf_metadata(project)
    est = estimate_project(project)
    gcode_files = list(meta.get("gcode_files") or [])
    parsed: dict[str, Any] | None = None
    if gcode_files and zipfile.is_zipfile(project):
        with zipfile.ZipFile(project) as zf:
            raw = zf.read(gcode_files[0]).decode("utf-8", errors="replace")
        parsed = _parse_gcode(raw)
        parsed["file"] = gcode_files[0]
        parsed["bytes"] = len(raw)
    plates = (meta.get("slice_info") or {}).get("plates") or []
    plate0 = plates[0] if plates else {}
    warnings: list[str] = []
    if not meta.get("sliced"):
        warnings.append("not sliced; run `bbl slice` first")
    pred = est.get("prediction") or plate0.get("prediction")
    weight = est.get("weight") or plate0.get("weight")
    try:
        grams = float(weight) if weight is not None else None
    except (TypeError, ValueError):
        grams = None
    if parsed and parsed.get("layers") == 0:
        warnings.append("gcode has no layer markers")
    if grams is not None and grams > 250:
        warnings.append(f"filament use {grams}g is high for a small coupon — check scale")
    if parsed and parsed.get("max_z_mm", 0) > 0 and grams is not None:
        z = parsed["max_z_mm"]
        if z < 20 and grams > 80:
            warnings.append(f"{grams}g for a {z}mm-tall part looks oversized")
    ok = bool(meta.get("sliced")) and not any("not sliced" in w for w in warnings)
    return {
        "ok": ok,
        "sliced": bool(meta.get("sliced")),
        "gcode": parsed,
        "estimate": {
            "prediction": pred,
            "weight": weight,
            "source": est.get("source"),
        },
        "plate": plate0,
        "warnings": warnings,
        "project": str(project),
    }
