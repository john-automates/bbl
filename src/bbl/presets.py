"""Preset index, inherits+include flattener, and name resolver."""

from __future__ import annotations

import json
import os
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Literal

from bbl.studio import resolve_profiles_root

PresetKind = Literal["machine", "filament", "process"]
KINDS: tuple[PresetKind, ...] = ("machine", "filament", "process")
KIND_ALIASES = {"printer": "machine", "print": "process", "machine": "machine", "filament": "filament", "process": "process"}

META_SKIP = {"inherits", "include"}


def strip_clone_prefix(name: str) -> str:
    s = name.strip()
    if s.startswith("# "):
        return s[2:].strip()
    if s.startswith("#"):
        return s[1:].strip()
    return s


@dataclass
class IndexedProfile:
    name: str
    kind: PresetKind | None
    path: Path
    data: dict[str, Any]


@dataclass
class ProfileIndex:
    by_name: dict[str, IndexedProfile] = field(default_factory=dict)
    by_stem: dict[str, IndexedProfile] = field(default_factory=dict)
    profiles_root: Path = field(default_factory=Path)
    vendor: str = "BBL"

    def get(self, name: str) -> IndexedProfile | None:
        key = strip_clone_prefix(name)
        hit = self.by_name.get(key)
        if hit:
            return hit
        return self.by_stem.get(key)

    def all_of(self, kind: PresetKind) -> list[IndexedProfile]:
        seen: set[str] = set()
        out: list[IndexedProfile] = []
        for p in self.by_name.values():
            if p.kind == kind and p.name not in seen:
                seen.add(p.name)
                out.append(p)
        return sorted(out, key=lambda x: x.name.lower())


def _load_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def _user_preset_dirs() -> list[Path]:
    home = Path.home()
    roots = [
        home / ".config" / "BambuStudio" / "user",
        home / ".config" / "BambuStudioBeta" / "user",
    ]
    dirs: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        for child in root.iterdir():
            if child.is_dir():
                dirs.append(child)
    return dirs


def build_index(profiles_root: Path | None = None, vendor: str = "BBL") -> ProfileIndex:
    root = profiles_root or resolve_profiles_root()
    idx = ProfileIndex(profiles_root=root, vendor=vendor)
    search_roots = [root / vendor]
    for user in _user_preset_dirs():
        search_roots.append(user)

    for base in search_roots:
        for kind in KINDS:
            d = base / kind
            if not d.is_dir():
                continue
            for path in d.rglob("*.json"):
                data = _load_json(path)
                if not data:
                    continue
                name = data.get("name")
                if not isinstance(name, str) or not name:
                    name = path.stem
                name = strip_clone_prefix(name)
                typed = data.get("type")
                k: PresetKind | None
                if typed in KINDS:
                    k = typed  # type: ignore[assignment]
                else:
                    k = kind
                rec = IndexedProfile(name=name, kind=k, path=path, data=data)
                idx.by_name.setdefault(name, rec)
                idx.by_stem.setdefault(path.stem, rec)
                idx.by_stem.setdefault(strip_clone_prefix(path.stem), rec)
    return idx


def flatten_data(data: dict[str, Any], index: ProfileIndex, visiting: set[str] | None = None) -> dict[str, Any]:
    """Walk inherits then include; child keys win. Returns a full config."""
    visiting = set(visiting or ())
    raw_name = data.get("name")
    name = strip_clone_prefix(raw_name) if isinstance(raw_name, str) else ""
    token = name or f"<anon:{id(data)}>"
    if token in visiting:
        raise ValueError(f"Profile inheritance cycle at {token} (chain: {' -> '.join(visiting)})")
    visiting.add(token)

    merged: dict[str, Any] = {}

    parent = data.get("inherits")
    if isinstance(parent, str) and parent.strip():
        parent = strip_clone_prefix(parent)
        hit = index.get(parent)
        if not hit:
            raise ValueError(
                f'inherits "{parent}" not found (from {name or data.get("type")}). '
                f"Chain: {' -> '.join(visiting)}"
            )
        merged.update(flatten_data(hit.data, index, visiting))

    includes = data.get("include") or []
    if isinstance(includes, str):
        includes = [includes]
    for inc in includes:
        if not isinstance(inc, str) or not inc.strip():
            continue
        inc = strip_clone_prefix(inc)
        hit = index.get(inc)
        if not hit:
            raise ValueError(f'include "{inc}" not found (from {name}). Chain: {" -> ".join(visiting)}')
        merged.update(flatten_data(hit.data, index, visiting))

    for key, value in data.items():
        if key in META_SKIP:
            continue
        merged[key] = deepcopy(value)
    return merged


def flatten_name(name: str, index: ProfileIndex) -> dict[str, Any]:
    hit = index.get(strip_clone_prefix(name))
    if not hit:
        raise ValueError(f'preset "{name}" not found')
    return flatten_data(hit.data, index)


