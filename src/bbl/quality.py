"""Mesh + settings quality gate. No extra deps; print-doctor is optional."""

from __future__ import annotations

import math
import struct
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from bbl.settings import read_project_settings

_NS = {
    "": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02",
    "m": "http://schemas.microsoft.com/3dmanufacturing/material/2015/02",
}


class UnionFind:
    def __init__(self, n: int) -> None:
        self.p = list(range(n))

    def find(self, x: int) -> int:
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra

    def count(self) -> int:
        return len({self.find(i) for i in range(len(self.p))})


def _quant(v: tuple[float, float, float], q: float = 1e-4) -> tuple[int, int, int]:
    return (round(v[0] / q), round(v[1] / q), round(v[2] / q))


def analyze_triangles(tris: list[tuple[tuple[float, float, float], ...]]) -> dict[str, Any]:
    if not tris:
        return {
            "ok": False,
            "triangles": 0,
            "error": "no triangles",
            "watertight": False,
            "volumes": 0,
        }
    vmin = [math.inf, math.inf, math.inf]
    vmax = [-math.inf, -math.inf, -math.inf]
    verts: dict[tuple[int, int, int], int] = {}
    coords: list[tuple[float, float, float]] = []
    edges: dict[tuple[int, int], int] = {}
    degenerate = 0
    slivers = 0
    overhang_tris = 0
    min_edge = math.inf

    def vid(p: tuple[float, float, float]) -> int:
        k = _quant(p)
        i = verts.get(k)
        if i is None:
            i = len(coords)
            verts[k] = i
            coords.append(p)
        return i

    indexed: list[tuple[int, int, int]] = []
    for t in tris:
        a, b, c = t[0], t[1], t[2]
        for p in (a, b, c):
            for i in range(3):
                vmin[i] = min(vmin[i], p[i])
                vmax[i] = max(vmax[i], p[i])
        ia, ib, ic = vid(a), vid(b), vid(c)
        if ia == ib or ib == ic or ic == ia:
            degenerate += 1
            continue
        ab = math.dist(a, b)
        bc = math.dist(b, c)
        ca = math.dist(c, a)
        min_edge = min(min_edge, ab, bc, ca)
        # sliver: area tiny vs longest edge
        cr = (
            (b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1]),
            (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2]),
            (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]),
        )
        area2 = math.sqrt(cr[0] ** 2 + cr[1] ** 2 + cr[2] ** 2)
        longest = max(ab, bc, ca)
        if longest > 0 and area2 < 1e-8 * longest:
            slivers += 1
        if area2 > 0 and cr[2] / area2 < -0.5:
            overhang_tris += 1
        indexed.append((ia, ib, ic))
        for u, v in ((ia, ib), (ib, ic), (ic, ia)):
            key = (u, v) if u < v else (v, u)
            edges[key] = edges.get(key, 0) + 1

    uf = UnionFind(len(coords))
    for ia, ib, ic in indexed:
        uf.union(ia, ib)
        uf.union(ib, ic)
    unmatched = sum(1 for n in edges.values() if n != 2)
    bbox = {
        "min": [round(vmin[0], 4), round(vmin[1], 4), round(vmin[2], 4)],
        "max": [round(vmax[0], 4), round(vmax[1], 4), round(vmax[2], 4)],
        "size": [round(vmax[i] - vmin[i], 4) for i in range(3)],
    }
    watertight = unmatched == 0 and degenerate == 0
    return {
        "ok": True,
        "triangles": len(tris),
        "vertices": len(coords),
        "bbox": bbox,
        "watertight": watertight,
        "unmatched_edges": unmatched,
        "degenerate_faces": degenerate,
        "sliver_faces": slivers,
        "volumes": uf.count(),
        "overhang_triangles": overhang_tris,
        "min_edge_mm": None if min_edge is math.inf else round(min_edge, 4),
    }


def _read_stl(path: Path) -> list[tuple[tuple[float, float, float], ...]]:
    data = path.read_bytes()
    if data[:5].lower() == b"solid" and b"facet" in data[:400]:
        return _read_stl_ascii(data.decode("utf-8", errors="replace"))
    if len(data) < 84:
        raise ValueError(f"stl too small: {path}")
    count = struct.unpack_from("<I", data, 80)[0]
    tris = []
    off = 84
    for _ in range(count):
        if off + 50 > len(data):
            break
        nums = struct.unpack_from("<12f", data, off)
        tris.append((nums[3:6], nums[6:9], nums[9:12]))
        off += 50
    return tris


