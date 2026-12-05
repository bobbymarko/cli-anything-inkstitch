from cli_anything_inkstitch.artifact.naming import display_name, file_stem


def test_generic_svg_name_falls_back_to_folder():
    # Bob 2026-12-05: every project showed as "art.svg"
    assert display_name("/w/hida/blankets/inkstitch/h_scarlett/art.svg") == "h_scarlett"


def test_real_svg_name_kept():
    assert display_name("/w/lake/Superior_youth.svg") == "Superior_youth"


def test_title_wins():
    assert display_name("/w/a/art.svg", {"title": "Scarlett blanket"}) == "Scarlett blanket"


def test_file_stem_is_safe():
    assert file_stem("/w/a/art.svg", {"title": "Kiera / pink?"}) == "Kiera _ pink"