def flatten_file(path: Path, index: ProfileIndex | None = None) -> dict[str, Any]:
    data = _load_json(path)
    if not data:
        raise ValueError(f"cannot parse {path}")
    idx = index or build_index()
    return flatten_data(data, idx)


def _infer_extruder_count(flat: dict[str, Any]) -> int:
    for key in ("nozzle_diameter", "extruder_type", "extruder_variant_list"):
        v = flat.get(key)
        if isinstance(v, list) and v:
            return len(v)
    return 1


def derive_nozzle_volume_type(flat: dict[str, Any]) -> None:
    if isinstance(flat.get("nozzle_volume_type"), list):
        return
    default = flat.get("default_nozzle_volume_type")
    if isinstance(default, list) and default:
        flat["nozzle_volume_type"] = list(default)
        return
    flat["nozzle_volume_type"] = ["Standard"] * _infer_extruder_count(flat)


def harden_machine_for_cli(flat: dict[str, Any]) -> None:
    """Keep H2 dual-nozzle arrays consistent so CLI can resolve a nozzle."""
    n = _infer_extruder_count(flat)
    derive_nozzle_volume_type(flat)
    nvt = flat.get("nozzle_volume_type")
    if isinstance(nvt, list) and nvt and n:
        first = str(nvt[0] or "Standard")
        flat["nozzle_volume_type"] = [first] * n
    if not isinstance(flat.get("filament_colour"), list) or not flat.get("filament_colour"):
        flat["filament_colour"] = ["#00AE42"]
    if not flat.get("filament_map"):
        flat["filament_map"] = ["1"]


