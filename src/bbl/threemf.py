"""3MF helpers: plate preview extract and multi-part assemble."""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET


def extract_plate_preview(project: Path, dest: Path, *, plate: int = 1) -> dict[str, Any]:
    project = Path(project)
    dest = Path(dest)
    if not zipfile.is_zipfile(project):
        raise FileNotFoundError(f"not a 3mf: {project}")
    names = [
        f"Metadata/plate_{plate}.png",
        f"Metadata/plate_{plate}_small.png",
        f"Metadata/top_{plate}.png",
        f"Metadata/pick_{plate}.png",
    ]
    with zipfile.ZipFile(project) as zf:
        available = set(zf.namelist())
        chosen = next((n for n in names if n in available), None)
        if chosen is None:
            raise FileNotFoundError(
                f"no plate preview in {project}; slice or create first (looked for {names})"
            )
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(zf.read(chosen))
        return {"ok": True, "source": chosen, "output": str(dest), "bytes": dest.stat().st_size}


def _replace_once(text: str, old: str, new: str, label: str) -> str:
    if old not in text:
        raise ValueError(f"assemble: could not find {label}")
    return text.replace(old, new, 1)


def assemble_objects(project: Path, groups: list[list[int]]) -> dict[str, Any]:
    """Merge 0-based build-item groups into multi-part objects.

    Example: groups=[[0, 1]] folds the second build item into the first
    so they print as one object with two parts (two filaments).
    """
    project = Path(project)
    if not zipfile.is_zipfile(project):
        raise FileNotFoundError(f"not a 3mf: {project}")

    buf: dict[str, bytes] = {}
    with zipfile.ZipFile(project) as zf:
        for name in zf.namelist():
            buf[name] = zf.read(name)

    model_name = "3D/3dmodel.model"
    settings_name = "Metadata/model_settings.config"
    if model_name not in buf or settings_name not in buf:
        raise ValueError("3mf missing 3dmodel.model or model_settings.config")

    model = buf[model_name].decode("utf-8", errors="replace")
    settings = buf[settings_name].decode("utf-8", errors="replace")

    item_ids = re.findall(r'<item objectid="(\d+)"', model)
    if len(item_ids) < 2:
        return {"ok": True, "changed": False, "message": "fewer than two build items; nothing to assemble"}

    merged = 0
    for group in groups:
        if len(group) < 2:
            continue
        primary_idx = group[0]
        if primary_idx < 0 or primary_idx >= len(item_ids):
            raise ValueError(f"assemble index {primary_idx} out of range (have {len(item_ids)} items)")
        primary_id = item_ids[primary_idx]
        for other_idx in group[1:]:
            if other_idx < 0 or other_idx >= len(item_ids):
                raise ValueError(f"assemble index {other_idx} out of range")
            other_id = item_ids[other_idx]
            if other_id == primary_id:
                continue
            model, settings = _fold_object(model, settings, primary_id, other_id)
            merged += 1
            # refresh ids after fold
            item_ids = re.findall(r'<item objectid="(\d+)"', model)

    buf[model_name] = model.encode("utf-8")
    buf[settings_name] = settings.encode("utf-8")

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in buf.items():
            zf.writestr(name, data)
    project.write_bytes(out.getvalue())
    return {"ok": True, "changed": merged > 0, "merged": merged, "items": item_ids}


def _object_block(xml: str, object_id: str) -> str:
    pat = rf'  <object id="{object_id}"[\s\S]*?</object>\n'
    m = re.search(pat, xml)
    if not m:
        raise ValueError(f"object id={object_id} not found")
    return m.group(0)


def _fold_object(model: str, settings: str, primary_id: str, other_id: str) -> tuple[str, str]:
    other_model = _object_block(model, other_id)
    # Paths like /3D/Objects/foo.model contain slashes; do not use [^/]*.
    comps = re.findall(r"([ \t]*<component\b[^>]*/>\s*)", other_model)
    if not comps:
        raise ValueError(f"object {other_id} has no components")
    prim_model = _object_block(model, primary_id)
    if "</components>" not in prim_model:
        raise ValueError(f"object {primary_id} has no components block")
    inserted = prim_model.replace("</components>", "".join(comps) + "   </components>", 1)
    model = model.replace(prim_model, inserted, 1)
    model = model.replace(other_model, "", 1)
    model = re.sub(rf'  <item objectid="{other_id}"[^/]*/>\n', "", model, count=1)

    other_set = _object_block(settings, other_id)
    parts = re.findall(r"(    <part[\s\S]*?</part>\n)", other_set)
    prim_set = _object_block(settings, primary_id)
    if not parts:
        raise ValueError(f"settings object {other_id} has no parts")
    if "</object>" not in prim_set:
        raise ValueError(f"settings object {primary_id} malformed")
    new_prim = prim_set.replace("  </object>", "".join(parts) + "  </object>", 1)
    settings = settings.replace(prim_set, new_prim, 1)
    settings = settings.replace(other_set, "", 1)
    settings = re.sub(
        rf'    <model_instance>\s*<metadata key="object_id" value="{other_id}"/>[\s\S]*?</model_instance>\n',
        "",
        settings,
        count=1,
    )
    return model, settings


def list_plate_objects(project: Path) -> dict[str, Any]:
    """Object ids from model_settings / 3dmodel — use with `device print skip`."""
    project = Path(project)
    if not zipfile.is_zipfile(project):
        raise FileNotFoundError(f"not a 3mf: {project}")
    objects: list[dict[str, Any]] = []
    items: list[str] = []
    with zipfile.ZipFile(project) as zf:
        if "Metadata/model_settings.config" in zf.namelist():
            raw = zf.read("Metadata/model_settings.config")
            try:
                root = ET.fromstring(raw)
            except ET.ParseError:
                root = None
            if root is not None:
                for obj in root.iter("object"):
                    oid = obj.attrib.get("id")
                    name = ""
                    for meta in obj.findall("metadata"):
                        if meta.attrib.get("key") == "name":
                            name = meta.attrib.get("value") or ""
                            break
                    objects.append({"id": int(oid) if oid and oid.isdigit() else oid, "name": name})
        if "3D/3dmodel.model" in zf.namelist():
            model = zf.read("3D/3dmodel.model").decode("utf-8", errors="replace")
            items = re.findall(r'<item objectid="(\d+)"', model)
    return {
        "ok": True,
        "project": str(project),
        "objects": objects,
        "build_items": [int(x) for x in items],
        "skip_ids": [o["id"] for o in objects if isinstance(o.get("id"), int)],
    }
