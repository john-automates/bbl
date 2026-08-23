"""Project 3MF sidecar, create/info/set/get/slice/estimate."""

from __future__ import annotations

import json
import shutil
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from bbl.keys import Override, coerce_into, parse_assignment
from bbl.output import log, vlog
from bbl.presets import (
    build_index,
    flatten_name,
    prepare_for_cli,
    resolve_preset,
    write_json,
)
from bbl.studio import run_studio

SIDECAR_SUFFIX = ".bbl.json"

def repair_3mf_xml(project: Path) -> bool:
    """Escape Studio-written value=""Name";"Name2"" attributes in model_settings.config."""
    if not project.is_file() or not zipfile.is_zipfile(project):
        return False
    import io
    import re

    def fix_text(text: str) -> str:
        def repl(m: re.Match[str]) -> str:
            inner = m.group(1)
            parts = re.findall(r'"([^"]*)"', inner)
            if not parts:
                return m.group(0)
            return 'value="' + ";".join(parts) + '"'

        return re.sub(r'value="("[^"]+"(?:;"[^"]+")*)"', repl, text)

    buf = io.BytesIO()
    changed = False
    with zipfile.ZipFile(project, "r") as zin, zipfile.ZipFile(buf, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename.endswith("model_settings.config"):
                text = data.decode("utf-8", errors="replace")
                new = fix_text(text)
                if new != text:
                    data = new.encode("utf-8")
                    changed = True
            zout.writestr(info, data)
    if changed:
        project.write_bytes(buf.getvalue())
    return changed



def sidecar_path(project: Path) -> Path:
    return Path(str(project) + SIDECAR_SUFFIX)


def load_sidecar(project: Path) -> dict[str, Any]:
    p = sidecar_path(project)
    if not p.is_file():
        return {
            "machine": None,
            "process": None,
            "filaments": [],
            "overrides": {},
            "assignments": [],
        }
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        data = {}
    data.setdefault("overrides", {})
    data.setdefault("assignments", [])
    data.setdefault("filaments", [])
    return data


def save_sidecar(project: Path, data: dict[str, Any]) -> Path:
    p = sidecar_path(project)
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return p


def apply_overrides_to_flat(flat: dict[str, Any], overrides: list[Override], scope: str) -> None:
    for ov in overrides:
        # Bare KEY=VALUE is Process → Global. Do not copy those onto the machine
        # flat: H2C machine JSON already contains the same key names, and writing
        # scalars over multi-nozzle arrays makes Studio report "No valid nozzle".
        target = "process" if ov.scope == "unknown" else ov.scope
        if target != scope:
            continue
        if ov.key in flat:
            flat[ov.key] = coerce_into(flat[ov.key], ov.value)
        else:
            flat[ov.key] = ov.value


def assignments_from_sidecar(data: dict[str, Any]) -> list[Override]:
    out: list[Override] = []
    for raw in data.get("assignments") or []:
        if isinstance(raw, str) and "=" in raw:
            out.append(parse_assignment(raw))
    if not out:
        for k, v in (data.get("overrides") or {}).items():
            out.append(parse_assignment(f"{k}={v}"))
    return out


def flatten_triplet(
    machine: str,
    process: str,
    filaments: list[str],
    *,
    overrides: list[Override] | None = None,
) -> dict[str, Any]:
    idx = build_index()
    mrec = resolve_preset(machine, idx, kind="machine")
    prec = resolve_preset(process, idx, kind="process", machine=mrec.name)
    frecs = [resolve_preset(f, idx, kind="filament", machine=mrec.name) for f in filaments]
    mflat = prepare_for_cli(flatten_name(mrec.name, idx), "machine", mrec.name, machine_leaf=mrec.name, index=idx)
    pflat = prepare_for_cli(flatten_name(prec.name, idx), "process", prec.name, machine_leaf=mrec.name, index=idx)
    fflats = [
        prepare_for_cli(flatten_name(r.name, idx), "filament", r.name, machine_leaf=mrec.name, index=idx)
        for r in frecs
    ]
    ovs = overrides or []
    apply_overrides_to_flat(mflat, ovs, "machine")
    apply_overrides_to_flat(pflat, ovs, "process")
    for i, ff in enumerate(fflats):
        scoped = [o for o in ovs if o.scope != "filament" or o.index in (None, i)]
        apply_overrides_to_flat(ff, scoped, "filament")
    return {
        "machine": mflat,
        "process": pflat,
        "filaments": fflats,
        "resolved": {
            "machine": mrec.name,
            "process": prec.name,
            "filaments": [r.name for r in frecs],
        },
    }


def write_flats(work: Path, triplet: dict[str, Any]) -> dict[str, Path]:
    paths = {
        "machine": write_json(work / "machine.json", triplet["machine"]),
        "process": write_json(work / "process.json", triplet["process"]),
    }
    fpaths = []
    for i, f in enumerate(triplet["filaments"]):
        fpaths.append(write_json(work / f"filament-{i}.json", f))
    paths["filament"] = fpaths  # type: ignore[assignment]
    return paths


def create_project(
    model: Path | list[Path],
    *,
    printer: str,
    process: str,
    filament: str | list[str],
    output: Path,
    extra_args: list[str] | None = None,
    timeout: float = 300.0,
    filament_ids: list[int] | None = None,
    assemble: list[list[int]] | None = None,
    preview: Path | None = None,
) -> dict[str, Any]:
    models = [model] if isinstance(model, Path) else list(model)
    models = [m.resolve() for m in models]
    output = output.resolve()
    missing = [str(m) for m in models if not m.is_file()]
    if missing:
        raise FileNotFoundError("model not found: " + ", ".join(missing))
    filaments = [filament] if isinstance(filament, str) else list(filament)
    if len(filaments) == 1 and len(models) > 1:
        filaments = filaments * len(models)
    triplet = flatten_triplet(printer, process, filaments)
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="bbl-create-") as td:
        work = Path(td)
        outdir = work / "out"
        outdir.mkdir()
        paths = write_flats(work, triplet)
        fila = ";".join(str(p) for p in paths["filament"])  # type: ignore[arg-type]
        settings = f"{paths['machine']};{paths['process']}"
        tmp_out = outdir / output.name
        args = [
            "--orient",
            "1",
            "--arrange",
            "1",
            "--ensure-on-bed",
            "--load-settings",
            settings,
            "--load-filaments",
            fila,
            "--export-3mf",
            output.name,
            "--outputdir",
            str(outdir),
            "--debug",
            "2",
        ]
        if filament_ids:
            args.extend(["--load-filament-ids", ",".join(str(i) for i in filament_ids)])
        args.extend(str(m) for m in models)
        if extra_args:
            args = extra_args + args
        result = run_studio(args, cwd=work, timeout=timeout)
        produced = tmp_out if tmp_out.is_file() else None
        if produced is None:
            for cand in outdir.rglob("*.3mf"):
                produced = cand
                break
        if produced and produced.is_file():
            shutil.copy2(produced, output)
            repair_3mf_xml(output)
        elif result["ok"]:
            result["ok"] = False
            result["message"] = "slicer reported success but wrote no 3mf"
        if output.is_file():
            save_sidecar(
                output,
                {
                    "machine": triplet["resolved"]["machine"],
                    "process": triplet["resolved"]["process"],
                    "filaments": triplet["resolved"]["filaments"],
                    "source_model": str(models[0]),
                    "source_models": [str(m) for m in models],
                    "overrides": {},
                    "assignments": [],
                },
            )
            if assemble:
                from bbl.threemf import assemble_objects

                result["assemble"] = assemble_objects(output, assemble)
            if preview:
                from bbl.threemf import extract_plate_preview

                try:
                    result["preview"] = extract_plate_preview(output, preview)
                except FileNotFoundError as exc:
                    result["preview"] = {"ok": False, "error": str(exc)}
        result["output"] = str(output) if output.is_file() else None
        result["resolved"] = triplet["resolved"]
        result["models"] = [str(m) for m in models]
        return result


