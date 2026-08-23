---
name: openscad-printable
description: >-
  Write printable OpenSCAD: parameters, part selector, manifold booleans,
  print-oriented exports. Use when editing .scad files, adding a part,
  exporting STL, or the user mentions OpenSCAD, $fn, hull, difference, or
  linear_extrude.
---

# OpenSCAD, printable

Parametric OpenSCAD that exports one oriented solid per part. Patterns: [conventions.md](conventions.md).

## File shape

```
// What it is. Units: millimetres.
part = "preview";          // printable names vs preview names
$fn = 36;                  // raise on circles that must look round

// --- parameters (named, one job each) ---
wall = 2.4;
clear_slide = 0.40;

// --- derived ---
inner_w = box_w - 2 * wall;

// modules: 2D helpers, then solids, then *_print() rotations, then part switch
```

- Parameters at the top. Derived next. Lift magic numbers out of modules.
- `part` selects **one** top-level solid. Printable names vs `preview` / `preview_*`.
- Print modules rotate the upright design onto the bed. Preview stays upright.

## Manifold booleans (non-negotiable)

OpenSCAD warns `Object may not be a valid 2-manifold` when faces only *touch*.

- **Union:** overlap. Sink a boss `0.2–0.4` mm into the plate.
- **Difference:** overshoot. Cutters start `eps` before the wall and end `eps` past it. `eps = 0.05` (or `0.2` for big cuts).
- **Never** share a coincident face as the only contact.
- Prefer `hull()` of overlapping primitives when you need one organic solid.
- `offset(r=…) offset(delta=-…)` is the 2D fillet, then `linear_extrude`.

```openscad
eps = 0.05;

difference() {
    cube([20, 20, wall]);
    translate([10, 10, -eps])
        cylinder(h = wall + 2 * eps, d = hole_d);
}
```

## 2D then extrude

Default: 2D profile → `linear_extrude` / `rotate_extrude`. `polyhedron` only when a wedge cannot be a hull.

- Circles: `$fn` divisible by 4 when the bounding box should stay honest.
- Text strokes must stay fat (≥1.2 mm).

## Print orientation lives in CAD

```openscad
module housing_print() {
    // Back on the bed: a front opening becomes last-layer hole, not a bridge.
    translate([0, 0, box_d / 2])
        rotate([-90, 0, 0])
            housing_upright();
}
```

Name it `*_print()` or `*_upright()`. Export the print module. Do not ask the user to rotate in the slicer.

## Export

```bash
openscad -o prints/part.stl -D 'part="body"' cad/thing.scad
# or a project export.sh that loops part names
```

Preview STLs must include `PREVIEW_do_not_print`. After every CAD change, run [model-quality-gate](../model-quality-gate/SKILL.md).

## What not to do

- Do not leave disconnected solids as a “printable part”.
- Do not put assembly translations in a printable `part`.
- Do not hard-code a clearance on one mate and a parameter on the other.
- Do not raise `$fn` to 200 on the whole file.