def _read_stl_ascii(text: str) -> list[tuple[tuple[float, float, float], ...]]:
    verts: list[tuple[float, float, float]] = []
    tris = []
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) >= 4 and parts[0] == "vertex":
            verts.append((float(parts[1]), float(parts[2]), float(parts[3])))
            if len(verts) == 3:
                tris.append(tuple(verts))
                verts = []
    return tris


def _local(tag: str) -> str:
    return tag.split("}")[-1]


def _read_3mf_mesh(path: Path) -> list[tuple[tuple[float, float, float], ...]]:
    tris: list[tuple[tuple[float, float, float], ...]] = []
    with zipfile.ZipFile(path) as zf:
        names = [n for n in zf.namelist() if n.endswith(".model")]
        for name in names:
            raw = zf.read(name)
            try:
                root = ET.fromstring(raw)
            except ET.ParseError:
                continue
            for mesh in root.iter():
                if _local(mesh.tag) != "mesh":
                    continue
                verts: list[tuple[float, float, float]] = []
                for child in mesh:
                    if _local(child.tag) == "vertices":
                        for v in child:
                            if _local(v.tag) != "vertex":
                                continue
                            verts.append(
                                (
                                    float(v.attrib.get("x", 0)),
                                    float(v.attrib.get("y", 0)),
                                    float(v.attrib.get("z", 0)),
                                )
                            )
                    if _local(child.tag) == "triangles":
                        for t in child:
                            if _local(t.tag) != "triangle":
                                continue
                            try:
                                i = int(t.attrib["v1"])
                                j = int(t.attrib["v2"])
                                k = int(t.attrib["v3"])
                            except (KeyError, ValueError):
                                continue
                            if max(i, j, k) < len(verts):
                                tris.append((verts[i], verts[j], verts[k]))
    return tris


def analyze_mesh(path: Path) -> dict[str, Any]:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"model not found: {path}")
    suffix = path.suffix.lower()
    if suffix == ".stl":
        tris = _read_stl(path)
        source = "stl"
    elif suffix == ".3mf":
        tris = _read_3mf_mesh(path)
        source = "3mf"
    else:
        raise ValueError(f"unsupported mesh type: {suffix}")
    rec = analyze_triangles(tris)
    rec["path"] = str(path)
    rec["source"] = source
    return rec


def _f(value: Any, default: float | None = None) -> float | None:
    if value is None:
        return default
    if isinstance(value, list):
        value = value[0] if value else default
    if value is None:
        return default
    try:
        return float(str(value).rstrip("%"))
    except (TypeError, ValueError):
        return default


def settings_vs_geometry(project: Path, mesh: dict[str, Any]) -> list[dict[str, Any]]:
    ps = read_project_settings(project) if Path(project).suffix.lower() == ".3mf" else {}
    findings: list[dict[str, Any]] = []
    if not ps:
        return findings
    size = (mesh.get("bbox") or {}).get("size") or [0, 0, 0]
    min_dim = min(size) if size else 0
    line = _f(ps.get("line_width"), 0.42) or 0.42
    walls = int(_f(ps.get("wall_loops"), 2) or 2)
    need = line * walls
    if min_dim and min_dim < need:
        findings.append(
            {
                "id": "thin_for_walls",
                "severity": "warning",
                "text": f"smallest bbox {min_dim}mm < wall_loops*{line}={need:.2f}mm",
                "fix": f"wall_loops={max(1, int(min_dim / line))}",
            }
        )
    layer = _f(ps.get("layer_height"), 0.2) or 0.2
    if min_dim and min_dim < layer * 2:
        findings.append(
            {
                "id": "feature_vs_layer",
                "severity": "warning",
                "text": f"smallest bbox {min_dim}mm is under 2× layer_height {layer}",
                "fix": f"layer_height={max(0.08, round(min_dim / 3, 2))}",
            }
        )
    support = str(ps.get("enable_support") or "0")
    overhangs = int(mesh.get("overhang_triangles") or 0)
    if overhangs > 20 and support in ("0", "false", "False"):
        findings.append(
            {
                "id": "overhangs_no_support",
                "severity": "warning",
                "text": f"{overhangs} downward faces and enable_support=0",
                "fix": "enable_support=1",
            }
        )
    return findings


