"""Settings catalog from flattened system presets (not a hand-maintained allowlist)."""

from __future__ import annotations

from typing import Any

from bbl.presets import (
    KINDS,
    PresetKind,
    ProfileIndex,
    build_index,
    flatten_name,
    prepare_for_cli,
    resolve_preset,
)

# Representative leaves used to union keys. Real values come from flattened JSON.
DEFAULT_LEAVES = {
    "machine": "Bambu Lab P1S 0.4 nozzle",
    "process": "0.20mm Standard @BBL X1C",
    "filament": "Bambu PLA Basic @BBL P1S 0.4 nozzle",
}

IDENTITY_KEYS = {
    "type",
    "name",
    "from",
    "inherits",
    "instantiation",
    "setting_id",
    "description",
    "include",
    "compatible_printers",
    "compatible_printers_condition",
    "compatible_prints",
    "compatible_prints_condition",
}


def _classify(key: str, kind: PresetKind) -> str:
    if kind == "machine":
        return "printer"
    return kind


def build_catalog(
    index: ProfileIndex | None = None,
    *,
    kind: PresetKind | None = None,
    machine: str | None = None,
    process: str | None = None,
    filament: str | None = None,
) -> dict[str, dict[str, Any]]:
    idx = index or build_index()
    kinds = (kind,) if kind else KINDS
    catalog: dict[str, dict[str, Any]] = {}

    leaves = {
        "machine": machine or DEFAULT_LEAVES["machine"],
        "process": process or DEFAULT_LEAVES["process"],
        "filament": filament or DEFAULT_LEAVES["filament"],
    }
    resolved_machine = None
    try:
        resolved_machine = resolve_preset(leaves["machine"], idx, kind="machine").name
    except ValueError:
        resolved_machine = leaves["machine"]

    for k in kinds:
        try:
            rec = resolve_preset(leaves[k], idx, kind=k, machine=resolved_machine)
            flat = flatten_name(rec.name, idx)
            flat = prepare_for_cli(flat, k, rec.name, machine_leaf=resolved_machine, index=idx)
        except ValueError:
            continue
        for key, value in flat.items():
            if key in IDENTITY_KEYS:
                continue
            if key.startswith("#"):
                continue
            entry = catalog.setdefault(
                key,
                {
                    "key": key,
                    "applies_to": [],
                    "default": value,
                    "source_preset": rec.name,
                    "preset_type": k,
                },
            )
            label = _classify(key, k)
            if label not in entry["applies_to"]:
                entry["applies_to"].append(label)
            # first-seen default wins (process, then machine, then filament as we iterate KINDS)
    return catalog


def get_key(key: str, catalog: dict[str, dict[str, Any]] | None = None) -> dict[str, Any] | None:
    cat = catalog if catalog is not None else build_catalog()
    if key in cat:
        return cat[key]
    # dotted
    bare = key.split(".")[-1]
    bare = bare.split("[")[0] if "[" in bare else bare
    return cat.get(bare)
