from cli_anything_inkstitch.artifact.naming import display_name, file_stem


def test_generic_svg_name_falls_back_to_folder():
    # Bob 2026-12-05: every project showed as "art.svg"
    assert display_name("/w/client/blankets/inkstitch/order_a/art.svg") == "order_a"


def test_real_svg_name_kept():
    assert display_name("/w/lake/Superior_youth.svg") == "Superior_youth"


def test_title_wins():
    assert display_name("/w/a/art.svg", {"title": "Sample blanket"}) == "Sample blanket"


def test_file_stem_is_safe():
    assert file_stem("/w/a/art.svg", {"title": "Name / pink?"}) == "Name _ pink"


def test_file_stem_is_ascii():
    # a non-latin-1 title used to crash Export in send_header
    assert file_stem("/w/a/art.svg", {"title": "Café"}) == "Cafe"
    file_stem("/w/a/art.svg", {"title": "Łódź"}).encode("latin-1")
    assert file_stem("/w/a/art.svg", {"title": "Привет"}) == "design"
    file_stem("/w/a/art.svg", {"title": "Ünïcödé — test"}).encode("latin-1")
