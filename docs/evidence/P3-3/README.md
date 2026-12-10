# P3-3 — `tools sequence --cap`

Bottom-up, centre-out, colours kept (see `embroidery/sequence.py`).

On the reference designs (dry run, then real run):

* cap_logo: the letters C A P S become A C P S (A sits nearest the centre
  line, then C to its left, then P and S to the right). 2 units moved.
* small_lettering: "EST 2026" now sews before "Brooklyn NY"; each word goes
  centre-out ("k l y n" side order from the middle letter). Letters' own
  columns and the engine's Auto-Route groups are not reordered inside.
  12 units moved.
* round_patch: nothing to move (one unit per colour).

`small_lettering_compare.png` / `.json`: `tools/evidence_compare.py`, DST,
before vs after. The first version of the tool lost one trim here: "Brooklyn
NY" ended without `trim_after` and relied on its 40 mm jump to "EST 2026",
which DST writes as 4 jumps and a machine reads as a trim. Reordered, that
jump became 14 mm, 2 jumps, and laid 16.6 mm of untrimmed thread (longest
thread 3.01 → 16.59 mm, trims 17 → 16; PES hid it because its reader flags
long jumps as trims). Now every unit but a run's last ends in a trim after a
reorder: 17 trims and a 3.01 mm longest thread on both sides, same stitch
count.
