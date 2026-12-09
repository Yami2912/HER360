import pathlib
import sys

import pandas as pd
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "preprocessing" / "menstrual"))
from cycle_prep import cycles_by_woman, prepare

RAW = ROOT / "datasets" / "menstrual" / "FedCycleData071012.csv"


def tiny():
    return pd.DataFrame({
        "ClientID": ["a", "a", "a", "a", "b", "b", "a"],
        "CycleNumber": ["2", "1", "3", "4", "1", "2", "2"],          # text, out of order, one repeat
        "LengthofCycle": ["29", "28", "30", "27", "31", " ", "35"],  # a blank, and a repeat with another length
        "Age": ["25", "25", "25", "25", " ", " ", "25"],
    })


def test_sorts_and_keeps_first_repeat_without_changing_lengths():
    out, log = prepare(tiny())
    a = out[out.ClientID == "a"]
    assert a.CycleNumber.tolist() == [1, 2, 3, 4]
    assert a.LengthofCycle.tolist() == [28, 29, 30, 27]          # the first copy (29) kept, not 35
    assert log["repeated_cycles_removed"] == 1 and log["repeats_with_different_length"] == 1
    assert log["values_imputed"] == 0 and log["lengths_modified"] == 0


def test_drops_blank_lengths_and_marks_usable_women():
    out, log = prepare(tiny())
    assert log["rows_without_cycle_length_dropped"] == 1
    assert out[out.ClientID == "b"].usable_for_prediction.all() == False
    assert list(cycles_by_woman(out)) == ["a"]


@pytest.mark.skipif(not RAW.exists(), reason="raw dataset not in this checkout")
def test_real_file_matches_the_readme():
    out, log = prepare(pd.read_csv(RAW))
    assert log["rows_in"] == 1665 and log["repeated_cycles_removed"] == 16
    assert log["women"] == 159 and log["women_usable_for_prediction"] == 134
    assert not out.duplicated(["ClientID", "CycleNumber"]).any()
