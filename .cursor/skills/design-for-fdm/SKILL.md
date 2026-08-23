---
name: design-for-fdm
description: >-
  Design-for-FDM rules for printable models: overhangs, walls, orientation,
  supports, bridging, first layer, and strength. Use when modeling a part,
  choosing print orientation, deciding on supports, or the user mentions
  overhangs, bridges, walls, chamfers, fillets, warping, or layer strength.
---

# Design for FDM

Assumption: **0.4 mm nozzle**, 0.20 mm layers, Bambu. Numbers: [rules.md](rules.md).

FDM is gravity + cooling. Every layer must sit on plastic, air (a short bridge), or support. Design the solid so the first two win.

## Orientation first

Decide the bed face before features.

1. Put the largest flat face on the bed.
2. Put tensile load in XY (along roads), never as Z-peel on a hook, pin, or clip.
3. Turn steep overhangs into top faces or into holes in the last layers.
4. Accept a weird-looking pose if it kills supports. A box with a front opening prints on its back so the opening is a hole, not a long bridge.

Bed face = smoothest cosmetic face. Support-facing face = roughest. Do not put lettering or a mating plane on supports.

## The 45° rule

Measure from vertical (Z):

| Angle from vertical | Action |
|---|---|
| 0–45° | Self-supporting. Quality falls as you approach 45°. |
| 45–60° | Possible with slow layers + cooling. Do not rely on it for a show face. |
| >60° or 90° roofs | Support, split, or redesign. |

**Chamfer, don’t fillet, toward the bed.** A bottom fillet is a steep overhang on layer 1–3. A 45° chamfer prints clean and also fights elephant’s foot. Fillets belong on top edges and inside corners (stress).

## Walls and features

Walls are integer perimeters. Design thickness as a multiple of ~0.4 mm.

| Role | Thickness | Why |
|---|---|---|
| Minimum real wall | 0.8 mm | Two perimeters. One-line walls fail. |
| Everyday | 1.2–1.6 mm | Cosmetic + light use |
| Functional shells | 2.0–2.4 mm | Boxes, drawers — stiff, still hollow |
| Structural | 2.4–3.2 mm + ribs | Add ribs before bloating the whole wall |

- 1.0 mm and 1.5 mm walls force gap-fill. Avoid them.
- Emboss: ≥0.8 mm tall, strokes ≥1.2 mm wide (0.4–0.9 mm height is enough on large type).
- Holes: smallest reliable ~1.2 mm. Vertical holes print undersized — open them 0.2 mm or ream after.
- Circles that look round in the viewport can still print as hexagons. `$fn = 36` minimum on parts.

## Bridges vs supports

| Span (PLA, cooled) | Expectation |
|---|---|
| <10 mm | Fine |
| 10–30 mm | Usually OK if slow |
| 30–50 mm | Sag risk; inspect |
| >50 mm | Redesign or support |

Prefer no supports: scars, time, and `bbl check` will flag overhangs. If you must, `bbl config set` `enable_support`, `support_type`, `support_threshold_angle` after the mesh is otherwise clean.

Split instead of support when the split plane gives two flat beds and a simple joint (pins + hooks).

## Strength (CNC Kitchen)

- Add **walls** (and top/bottom layers) before raising infill. 4–5 walls + 15–25% gyroid beats 2 walls + 80% infill.
- Infill spans top layers and stops crush. 15% gyroid is the desktop default.
- PLA indoor; PETG for clips that flex or live warmer; ASA/PC only if outdoor/heat is stated.

## First layer is a design problem too

- Large bed area sticks; tiny footprints need a brim or a designed pad.
- Sharp corners warp — round the plan or add a mouse-ear.
- 0.3–0.6 mm 45° chamfer on bed-touching edges. Pair with `elefant_foot_compensation=0.15`.
- If the first layer is not slightly squished and closed, stop; do not debug the model.

## Manifold or it does not exist

- Union overlapping volumes (sink a boss 0.2 mm into the plate).
- Difference cutters punch through (`eps` past the wall).
- One printable part = one volume. Preview assemblies are a different export.

## Checklist before you export

- [ ] Bed face chosen; export already rotated
- [ ] Overhangs ≤45° or explicitly supported / split
- [ ] Walls on 0.4 mm multiples, ≥0.8 mm
- [ ] Bottom = chamfer, top/inside = fillet
- [ ] Load in XY
- [ ] Fits have clearance (not zero)
- [ ] Single manifold per printable part
