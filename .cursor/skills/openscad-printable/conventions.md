# OpenSCAD conventions (agent CAD)

## File layout

1. Header comment + `part` + `$fn`
2. Grouped parameters
3. Derived dimensions
4. 2D helpers
5. Feature modules
6. Upright assemblies
7. Print rotations (`*_print`)
8. Preview assemblies
9. `if (part == …)` switch — only place that instantiates a top-level solid

## Naming

| Pattern | Meaning |
|---|---|
| `*_upright()` | Designed pose |
| `*_print()` | Bed pose (already rotated) |
| `*_cut()` / `*_holes()` | Subtracted geometry |
| `preview_*` | Do not print |
| `eps` | Boolean overshoot |

## Patterns that print

**Funnel / relief:** two `hull()`s — one above a slot so a part finds the gap, one below so it does not hang on a lip.

**45° printable ramp:** `polyhedron` (or hull) with the slope facing the cavity; overlap the wall so it unions.

**Finger scoop:** cylinder subtracted from the *top* edge of a thick wall. No support when the part sits on its floor.

**Snap hooks:** cantilever + lead-in ramp + 90° catch. Windows oversized by `hook_clear`.

**Pins:** cylinder on one part, hole = `pin_d + 2*pin_clear` on the mate.

**AMS graphic:** separate mesh, sunk ~0.15 mm so it fuses; `bbl project create --assemble 0,1`.

**Witness coupon:** one hulled solid with a hole, a 1.2 mm wall, a short bridge, a pad — for settings tests, not a product.

## Units

Millimetres only. Comment *why* on fit and print-orientation parameters.
