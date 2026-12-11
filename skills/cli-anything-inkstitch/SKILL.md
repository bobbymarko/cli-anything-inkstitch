---
name: "cli-anything-inkstitch"
description: >-
  Command-line interface for Ink/Stitch — A stateful command-line interface for machine-embroidery digitization, following the same patterns as cli-anything-inkscape. Directly manipulates SVG (XML) documents with `inkstitch:` namespace attributes via lxml, then invokes the Ink/Stitch binary for stitch generation, preview, and export to DST/PES/JEF/VP3 and other machine formats.
---

# cli-anything-inkstitch

A stateful command-line interface for machine-embroidery digitization, following the same patterns as `cli-anything-inkscape`. Sits between vector preparation and stitch generation: writes `inkstitch:` namespace attributes onto SVG path elements via lxml (the digitization step has no native CLI in Ink/Stitch), then delegates to the Ink/Stitch binary for stitch-plan preview and machine-format export.

> **Starting from a Melco/Chroma `.rde` file?** Convert it first with
> `python3 tools/rde_to_inkstitch.py design.rde design.svg`, then `document
> open` the result. See the **chroma-rde-import** skill for what the converter
> decides and how to verify it.

## Installation

```bash
pip install cli-anything-inkstitch
```

**Prerequisites:**
- Python 3.10+
- Ink/Stitch must be installed on your system (https://inkstitch.org/docs/install/)
- The Ink/Stitch binary must be on `PATH`, or pointed at via `INKSTITCH_BINARY`, or recorded in the project JSON's `session.inkstitch_binary`.

## Usage

### Basic Commands

```bash
# Show help
cli-anything-inkstitch --help

# Start interactive REPL mode (against an existing or new project)
cli-anything-inkstitch --project /abs/path/logo.inkstitch-cli.json

# Open an SVG into a new project
cli-anything-inkstitch document open --project /abs/path/logo.inkstitch-cli.json --svg /abs/path/logo.svg

# Run with JSON output (for agent consumption)
cli-anything-inkstitch --json element list --project /abs/path/logo.inkstitch-cli.json --refresh
```

### REPL Mode

When invoked with only `--project` and no subcommand, the CLI enters an interactive REPL session:

```bash
cli-anything-inkstitch --project /abs/path/logo.inkstitch-cli.json
```

You can also start the REPL with a nonexistent project path. The CLI seeds a new in-memory project (you must `document open --svg <path>` before mutating):

```bash
cli-anything-inkstitch --project /abs/path/new-logo.inkstitch-cli.json
```

REPL meta-commands are prefixed with `:`  — `:save`, `:exit`, `:help`. All other input is parsed as a normal subcommand.

### Digitization model

Every embroidery file starts as an SVG annotated with `inkstitch:*` attributes. This CLI's job is to set those attributes correctly per element, then hand the SVG to Ink/Stitch for stitch math. The element's *stitch type* (`auto_fill`, `satin_column`, `running_stitch`, etc.) is determined by a combination of the path's geometry (fill / stroke / stroke-width) and the `inkstitch:*` attributes set on it. Use `schema get-stitch-type --type <name>` to discover what params each type accepts.

## Command Groups


### Document

Document and project management.

| Command | Description |
|---------|-------------|
| `new` | Create a new project (no SVG attached yet) |
| `open` | Open an existing SVG and create/attach a project |
| `import-image` | Color raster (PNG/JPG logo) → traced px-unit SVG of plain fills, one `<g id="color_N">` per color, largest area first, and attach it to the project. `--image`, one of `--width-mm`/`--height-mm`, `--colors N` (max, default 6; near-identical colors merge, so you can get fewer), `--background auto\|none\|#rrggbb` (auto = transparent pixels, else the dominant border color; it is not stitched), `--overlap-mm` (each color runs this far under the colors stitched after it; default 0.3), `--sew-first '#rrggbb,...'` (these colors sew first, in that order; a raster can't say which shape is in front, so list the ones behind: a sun behind a mountain, so the mountain sews last with a crisp edge), `--min-area-mm2` / `--min-width-mm` (regions smaller than the engine's Small Fill limit, 1.4 mm², or thinner everywhere than 0.5 mm merge into their surroundings: specks dropped, pinholes closed; 0 = off; payload `specks` lists them), `--simplify-mm` (outline refit tolerance, default 0.05, never below 0.75 source pixels so pixel stair-steps on slopes come back straight; payload `nodes {before, after}`), `--palette NAME` (snap each layer to its nearest thread, as `apply-palette`; layers then carry `source_color` and `thread`), `--preview PNG` (source \| color-reduced \| traced), `--svg-out`, `--force`. Anti-aliased and JPEG edge colors are folded into their neighbours instead of becoming hairline layers. Payload: `layers [{group, color, area_mm2, elements}]`, `background`, `fidelity {agreement, layer_iou}` (traced layers vs the color-reduced source, pixel by pixel). Look at the preview: fidelity says the trace matches the reduced image, not that the reduction kept what matters. Requires the `trace` extra. |
| `prep` | Assign IDs, inline CSS-class fills/strokes, and detect/handle Illustrator stroke-to-outline rings (`--illustrator-rings={detect\|skip\|fill-black\|satin}`) |
| `set-context` | Capture design-intent context (material, stretch, thread, stabilizer, hoop_tension, intent, plus arbitrary `--set KEY=VALUE`). Caps: `--cap-style structured\|unstructured\|trucker\|beanie` and `--cap-frame wide-angle\|standard\|flat` (~270° cap driver, ~180° cap frame, hooped flat); both are validated also when set through `--set`, and the cap checks and presets read them. Surfaced in `element list` / `describe`. |
| `get-context` | Print the design-intent context. |
| `set-reference` | Attach reference artwork (`--image` PNG/JPG/SVG) the artifact editor overlays under the design for tracing/alignment. `--opacity 0..1` (default 0.4), `--visible/--hidden`, `--x/--y` (document units), `--scale`, `--clear`. Stored in the project session, NEVER in the SVG — the engine, gate, and exports never see it. Default fit stretches the image to the document viewBox, so a doc built from the same source art aligns 1:1 with no tweaking. |
| `save` | Flush in-memory mutations to the SVG and project JSON |
| `info` | Show SVG dimensions, hoop, units, palette, element counts, stitch_type histogram |
| `set-hoop` | Set hoop size (`--name 100x100` or `--width-mm W --height-mm H`) |
| `set-units` | Set display units (`mm` or `in`); XML always stores `_mm` |
| `set-machine-target` | Set the default export format (`dst`, `pes`, `jef`, `vp3`, `exp`) |
| `set-palette` | Set the thread palette name. Writes BOTH session JSON and the SVG's `<metadata>/<inkstitch:thread-palette>` element — the latter is what inkstitch's exports / threadlists / apply-palette extension actually read. |
| `apply-palette` | Snap every stitched color to its nearest thread in a palette (`--palette NAME`, `--ids`, `--dry-run`): the engine's Apply Palette extension, headless — same elements (fill and stroke; not clones, guide lines or hidden elements; gradients listed under `skipped`), same nearest-thread rule (CIE94 textiles, checked against the engine's colormath2), and the palette recorded in `<metadata>` for exports. One undo step. Payload: `colors [{from, to, thread, number, delta_e94}]`, `collisions` (several colors now on one thread, which then sew as one). |
| `list-palettes` | Names of the thread palettes the engine ships (for `--palette`). |
| `list-thread-colors` | Enumerate unique thread colors in the design (with element counts and closest CSS named color), plus the current palette. Useful for operator handoff: "load these N threads." |
| `set-collapse-len` | Set the collapse-jump distance in mm (default 3.0) |
| `set-min-stitch-len` | Set the minimum stitch length in mm (default 0.1) |
| `json` | Print raw project JSON |


### Element

Enumerate and inspect SVG elements; clear digitization state.

