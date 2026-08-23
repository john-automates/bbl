"""Map mesh/HMS/defect findings to Process KEY=VALUE the agent can set."""

from __future__ import annotations

from typing import Any

# Ranked hints. HMS and mesh scores outrank photo labels.
RULES: list[dict[str, Any]] = [
    {
        "id": "first_layer",
        "when": ("0C00_0100", "0C00_0300_0002", "first layer", "first-layer", "not sticking"),
        "text": "First layer failed. Clean the plate, slow the first layer, check Z offset.",
        "set": [
            "initial_layer_speed=40",
            "initial_layer_print_height=0.2",
            "elefant_foot_compensation=0.15",
            "brim_type=outer_only",
            "brim_width=5",
        ],
        "next": ["bbl --json device camera snap -o snap.jpg"],
    },
    {
        "id": "spaghetti",
        "when": ("0C00_0300_0003", "spaghetti", "blob", "clump"),
        "text": "Spaghetti / nozzle clump. Pause, snap, skip the failed object if others are fine.",
        "set": ["enable_support=1", "outer_wall_speed=50"],
        "next": [
            "bbl --json device print pause --confirm",
            "bbl --json device camera snap -o snap.jpg",
            "bbl --json project objects PROJECT.3mf",
        ],
    },
    {
        "id": "stringing",
        "when": ("string", "ooze", "hairs"),
        "text": "Stringing. Dry filament, then lower temp / add wipe.",
        "set": ["wipe_speed=80%", "travel_speed=500"],
        "filament": ["filament[0].nozzle_temperature=210"],
    },
    {
        "id": "warping",
        "when": ("warp", "corner lift", "bed adhe"),
        "text": "Corners lifting. Add a brim and slow the first layer.",
        "set": ["brim_type=outer_only", "brim_width=8", "initial_layer_speed=35", "raft_layers=0"],
    },
    {
        "id": "layer_shift",
        "when": ("layer shift", "shifted", "skipped steps"),
        "text": "Layer shift. Check the plate lock and drop speed one profile.",
        "set": ["travel_speed=400", "default_acceleration=3000"],
        "next": ["bbl --json device speed silent --confirm"],
    },
    {
        "id": "under_extrusion",
        "when": ("under-extrud", "under extrud", "gaps in walls", "weak infill"),
        "text": "Under-extrusion. Check AMS humidity, raise flow / temp one step.",
        "set": ["sparse_infill_density=20%"],
        "filament": ["filament[0].filament_flow_ratio=1.02"],
    },
    {
        "id": "over_extrusion",
        "when": ("over-extrud", "over extrud", "elephants", "blobs on walls"),
        "text": "Over-extrusion. Drop flow slightly and keep elephant-foot compensation.",
        "set": ["elefant_foot_compensation=0.2"],
        "filament": ["filament[0].filament_flow_ratio=0.96"],
    },
    {
        "id": "not_watertight",
        "when": ("not_watertight", "not watertight", "unmatched edges"),
        "text": "Mesh is open. Repair in CAD before changing print settings.",
        "set": [],
        "next": ["bbl --json check MODEL.stl --watertight"],
    },
    {
        "id": "overhangs_no_support",
        "when": ("overhangs_no_support", "overhang"),
        "text": "Overhangs with supports off. Enable supports or reorient.",
        "set": ["enable_support=1", "support_type=tree(auto)", "support_on_build_plate_only=1"],
    },
    {
        "id": "thin_for_walls",
        "when": ("thin_for_walls", "thin wall"),
        "text": "A feature is thinner than the wall stack. Detect thin walls or drop wall_loops.",
        "set": ["detect_thin_wall=1", "wall_loops=2"],
    },
    {
        "id": "humidity",
        "when": ("0700_", "humidity", "wet", "stringy and wet"),
        "text": "AMS humidity is high. Dry the spool if walls look fuzzy or stringy.",
        "set": [],
        "advisory": True,
    },
]


def _haystack(parts: list[str]) -> str:
    return " ".join(p.lower() for p in parts if p)


def advise(
    *,
    issues: list[dict[str, Any]] | None = None,
    hms: list[dict[str, Any]] | None = None,
    defect: str | None = None,
    extra: list[str] | None = None,
) -> dict[str, Any]:
    tokens = list(extra or [])
    if defect:
        tokens.append(defect)
    for iss in issues or []:
        tokens.append(str(iss.get("id") or ""))
        tokens.append(str(iss.get("text") or ""))
    for item in hms or []:
        tokens.append(str(item.get("id") or ""))
        tokens.append(str(item.get("text") or ""))
    blob = _haystack(tokens)
    hits: list[dict[str, Any]] = []
    assignments: list[str] = []
    next_cmds: list[str] = []
    for rule in RULES:
        if any(key.lower() in blob for key in rule["when"]):
            rec = {
                "id": rule["id"],
                "text": rule["text"],
                "set": list(rule.get("set") or []),
                "filament": list(rule.get("filament") or []),
                "advisory": bool(rule.get("advisory")),
            }
            hits.append(rec)
            for a in rec["set"] + rec["filament"]:
                if a not in assignments:
                    assignments.append(a)
            for cmd in rule.get("next") or []:
                if cmd not in next_cmds:
                    next_cmds.append(cmd)
    return {
        "ok": True,
        "hits": hits,
        "assignments": assignments,
        "next": next_cmds,
        "summary": (
            f"{len(hits)} advice rule(s): " + ", ".join(h["id"] for h in hits) if hits else "no matching advice"
        ),
    }