def score_mesh(mesh: dict[str, Any], findings: list[dict[str, Any]]) -> tuple[int, list[dict[str, Any]]]:
    issues: list[dict[str, Any]] = list(findings)
    score = 100
    if not mesh.get("ok"):
        return 0, [{"id": "empty", "severity": "critical", "text": mesh.get("error") or "empty mesh"}]
    if not mesh.get("watertight"):
        score -= 40
        issues.append(
            {
                "id": "not_watertight",
                "severity": "critical",
                "text": f"not watertight ({mesh.get('unmatched_edges')} unmatched edges)",
                "fix": "repair the mesh in CAD (union overlaps, close holes)",
            }
        )
    vols = int(mesh.get("volumes") or 0)
    if vols > 1:
        score -= 15
        issues.append(
            {
                "id": "multiple_volumes",
                "severity": "warning",
                "text": f"{vols} disconnected volumes — possible sliver or leftover body",
                "fix": "boolean-union in CAD so OpenSCAD reports 1 solid",
            }
        )
    deg = int(mesh.get("degenerate_faces") or 0)
    if deg:
        score -= min(20, deg)
        issues.append({"id": "degenerate", "severity": "warning", "text": f"{deg} degenerate faces"})
    if int(mesh.get("overhang_triangles") or 0) > 50:
        score -= 5
    score = max(0, min(100, score))
    return score, issues


def apply_asserts(
    mesh: dict[str, Any],
    *,
    watertight: bool = False,
    bbox: tuple[float, float, float] | None = None,
    bbox_tol: float = 0.8,
    min_feature: float | None = None,
    max_volumes: int | None = None,
) -> list[str]:
    fails: list[str] = []
    if watertight and not mesh.get("watertight"):
        fails.append("mesh is not watertight")
    if bbox:
        size = (mesh.get("bbox") or {}).get("size") or []
        if len(size) != 3:
            fails.append("no bbox")
        else:
            for i, label in enumerate(("x", "y", "z")):
                if abs(float(size[i]) - bbox[i]) > bbox_tol:
                    fails.append(f"bbox {label} {size[i]} != {bbox[i]} ±{bbox_tol}")
    if min_feature is not None:
        edge = mesh.get("min_edge_mm")
        size = (mesh.get("bbox") or {}).get("size") or [0]
        thinnest = min([x for x in ([edge] if edge else []) + list(size) if x])
        if thinnest < min_feature:
            fails.append(f"min feature {thinnest}mm < {min_feature}mm")
    if max_volumes is not None and int(mesh.get("volumes") or 0) > max_volumes:
        fails.append(f"volumes {mesh.get('volumes')} > {max_volumes}")
    return fails


def parse_bbox(text: str) -> tuple[float, float, float]:
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if len(parts) != 3:
        raise ValueError("bbox must be W,D,H in millimetres")
    return (float(parts[0]), float(parts[1]), float(parts[2]))


def check_path(
    path: Path,
    *,
    watertight: bool = False,
    bbox: str | None = None,
    bbox_tol: float = 0.8,
    min_feature: float | None = None,
    max_volumes: int | None = None,
) -> dict[str, Any]:
    path = Path(path)
    mesh = analyze_mesh(path)
    findings = settings_vs_geometry(path, mesh) if path.suffix.lower() == ".3mf" else []
    score, issues = score_mesh(mesh, findings)
    want_bbox = parse_bbox(bbox) if bbox else None
    assert_fails = apply_asserts(
        mesh,
        watertight=watertight,
        bbox=want_bbox,
        bbox_tol=bbox_tol,
        min_feature=min_feature,
        max_volumes=max_volumes,
    )
    critical = [i for i in issues if i.get("severity") == "critical"] or [
        {"id": "assert", "severity": "critical", "text": f} for f in assert_fails
    ]
    # asserts that are only size constraints should fail even if mesh is healthy
    blocking = bool(critical) if (not watertight and not bbox and min_feature is None and max_volumes is None) else bool(
        [i for i in issues if i.get("severity") == "critical"] or assert_fails
    )
    if assert_fails and not any(i.get("id") == "assert" for i in issues):
        issues.extend({"id": "assert", "severity": "critical", "text": f} for f in assert_fails)
        score = min(score, 40)
        blocking = True
    ok = score >= 70 and not blocking
    return {
        "ok": ok,
        "score": score,
        "path": str(path),
        "mesh": mesh,
        "issues": issues,
        "asserts": assert_fails,
        "blocking": blocking,
        "engine": "bbl.quality",
    }
