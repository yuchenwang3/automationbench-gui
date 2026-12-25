import pytest

from scripts.check_results import ROOT, check


def test_published_margins():
    rows, n, api, gui = check()
    assert (len(rows), n, api, gui) == (6, 600, 337, 55)


def test_detect_mismatched_aggregate(tmp_path):
    (tmp_path / "results.csv").write_text((ROOT / "results.csv").read_text().replace("9.17,", "9.18,"))
    (tmp_path / "paired.csv").write_bytes((ROOT / "paired.csv").read_bytes())
    with pytest.raises(ValueError, match="disagrees"):
        check(tmp_path)


def test_reject_wrong_paired_cells_even_if_margins_match(tmp_path):
    (tmp_path / "results.csv").write_bytes((ROOT / "results.csv").read_bytes())
    pairs = (ROOT / "paired.csv").read_text()
    for old, new in [(47, 48), (290, 289), (8, 7), (255, 256)]:
        pairs = pairs.replace(f",{old}\n", f",{new}\n")
    (tmp_path / "paired.csv").write_text(pairs)
    with pytest.raises(ValueError, match="Table 3"):
        check(tmp_path)


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-3", "100.2", ""])
def test_reject_invalid_gui_score(tmp_path, value):
    (tmp_path / "paired.csv").write_bytes((ROOT / "paired.csv").read_bytes())
    (tmp_path / "results.csv").write_text((ROOT / "results.csv").read_text().replace("65.50", value))
    with pytest.raises(ValueError, match="value"):
        check(tmp_path)
