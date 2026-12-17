"""
HER360 Menstrual: data preparation for FedCycleData (v1)

Turns the raw FedCycleData file into the cycle table every Menstrual script uses, WITHOUT inventing any
value and WITHOUT changing any cycle length. Same style as preprocessing/fertility/ovulation_prep.py.

Corrections made (each is counted in the log):
  1. Read cycle number and cycle length as numbers (the raw file stores many columns as text with blanks).
  2. Drop rows with no cycle length.
  3. Remove repeated (woman, cycle number) rows, keeping the first in file order. The raw file repeats the
     whole history of 4 women (16 cycles); one repeat even has a different length (26 vs 27 days).
     Before 6 Dec the scripts did not remove these, so a repeated cycle could be "predicted" from itself.
  4. Sort each woman's cycles in order.
  5. Count cycles per woman and mark who has enough history (3 or more cycles) for the prediction experiments.
Not done on purpose: no imputation, no changing lengths, no removing unusual but possible lengths
(the raw lengths are 18 to 54 days; values outside 10 to 180 would be flagged, none exist).
"""
import pandas as pd

KEEP = ["ClientID", "CycleNumber", "LengthofCycle", "Age"]
MIN_PLAUSIBLE, MAX_PLAUSIBLE = 10, 180
MIN_CYCLES_FOR_PREDICTION = 3


def load_raw(path):
    return pd.read_csv(path)


def prepare(df_raw):
    """Return (cycle_table, log). cycle_table: one row per cycle, sorted by woman and cycle number."""
    log = {"rows_in": int(len(df_raw))}
    df = df_raw.reset_index().rename(columns={"index": "raw_row"})
    df.columns = [str(c).strip() for c in df.columns]
    for col in ("CycleNumber", "LengthofCycle", "Age"):
        df[col] = pd.to_numeric(df[col], errors="coerce")

    missing = df["LengthofCycle"].isna()
    log["rows_without_cycle_length_dropped"] = int(missing.sum())
    df = df[~missing]

    repeats = df[df.duplicated(["ClientID", "CycleNumber"], keep="first")]
    log["repeated_cycles_removed"] = int(len(repeats))
    log["women_with_repeats"] = sorted(repeats["ClientID"].unique().tolist())
    first = df.drop_duplicates(["ClientID", "CycleNumber"], keep="first").set_index(["ClientID", "CycleNumber"])["LengthofCycle"]
    later = repeats.set_index(["ClientID", "CycleNumber"])["LengthofCycle"]
    log["repeats_with_different_length"] = int((later != first.reindex(later.index)).sum())
    df = df.drop_duplicates(["ClientID", "CycleNumber"], keep="first")

    odd = (df["LengthofCycle"] < MIN_PLAUSIBLE) | (df["LengthofCycle"] > MAX_PLAUSIBLE)
    log["implausible_lengths_flagged"] = int(odd.sum())

    out = df.sort_values(["ClientID", "CycleNumber"], kind="stable")[KEEP + ["raw_row"]].reset_index(drop=True)
    out["LengthofCycle"] = out["LengthofCycle"].astype(int)
    out["cycles_for_woman"] = out.groupby("ClientID")["CycleNumber"].transform("size")
    out["usable_for_prediction"] = out["cycles_for_woman"] >= MIN_CYCLES_FOR_PREDICTION

    log.update(rows_out=int(len(out)), women=int(out["ClientID"].nunique()),
               women_usable_for_prediction=int(out.loc[out.usable_for_prediction, "ClientID"].nunique()),
               length_min=int(out["LengthofCycle"].min()), length_max=int(out["LengthofCycle"].max()),
               women_with_age=int(out.groupby("ClientID")["Age"].first().notna().sum()),
               values_imputed=0, lengths_modified=0)
    return out, log


def cycles_by_woman(table, usable_only=True):
    """{woman: array of her cycle lengths in order}: the input every Menstrual experiment starts from."""
    t = table[table.usable_for_prediction] if usable_only else table
    return {cid: g["LengthofCycle"].to_numpy(float) for cid, g in t.groupby("ClientID")}


if __name__ == "__main__":
    import json, pathlib, sys
    root = pathlib.Path(__file__).resolve().parents[2]
    raw = sys.argv[1] if len(sys.argv) > 1 else root / "datasets/menstrual/FedCycleData071012.csv"
    table, log = prepare(load_raw(raw))
    out_dir = root / "datasets/menstrual/processed"
    out_dir.mkdir(exist_ok=True)
    table.to_csv(out_dir / "cycle_table_v1.csv", index=False)
    (out_dir / "cycle_prep_log_v1.json").write_text(json.dumps(log, indent=2))
    print(json.dumps(log, indent=2))
