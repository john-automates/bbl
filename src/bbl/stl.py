"""Tiny ASCII STL writer (no extra deps)."""

from __future__ import annotations

from pathlib import Path


def write_cube_stl(path: Path, size: float = 20.0) -> Path:
    """Axis-aligned cube from (0,0,0) to (size,size,size) millimetres."""
    s = float(size)
    # (normal, v1, v2, v3) — two triangles per face, CCW when looking along -normal? 
    # Use outward normals.
    faces = [
        ((0, 0, -1), (0, 0, 0), (s, 0, 0), (s, s, 0)),
        ((0, 0, -1), (0, 0, 0), (s, s, 0), (0, s, 0)),
        ((0, 0, 1), (0, 0, s), (s, s, s), (s, 0, s)),
        ((0, 0, 1), (0, 0, s), (0, s, s), (s, s, s)),
        ((0, -1, 0), (0, 0, 0), (s, 0, s), (s, 0, 0)),
        ((0, -1, 0), (0, 0, 0), (0, 0, s), (s, 0, s)),
        ((0, 1, 0), (0, s, 0), (s, s, 0), (s, s, s)),
        ((0, 1, 0), (0, s, 0), (s, s, s), (0, s, s)),
        ((-1, 0, 0), (0, 0, 0), (0, s, 0), (0, s, s)),
        ((-1, 0, 0), (0, 0, 0), (0, s, s), (0, 0, s)),
        ((1, 0, 0), (s, 0, 0), (s, 0, s), (s, s, s)),
        ((1, 0, 0), (s, 0, 0), (s, s, s), (s, s, 0)),
    ]
    lines = ["solid cube"]
    for n, a, b, c in faces:
        lines.append(f"  facet normal {n[0]:.6f} {n[1]:.6f} {n[2]:.6f}")
        lines.append("    outer loop")
        for v in (a, b, c):
            lines.append(f"      vertex {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}")
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append("endsolid cube")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    return path