def _read_zip_text(zf: zipfile.ZipFile, name: str) -> str | None:
    try:
        return zf.read(name).decode("utf-8", errors="replace")
    except KeyError:
        return None


def read_3mf_metadata(project: Path) -> dict[str, Any]:
    info: dict[str, Any] = {"path": str(project), "entries": []}
    if not project.is_file():
        return info
    if not zipfile.is_zipfile(project):
        info["error"] = "not a zip/3mf"
        return info
    with zipfile.ZipFile(project) as zf:
        info["entries"] = zf.namelist()
        ps = _read_zip_text(zf, "Metadata/project_settings.config")
        if ps:
            try:
                info["project_settings"] = json.loads(ps)
            except json.JSONDecodeError:
                info["project_settings_raw"] = ps[:2000]
        si = _read_zip_text(zf, "Metadata/slice_info.config")
        if si:
            info["slice_info_xml"] = si
            info["slice_info"] = _parse_slice_info(si)
        plates = []
        for name in zf.namelist():
            if name.startswith("Metadata/plate_") and name.endswith(".json"):
                raw = _read_zip_text(zf, name)
                if raw:
                    try:
                        plates.append({"file": name, "data": json.loads(raw)})
                    except json.JSONDecodeError:
                        plates.append({"file": name})
        info["plates"] = plates
        gcodes = [n for n in zf.namelist() if n.startswith("Metadata/plate_") and n.endswith(".gcode")]
        info["gcode_files"] = gcodes
        info["sliced"] = bool(gcodes)
    return info


