# FDM starting numbers (0.4 mm nozzle)

Tune after a test print on the user’s machine. Design-time defaults, not slicer law.

## Geometry

| Feature | Start | Notes |
|---|---|---|
| Wall, cosmetic | 1.2 mm | 3 perimeters |
| Wall, functional | 2.0–2.4 mm | Boxes, drawers, housings |
| Min feature / text stroke | 0.8–1.2 mm | Below 0.8 mm is luck |
| Emboss height | 0.4–0.9 mm | Large type |
| Deboss depth | 0.4–0.7 mm | Large type |
| Bottom chamfer | 0.3–0.6 mm @ 45° | Elephant foot |
| Inside fillet | 0.5–1.0 mm | Stress, not bed edges |
| Hole oversize (vertical) | +0.20 mm dia | Or ream |
| Bridge budget | ≤30 mm | Prefer holes-in-last-layers |
| Self-support angle | ≤45° from Z | 60° only on hidden faces |

## Fits (also see fits-and-joints)

| Fit | Per-side gap | Suggested param |
|---|---|---|
| Friction / press | 0.05–0.15 mm | Prototype; do not ship first try |
| Sliding (drawer, lid) | 0.30–0.50 mm | `clear_slide = 0.40` |
| Pin in hole | 0.20–0.30 mm | `pin_clear = 0.28` |
| Snap / hook | 0.25–0.35 mm + lead-in | `hook_clear = 0.30`, `hook_catch = 1.20` |
| Closed inset (no grind) | 0.30–0.50 mm | `front_inset = 0.40` |

## Slice defaults we design against

Set with `bbl --json config set PROJECT KEY=VALUE`.

| Setting | Value |
|---|---|
| `layer_height` | 0.20 |
| `initial_layer_print_height` | 0.20 |
| `wall_loops` | 3 (5 if the part is a clip or hook) |
| `sparse_infill_density` | 15 |
| `sparse_infill_pattern` | gyroid |
| `top_shell_layers` / `bottom_shell_layers` | 5 |
| `elefant_foot_compensation` | 0.15 |
| `enable_support` | 0 unless the user accepts it |

## Strength vs mass

Add in this order: more walls → more top/bottom → ribs → orientation change → more infill. Stop at 4–5 walls and ~25% infill for almost every desktop part.
