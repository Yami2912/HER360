# Run the HER360 Healthcare demo on your laptop (Windows)

## 1. One-time setup (about 10 minutes)
Open **Command Prompt** in the repo folder (the folder that has `run_demo.py`), then:

```
python --version
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-demo.txt
```

`python --version` should say 3.10 or newer. If `python` is not found, try `py` instead.
If torch is slow to download, use the smaller CPU build:
`pip install torch --index-url https://download.pytorch.org/whl/cpu`

## 2. Put the ultrasound model in place
Copy `pcos_us_model.pt` (about 59 MB, from Drive: the v7 VGG16 run) into
`models\pcos_ultrasound\deploy\`. `pcos_us_config.json` is already there.
Without the model, everything works except the Ultrasound image tab.

## 3. Check everything works
```
python -m pytest tests/menstrual tests/pcos tests/pcos_ultrasound tests/api tests/new_features -q
```
Expected: 112 passed, 2 skipped. (The 2 skipped tests need the raw menstrual dataset.)

## 4. Start the demo
```
.venv\Scripts\activate
python run_demo.py
```
The browser opens http://127.0.0.1:8000 by itself. The first start takes about 20 seconds (the model loads).
Leave the black window open; close it, or press Ctrl+C, to stop. API docs: http://127.0.0.1:8000/docs

The data is saved in `her360_demo.db`. To start fresh, stop the server and delete that file.
If port 8000 is busy: `set PORT=8010` then `python run_demo.py`.

## 5. Before the review
- Wi-Fi on: the **Find gynaecologist** tab needs the internet (OpenStreetMap). Without it, it shows a Google Maps link.
- Run once fully the night before, so the first-start wait doesn't happen in front of ma'am.

---

# Demo script (about 8 minutes)

1. **Profile**: create "Riya", age 26, first period at 12, then press **Demo: irregular cycles**
   (fills 8 weeks of made-up periods, symptoms and lifestyle log). Say: the data is saved in a database
   (SQLite now, PostgreSQL in the team backend).
2. **Menstrual**: irregular, so the app **refuses to predict a date** and says why. That's on purpose:
   a confident date for irregular cycles would be wrong. Make a second profile with **Demo: regular cycles**
   to show the predicted window, the chart and the 21-35 day band.
3. **PCOS screen**: five questions. Cycle regularity comes from the log, not from the answer. Shows a band
   (lower / moderate / higher) with reasons, never a percentage.
4. **Ultrasound image**: click the 8 sample scans. They are held-out test images the model never saw; the expert
   label is shown after each check. Expect **7 of 8** agreeing: Sample 4 is a real miss, which shows
   the model is not perfect. Say the numbers: AUROC 0.94 on unseen patients of the Borna hospital, sensitivity
   96%, specificity 84%; 24 of 27 correct on the held-out PCOSGen test scans. Results on other clinics' machines
   are lower: trained on PCOSGen only and tested on Borna, a hospital it never saw, the AUROC was about 0.80 (v3.2). That's why it says "screening aid".
5. **Report explainer**: type 24 follicles, transvaginal. Shows PCOM met, threshold 20 (2023 guideline rec 1.4.4),
   and says PCOM alone is not PCOS. Try age 16 to show it refuses (no adolescent criteria, rec 1.4.6).
6. **PCOS summary**: combines all three features with the guideline's "two of three" rule, to take to a doctor.
7. **Diagnosed mode**: tick "diagnosed" in Profile. Trend cards (8 weeks): weight, waist, activity, sleep,
   symptoms, each marked improving / stable / worse, plus the activity-target streak.
8. **Lifestyle**: rule-based recommendations, each with its guideline recommendation number.
9. **Find gynaecologist**: type an area or press "Use my location".

**If asked "where does the duplicate removal come in?"**: it's the research part (notebooks and results);
the app model was trained on the de-duplicated data, so its test numbers are not inflated by the same scan
appearing in train and test.