def _parse_slice_info(xml_text: str) -> dict[str, Any]:
    out: dict[str, Any] = {"plates": []}
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return out
    for plate in root.findall(".//plate"):
        rec: dict[str, Any] = {}
        for child in plate:
            tag = child.tag.split("}")[-1]
            if tag == "metadata":
                key = child.attrib.get("key")
                if key:
                    rec[key] = child.attrib.get("value")
                continue
            if child.attrib:
                rec[tag] = child.attrib
            elif child.text and child.text.strip():
                rec[tag] = child.text.strip()
        filaments = []
        for fil in plate.findall("filament"):
            filaments.append(fil.attrib)
        if filaments:
            rec["filaments"] = filaments
        out["plates"].append(rec)
    return out


def project_info(project: Path, *, timeout: float = 60.0) -> dict[str, Any]:
    project = project.resolve()
    meta = read_3mf_metadata(project)
    side = load_sidecar(project)
    studio: dict[str, Any] | None = None
    if project.is_file():
        with tempfile.TemporaryDirectory(prefix="bbl-info-") as td:
            work = Path(td)
            studio = run_studio(["--info", str(project), "--debug", "1"], cwd=work, timeout=timeout)
    return {
        "ok": True,
        "project": str(project),
        "sidecar": side,
        "metadata": {
            "sliced": meta.get("sliced"),
            "gcode_files": meta.get("gcode_files"),
            "slice_info": meta.get("slice_info"),
            "plates": meta.get("plates"),
            "project_settings_keys": sorted((meta.get("project_settings") or {}).keys()),
        },
        "studio_info": {
            "ok": studio.get("ok") if studio else None,
            "stdout": (studio or {}).get("stdout"),
            "stderr": (studio or {}).get("stderr"),
            "message": (studio or {}).get("message"),
        },
    }