def apply_cli_overlay(flat: dict[str, Any], index: ProfileIndex) -> bool:
    cli_path = index.profiles_root / index.vendor / "cli_config.json"
    if not cli_path.is_file():
        return False
    try:
        cfg = json.loads(cli_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    printers = cfg.get("printer") or {}
    if not isinstance(printers, dict):
        return False

    def strip_nozzle(n: str) -> str:
        import re
        return re.sub(r"\s+\d+\.\d+\s+nozzle.*$", "", n)

    candidates = [
        flat.get("printer_model"),
        strip_nozzle(str(flat.get("printer_settings_id") or "")),
        strip_nozzle(str(flat.get("name") or "")),
        flat.get("name"),
    ]
    for key in candidates:
        if not isinstance(key, str) or not key:
            continue
        block = printers.get(key)
        if not isinstance(block, dict):
            continue
        limits = block.get("machine_limits")
        if isinstance(limits, dict):
            for lk, lv in limits.items():
                flat.setdefault(lk, lv)
            return True
    return False


def apply_machine_model_meta(flat: dict[str, Any], index: ProfileIndex) -> None:
    model = flat.get("printer_model")
    if not isinstance(model, str):
        return
    hit = index.get(model)
    if not hit:
        return
    for key in ("default_bed_type", "image_bed_type", "not_support_bed_type", "bed_model", "model_id"):
        if key not in flat and key in hit.data:
            flat[key] = deepcopy(hit.data[key])


def ensure_compat(flat: dict[str, Any], machine_leaf: str) -> None:
    lst = flat.get("compatible_printers")
    if not isinstance(lst, list):
        flat["compatible_printers"] = [machine_leaf]
        return
    if machine_leaf not in lst:
        lst.append(machine_leaf)


def prepare_for_cli(
    flat: dict[str, Any],
    kind: PresetKind,
    leaf_name: str,
    *,
    machine_leaf: str | None = None,
    index: ProfileIndex | None = None,
) -> dict[str, Any]:
    """Rewrite a flattened preset so official --load-settings accepts it."""
    out = deepcopy(flat)
    out["name"] = leaf_name
    out["type"] = kind
    # CLI treats from==User + inherits as system_name for compat checks
    # (bambu-printer-mcp / Bambuddy). Do not leave a parent inherits —
    # that caused silent exits (#10402).
    out["from"] = "User"
    out["inherits"] = leaf_name
    out.pop("instantiation", None)
    out.pop("setting_id", None)
    out.pop("is_custom_defined", None)
    out.pop("include", None)
    if out.get("from") == "User" and str(out.get("from", "")).lower() == "user":
        pass
    # Drop clone prefix leftovers
    if isinstance(out.get("name"), str):
        out["name"] = strip_clone_prefix(out["name"])

    if kind == "machine":
        out["printer_settings_id"] = leaf_name
        derive_nozzle_volume_type(out)
        harden_machine_for_cli(out)
        if index:
            apply_cli_overlay(out, index)
            apply_machine_model_meta(out, index)
    elif kind == "process":
        out["print_settings_id"] = leaf_name
    elif kind == "filament":
        # filament_settings_id is an array in projects; a string is also seen
        out["filament_settings_id"] = leaf_name

    if machine_leaf:
        out["compatible_printers"] = [machine_leaf]
    else:
        out.pop("compatible_printers", None)
    out.pop("compatible_prints", None)

    # post_process is forbidden under CLI
    if "post_process" in out:
        pp = out["post_process"]
        if pp in (None, "", [], [""]):
            out.pop("post_process", None)
        else:
            raise ValueError("post_process is not supported under CLI")
    return out


def _machine_variant(machine_name: str, index: ProfileIndex) -> str:
    hit = index.get(machine_name)
    if hit:
        v = hit.data.get("printer_variant") or (flatten_data(hit.data, index).get("printer_variant"))
        if isinstance(v, str) and v:
            return v
    import re
    m = re.search(r"(\d+\.\d+)\s+nozzle", machine_name)
    return m.group(1) if m else "0.4"


def _p1s_process_alias(name: str) -> str | None:
    """P1S 0.20mm Standard ships as the X1C process (compatible_printers includes P1S)."""
    if "@BBL P1S" in name and "nozzle" not in name:
        return name.replace("@BBL P1S", "@BBL X1C")
    return None


def resolve_preset(
    name: str,
    index: ProfileIndex,
    *,
    kind: PresetKind | None = None,
    machine: str | None = None,
) -> IndexedProfile:
    raw = strip_clone_prefix(name)
    hit = index.get(raw)
    if hit and (kind is None or hit.kind == kind or hit.kind is None):
        return hit

    candidates: list[str] = []
    if machine:
        variant = _machine_variant(machine, index)
        candidates.append(f"{raw} {variant} nozzle")
        candidates.append(f"{raw} @BBL {machine.split()[-1]}" if " @BBL " not in raw else raw)
    alias = _p1s_process_alias(raw)
    if alias:
        candidates.append(alias)

    for c in candidates:
        hit = index.get(c)
        if hit and (kind is None or hit.kind == kind or hit.kind is None):
            return hit

    # prefix / contains match among instantiable leaves
    pool = [p for p in index.by_name.values() if kind is None or p.kind == kind]
    inst = [p for p in pool if str(p.data.get("instantiation", "")).lower() == "true"]
    search = inst or pool

    def score(p: IndexedProfile) -> tuple[int, int, str]:
        n = p.name
        s = 0
        if n == raw:
            s += 100
        if n.startswith(raw):
            s += 50
        if raw in n:
            s += 20
        if machine and machine in (p.data.get("compatible_printers") or []):
            s += 30
        if machine and "compatible_printers" in p.data:
            pass
        return (-s, len(n), n)

    fuzzy = [p for p in search if raw.lower() in p.name.lower() or p.name.lower() in raw.lower()]
    if machine:
        compat = [
            p
            for p in fuzzy
            if machine in (p.data.get("compatible_printers") or [])
            or not p.data.get("compatible_printers")
        ]
        if compat:
            fuzzy = compat
    if fuzzy:
        fuzzy.sort(key=score)
        return fuzzy[0]

    # last resort: machine default profiles
    if machine and kind in ("process", "filament"):
        mhit = index.get(machine)
        if mhit:
            flat = flatten_data(mhit.data, index)
            if kind == "process":
                d = flat.get("default_print_profile")
                if isinstance(d, str) and index.get(d):
                    # only if family-ish matches
                    family = raw.split(" @")[0].strip()
                    if family and family in d:
                        return index.get(d)  # type: ignore[return-value]
                    if raw.startswith("0.20mm Standard"):
                        return index.get(d)  # type: ignore[return-value]
            if kind == "filament":
                d = flat.get("default_filament_profile")
                if isinstance(d, list) and d:
                    d = d[0]
                if isinstance(d, str) and index.get(d):
                    base = raw.split(" @")[0].strip()
                    if base and base in d:
                        return index.get(d)  # type: ignore[return-value]

    raise ValueError(f'preset "{name}" not found' + (f" (kind={kind})" if kind else ""))


def list_presets(
    index: ProfileIndex,
    *,
    kind: PresetKind | None = None,
    machine: str | None = None,
    include_abstract: bool = False,
) -> list[dict[str, Any]]:
    kinds: Iterable[PresetKind] = (kind,) if kind else KINDS
    rows: list[dict[str, Any]] = []
    for k in kinds:
        for p in index.all_of(k):
            inst = str(p.data.get("instantiation", "")).lower() == "true"
            if not include_abstract and not inst:
                # still include nozzle variants / named leaves
                if p.name.startswith("fdm_") or "template" in p.name.lower() or p.name.endswith("@base"):
                    continue
                if not inst and k != "machine":
                    continue
            compat = p.data.get("compatible_printers")
            if machine and isinstance(compat, list) and compat and machine not in compat:
                continue
            rows.append(
                {
                    "name": p.name,
                    "type": k,
                    "instantiation": inst,
                    "inherits": p.data.get("inherits"),
                    "path": str(p.path),
                    "compatible_printers": compat if isinstance(compat, list) else None,
                }
            )
    return rows


def write_json(path: Path, data: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=4, ensure_ascii=False) + "\n", encoding="utf-8")
    return path
