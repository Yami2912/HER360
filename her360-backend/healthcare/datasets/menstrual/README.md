# Menstrual dataset notes (v1)

Status: college major project use only. Not validated for clinical or production use.

## FedCycleData071012.csv (raw; do not edit)
- What: one row per menstrual cycle; 1,665 rows, 159 women, 80 columns. HER360 uses only `ClientID`,
  `CycleNumber`, `LengthofCycle` (days) and `Age`.
- Source: a published fertility-awareness study dataset, widely shared on Kaggle as "FedCycleData".
  The original paper still has to be found and cited, and its licence confirmed, before any publication.
- Who it covers: women aged 21 to 43 (age known for 138 of 159). Nobody under 21, so nothing here is
  validated for HER360's 16-20 users. Not an Indian population.

## Preparation
`preprocessing/menstrual/cycle_prep.py` turns the raw file into `processed/cycle_table_v1.csv` and records
every change in `processed/cycle_prep_log_v1.json`. Run: `python preprocessing/menstrual/cycle_prep.py`
- Removes 16 repeated cycles: the full histories of 4 women (nfp8106, nfp8107, nfp8109, nfp8114) appear
  twice; one repeat has a different length (26 vs 27 days). The first copy is kept.
- Keeps every cycle length as recorded (18 to 54 days); no values are invented.
- After preparation: 1,649 cycles, 159 women, 134 women with 3 or more cycles (used for prediction).

## Known limits
- Only 16 women have cycle-length spread above 4 days, so irregular cycles are thinly covered.
- No symptoms, sleep, stress or exercise per cycle: those features are tested on synthetic data only.
- Removing the repeats changed results by at most 0.1 percentage point of coverage (findings log E25).