def set_keys(project: Path, assignments: list[str]) -> dict[str, Any]:
    project = project.resolve()
    if not project.is_file():
        raise FileNotFoundError(f"project not found: {project}")
    ovs = [parse_assignment(a) for a in assignments]
    data = load_sidecar(project)
    warnings = []
    for ov in ovs:
        if not ov.looks_like_printconfig:
            warnings.append(f"key {ov.key!r} does not look like a PrintConfig key; still stored")
        data.setdefault("overrides", {})[ov.key] = ov.value
        if ov.dotted != ov.key:
            data["overrides"][ov.dotted] = ov.value
        existing = [a for a in data.get("assignments", []) if not a.startswith(ov.dotted + "=") and not a.startswith(ov.key + "=")]
        existing.append(ov.raw)
        data["assignments"] = existing
    save_sidecar(project, data)
    baked: dict[str, Any] = {"ok": False, "baked": False}
    try:
        from bbl.settings import bake_assignments

        baked = bake_assignments(project, [ov.raw for ov in ovs])
    except (FileNotFoundError, ValueError, OSError) as exc:
        warnings.append(f"3mf bake skipped: {exc}")
    return {
        "ok": True,
        "project": str(project),
        "sidecar": str(sidecar_path(project)),
        "overrides": data["overrides"],
        "baked": bool(baked.get("baked")),
        "warnings": warnings,
    }


def get_key(project: Path, key: str) -> dict[str, Any]:
    project = project.resolve()
    data = load_sidecar(project)
    ovs = assignments_from_sidecar(data)
    from bbl.keys import parse_dotted

    scope, index, bare = parse_dotted(key)
    # sidecar first
    if key in (data.get("overrides") or {}):
        return {"ok": True, "key": key, "value": data["overrides"][key], "source": "sidecar"}
    if bare in (data.get("overrides") or {}):
        return {"ok": True, "key": bare, "value": data["overrides"][bare], "source": "sidecar"}
    for ov in ovs:
        if ov.key == bare or ov.dotted == key:
            return {"ok": True, "key": key, "value": ov.value, "source": "sidecar"}

    meta = read_3mf_metadata(project)
    ps = meta.get("project_settings") or {}
    if bare in ps:
        value = ps[bare]
        if isinstance(value, list) and index is not None and index < len(value):
            value = value[index]
        return {"ok": True, "key": bare, "value": value, "source": "project_settings"}

    machine = data.get("machine")
    process = data.get("process")
    filaments = data.get("filaments") or []
    if not machine:
        raise FileNotFoundError("no sidecar presets; run project create or set machine/process first")
    triplet = flatten_triplet(machine, process or "", filaments or ["Bambu PLA Basic @BBL P1S"])
    blobs = {
        "machine": triplet["machine"],
        "process": triplet["process"],
        "filament": triplet["filaments"][index or 0] if triplet["filaments"] else {},
    }
    if scope in blobs and bare in blobs[scope]:
        return {"ok": True, "key": key, "value": blobs[scope][bare], "source": f"flattened.{scope}"}
    for name, blob in blobs.items():
        if bare in blob:
            return {"ok": True, "key": key, "value": blob[bare], "source": f"flattened.{name}"}
    meta = read_3mf_metadata(project)
    ps = meta.get("project_settings") or {}
    if bare in ps:
        return {"ok": True, "key": bare, "value": ps[bare], "source": "project_settings"}
    return {"ok": False, "key": key, "value": None, "error": "key not found"}