| Command | Description |
|---------|-------------|
| `list` | List elements with stitch_type, set params, warnings (`--refresh` rescans the SVG). Each element gains a `warnings: [...]` field if it would behave unexpectedly under inkstitch (e.g. `default_fill_black` for paths with no fill/stroke that will silently stitch as solid black). |
| `get` | Full attribute dump for one element by `--id` |
| `describe` | Rich derived context for AI reasoning: bbox in mm + as % of design, position (3x3 grid), aspect ratio, area %, closest named color, neighbors. `--id` for one element or omit for all. `--no-neighbors` to skip overlap analysis. Satin columns also get `width_advice` (P4-3): `choice` (`running_stitch` \| `satin` \| `split_satin` \| `fill`), `reason`, `next` (the command to run) and `width_mm` (median / narrowest / widest). |
| `identify` | Echo the element-class dispatch (FillStitch / SatinColumn / Stroke / …) |
| `delete` | Remove an SVG node entirely |
| `clear-params` | Strip all `inkstitch:*` attributes from an element (`--keep-commands` to preserve attached visual commands) |
| `clear-commands` | Remove all visual commands attached to an element |
| `ensure-id` | Assign an `@id` to an element matched by `--xpath` if missing; returns the id |


### Params

The core digitization group. Set stitch type and parameters on individual elements.

