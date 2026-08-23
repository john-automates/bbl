---
name: fusion360-prints
description: >-
  Design printable parts in Fusion 360 (parametric tolerances, orientation,
  threads, STL export). Use only when the user asks for Fusion 360, .f3d, or
  Product Design Online-style CAD — default CAD for bbl workflows is OpenSCAD.
---

# Fusion 360 for printable parts

Use when the user explicitly wants Fusion. Print rules still come from [design-for-fdm](../design-for-fdm/SKILL.md) and [fits-and-joints](../fits-and-joints/SKILL.md).

Product Design Online pattern: **parameters first, printer second**. Fusion will not add FDM clearance for you.

## Start every file with user parameters

`Modify → Change Parameters`:

| Name | Start | Use |
|---|---|---|
| `nozzle` | 0.4 mm | Walls = n × nozzle |
| `layer` | 0.2 mm | Feature heights |
| `clear_slide` | 0.40 mm | Per-side sliding gap |
| `clear_pin` | 0.28 mm | Pins / loose holes |
| `wall` | 2.4 mm | Shells |

Dimension from these. After a test print, change one parameter.

## Model like you will print it

1. Sketch on the bed face when possible.
2. `Inspect → Draft Analysis` with pull direction = print Z. Steeper than 45° from Z → chamfer, split, or accepted support.
3. Shell walls to `wall`.
4. Chamfer bed edges 0.4 mm × 45°. Fillet internal corners 0.5–1.0 mm. Do not fillet the bed.
5. Separate **bodies** per printable part (and per AMS color). Each body is a solid. Export each as its own STL, already rotated. Assemblies get `PREVIEW` in the filename.

## Fits

- Moving pin: `nominal + 2*clear_pin` (diameter).
- Snap lids: offset by `clear_slide`; never mate at zero.
- Heat-set inserts: hole ~0.1 mm under insert OD.
- Printed threads: Fusion’s ~0.1 mm clearance is for machining. **Offset Face** ~0.3–0.5 mm, ≥M8, coarse pitch. Tap small holes instead.

## Export STL

- `File → 3D Print` or Save as STL.
- Refinement: High or ~0.05 mm deviation / 1°. Units: millimetres.
- Then [model-quality-gate](../model-quality-gate/SKILL.md) the same as an OpenSCAD export.

## Do not

- Do not send a Fusion assembly with six loose bodies as “one part”.
- Do not rely on cosmetic (not modeled) threads for a printed screw.