def slice_project(
    project: Path,
    *,
    plate: int = 0,
    output: Path | None = None,
    extra_args: list[str] | None = None,
    timeout: float = 600.0,
) -> dict[str, Any]:
    project = project.resolve()
    if not project.is_file():
        raise FileNotFoundError(f"project not found: {project}")
    if output is None:
        output = project.with_suffix("").with_suffix("")  # strip .3mf maybe twice
        output = project.parent / (project.name.replace(".gcode.3mf", "").removesuffix(".3mf") + ".gcode.3mf")
    output = output.resolve()

    data = load_sidecar(project)
    ovs = assignments_from_sidecar(data)
    machine = data.get("machine") or "Bambu Lab P1S 0.4 nozzle"
    process = data.get("process") or "0.20mm Standard @BBL X1C"
    filaments = data.get("filaments") or ["Bambu PLA Basic @BBL P1S 0.4 nozzle"]
    triplet = flatten_triplet(machine, process, filaments, overrides=ovs)
    repair_3mf_xml(project)
    from bbl.settings import harden_project_nozzles

    nozzle_fix = harden_project_nozzles(project)

    with tempfile.TemporaryDirectory(prefix="bbl-slice-") as td:
        work = Path(td)
        outdir = work / "out"
        outdir.mkdir()
        paths = write_flats(work, triplet)
        fila = ";".join(str(p) for p in paths["filament"])  # type: ignore[arg-type]
        settings = f"{paths['machine']};{paths['process']}"
        tmp_out = outdir / output.name
        args = [
            "--slice",
            str(plate),
            "--load-settings",
            settings,
            "--load-filaments",
            fila,
            "--export-3mf",
            output.name,
            "--outputdir",
            str(outdir),
            "--debug",
            "2",
        ]
        # Do not pass PrintConfig as --hyphen-flags. Official CLI only accepts a
        # handful of those names (`Invalid option --adaptive-layer-height`).
        # Overrides already live in the flattened --load-settings JSON and in
        # the baked 3MF project_settings.
        extras = list(extra_args or [])
        extras.append("--load-defaultfila=1")
        args.extend(extras)
        args.append(str(project))
        vlog("slice flats in " + str(work))
        result = run_studio(args, cwd=work, timeout=timeout)
        produced = tmp_out if tmp_out.is_file() else None
        if produced is None:
            for cand in list(outdir.rglob("*.3mf")) + list(work.rglob("*.gcode.3mf")):
                produced = cand
                break
        if produced and produced.is_file():
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(produced, output)
            result["output"] = str(output)
            # copy sidecar alongside
            if sidecar_path(project).is_file():
                save_sidecar(output, load_sidecar(project))
        else:
            result["output"] = None
            if result["ok"]:
                result["ok"] = False
                result["message"] = "slicer reported success but wrote no gcode.3mf"
        result["resolved"] = triplet["resolved"]
        result["overrides"] = [o.raw for o in ovs]
        result["nozzle_fix"] = nozzle_fix
        # estimate bits from result.json
        rj = result.get("result") or {}
        result["estimate"] = _estimate_from_result(rj)
        return result


def _estimate_from_result(rj: dict[str, Any]) -> dict[str, Any]:
    plates = rj.get("sliced_plates") or []
    times = []
    grams = []
    for p in plates:
        if not isinstance(p, dict):
            continue
        if p.get("total_predication") is not None:
            times.append(p.get("total_predication"))
        if p.get("sliced_time") is not None:
            times.append(p.get("sliced_time"))
        for f in p.get("filaments") or []:
            if isinstance(f, dict) and f.get("total_used_g") is not None:
                grams.append(f.get("total_used_g"))
    return {
        "layer_height": rj.get("layer_height"),
        "wall_loops": rj.get("wall_loops"),
        "sparse_infill_density": rj.get("sparse_infill_density"),
        "sliced_plates": plates,
        "prediction": times[0] if times else None,
        "used_g": sum(float(g) for g in grams) if grams else None,
    }


def estimate_project(project: Path) -> dict[str, Any]:
    project = project.resolve()
    meta = read_3mf_metadata(project)
    if meta.get("sliced") and meta.get("slice_info"):
        plates = (meta["slice_info"] or {}).get("plates") or []
        pred = None
        weight = None
        if plates:
            pred = plates[0].get("prediction")
            weight = plates[0].get("weight")
        return {
            "ok": True,
            "needs_slice": False,
            "source": "slice_info",
            "prediction": pred,
            "weight": weight,
            "plates": plates,
            "gcode_files": meta.get("gcode_files"),
        }
    return {
        "ok": False,
        "needs_slice": True,
        "error": "no slice_info in 3mf; run `bbl slice` first",
        "sliced": bool(meta.get("sliced")),
    }
