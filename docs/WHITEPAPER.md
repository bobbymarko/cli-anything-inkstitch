# cli-anything-inkstitch (Eshu-Ruky fork) — Whitepaper

**Owner:** Ruky (Eshu-Ruky)
**Upstream:** bobbymarko/cli-anything-inkstitch
**Purpose of this document:** Explain *why* this project exists, *what* is missing, and *what "good" looks like*, so any AI agent can pick up a single task from `ROADMAP.md` and do it well without needing the whole history.

You do not need to memorize this document. Read sections 1–4 once, then return to the section that matches your task.

---

## 1. Vision

Turn artwork (SVG today; PNG/JPG later) into **professional-quality machine embroidery files** from the command line, driven by AI agents, with results that match or beat what a skilled human digitizer produces in paid software like Wilcom EmbroideryStudio or Hatch.

The primary use case is **custom caps and patches**: small logos, lettering on structured and unstructured cap fronts, and sew-on patches. Every decision should be judged first by "does this make cap and patch output better?"

## 2. What exists today

The upstream project is a stateful Python CLI (click + lxml + pyembroidery) that:

- Opens an SVG into a project file, preps it, and records material/intent context.
- Writes `inkstitch:*` attributes onto SVG elements (stitch type, density, underlay, compensation, trims).
- Delegates stitch generation, preview, and export (DST/PES/JEF/etc.) to the Ink/Stitch binary.
- Ships agent skills: `cli-anything-inkstitch` (CLI usage), `embroidery-digitization` (parameter wisdom), and `chroma-rde-import`.

Its strengths: good architecture for agents (JSON output, undo/redo, schema validation), and a strong general digitizing skill.

## 3. The gaps (why this fork exists)

### 3.1 Cap digitizing is almost absent
The skill mentions caps only as a stabilizer choice. Professional cap digitizing requires:
- **Bottom-up, center-out sequencing** (bill toward crown, center seam toward sides) to stop the cap from buckling and outlines from missing fills.
- **Size limits** for standard caps (roughly 2.1 in / 53 mm tall max, bottom at least 0.5 in / 13 mm above the bill seam — starting points, varies by cap and machine).
- **Stronger underlay and pull compensation** for structured fronts, **widened small text**, and **center-run underlay** for small cap lettering.
- **3D puff** support (foam, denser satins, capping stitches at column ends).

### 3.2 Some guidance is outdated or inconsistent
- The skill says Ink/Stitch has no fill pull compensation. Ink/Stitch v3+ supports `pull_compensation_mm` and `pull_compensation_percent` on fills. Verify against the installed version and update.
- Density guidance conflicts internally (one section gives ~0.6–1.5 stitches/mm², another reports ~32/mm² as normal). Resolve with measurement, not opinion.
- Ink/Stitch can exit 0 even on errors; success must be judged from output content, not exit codes.

### 3.3 Satin automation is weak
Upstream notes that automatic satin conversion failed review until a human drew the rung lines. Automating rung placement (curvature-adaptive spacing, perpendicular to the local axis) is a high-value goal.

### 3.4 Missing techniques that paid software automates
- **Auto split** for wide satins (break long stitches, randomize penetrations; ~7 mm is a common starting point).
- **Auto spacing** (satin density that adapts to column width).
- **Stitch angle flow** (turning angles that follow curves), **short stitches** on tight curves.
- **Automatic overlaps** where colors touch, **knockouts** of hidden stitching.
- **Branching / auto-sequencing** with hidden travel runs to cut trims.
- **Auto Fabric**: pick a fabric, every element gets matching settings that update on resize.
- **Laydown stitch** for towels, fleece, and knits.
- Texture effects (carving/emboss splits, hand-stitch randomization), motif runs/fills, raised satin, photo stitch, thread painting, appliqué, gradients.

### 3.5 Customization and personalization gaps
- Lettering fonts only scale within fixed ranges; no warnings or alternatives.
- No batch personalization (one file per name) even though Ink/Stitch has batch lettering.
- No brand profiles, cap-style presets, colorways, or templates.
- Resizing does not recalculate density/underlay/compensation.

### 3.6 Input and output gaps
- Input is SVG only; no raster (PNG/JPG) tracing.
- No production worksheet, realistic preview, or cap mockup.
- Trims reportedly not exported to JEF in some Ink/Stitch versions — must be verified.

### 3.7 Community requests (Ink/Stitch issue tracker)
Proportional pull compensation for fills, realistic view, hoop size setting, fishbone satin, variegated thread preview, better line-to-satin conversion, design splitting for multi-hooping.

## 4. Principles every agent must follow

1. **Small steps.** One roadmap task per session, per branch, per pull request.
2. **Measure, don't guess.** Any change to stitch output needs before/after previews and a decoded check of the exported machine file (stitch count, color changes, trims, jumps).
3. **Backward compatible.** Existing commands and flags keep working unless Ruky approves a break.
4. **Tests with every change.** Add or update tests; the full suite must pass.
5. **Docs with every change.** Update the relevant skill and README when behavior changes.
6. **Ask before adding dependencies** or copying code from other projects (check licenses; Ink/Stitch is GPL).
7. **Starting points, not laws.** Embroidery is empirical. Encode numbers as tunable defaults with the reasoning recorded, never as hard-coded magic values.
8. **Use Ink/Stitch first.** Before building a new stitch feature, check whether Ink/Stitch already provides it (guided fill, contour fill, ripple, S-stitch, gradient fill, lettering, etc.) and expose that instead.
9. **Leave a trail.** Update `ROADMAP.md` and add an entry to `AGENT_LOG.md` at the end of every task.

## 5. Definition of done (for any task)

- [ ] Code change is limited to the task's scope.
- [ ] Tests added/updated and the full suite passes.
- [ ] If stitch output changed: before/after previews saved under `docs/evidence/<TASK-ID>/` and decoded export checked.
- [ ] Skills/README updated if behavior or guidance changed.
- [ ] `ROADMAP.md` checkbox ticked; `AGENT_LOG.md` entry written with what changed, what was learned, and any follow-ups.

## 6. Reference test designs

Phase 0 creates a small fixed set of sample designs used by every later task, so results are comparable:
- A cap-front logo (~50 × 50 mm) with a fill, a satin border, and text.
- Small cap lettering (~6 mm and ~4 mm tall).
- A round patch (~75 mm) with a satin border.
- A wide shape (12+ mm) to test satin vs split vs fill.
- A shape with tight curves.

## 7. Glossary

- **Satin column:** zigzag stitches spanning a narrow shape between two rails; **rungs** set stitch direction.
- **Fill / tatami:** rows of running stitches covering an area.
- **Underlay:** foundation stitches beneath the visible stitches.
- **Pull compensation:** widening shapes to counter fabric pulling inward.
- **Trim / jump:** cutting thread vs moving the needle without stitching.
- **Bottom-up, center-out:** cap stitching order from bill to crown and from center seam outward.
- **Knockout:** removing stitching hidden under another element.
- **Branching:** auto-sequencing elements with travel runs hidden under later stitching.

## 8. Sources consulted

- Upstream repo and skills: https://github.com/bobbymarko/cli-anything-inkstitch
- Ink/Stitch docs (fill stitch, lettering, fonts): https://inkstitch.org/docs/
- Ink/Stitch issues: https://github.com/inkstitch/inkstitch/issues
- Cap digitizing practice: Melco, SanMar, BERNINA, Impressions Magazine, ASI articles
- Wilcom docs (Auto Split, Auto Fabric, Custom Splits, branching): https://docs.wilcom.com
- Related agent tools: GreerBK/InkStitchMCP, simpsoka/zigzag
