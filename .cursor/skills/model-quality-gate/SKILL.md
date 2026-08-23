---
name: model-quality-gate
description: >-
  Export CAD and verify it is printable before slicing: manifold mesh, single
  volume, feature size, settings vs geometry, then bbl check / inspect / advise.
  Use after CAD edits, before a print, or when a model looks fine but the
  slicer or bbl check complains.
---

# Model quality gate

Do not slice or print a part that failed this gate. Fix the CAD, re-export, re-run. The slicer is not a mesh hospital. Always `bbl --json`.

## 1. Export

```bash
openscad -o prints/part.stl -D 'part="body"' cad/thing.scad
```

OpenSCAD warnings:

- `Object may not be a valid 2-manifold` → overlap unions, overshoot differences, hull disconnected lumps. See [openscad-printable](../openscad-printable/SKILL.md).
- Preview can look closed while CLI render drops faces. Trust the CLI export.

Never export a preview assembly as a printable STL. Those names must keep `PREVIEW_do_not_print`.

## 2. Mesh check

```bash
bbl --json check prints/part.stl --watertight
bbl --json mesh assert prints/part.stl \
  --watertight --max-volumes 1 --min-feature 0.28
```

For a known-size part, add `--bbox W,D,H` in **print** orientation.

| Result | Action |
|---|---|
| Score ≥90, 1 volume, watertight | Continue |
| Not watertight, 0 unmatched edges | Overlap unions; do not ignore exit 2 |
| Multiple volumes on one part | Hull/join, or split into two `part`s |
| Degenerate faces | Coincident faces — fix booleans |
| `overhangs_no_support` | Reorient, chamfer, split, or `bbl advise` + supports |
| Thin walls / min-feature fail | Thicken to 0.8 / 1.2 / 2.0 / 2.4 |

A multi-body 3MF assembly may have multiple volumes. A single STL named as one part may not.

## 3. Settings vs geometry

```bash
bbl --json check project.3mf --watertight
bbl --json advise project.3mf
bbl --json config set project.3mf KEY=VALUE
```

Do not pass Process keys as Studio CLI hyphen-flags. Bake with `config set`.

## 4. Slice and inspect

```bash
bbl slice project.3mf -o project.gcode.3mf
bbl --json inspect project.gcode.3mf
```

H2C CLI may fail `No valid nozzle found` (Studio 02.08). Settings are still baked — slice in the Studio GUI if CLI exits that error. Do not print an unsliced 3MF.

If time or supports explode, the model is wrong, not just the profile.

## 5. Physical test

1. Dry-fit. Note bind location (bottom corners = elephant foot).
2. Exercise the function (slide, snap, drop-through).
3. Change **one** parameter. Re-export **one** STL. Reprint that part.

## Agent loop

```
edit CAD
→ export
→ bbl check / mesh assert
→ if fail: advise + fix CAD (not the STL)
→ project create / config set
→ slice + inspect
→ print only when check is clean and the printer is idle
```

Follow `next` in every `bbl --json` payload unless the user asked for something else.
