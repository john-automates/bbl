"""Read/write Studio Process → Global (and any PrintConfig key) in a 3MF.

Studio stores the live values in Metadata/project_settings.config.
`bbl set` used to write only a sidecar; agents need the 3MF itself updated.
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import Any

from bbl.keys import Override, coerce_into, parse_assignment, parse_dotted

PROJECT_SETTINGS = "Metadata/project_settings.config"

# Studio Process → Global tabs. Unknown keys still set; they land in "other".
PROCESS_GROUPS: dict[str, list[str]] = {
    "quality": [
        "layer_height",
        "initial_layer_print_height",
        "adaptive_layer_height",
        "line_width",
        "initial_layer_line_width",
        "inner_wall_line_width",
        "outer_wall_line_width",
        "top_surface_line_width",
        "sparse_infill_line_width",
        "internal_solid_infill_line_width",
        "wall_generator",
        "wall_sequence",
        "wall_infill_order",
        "precise_outer_wall",
        "precise_z_height",
        "only_one_wall_first_layer",
        "only_one_wall_top",
        "detect_thin_wall",
        "detect_overhang_wall",
        "detect_narrow_internal_solid_infill",
        "enable_arc_fitting",
        "reduce_crossing_wall",
        "resolution",
        "elefant_foot_compensation",
        "xy_hole_compensation",
        "xy_contour_compensation",
        "enable_circle_compensation",
        "seam_position",
        "seam_placement_away_from_overhangs",
        "seam_gap",
        "override_filament_scarf_seam_setting",
        "seam_slope_type",
        "seam_slope_start_height",
        "seam_slope_gap",
        "seam_slope_min_length",
        "scarf_angle_threshold",
        "seam_slope_conditional",
        "seam_slope_inner_walls",
        "apply_scarf_seam_on_circles",
        "ironing_type",
        "ironing_flow",
        "ironing_spacing",
        "ironing_speed",
        "ironing_inset",
        "ironing_pattern",
        "fuzzy_skin",
        "top_surface_pattern",
        "bottom_surface_pattern",
    ],
    "strength": [
        "wall_loops",
        "top_shell_layers",
        "bottom_shell_layers",
        "top_shell_thickness",
        "bottom_shell_thickness",
        "sparse_infill_density",
        "sparse_infill_pattern",
        "infill_wall_overlap",
        "infill_direction",
        "infill_combination",
        "alternate_extra_wall",
        "minimum_sparse_infill_area",
        "internal_solid_infill_pattern",
        "skeleton_infill_density",
        "skin_infill_density",
    ],
    "speed": [
        "initial_layer_speed",
        "initial_layer_infill_speed",
        "outer_wall_speed",
        "inner_wall_speed",
        "top_surface_speed",
        "sparse_infill_speed",
        "internal_solid_infill_speed",
        "gap_infill_speed",
        "travel_speed",
        "enable_overhang_speed",
        "overhang_1_4_speed",
        "overhang_2_4_speed",
        "overhang_3_4_speed",
        "overhang_4_4_speed",
        "overhang_totally_speed",
        "small_perimeter_speed",
        "bridge_speed",
        "default_acceleration",
        "initial_layer_acceleration",
        "outer_wall_acceleration",
        "travel_acceleration",
    ],
    "support": [
        "enable_support",
        "support_type",
        "support_style",
        "support_threshold_angle",
        "support_on_build_plate_only",
        "raft_layers",
        "brim_type",
        "brim_width",
        "brim_object_gap",
        "skirt_loops",
        "skirt_height",
        "skirt_distance",
        "draft_shield",
        "tree_support_branch_angle",
        "tree_support_branch_diameter",
        "support_filament",
        "support_interface_filament",
    ],
    "others": [
        "print_sequence",
        "enable_prime_tower",
        "prime_tower_width",
        "spiral_mode",
        "scan_first_layer",
        "filename_format",
        "wipe_speed",
        "role_base_wipe_speed",
    ],
}

ENUMS: dict[str, list[str]] = {
    "seam_position": ["nearest", "aligned", "rear", "random"],
    "seam_slope_type": ["none", "contour", "contour and hole"],
    "ironing_type": ["no ironing", "top surfaces", "topmost surface"],
    "brim_type": ["auto_brim", "no_brim", "outer_only", "inner_only", "brim_ears"],
    "wall_generator": ["classic", "arachne"],
    "print_sequence": ["by layer", "by object"],
    "sparse_infill_pattern": [
        "gyroid",
        "grid",
        "honeycomb",
        "cubic",
        "triangles",
        "stars",
        "tri-hexagon",
        "line",
        "concentric",
        "zigzag",
        "crosshatch",
        "lightning",
    ],
    "support_type": ["none", "normal(auto)", "tree(auto)", "normal(manual)", "tree(manual)"],
    "draft_shield": ["disabled", "enabled"],
    "fuzzy_skin": ["none", "all walls", "external walls", "all"],
    "top_surface_pattern": ["monotonicline", "monotonic", "concentric", "rectilinear", "hilbertcurve"],
}

_KEY_TO_GROUP = {key: group for group, keys in PROCESS_GROUPS.items() for key in keys}


def group_for(key: str) -> str:
    return _KEY_TO_GROUP.get(key, "other")


def schema(*, group: str | None = None) -> list[dict[str, Any]]:
    groups = [group] if group else list(PROCESS_GROUPS)
    if group and group not in PROCESS_GROUPS:
        raise ValueError(f"group must be {', '.join(PROCESS_GROUPS)}")
    out: list[dict[str, Any]] = []
    for g in groups:
        for key in PROCESS_GROUPS[g]:
            rec: dict[str, Any] = {"key": key, "group": g, "scope": "process"}
            if key in ENUMS:
                rec["choices"] = ENUMS[key]
            out.append(rec)
    return out


def read_project_settings(project: Path) -> dict[str, Any]:
    project = Path(project)
    if not zipfile.is_zipfile(project):
        return {}
    with zipfile.ZipFile(project) as zf:
        if PROJECT_SETTINGS not in zf.namelist():
            return {}
        raw = zf.read(PROJECT_SETTINGS)
    try:
        data = json.loads(raw.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def write_project_settings(project: Path, settings: dict[str, Any]) -> None:
    project = Path(project)
    if not zipfile.is_zipfile(project):
        raise FileNotFoundError(f"not a 3mf: {project}")
    payload = json.dumps(settings, indent=4, ensure_ascii=False).encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(project) as zin, zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        wrote = False
        for info in zin.infolist():
            if info.filename == PROJECT_SETTINGS:
                zout.writestr(info, payload)
                wrote = True
            else:
                zout.writestr(info, zin.read(info.filename))
        if not wrote:
            zout.writestr(PROJECT_SETTINGS, payload)
    project.write_bytes(buf.getvalue())


def apply_overrides(settings: dict[str, Any], overrides: list[Override]) -> dict[str, Any]:
    """Mutate a project_settings dict. Filament-indexed keys update one slot."""
    for ov in overrides:
        current = settings.get(ov.key)
        if ov.scope == "filament" and ov.index is not None:
            if isinstance(current, list):
                arr = list(current)
                while len(arr) <= ov.index:
                    arr.append(arr[-1] if arr else ov.value)
                arr[ov.index] = ov.value
                settings[ov.key] = arr
            else:
                settings[ov.key] = ov.value
            continue
        if current is not None:
            settings[ov.key] = coerce_into(current, ov.value)
        else:
            settings[ov.key] = ov.value
    return settings


def harden_project_nozzles(project: Path) -> dict[str, Any]:
    """Fill nozzle/filament fields the H2 CLI looks up before slice."""
    settings = read_project_settings(project)
    if not settings:
        return {"ok": False, "changed": []}
    changed: list[str] = []
    diameters = settings.get("nozzle_diameter")
    n = len(diameters) if isinstance(diameters, list) and diameters else 1
    nvt = settings.get("nozzle_volume_type")
    if not isinstance(nvt, list) or len(nvt) != n:
        first = str(nvt[0]) if isinstance(nvt, list) and nvt else "Standard"
        settings["nozzle_volume_type"] = [first] * n
        changed.append("nozzle_volume_type")
    colour = settings.get("filament_colour") or settings.get("filament_color")
    if not colour:
        settings["filament_colour"] = ["#00AE42"]
        changed.append("filament_colour")
    fmap = settings.get("filament_map")
    if not fmap:
        settings["filament_map"] = ["1"]
        changed.append("filament_map")
    if changed:
        write_project_settings(project, settings)
    return {"ok": True, "changed": changed}


def bake_assignments(project: Path, assignments: list[str]) -> dict[str, Any]:
    ovs = [parse_assignment(a) for a in assignments]
    settings = read_project_settings(project)
    if not settings and not zipfile.is_zipfile(project):
        return {"ok": False, "baked": False, "reason": "not a 3mf"}
    apply_overrides(settings, ovs)
    if settings:
        write_project_settings(project, settings)
    return {
        "ok": True,
        "baked": True,
        "keys": [ov.key for ov in ovs],
    }


def show_process(
    project: Path,
    *,
    group: str | None = None,
) -> dict[str, Any]:
    settings = read_project_settings(project)
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    groups = [group] if group else list(PROCESS_GROUPS)
    if group and group not in PROCESS_GROUPS:
        raise ValueError(f"group must be {', '.join(PROCESS_GROUPS)}")
    for g in groups:
        for key in PROCESS_GROUPS[g]:
            seen.add(key)
            rec: dict[str, Any] = {
                "key": key,
                "group": g,
                "value": settings.get(key),
                "present": key in settings,
            }
            if key in ENUMS:
                rec["choices"] = ENUMS[key]
            rows.append(rec)
    extra = []
    if group is None:
        for key, value in sorted(settings.items()):
            if key in seen:
                continue
            if key.startswith("filament_") or key.startswith("machine_"):
                continue
            extra.append({"key": key, "group": group_for(key), "value": value, "present": True})
    return {
        "ok": True,
        "project": str(project),
        "group": group,
        "count": len(rows),
        "settings": rows,
        "extra": extra,
    }


def resolve_value(project: Path, key: str) -> dict[str, Any]:
    scope, index, bare = parse_dotted(key)
    settings = read_project_settings(project)
    if bare in settings:
        value = settings[bare]
        if isinstance(value, list) and index is not None and index < len(value):
            value = value[index]
        return {
            "ok": True,
            "key": bare,
            "value": value,
            "source": "project_settings",
            "group": group_for(bare),
            "choices": ENUMS.get(bare),
        }
    return {"ok": False, "key": bare, "value": None, "error": "not in project_settings"}
