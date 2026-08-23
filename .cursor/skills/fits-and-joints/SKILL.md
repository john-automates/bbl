---
name: fits-and-joints
description: >-
  Size clearances, sliding fits, snap hooks, pins, holes, and printed threads
  for FDM parts. Use when designing mating parts, drawers, lids, clips,
  holes for hardware, or when a print binds, rattles, or will not snap.
---

# Fits and joints

FDM is not a mill. Two faces modeled at the same number will **weld or bind**. Put the gap in a named parameter and reprint only the cheaper mate after the first test.

Target: Bambu, 0.4 mm nozzle, PLA/PETG. Numbers below are H2C starting points.

## Starting gaps (per side unless noted)

| Intent | Gap | Suggested param | Feel |
|---|---|---|---|
| Sliding tray / drawer | 0.40 mm | `clear_slide` | Moves, does not dump on a nudge |
| Close without grinding | 0.40 mm | `front_inset` | Front sits slightly inset |
| Hidden lost-part gap | 1.2 mm + 45° ramp | `rear_gap` | Nothing falls behind |
| Pin alignment | 0.28 mm | `pin_clear` | Drops in, little rattle |
| Cantilever hook | 0.30 mm | `hook_clear` | Clicks; `hook_catch = 1.20` |
| Detent bump | +0.18 mm on pocket | `detent_r` vs pocket | Soft click |
| Opening vs rounded corners | +0.80 mm | `opening_extra` | Radiused hole does not pinch |

If it **binds**: add 0.10 mm to that one parameter, re-export that part only. If it **rattles**: subtract 0.10 mm. Do not sand a design you can re-print in an hour.

## Rules

1. **One parameter owns the fit.** Both sides read it.
2. **Elephant’s foot eats clearance** on the first 0.4–0.8 mm of Z. Chamfer bed edges; `elefant_foot_compensation=0.15`.
3. **Holes print small.** Vertical holes: +0.20 mm diameter, or ream. Horizontal holes are oblong — print them as Z holes or add a teardrop.
4. **Inner corners stay sharp-ish** when a rectangular part must slide. A large inner radius pinches a square drawer.
5. **Lead-ins.** Chamfer the entering edge of every slide and snap. Hooks get a ramp, then a 90° catch.
6. **Anisotropy.** Print cantilevers so the beam’s length is in XY.
7. **Iterate on a coupon** if the joint is new: 20 mm of slide, or two hooks and two pins.

## Snap hooks

```
hook_w = 8.0;     // beam width
hook_t = 1.6;     // ~4 perimeters
hook_l = 7.2;
hook_catch = 1.20;
hook_clear = 0.30;
```

- Pins take shear; hooks take retention.
- PETG hooks flex more than PLA; PLA wants slightly longer/thinner beams.

## Hardware holes

| Hardware | Hole | Notes |
|---|---|---|
| Heat-set insert (M3 typical) | ~0.1 mm *under* insert OD | Iron in; do not model threads |
| Clearance for M3 screw | 3.2–3.4 mm | |
| Printed nut trap | hex + 0.2 mm across flats | Walls ≥1.2 mm around it |

## Printed threads (Product Design Online)

Avoid unless asked. Prefer ≥M8–M12, coarse pitch, 0.16 mm layers. Fusion’s ~0.1 mm thread clearance is too tight — offset ~0.3–0.5 mm and test. Or tap after printing.

## Living hinges

Thin PETG strap, printed flat. Not PLA.

## Diagnose

| Symptom | First change |
|---|---|
| Won’t start | Chamfer + 0.10 mm more clear |
| Starts, then binds | Check derived width; square the pocket |
| Falls out | `clear_slide -= 0.10` or add detent |
| Snap won’t click | Lower `hook_catch` or thin `hook_t` |
| Snap pops loose | Longer catch, PETG, or more `hook_w` |
| Hole too tight for pin | `2 * pin_clear` += 0.10 |
