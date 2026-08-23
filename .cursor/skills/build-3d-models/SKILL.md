---
name: build-3d-models
description: >-
  Design printable 3D models (OpenSCAD → STL → bbl check → slice → print).
  Use when the user asks to build, model, CAD, design, remix, or iterate a 3D
  part; mentions OpenSCAD, Fusion 360, STL, 3MF, print orientation, or a new
  physical object.
---

# Build 3D models

Companion to the [bbl](../../../SKILL.md) printer skill. Default target: **Bambu Lab, 0.4 mm nozzle**. Prefer OpenSCAD unless the user asks for Fusion 360.

| Need | Skill |
|---|---|
| Overhangs, walls, orientation, supports | [design-for-fdm](../design-for-fdm/SKILL.md) |
| How to write the SCAD | [openscad-printable](../openscad-printable/SKILL.md) |
| Clearances, snaps, holes, drawers | [fits-and-joints](../fits-and-joints/SKILL.md) |
| Export + mesh/print checks | [model-quality-gate](../model-quality-gate/SKILL.md) |
| Fusion 360 (only if asked) | [fusion360-prints](../fusion360-prints/SKILL.md) |

Sources: [sources.md](sources.md).

## Loop

1. **Write the job, not the mesh.** What it does, what must fit, whether it must print without supports. Put numbers in parameters. A short PRD if it is more than a coupon.
2. **Pick print orientation before you sketch.** Bed face = smoothest and strongest in XY. Rotate the *export* so that face is +Z. Preview assemblies stay upright and are never printed.
3. **Design to the nozzle.** Walls are multiples of 0.4 mm (1.2 / 1.6 / 2.0 / 2.4). Features thinner than 0.8 mm do not print reliably.
4. **Avoid supports by geometry.** ≤45° from vertical. Chamfer bed-facing edges. Split the part instead of hanging a long bridge.
5. **Parametrize fits.** Never mate two solids at the same number. Sliding ≈ 0.40 mm/side on a tuned H2C. See fits-and-joints.
6. **One solid per printable part.** Union overlapping volumes. Cuts punch through with `eps`.
7. **Export, then gate.** `openscad` (or the project’s export script) → `bbl --json check` / `mesh assert`. Fix CAD, do not “heal” the STL in the slicer.
8. **Test the function.** If it binds, change one parameter and reprint only that part.

Recommended project layout (when starting a new object):

```
cad/           # .scad (or Fusion exports)
prints/        # oriented STLs + 3MF
scripts/       # export.sh
PRD.md         # job + numbers
```

## Defaults

| Knob | Start here |
|---|---|
| Layer height | 0.20 mm |
| Walls | 3 (cosmetic) / 4–5 (load) |
| Infill | 15% gyroid; add walls before infill |
| Top / bottom | 5 |
| Supports | None unless the user accepts scars |
| Elephant-foot | 0.15 mm in slicer + small bed chamfer in CAD |
| Material | PLA indoor; PETG if it must flex, heat, or live near a window |

## Hard rules

- Printable exports are already oriented. Do not ask the user to rotate a designed bed-face in the slicer.
- Preview / assembly meshes keep `PREVIEW_do_not_print` in the name.
- Strength is anisotropic: load along layers, not across them (hooks, pins, clips).
- If `bbl check` fails watertight or reports multiple volumes on a single part, fix the boolean.
- Slice and print with `bbl`. Do not start a print while the printer is RUNNING or PAUSE.

## One part vs split

Split when a face would be a long unsupported bridge, a cosmetic face would land on supports, a snap or graphic needs a different bed face, or a reprint should not rebuild the whole object. Keep one piece when the joint is worse than the overhang.
