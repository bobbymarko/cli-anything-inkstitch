"""embroidery/trim_rule.py: the shared keep/strip rule, plain geometry (no lxml)."""

from cli_anything_inkstitch.embroidery.trim_rule import decide, satin_ring


def test_rule_has_no_lxml_dependency():
    import importlib
    import sys
    mod = importlib.import_module("cli_anything_inkstitch.embroidery.trim_rule")
    src = open(mod.__file__).read()
    assert "lxml" not in src.split('"""', 2)[2]          # importable without the editor's deps
    assert "cli_anything_inkstitch.embroidery.trim_rule" in sys.modules


def test_exposed_walk_between_serif_feet_keeps():
    # n's feet: one ends at x=9.9, the next starts at x=11.35, nothing sewn later covers the gap
    r = decide((9.9, 0.0), (11.35, 0.0), satin_ring([(11.35, -1), (19, -1)], [(11.35, 1.5), (19, 1.5)]) and [])
    assert r["action"] == "keep" and r["jump_mm"] == 1.45


def test_walk_under_next_column_strips():
    ring = satin_ring([(9, -1), (19, -1)], [(9, 1.5), (19, 1.5)])
    r = decide((9.9, 0.0), (11.35, 0.0), ring)
    assert r["action"] == "strip" and "covered" in r["reason"]


def test_tiny_hop_strips():
    assert decide((0, 0), (0.4, 0), [])["action"] == "strip"


def test_units():
    px = 96 / 25.4
    assert decide((0, 0), (1.45 * px, 0), [], px_per_mm=px)["jump_mm"] == 1.45


def test_any_candidate_exposed_keeps():
    from cli_anything_inkstitch.embroidery.trim_rule import decide_any
    ring = satin_ring([(9, -1), (19, -1)], [(9, 1.5), (19, 1.5)])
    # from (9.9, 0) the walk is under the next column; from (9.9, 5) it crosses open fabric
    r = decide_any([(9.9, 0.0), (9.9, 5.0)], [(11.35, 0.0)], ring)
    assert r["action"] == "keep"
    assert decide_any([(9.9, 0.0)], [(11.35, 0.0)], ring)["action"] == "strip"


def test_plan_from_runs_uses_real_needle_positions():
    from cli_anything_inkstitch.embroidery.trim_rule import plan_from_runs
    feet = [satin_ring([(2, 0), (9.9, 0)], [(2, 2.4), (9.9, 2.4)]), satin_ring([(11.35, 0), (19, 0)], [(11.35, 2.4), (19, 2.4)])]
    runs = [[(2, 1), (9.9, 1.2)], [(11.35, 1.2), (19, 1)]]
    assert plan_from_runs(runs, feet)[0]["action"] == "keep"       # n's feet: 1.45 mm over bare fabric
    runs = [[(2, 1), (12, 1.2)], [(12.5, 1.2), (19, 1)]]
    assert plan_from_runs(runs, feet)[0]["action"] == "strip"      # 0.5 mm hop


def test_satin_ends_pairs_reversed_rail():
    from cli_anything_inkstitch.embroidery.trim_rule import satin_ends
    a = [(0, 0), (10, 0)]
    entries, exits = satin_ends(a, [(10, 2), (0, 2)])   # rail B drawn backwards
    assert entries == [(0, 0), (0, 2)] and exits == [(10, 0), (10, 2)]