| Command | Description |
|---------|-------------|
| `set` | Set `--stitch-type` and any `--<param>` values on element(s). Validates against the schema before writing. Bulk mode: `--ids a,b,c` applies the same assignments to every element in ONE process and ONE history entry (undo reverts the whole batch; per-element failures land in the payload's `errors` without aborting the rest). Always prefer `--ids` over looping `--id` — a 100-invocation loop once flooded the 50-entry undo ring and evicted the snapshot needed to recover from a bad routing pass. |
| `unset` | Remove specific params from an element |
| `get` | Dump current params for an element (with defaults and types) |
| `copy` | Copy params from one element `--from` to one or more `--to` elements (with `--only`/`--except` allowlists) |
| `apply-preset` | Apply a saved or built-in preset of params. `--preset cap` picks the built-in cap preset for the project's cap style (`set-context --cap-style`; trucker uses structured) and the element (satin_column or tatami fill): `cap-structured-satin` (contour + zigzag underlay, pull comp 0.25 mm), `cap-structured-fill` (crossed 45/-45 underlay at 1.0 mm, pull comp 0.15 mm), `cap-unstructured-*` (lighter), `cap-beanie-*` (knit numbers). Starting points with their sources in the JSON (`why`, `sources`); a user preset of the same name wins. |
| `save-preset` | Save the current params on an element as a named preset |
| `list-presets` | List all available presets (user and built-in, `builtin: true`) |
| `auto-spacing` | Set each satin's `zigzag_spacing_mm` from its column width (P4-1): narrow (< 1.5 mm) 0.45, standard left at the engine's 0.4, wide (>= 7 mm, or a split satin's split length) 0.36. `--thread-weight 30|40|60|100`, `--percent` (Wilcom-style scale, over 100 opens), `--ids`, `--overwrite` (replace a spacing already set; kept by default), `--dry-run`. Payload per element: `width_mm`, `width_range_mm`, `band`, `old`, `new`, `changed`, `crosses_bands` when one column spans two bands. One history entry. |
| `auto-split` | Split the stitches of satins wider than `--max-mm` (default 7, Wilcom's "preserve the satin effect" length) with the engine's own settings (P4-2): `max_stitch_length_mm`, `split_method` (`--method staggered` default: splits never line up into a valley; `random`: random phase, `--jitter` %; `simple`: centred), `--staggers`, and the zigzag underlay's split when it has one. Keeps an existing split unless `--overwrite`; `--ids`, `--dry-run`; one history entry. Run `auto-spacing` after it. |
| `auto-short-stitch` | Give satins whose stitch ends crowd on the inside of a tight curve a second short-stitch inset level (P4-5). Plans each satin alone with the engine (underlay off), measures the spacing of its stitch ends along each rail, and where any are under 0.2 mm sets `short_stitch_inset` "15 30" (or "25 50" if that still leaves some). Satins the engine's default already handles are left alone; split satins are skipped. Keeps an existing inset unless `--overwrite`; `--ids`, `--dry-run`; payload `before`/`after` crowded counts per satin; one history entry. |

Param flags are kebab-cased versions of the inkstitch attribute names: `inkstitch:row_spacing_mm` ⇒ `--row-spacing-mm`. Booleans accept `true|false|yes|no|1|0`.


### Commands

Attach and detach Ink/Stitch visual commands (stops, trims, ignores, fill start/end markers).

| Command | Description |
|---------|-------------|
| `list` | Show all visual commands in the document, optionally filtered by `--id` |
| `attach` | Attach a visual command (`--command starting_point|ending_point|target_point|stop|trim|ignore_object|satin_cut_point|...` — engine names from `list-types`; legacy `fill_start`/`fill_end` map automatically). Writes the full engine structure: defs symbol + marker + connector. |
| `migrate` | Upgrade legacy bare-`<use>` markers (which the engine silently ignores) to the connector structure it honors |
| `detach` | Detach all matching visual commands from an element |
| `list-types` | List all visual command types this Ink/Stitch install supports |


### Tools

Binary-backed geometry rewrites — operations that require Ink/Stitch's stitch math.

| Command | Description |
|---------|-------------|
| `auto-satin` | Convert selected satin segments into one continuous auto-routed path (`--trim`, `--preserve-order`, `--keep-originals`) |
| `convert-to-satin` | Convert a stroke to a satin column |
| `guide-fill` | Make a fill's rows follow its shape (P4-6): the fill's longest medial-axis branch, run on to the shape's ends, becomes a guide line, the fill becomes the engine's `guided_fill` (`--strategy copy` default, as the engine's; `parallel_offset` keeps rows more even round a strong bend but piled stitches into wide_shape's acute corner; `buffer`), and the engine's own Selection to guide line tool marks the line. The engine applies a guide to every fill in its group, so a fill that shares its group (or sits at the top level) is wrapped in a group of its own (`<id>_flow`). Keeps an existing guide unless `--overwrite`; one history entry. `--ids` required. |
| `suggest-rungs` | Append red rung GUIDE strokes across fill(s) for review — placement imitates a digitizer (perpendicular to the medial axis, sparse on straights, clusters at turns; `--spacing-mm` (default 7.9), `--turn-deg`; `--spacing` in document units is kept for old scripts). `--preview PNG` draws the fills with their proposed rungs for approval. Review/edit the guides in the artifact editor, then run `fill-to-satin`. Never converts by itself — the review step is the point (embroidery SKILL §15). |
| `fill-to-satin` | Engine fill_to_satin on fill(s) + their crossing rung strokes (`--pull-compensation-mm`). Uses keep=none: the engine DELETES fill sections no rung bounds and pops a GUI dialog for fills with zero rungs — convert one shape per run with only its own rungs. Output rails are refit as bezier curves automatically (≤0.05 mm from the engine's polyline; payload `simplified_rails`). `fill-to-stroke` / `satin-to-stroke` outputs get the same refit (payload `fitted_strokes`). |
| `text-to-satin` | Set one line of text from a TTF/OTF as per-stroke satin columns, no rung review: each letter is cut at its junctions into strokes and each stroke becomes a satin whose rails are paired by construction (the column planner in `planner/`; needs the `satin` extra: `pip install 'cli-anything-inkstitch[satin]'`). `--font`, `--text`, `--height-mm` (cap height, as ES's lettering Height), `--wght` (variable fonts), `--letter-spacing-pct` or `--width-mm` (fit), `--cx-mm/--cy-mm`, `--rotate-deg` (CCW), `--merge-joins` (script fonts: touching letters planned as one shape). Every letter is checked against its outline (bare %, outside %, overlap, twisted pairs) and for **stacked columns**: a column lying more than 35% on top of another (at least 0.5 mm² of overlap) makes the satin cross itself when sewn, the twisted "B" (P1-10; `stacked_share` per letter). A letter that fails is first re-planned with its junctions cut other ways (another pair of strokes running through, or a corner; P1-26), and the re-cut is kept only if it passes the same checks plus a quality gate measured on letters that already pass (`junction_choices` and `search_quality` in the letter's check). A letter that still fails becomes a tatami fill (`--fallback fill`, the default). The payload lists it in `failed_plans`, with the reason in that letter's `error`; without `--json` a `warning:` line names it on stderr. **For small cap lettering, try a shipped Ink/Stitch font first** (`font compose`; see the embroidery-digitization skill, "Small lettering"). Underlay by column width (centre walk < 1.5 mm, edge walk, + zigzag ≥ 4 mm), pull comp 0.2 mm, split satin above 7 mm. Letters whose planned order would lay travel on bare fabric (an E's arms) are routed with the engine's auto_satin (`routed` per letter); a trim follows each letter. Every satin sews in one pass (`--no-one-pass` for the engine default, which splits a column's top layer to finish near the next element): `end_at_nearest_point` off; unrouted letters get shapes-to-satin's one-pass plan (each column finishes nearest the next, a trim where a handoff inside the letter is longer than 3 mm or crosses bare fabric, exact starts after a trim); routed letters keep auto_satin's order and direction. Undo steps: planned columns, then each routed letter, then the trims. Look at the result: script joins (Lobster) can still come out nicked. Slanted or pointed free ends (a V's top, a Y's arms) follow the end cut's slant: `--end-style path` (default, Ruky's choice) keeps the stitches at the cut's angle for 4 mm, then turns them square over ~15 mm; `ease` starts that turn at the tip; `engine` leaves the planner's rungs. Where holding the slant would fan the stitches (a narrow point), the end is eased instead or left; junction ends are left as planned. |
| `shapes-to-satin` | Filled artwork (a logo) → per-stroke satin columns with the same planner. Cleans the art first: CSS-class fills read, shapes hidden under an identical copy dropped, fills within ΔE 8 merged into one thread (`--merge-colors-de`, `--max-colors`), one block per thread where layering allows. `--fabric standard|twill|knit|fleece` sets spacing, pull comp and the underlay ladder. A shape with a column over 7 mm whose width at least doubles along it (a disc, a wedge) stays a fill, as `element describe` width_advice says (`--no-wide-as-fill` to satin it anyway; payload `wide_as_fill` gives the reason). Unbranched strokes cut by the planner (an S) are re-joined into one column with outline rails (`--no-one-column` to keep the cuts); where columns meet, overlaps deeper than ~1 mm are trimmed back to 0.4 mm (an arm's end along its bar's edge, a V or mitred tip cut on its mitre), bare wedges at junctions and crotches over a straight outline are closed, and a wide strand's blunt cap whose rungs fan from one corner is re-paired with parallel rungs (`--no-tidy-joins` to skip; payload `joins_trimmed`, `wedges_closed`); travel over bare fabric is trimmed (`--travel trim|route|leave`). Every satin sews in one pass (`--no-one-pass` for the engine default, which splits a column's top layer to finish near the next element): `end_at_nearest_point` off, each column oriented to finish nearest the next, a trim where a handoff is longer than 3 mm or crosses bare fabric, and columns after a trim starting exactly at their start (`start_at_nearest_point` off); payload `one_pass` per shape. Free slanted ends follow the end cut's slant (`--end-style path|ease|engine`, default path, as text-to-satin). Tight turns get their rungs tilted so the inner ends spread along the inner curve instead of pinching at one point (`--no-spread-turns` to keep the planner's), and the twill/knit/fleece presets turn on short stitches (inset "30 50" at 0.25 mm: keep the distance below the satin spacing or every stitch is shortened and the column thins). `--overrides ov.json` fixes single shapes by id or `sha:<hash>`: `split` ("none" or points), `seam` (ring start), `rungs` (hand-placed rungs, `[[[x1, y1], [x2, y2]], ...]`, replacing the generated ones), `underlay`, `density_mm`, `pull_comp_mm`, `short_stitch_inset`, `short_stitch_distance_mm`, `angle` (fills), `stitch`, `reason`; each is logged to a cases file. Points are document mm, y down. Joint ends: a butting end is laid flat along the edge it meets and runs `--joint-overlap-mm` under it (fabric preset: 0.4 standard/twill/cap, 0.6 knit/fleece; 0 butts exactly on the edge; per shape: override key `joint_overlap_mm`), and the column it tucks under sews after it (payload `joint_ends_flattened`, `sew_order_changed`). |
| `review` | Read-only problem list for a digitized design, by shape id and document-mm position: fans, hard seams, ring seams, tight turns (listed to look at, not defects), density hot spots, long stitches, thread count and colour changes. `--out review.png` draws the stitches with each flag circled and numbered; `--zoom <shape>` crops to one shape. The loop: shapes-to-satin → review → write overrides for the flagged shapes → shapes-to-satin again. |
| `optimize-trims` | Strip `trim_after` where the jump is short (`--min-jump-mm`, default 2) or covered by later stitching; always keeps trims at color changes and across exposed fabric. `--dry-run` reports decisions with reasons. On the celtic patch: 37 trims → 30 kept (27 would cross the visible backing), 7 stripped. |
| `density-map` | Needle penetrations per mm² from the ENGINE's stitch plan (what the machine sews, not what the vectors imply): heatmap PNG + hotspot regions with severity/area/position. Thresholds calibrated against the validated celtic sew-out (peaked 32/mm² and stitched clean): warn 20, error 35, both flags. The artifact editor has the same overlay live (heart toolbar button — works in any view mode). Requires the binary. |
| `convert-satin-to-stroke` | Convert a satin column back to a stroke |
| `flip-satin` | Swap rails on a satin column |
| `auto-run` | Auto-route running-stitch elements. Stale `autorun-underpath` travel from a previous routing pass is dropped automatically (the engine would re-route travel as art, doubling the design); the payload reports `removed_stale_underpaths`, `--keep-underpaths` opts out |
| `break-apart` | Split a compound path into individual subpaths |
| `sequence --cap` | Reorder for a cap (document order is stitch order): inside each run of siblings that sew one colour, rows go bottom-up (bill first) and each row centre-out (the unit nearest the centre line, then left outward, then right outward). Nothing passes an element of another colour, so colour changes and layering stay. Letter groups from `text-to-satin` and the engine's Auto-Route groups move whole. Every reordered unit but the run's last ends in `trim_after` (the old neighbour's keep/strip decision no longer holds); run `optimize-trims` afterwards to strip the needless ones. `--dry-run` lists the runs, before and after. One undo step. |
| `cleanup` | Remove empty `<path>` elements, fills below an area threshold, strokes/satins below a length threshold, and empty groups (the engine's Cleanup). `--fill-threshold-mm2` (5), `--stroke-threshold-mm`/`--satin-threshold-mm` (1.35), `--keep-fills/--keep-strokes/--keep-satins/--keep-empty-groups`. `--dry-run` lists `would_remove` ids and changes nothing; a real run lists `removed` and is one undo step |
| `digitize-lineart` | Raster line art → verified stroke-only design in one command: threshold → vtracer trace → px-unit document → engine centerlines → ink-fraction spur sweep (red/green overlay PNG rendered before anything is deleted) → reverse-coverage recovery of thin marks the trace dropped → auto-run + bean styling → gate. `--image`, one of `--width-mm`/`--height-mm`, `--spur-ink-threshold`, `--stitch-length-mm`, `--bean-repeats`, `--no-route`. Requires the `trace` extra (`pip install 'cli-anything-inkstitch[trace]'`); vtracer 0.6.x and 1.x both work (P1-8: same trace within 0.1 mm). Inspect the overlay PNG after every run — it is the visual proof the sweep deleted spurs and not drawing. Drawn ink that still has no stitches is painted magenta there and listed in the payload as `uncovered_ink: [{bbox_mm, area_mm2}]` with `coverage_ok: false` (human mode also warns on stderr). `gate_ok` only judges what was made, so check `coverage_ok` too: small text touching a shape is the usual loss (P1-24). Corner nubs shorter than a line width are not reported |

#### When a binary tool does nothing

Read the payload's `engine_message`: it is Ink/Stitch's own reason, for example `"Please select at least one satin column."` from `auto-satin` on a fill. `changed: false` with only the generic note means the engine gave no reason. `changed` compares the art outside `<metadata>`: if the engine only wrote metadata (its version, its settings' defaults) the payload says `changed: false` and lists them as `engine_metadata_written` (P1-30).

#### Geometry safety around binary tools

Engine extensions write geometry in **px space** with a compensating
`transform` when the document's user unit isn't 1 px (engine readers
`lib/svg/path.py get_correction_transform`, `lib/svg/units.py
get_viewbox_transform`; measured ×3.78 raw-coordinate offsets on v3.3.0
mm-unit docs). The tool wrappers bake those transforms into the path data
after every run (`baked_transforms` in the payload) and **refuse output
whose art actually rescaled** — that error means a transform got dropped
somewhere and the output cannot be trusted. `document open`/`prep` emit
`unit_warning` for non-px-unit documents; prefer building SVGs with px
user units (viewBox = width/height converted at 96 px/inch) so raw path
data always equals effective geometry.


### Validate

Static and binary-backed checks for digitization completeness and geometry health.

| Command | Description |
|---------|-------------|
| `run` | Invoke the Ink/Stitch troubleshoot extension; returns errors, warnings, type warnings as JSON. Each issue carries the `id` of the element it belongs to (`null` with `id_candidates` if it could not be settled), so you can go straight to `element describe --id`. `--strict` makes any error a non-zero exit. |
| `static` | Run harness-only checks (no binary): missing required params, unknown attrs, param values — `invalid_param_value` error when a value is past the engine's own clamp (it would silently stitch as the bound), `unusual_param_value` warning outside the usual range |
| `fix` | Categorize issues: auto-fixable ones (empty paths, tiny fills) are dispatched to `cleanup` (default `--auto`; pass `--no-auto` to skip). Manual issues come back with one-line suggestions. `--strict` exits non-zero if any errors remain. |
| `lint` | Physical limits from the vectors and the engine's plan: satin width (`width_min`/`width_narrow`/`width_wide`/`width_max`; a satin with `max_stitch_length_mm` is judged by its split length), `stitch_long` (> 8 mm warning, > 12 mm error), `stitch_short` (4+ stitches under 0.3 mm in a row), `tiny_object` (< 1 mm), `text_small` (lettering capitals < 4 mm), `hoop` (plan bigger than the project hoop, rotation allowed). When the context names a cap (`set-context --cap-style/--cap-frame`): `cap_height` (structured/trucker 53.3 mm, unstructured/beanie 50.8 mm), `cap_width` (standard frame 114.3 mm, wide-angle 139.7 mm front only), `cap_bill_gap` (design bottom under 9.5 mm above the bill seam; set the planned gap with `--set cap_bill_gap_mm=12`). All are warnings and tunable: `--set cap_max_height_mm=…`, `cap_max_width_mm`, `cap_min_bill_gap_mm`. The payload's `cap` shows the limits in force. Cap lettering (`text-to-satin` groups): `cap_text_small` (under 0.25 in = 6.35 mm, `cap_min_text_mm`), `cap_text_underlay` (columns under 2 mm without center-walk underlay, or with zigzag: apply `--preset cap-small-text-satin`), `cap_text_narrow` (sewn width under 1 mm, with `suggest_pull_compensation_mm` per column: the fabric's share, 0.2 mm or 0.35 on a beanie (`cap_fabric_pull_comp_mm`), plus half the missing width). `--strict` exits non-zero on errors. |
| `decode PATH` | What an exported machine file really holds — no project or binary needed: stitches, jumps, trims, color changes, stops, threads, longest stitch / jump / thread, bounding box (mm). JEF is read with the engine's trim settings. `longest_thread_mm` follows thread across untrimmed jumps, so a 14 mm stitch DST splits into jump + stitch reads 14 mm in every format. |


### Preview

Generate a stitch-plan preview SVG and extract stitch-plan statistics.

| Command | Description |
|---------|-------------|
| `generate` | Render the stitch plan to an SVG file (`--render-mode simple\|realistic-300\|realistic-600\|realistic-vector`, `--needle-points`, `--visual-commands`, `--render-jumps`). Add `--raster --dpi 150` to also write a PNG via Inkscape showing what the *design* will look like (filled areas, not individual stitches). |
| `stitch-sim` | **Primary QA tool.** Renders the actual needle path of any DST/PES file as a PNG — stitches as solid lines in each colour block's thread colour (a palette when the file stores none, e.g. DST), untrimmed travel as dashed dark grey, moves with the thread cut as dashed light grey. It follows the thread from needle drop to needle drop, so a long stitch DST stores as jump + stitch (> 12.1 mm on an axis) is drawn as the stitch it is; the JSON reports `split_stitches` and `untrimmed_travel`. No project file or Ink/Stitch binary required. Options: `--dst <file>`, `--out <png>`, `--thread-color <hex>`, `--width`, `--height`, `--show-jumps/--hide-jumps`. Run after every export to catch fill-direction problems, excessive jumps, and travel stitches before a physical test-sew. |
| `density` | Low / ok / high heat map from the engine's plan. Low = the art's thread coverage (each stitch drawn 0.37 mm wide) under 0.37/0.6, i.e. rows wider than ~0.6 mm where fabric shows; high = needle-penetration hotspots (`--warn` 20, `--error` 35 per mm²). `--cell-mm`, `--out` (PNG: blue low, green ok, red high). |
| `stats` | Return JSON with stitch count, color stops, and estimated runtime. A design with nothing stitchable is an `EngineOutputError` (exit 3), not a 0-stitch result. |
| `rasterize` | Standalone SVG → PNG conversion via Inkscape (`--svg`, `--out`, `--dpi`). Useful for converting validation-layer SVGs or old previews into a visual. |


### Export

Produce machine-format embroidery files via the Ink/Stitch `output` and `zip` extensions.

| Command | Description |
|---------|-------------|
| `formats` | List supported export formats (introspected from pyembroidery: dst, pes, jef, vp3, exp, u01, pec, xxx, tbf, gcode, csv, json, svg, png, txt) |
| `file` | Export to a single file (`--format <fmt> --out <abs>`); `--id` (repeatable) exports only those elements — every id must exist, or it refuses (Ink/Stitch would export the whole design). Trims and color changes survive in DST, PES and JEF (P1-5: every planned one, at the same point; PES adds a trim before each color change; DST carries no thread colors). JEF stores a trim as three zero-length jumps — to decode a JEF yourself use `pyembroidery.read(path, {"trims": True, "trim_at": 3, "trim_distance": None})`, the default reader loses trims and invents one per long stitch. The output is decoded before it is written; the payload's `stitches` is the count read back from the file. If the engine produced nothing usable (e.g. no stitchable objects) it fails with `EngineOutputError` (exit 3) quoting Ink/Stitch's reason, and no file is written. The payload's `engine_check` holds Ink/Stitch's own warnings for what was exported (troubleshoot over the same selection) — **read it**: exit 0 and a plausible stitch count do not mean the design is right (a one-rail satin exports as a straight run, reported only as "Too narrow satin"). It never blocks; `--no-engine-check` skips it, `--require-gate` blocks on errors instead. |
| `zip` | Export multiple formats together (`--formats dst,pes,jef --out <abs.zip>`); add `--png-realistic` (the engine's realistic thread render, `*_realistic.png`; needs Inkscape on PATH), `--svg`, `--threadlist` for bonus contents. `--png-simple` adds the engine's simple line render (`*_simple.png`, also needs Inkscape; `--png-simple-line-width-mm`, default 0.3); `--dpi-realistic` / `--dpi-simple` set render resolution (default 300). `--x-repeats N --x-spacing-mm D` lays out N copies D mm apart, `--y-repeats` / `--y-spacing-mm` the rows (defaults 1 and 100, as the engine; y spacing does nothing with one row). The archive is checked to hold every requested format (`files` in the payload), else `EngineOutputError`. Also carries `engine_check` (whole design), same as `file`. |


### Schema

Introspect the param schema (cached at install time from Ink/Stitch's element classes and INX templates).

| Command | Description |
|---------|-------------|
| `list-stitch-types` | List all assignable stitch types |
| `get-stitch-type` | Full param schema for one stitch type: name, type, default, min/max, enum, gui_text, description |
| `get-extension` | Full INX-style schema for any Ink/Stitch extension |
| `list-commands` | All available visual commands |
| `list-machine-formats` | All export formats with reader/writer flags |

Pass `--refresh-schema` on any command to rebuild the cache (also runs automatically when the resolved Ink/Stitch binary version or hash changes).


### Session

Undo / redo / history. Up to 50 levels.

| Command | Description |
|---------|-------------|
| `status` | Current SVG path, history cursor, dirty flag |
| `undo` | Undo the last operation (`--steps N` for multiple) |
| `redo` | Redo the last undone operation |
| `history` | Show undo history (`--limit N`, `--json`) |
| `reset` | Drop history; current SVG state is retained |
| `checkpoint create` | Flag a durable state: `-m "why it matters"`, `--at <history-entry-id>` for an older state (default current). The state is materialized to a content-addressed SVG snapshot in `.checkpoints/` next to the project the moment it is flagged — after that it survives history-ring eviction, resets, everything short of deleting the folder |
| `checkpoint list` | All flagged states with annotations and hashes |
| `checkpoint restore` | Swap a flagged state back in (`--id`). Recorded as a NORMAL history entry — restore is itself undoable, so flagged states behave like branches to hop between, never rollbacks |
| `checkpoint annotate` | Update a checkpoint's annotation (`--id`, `-m`) |
| `checkpoint delete` | Remove a checkpoint (snapshot file is kept while other checkpoints share its content hash) |

Checkpoints exist because undo history is a 50-entry ring of diff patches —
old states become unreconstructable through eviction and structural drift.
Flag states **while they're current** (or still recent); `--at` on an evicted
entry fails with a clear error, by design. `tools auto-run`/`auto-satin`
take an automatic checkpoint before rewriting the document (pruned to the
newest 5 autos; user flags are never pruned). In the artifact editor,
right-click any History row → "Flag this state…"; flagged states appear as
annotated thumbnail cards — click to restore, right-click to annotate or
delete.


### Font

Create, import, calibrate, and validate Inkstitch-compatible embroidery font packages from per-letter embroidery files (DST, PES, EXP, etc.). Font commands operate on a font directory directly — no `--project` file required.

| Command | Description |
|---------|-------------|
| `fonts` | List the 140 fonts shipped with the installed Ink/Stitch binary (name, mm size, glyph count, scale range) |
| `compose` | Compose text from a pre-digitized Ink/Stitch font into the design as one labeled group of finished satin/stroke elements — layout, not digitization (kerning, per-glyph advances, leading, baseline guide all honored; handles the shipped .xz-compressed fonts). `--font <shipped-name or dir>`, `--text` (\\n = newline), `--height-mm` (scales GEOMETRY only — satin params are physical mm, which is why fonts carry min/max scale limits; violations become warnings), `--at-mm x,y` baseline start. Fonts flagged auto_satin want `tools auto-satin` over the group afterward (the payload says so). |
| `batch` | One machine file per name, each fitted to a size box (P6-1). The lettering is Ink/Stitch's own Batch Lettering (`lib/extensions/batch_lettering.py`), which takes one scale for the whole batch, so every name is measured first and then rendered at the largest whole-percent scale whose decoded size fits, stepping down 1 % if pull compensation makes it a hair over. `--font` (shipped directory or name), `--names` (.txt one per line, or .csv with a header; `--column`), `--max-width-mm` / `--max-height-mm`, `--out-dir` (files `NNN-<name>.<fmt>`), `--formats dst,pes,svg,...`, `--align`, `--trim off|line|word|glyph`. A name that fits only below the font's min_scale is sewn at the minimum with `fits: false` and a warning (satin params are physical mm, so the font can't shrink past its range). Payload: per name `scale_pct`, `width_mm`, `height_mm`, `stitches`, `fits`, `files`; `all_fit`. A character the font lacks gets `missing_glyphs` and `fits: false` (the engine sews the font's default glyph in its place without an error). For every name that doesn't fit, `--suggest N` (default 3, 0 = off) lists `suggestions`: shipped fonts that reach the box inside their own range with every glyph, same style keywords first, then the tallest letters; the top one is rendered and measured by the engine (`suggestions[0].verified`). |
| `suggest` | Quick look (P6-2), no rendering: which shipped fonts sew `--text` inside `--max-width-mm` / `--max-height-mm` within their scale range. `--like <font>` checks that font first (`needed_scale`, `limited_by: box|font_min|font_max`, `missing`) and ranks by its style keywords; technique fonts (applique, cross stitch, multicolor, ...) are left out unless `--like` is one. `--count`. Width is estimated from font.json advances and kerning (the font SVG's glyph edges where font.json has none): median 1.7 % wider than the sewn file, -6 % to +14 % over 21 fonts (docs/evidence/P6-2), so suggestions keep a 7 % width margin; use `font batch` for the real size. |
| `init` | Create a blank font directory (SVG skeleton + `font.json`) |
| `import` | Import per-letter embroidery files into a complete font package. Key options: `--bx-file` for Embrilliance BX baseline extraction; `--baseline-method bbox-bottom\|last-stitch\|reference-letter`; `--script` for connecting script fonts; `--advance-padding` for extra spacing. |
| `set-baseline` | Per-glyph vertical shift correction (`--char`, `--shift-mm`). Positive = up. Cumulative; stored in `font.json["baseline_overrides"]`. |
| `add-glyph` | Add or replace a single glyph from an embroidery file |
| `remove-glyph` | Remove a glyph from an existing font |
| `set-advance` | Manually override the advance width for a specific glyph |
| `set-field` | Set any `font.json` field (name, description, keywords, etc.) |
| `info` | Show font metadata, glyph inventory, and advance widths |
| `preview` | Regenerate `preview.png` for an existing font |
| `render-test` | Render a phrase to a large PNG for visual advance-width inspection |
| `validate` | Validate all glyphs: missing characters, advance widths, SVG structure |
| `adjust-advances` | Bulk-adjust advance widths (`--add`, `--subtract`, `--min`, `--max`) |
| `import-bx-pack` | Batch-import a whole Embrilliance BX pack + matching EXP/DST directories |

### Brand

Brand profiles (P6-3): a brand's threads, lettering fonts, default size box and project context, saved as JSON in `$XDG_CONFIG_HOME/cli-anything-inkstitch/brands/`.

| Command | Description |
|---|---|
| `create` | `--name`, `--thread "Name=#RRGGBB[@NUMBER]"` (repeatable; no number gets `B<n>`), `--catalog-thread "Madeira Polyneon:1743"` (a shipped palette's thread by number), `--font-primary` / `--font-secondary` (checked against the shipped fonts when the binary is installed), `--max-width-mm` / `--max-height-mm` (the default box for `font batch --brand`), `--context KEY=VALUE` (keys of `document set-context`, e.g. `cap_style=structured`), `--force`. Two threads of one color are refused: the engine's palette keys threads by color and would keep only one. |
| `list` / `show NAME` | Saved profiles / one profile. |
| `apply` | `--project`, `--brand`, `--ids`, `--dry-run`. Writes the brand's threads as an Ink/Stitch palette (`InkStitch Brand <slug>.gpl` in Inkscape's palettes folder, which the engine reads before its own), snaps every stitched color to the nearest brand thread (same rule as `document apply-palette`), names the palette in `<metadata>` so exports (thread lists) carry the brand thread names and numbers, and merges the brand's context into the project. Undo: one step for colors, one for the context. |

`font batch --brand NAME` takes the brand's primary font and box unless `--font` / a box is given.

### Colorway

Colorways (P6-5): one design in several thread schemes, each exported. A colorway is stored in a brand profile as an ordered thread list, one thread per *slot*. A design's slots are its distinct stitched colors in the order the engine first sews them (document order; fill before stroke unless `stroke_first`; a clone sews its source's color at the clone's place), so a colorway written once fits every design of the brand with that many colors. Run `colorway slots` first to see which color is slot 1.

| Command | Description |
|---|---|
| `add` | `--brand`, `--name`, `--thread REF` (repeatable, slot order): a brand thread's name or number, `PALETTE:NUMBER` from a shipped palette, or `NAME=#RRGGBB[@NUMBER]`; `--force` replaces. The same thread in two slots is allowed (the slots merge); two different threads of one color are refused. |
| `list` / `remove` | `--brand` (and `--name` for remove). `brand show` lists colorways too. |
| `slots` | `--project`. Distinct stitched colors in sewing order, with element ids. Gradients are not slots. |
| `apply` | `--project`, `--brand`, `--colorway`, `--dry-run`. Recolors the design itself (one undo step) and names the colorway's palette in `<metadata>`. Refused when the colorway has fewer threads than the design has slots; extra threads are a warning. `merged_slots` lists slots sent to one thread. |
| `export` | `--project`, `--brand`, `--colorway` (repeatable; default all), `--formats dst,pes`, `--out-dir`, `--threadlist`. Writes `<design>_<colorway>.<fmt>` per colorway from a recolored copy (one engine zip run each); the project is not changed. Each file's decoded stitches and colour changes are in the payload. |

Each colorway's threads are installed as their own engine palette (`InkStitch Brand <brand> colorway <name>.gpl`, named `<Brand> / <Colorway>`), so the threadlist names exactly those threads. DST carries no colors at all, and the engine writes PES v1, which holds only Brother's nearest PEC color, not the thread name: send the threadlist with the files.

### Artifact

The digitizing-artifact correction loop (see `docs/digitizing-artifact-spec.md`): opens a browser editor on the project's design where a human corrects the digitization by direct manipulation (drag satin rail nodes, rungs, fill start/end handles) and chat, while the agent long-polls for feedback and edits the same design through the CLI. All editor manipulations write through the project layer, so history/undo and SHA coherence keep working.

| Command | Description |
|---------|-------------|
| `open` | Open (or resume) the editor session; spawns a detached local server and opens the browser. `--no-browser` to just print the URL; `--reopen` only if the user ended the session from the browser and asked for further review. |
| `poll` | Long-poll for the next human feedback batch (`{objects, manipulation, text}` items). `--agent-reply "msg"` sends a chat reply first. Re-run after each result; queued feedback is never lost. Run exactly ONE poll at a time — the server supersedes older polls when a new one starts (`{"status": "superseded"}`), so never run concurrent polls expecting both to receive feedback. |
| `reply` | Send a chat reply into the editor without polling |
| `ask` | Ask the user a question IN the artifact chat with clickable answer buttons (`--text`, repeatable `--option`). Clicking an option sends it back through the normal feedback queue — follow with `poll`. RULE: any question arising from artifact work MUST go through `ask` (optionally mirrored in the agent's own app) — a decision prompt that renders only agent-side while the artifact sits at "working" reads as a hang to the user, who cannot see that a question exists. |
| `status` | Send a transient progress line to the editor's working indicator ("recomputing the stitch plan…"). Send one before each substantial step while handling feedback — the human sees live narration instead of a static spinner. Not stored in chat. |
| `gate` | Stitchability audit: desynced satin rungs, width limits, self-crossing rails, twist risk (rung-less satin whose rails differ in node count), misplaced fill handles. Fix `errors` before handback; `warnings` are advisory. An editor path edit that leaves a rung-less satin's rails at different node counts gets square pairing rungs added automatically (every 2.5 mm, rails untouched; the edit result reports `rungs_added`), so that twist risk clears without hand-drawn rungs. |
| `end` | End the session (agent-initiated; a plain `open` can revive it) |
| `stop` | Shut down the background artifact server |

Loop shape: `open` → repeat (`poll` → `status --text "working on it…"` → apply requested edits via `element`/`params`/`commands` or the server edit API, sending `status` updates per step → `poll --agent-reply "what changed"`) → `gate` → `end`. The editor live-reloads whenever the design changes on disk, and its "Stitch plan" toggle overlays the binary's authoritative render (~1.5s after each edit).

#### Engine capability warnings

The schema is mined from engine SOURCE, which can be newer than the
installed binary — an option the binary doesn't know is silently stitched
as plain auto fill. Support is MEASURED per binary version (a background
probe renders each fill method vs auto fill; cached). Heed the warnings:
`params set` returns `capability_warning` when a value provably has no
effect on the installed engine, the editor badges those options, and the
gate errors on elements using them (`ignored_fill_method`). If the engine cannot render an element for that comparison, the gate says so with a `fill_method_not_checked` **warning** (with the engine's `reason`) instead of passing it silently. With no binary installed it gives one such warning for the whole design (`object: "design"`, with the unmeasured `ids`).

**Value ranges.** `params set` refuses a value past the engine's own clamp —
the engine would silently stitch the bound instead (fill `row_spacing_mm`
below 0.1, negative fill `pull_compensation_mm`, `repeats` 0, `zigzag_angle`
past ±89…). The bounds are mined from the reading code and cited
(`schema get-stitch-type` shows `engine_min` / `engine_max` /
`engine_clamp_source`). These clamps ship with the package, so they apply
even without the engine source (bootstrap schema). The usual `min`/`max` follow the digitization skill's starting
numbers (e.g. fill `max_stitch_length_mm` 1.5–7, `row_spacing_mm` 0.2–0.6,
satin `zigzag_spacing_mm` 0.3–0.6). A value outside them is legal: it is
written and `range_warnings` says so — treat that as "double-check", not
"wrong".

#### Polling discipline (message-loss hazard)

The poll's **stdout IS the human's message**. A poll launched fire-and-forget
(`artifact poll ... >/dev/null &`) that happens to win the feedback batch
**discards what the human typed** — they watch "agent is working…" forever
while nobody has their message. This happened in practice; treat it as the
loop's number-one operational hazard.

- **Always run `poll` as a tracked process you will read the output of** — an
  awaited foreground call, or your harness's tracked background task that
  returns stdout on completion. Never `&` + `/dev/null`.
- **To speak without listening, use `reply` or `status`** — never a throwaway
  poll just to carry `--agent-reply`.
- **Reply == acknowledgment.** Delivery is at-least-once: a delivered batch is
  held unacknowledged until the agent sends a reply (`reply` or the next
  `poll --agent-reply`). If a poll consumes feedback and dies without
  replying, the next poll receives the same items again flagged
  `"redelivered": true` — so always reply after handling a batch, and treat a
  `redelivered` item you've already acted on as a duplicate, not new intent.
- **One poll at a time** (see the `poll` row above): a newer poll supersedes
  the older one, which returns `{"status": "superseded"}` — exit that one
  quietly; the newer poll owns the queue.


## Examples


### Open an SVG and Inspect

```bash
PROJ=/tmp/logo.inkstitch-cli.json

cli-anything-inkstitch document open --project $PROJ --svg /tmp/logo.svg
cli-anything-inkstitch document set-hoop --project $PROJ --name 100x100
cli-anything-inkstitch document set-machine-target --project $PROJ --format dst

cli-anything-inkstitch --json element list --project $PROJ --refresh
```


### Prep an Illustrator-exported SVG

Illustrator emits SVGs without element IDs and with fills/strokes defined via `<style>` CSS classes (`.cls-1 { fill: #abc }`). The CLI cannot address or classify those elements until they're prepped:

```bash
cli-anything-inkstitch document open --project $PROJ --svg /tmp/illustrator-export.svg
cli-anything-inkstitch --json document prep --project $PROJ
# → {"assigned_ids": 47, "inlined_styles": 47,
#    "illustrator_rings_found": 4, "illustrator_rings_action": "detect", ...}
```

`prep` also detects **Illustrator stroke-to-outline rings**: when you stroke a shape in Illustrator and export to SVG, the stroke is converted into a separate filled-ring `<path>` with no fill attribute and 2+ subpaths. SVG defaults that to black, and inkstitch will silently auto-fill the ring as solid black — usually not what you want.

`--illustrator-rings={detect|skip|fill-black|satin}` controls handling:

- `detect` (default): report only, don't modify. Good for inspecting first.
- `skip`: set `display="none"` so inkstitch ignores them entirely.
- `fill-black`: set explicit `fill="#000000"` so the auto-fill behavior is visible in `element list` (matches what inkstitch does silently anyway).
- `satin`: set `inkstitch:satin_column="True"` — the two subpaths become the satin rails. Best fit for designs where the rings represent intended outline embroidery. The path's `d` attribute is also rewritten to replace each `Z` close-path with an explicit lineto-back-to-start, preserving ring geometry while eliminating the literal `Z` that triggers inkstitch's `ClosedPathWarning`.

```bash
# typical Illustrator import workflow:
cli-anything-inkstitch document open --project $PROJ --svg /tmp/illustrator-export.svg
cli-anything-inkstitch --json document prep --project $PROJ --illustrator-rings satin
```

`prep` is self-contained (no Inkscape dependency). Idempotent — safe to re-run.


### Discover what's possible before assigning params

```bash
cli-anything-inkstitch --json schema list-stitch-types
cli-anything-inkstitch --json schema get-stitch-type --type satin_column
```


### Capture design intent before reasoning about params

```bash
# Tell the CLI (and the LLM) what this design is FOR
cli-anything-inkstitch document set-context --project $PROJ \
    --material "knit cotton t-shirt" \
    --stretch high \
    --thread "40wt polyester" \
    --stabilizer "medium cut-away" \
    --hoop-tension medium \
    --intent "team logo for left chest, will be washed weekly"

# Add arbitrary keys not covered by the typed flags
cli-anything-inkstitch document set-context --project $PROJ \
    --set "color_palette=team_2026" --set "wash_count=50"
```

Stored in `session.context`; surfaced as `document_context` at the top of every `element list` and `element describe` payload so the LLM sees it on every contextual call. This is what makes "more pull comp because it's stretchy" possible — the choice is grounded in real conditions, not assumed defaults.

`--stretch` accepts `none|low|medium|high`; `--hoop-tension` accepts `light|medium|firm`. Other values are free-form. `--unset KEY` removes one key, `--clear` wipes the whole context.


### Get rich design context before reasoning about params

```bash
# Per-element context: position, size, color name, neighbors
cli-anything-inkstitch --json element describe --project $PROJ
# → { design_size_mm: [60.2, 76.2],
#     document_context: { material: "...", stretch: "high", ... },
#     elements: [
#       { id: "elem_3", stitch_type: "auto_fill", color_name: "black",
#         size_mm: [68.4, 49.8], bbox_pct_of_design: { area: 74.2 },
#         position: "center", aspect_ratio: 1.37,
#         neighbors: [{id: "elem_1", relation: "contained_by"}, ...] },
#       ...
#     ] }
```

This is the LLM's window into the design. Use it before `params set` so
parameter choices are informed by what each element *is* (a small detail vs
a large background, near the edge vs centered, surrounded by what colors)
rather than just its fill hex. `--id X` for one element; omit for all.


### Assign stitch types and parameters

```bash
cli-anything-inkstitch params set --project $PROJ --id logo_outline \
    --stitch-type satin_column \
    --pull-compensation-mm 0.4 \
    --zigzag-spacing-mm 0.35 \
    --contour-underlay true \
    --contour-underlay-inset-mm 0.4

cli-anything-inkstitch params set --project $PROJ --id logo_text \
    --stitch-type auto_fill \
    --angle 45 --row-spacing-mm 0.25 \
    --fill-underlay true
```


### Attach a visual command (thread trim)

```bash
cli-anything-inkstitch commands attach --project $PROJ --id logo_text --command trim
```


### Validate, preview, then export

```bash
# Run binary-backed validation first
cli-anything-inkstitch --json validate run --project $PROJ

# Auto-fix what's auto-fixable; report manual issues with suggestions
cli-anything-inkstitch --json validate fix --project $PROJ
# → { ok, before, after, applied: [{tool: "cleanup", addresses: [...]}],
#     manual: [{name, label, suggestion, x_mm, y_mm, ...}] }

# Iterate manual fixes via params/tools, then strict-gate before export
cli-anything-inkstitch --json validate run --project $PROJ --strict

cli-anything-inkstitch preview generate --project $PROJ --out /tmp/logo-preview.svg

# Physical limits before export: satin width, long/short stitches, tiny
# objects, small lettering, hoop fit (vectors + the engine's plan)
cli-anything-inkstitch --json validate lint --project $PROJ
# → { ok, errors: [{object, check, message, ...}], warnings: [...] }

# After export: what the machine file really holds (no project or binary needed)
cli-anything-inkstitch --json validate decode /tmp/logo.dst
# → { stitches, jumps, trims, color_changes, stops, threads, longest_stitch_mm,
#     longest_jump_mm, longest_thread_mm, bounding_box: {width_mm, height_mm, ...} }
# longest_thread_mm counts thread laid across untrimmed jumps too: a 14 mm satin
# stitch DST splits into jump + stitch still reads 14 mm here.
cli-anything-inkstitch --json preview stats --project $PROJ

# Where fabric will show (low) and where needles pile up (high), from the plan
cli-anything-inkstitch --json preview density --project $PROJ --out /tmp/density.png
# → { coverage: {low_cells, low_share, ...}, low: [{area_mm2, coverage, bbox_mm}],
#     high: [...hotspots], heatmap } — blue = low, green = ok, red = high

cli-anything-inkstitch export file --project $PROJ --format dst --out /tmp/logo.dst
cli-anything-inkstitch export zip  --project $PROJ --formats dst,pes,jef --out /tmp/logo.zip
```


### Iterate with undo/redo

```bash
cli-anything-inkstitch params set --project $PROJ --id logo_outline --zigzag-spacing-mm 0.4
cli-anything-inkstitch session history --project $PROJ
cli-anything-inkstitch session undo --project $PROJ
cli-anything-inkstitch document save --project $PROJ
```


### Copy params between elements

```bash
cli-anything-inkstitch params copy --project $PROJ \
    --from logo_outline --to logo_subtitle --to logo_caption \
    --only pull_compensation_mm,zigzag_spacing_mm
```


## State Management

The CLI maintains session state with:

- **Undo/Redo**: Up to 50 levels of history
- **Project persistence**: Save/load project state as `.inkstitch-cli.json`
- **Session tracking**: Hoop size, units, machine target, palette, collapse/min-stitch lengths
- **SVG integrity**: SHA-256 of the SVG is recorded; mismatch on next invocation requires `--force`

The SVG is the source of truth — the project JSON is an index plus history. If you edit the SVG outside this CLI, run `element list --refresh` to resync.


## Output Formats

All commands support dual output modes:

- **Human-readable** (default): Tables, colors, formatted text
- **Machine-readable** (`--json` flag): Structured JSON for agent consumption

```bash
# Human output
cli-anything-inkstitch document info --project $PROJ

# JSON output for agents
cli-anything-inkstitch --json document info --project $PROJ
```

Errors always go to **stderr**. With `--json`, errors also appear on stdout as `{"error": {"type": "...", "message": "..."}}` while the exit code is preserved. That includes a bad flag, a missing required option or a `--font`/`--image` path that does not exist: `type: "UsageError"`, exit **1**, plus `usage`. `--json` must come before the command name (it is a root option).


## For AI Agents

When using this CLI programmatically:

1. **Always use `--json`** for parseable output.
2. **Check return codes**: `0` success, `1` user error, `2` project/SVG error, `3` Ink/Stitch binary error, `4` validation error (under `--strict`).
3. **Parse stderr** for human-readable error messages on failure.
4. **Paths may be relative** (resolved against the working directory) or absolute, for `--project`, `--svg`, `--out` and every other file argument. Payloads always report absolute paths — prefer absolute paths when handing a command to another process whose working directory you don't control.
5. **Discover before assigning**: call `schema list-stitch-types` and `schema get-stitch-type --type <t>` before `params set`. The schema reflects the *installed* Ink/Stitch version, so don't hardcode param names.
6. **Refresh element state** with `element list --refresh` after any external edit or `tools` invocation — those rewrite SVG geometry.
7. **Validate before export**: `validate run --strict` catches malformed satin rails, too-narrow shapes, and missing rungs that would otherwise produce a useless DST file.
8. **Use `preview stats`** to sanity-check stitch counts and runtime before exporting — a 50,000-stitch file on a 50×50mm hoop is almost certainly an error.
9. **Geometry decides element type, not just attributes**: setting `--stitch-type satin_column` on a path with no stroke will fail validation. Use `cli-anything-inkscape` upstream to add a stroke first.
10. **Booleans** are written as Ink/Stitch's `True`/`False` (capital first letter); the CLI normalizes on input but agents reading SVG directly should expect that casing.
11. **Prep imported SVGs**: if `element list` returns nothing or every element shows `unassigned`, the SVG was likely exported from Illustrator (no IDs, CSS-class fills). Run `document prep` once before continuing. For Illustrator designs with stroked outlines, pass `--illustrator-rings=satin` to convert the auto-emitted outline-ring artifacts into satin columns rather than letting them stitch as solid black auto-fills.
12. **Use `validate fix` as a triage step**: it splits issues into auto-fixed (cleanup-handled) vs manual (with one-line suggestions). Pass `--no-auto` to inspect without mutating the SVG.
13. **Always run `element describe` before `params set`**: parameter choices are dependent on what each element *is* (small detail vs big background, surrounded by what colors, near the edge vs centered) — not just its fill hex. Describe gives the LLM the geometric and relational context heuristic auto-digitization can't see.
14. **Capture intent with `document set-context` early**: material, stretch, thread, stabilizer, hoop tension, what the design is for. This appears as `document_context` in every `element list` / `describe` call thereafter, so param choices ground in real conditions ("more pull comp because the substrate is stretchy") instead of assumed defaults.
15. **Consult the `embroidery-digitization` skill** when choosing stitch types or parameter values. It encodes the per-element decision flow (stitch type → direction → spacing → underlay → comp), fabric-specific starting numbers, satin width thresholds, and visual failure modes — knowledge the CLI surface alone doesn't carry.
16. **`preview generate --raster` shows design appearance; `preview stitch-sim` shows what the machine will do.** Use `generate --raster` to visually confirm design coverage and color layout (requires Inkscape). Use `stitch-sim` to inspect the actual needle path — fill sweep direction, jump distances, travel stitches around holes. They answer different questions; use both.
17. **Run `preview stitch-sim` after every export, before test-sewing.** It requires no project file or binary — just the DST. Read the PNG and check: are fill rows sweeping the right direction? Are jump stitches (dashed gray) short and local, or do they cross the whole design? Are there unexpected travel paths inside a fill? This catches problems that neither `validate run` nor `preview generate` will surface.
18. **Illustrator SVGs often have no physical size.** A bare `viewBox` with no `width`/`height` is interpreted by inkstitch as pixels at 96 dpi — a 300×300 viewBox unit design will digitize as ~79mm, not 300mm. Always check `document info` → `root_attrib` for explicit `width`/`height`. If absent, add them (e.g. `width="304.8mm"`) before assigning any params, or the output size will be wrong.
19. **SVG element order is stitch order. Scattered elements cause long jumps.** Decorative elements (sparkles, dots, scattered accents) that appear in arbitrary document order will be stitched in that order, zigzagging across the design and producing long jump stitches. Reorder them geographically — a clockwise sweep, or left-to-right — so each sequential jump is short. Visible in `stitch-sim` output as long dashed lines crossing the design.
20. **Compound paths with holes create fill travel stitches.** If an `auto_fill` element has cutout holes (eyes, smile, counters), inkstitch must navigate around each hole with travel stitches on every row that intersects it. Two clean solutions: (a) **`contour_fill`** — traces the outline spiraling inward, no row-by-row interruptions, good for organic shapes; creates visible concentric-line texture. (b) **Split the holes into separate elements** with a contrasting thread color stitched on top after the main fill — the main shape becomes a clean solid fill, and the face/counter features become second-color shapes that cover it.
21. **`starting_point` placement controls fill entry and chaining.** The fill routes from the `starting_point` command toward `ending_point`. For shapes where a single fill angle creates disconnected row sections (e.g., star tips, concave indentations), place `fill_start` at the topmost (or leading) point of the shape so the narrow extremity is stitched first and naturally connects into the widening body below — rather than being discovered mid-sweep as an isolated island requiring a jump. Use `commands attach --command starting_point --at-x <x> --at-y <y>` (user units) on the shape's boundary; `ending_point` controls the exit. Verify with a stitch-plan diff — if moving the marker doesn't change the plan, the command isn't reaching the engine.
22. **After any direct SVG edit outside the CLI, re-open with `--force`.** If you manipulate the SVG with Python/lxml directly (splitting compound paths, reordering elements, adding new elements), the project's stored SHA-256 will mismatch and the CLI will refuse to mutate. Resync with: `document open --project $PROJ --svg $SVG --force`.


### QA a digitized file with stitch-sim

Run this after every export — before loading into embroidery software or test-sewing:

```bash
cli-anything-inkstitch preview stitch-sim \
    --dst /path/to/design.dst \
    --out /path/to/design-sim.png \
    --width 1800 --height 1600
# (--thread-color "#e85454" draws every block in one colour; leave it out to
#  see which colour block is where)

# Read the PNG and check:
# - Fill rows sweep in the intended direction with no disconnected sections
# - Dashed lines are short and local — not crossing the whole design
#   (dark grey = untrimmed travel the thread lies across; light grey = moves with the thread cut)
# - No unexpected travel curves inside a filled area (sign of compound-path holes)
# - Scattered small elements travel in a logical geographic sequence
# - Underlay cross-hatch is visible beneath the top fill rows
```

If you see long jumps between scattered elements → reorder them in SVG document order geographically.
If you see travel curves inside a fill → the element has compound-path holes; use `contour_fill` or split the holes into a separate color.
If you see disconnected fill sections at a shape tip → move the `starting_point` command to that tip so it's stitched first.


### Before/after evidence for a change

```bash
python tools/evidence_compare.py --task P2-5 --before old.svg --after new.svg [--format dst]
# SVGs are exported through the engine; machine files are read as they are.
# Writes docs/evidence/<TASK>/compare.png (both whole designs side by side, one
# scale, drawn along the thread like stitch-sim) and compare.json (validate
# decode of each side and the difference).
```

### Import an embroidery font

**Happy path — with a BX file (most accurate baselines):**

```bash
font import \
    --name "My Script" \
    --source-dir /path/to/dst-files/ \
    --output-dir /path/to/fonts/my-script/ \
    --bx-file /path/to/MyScript.bx \
    --script \
    --advance-padding 8
```

The BX file is a metadata-only Embrilliance installer package. The parser extracts per-glyph `y_min` values (baseline/connection-point Y in 0.1 mm units) for exact placement without any vendor-specific handling.

**Without a BX file — using a reference letter for baseline alignment:**

```bash
font import \
    --name "My Block" \
    --source-dir /path/to/dst-files/ \
    --output-dir /path/to/fonts/my-block/ \
    --baseline-method reference-letter \
    --reference-letter H \
    --advance-padding 6
```

**Per-glyph correction after import:**

If a specific glyph sits too high or low after import, adjust it in place without re-importing:

```bash
font set-baseline --font-dir /path/to/fonts/my-block/ --char g --shift-mm -0.8
# Shifts 'g' descender down by 0.8 mm. Cumulative; safe to call multiple times.
```

**Visual advance-width inspection:**

```bash
font render-test \
    --font-dir /path/to/fonts/my-block/ \
    --text "Hamming distance" \
    --out /tmp/render-test.png \
    --dpi 150
# Open the PNG and look for gaps or collisions between letters.
# Adjust with: font set-advance --char <c> --advance <px>
# Or bulk-pad: font adjust-advances --add 4 --min 20
```


## More Information

- Full technical specification: See `SPEC.md` in the package
- Ink/Stitch documentation: https://inkstitch.org/docs/
- Ink/Stitch namespace reference: https://inkstitch.org/namespace/
- pyembroidery (machine-format library): https://github.com/EmbroidePy/pyembroidery


## Version

0.1.3
