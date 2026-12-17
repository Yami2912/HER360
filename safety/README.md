# HER360 Safety module

Owner: Yami. Branch: `feature/safety`. Status (17 Dec 2026): F1 research pipeline with two full runs (v1, v2); backend with
Walk Me Home, silent safeguards, SOS, saved contacts, image-abuse help and report/legal help; 67 tests.

| Feature | What it does | Status |
| --- | --- | --- |
| F1 Walk Me Home | Trip with ETA; sound check for screams (3-of-4-window vote, calibrated threshold); 10 s cancellable countdown; silent safeguards for when she cannot scream (below); alerts trusted contacts | Notebook + API + demo client |
| F2 SOS + live location | One-tap SOS; location link to contacts; SMS fallback text when there is no mobile data | API (stub sender) |
| F3 Night Safety Score | Street-image safety factors (lighting, openness, visibility, people, walkpath) on Indian low-light images | Planned (IEEE paper 2) |
| F4 Image-Abuse Shield | Step-by-step help for leaked images / blackmail; different steps for under-18s | API (rules, needs legal review) |
| F5 Report + legal help | Guided steps by situation (street harassment, stalking, workplace, cyber, domestic); workplace hands over to Career Feature B (POSH assistant) | API (rules, needs legal review) |

### Silent safeguards (rules, no ML)

| Safeguard | How it works |
| --- | --- |
| Safety PIN + duress PIN | Cancelling a countdown or marking "arrived" asks for her PIN. The duress PIN looks exactly like a normal cancel on screen, but silently alerts contacts. Three wrong PINs also alert. |
| Silent check-ins | Every N minutes (2-60) the phone vibrates; no "I'm OK" tap within 60 s starts the alert. |
| Stopped too long | No movement (all fixes within 40 m) for 8 minutes, away from the destination: check-in countdown, once per stop. |
| Off route | 500 m farther from the destination than her closest point so far: check-in countdown. |
| ETA overdue | 10 minutes past the ETA: 2-minute check-in countdown. |

## Research question (F1)

Published women-in-danger audio detectors report accuracy on test clips. Stampa et al. (*Electronics* 2026,
doi:10.3390/electronics15214985) report about 95 false alarms per hour on everyday audio (DESED) and call for more
realistic, diverse data. We measure **false alarms per hour** of women-in-danger detectors on the same 610 DESED clips
(plus Indian recordings), check the Fime dataset for **train/test leakage**, and **calibrate** the alarm threshold to a
false-alarm budget, reporting how many simulated screams are still caught.

## Folder layout

```
safety/
  ml/              shared by notebook and backend: audio features, alarm/calibration rules, leakage checks, small CNN
  notebooks/       F1_distress_audio_colab.ipynb (run on Colab) and its readable .py twin
  backend/         FastAPI router (/safety), walk sessions, drivers (stub/Firebase), help content, demo client
  integration/     Coordinator adapter + coarse safety_context for Career / Finance / Healthcare
  models/          put the notebook's export/ files here (alarm_config.json, model_mfcc_lr.joblib)
  tests/           pytest, 67 tests
```

## 1. Run the notebook (Kaggle or Colab, 80-90 min on CPU)

**Kaggle (what we used):** upload the Fime zip and `her360_safety_code.zip` as one private Kaggle dataset, import
`notebooks/F1_distress_audio_colab.ipynb`, add the dataset as input, turn Internet on, set `IMPROVE = True` (v2) or
`False` (v1), then Save Version → Save & Run All. Results appear in the Output tab (`results_F1_v2/` or `results_F1/`).
`notebooks/check_fime_screams.py` (one cell) checks what the Women/Child/Normal clips contain.

**Colab:**

1. Download the Fime dataset: https://data.mendeley.com/datasets/gfvsdtnf3v/1 → **Download All**.
   Rename the zip to `fime_danger_audio.zip` and put it in `My Drive/HER360_safety_data/`.
2. Optional: put 10-30 min of your own everyday recordings (road, auto, bus, home; no screaming) in
   `My Drive/HER360_safety_data/indian_noise/`.
3. Open `safety/notebooks/F1_distress_audio_colab.ipynb` in Colab (File → Open notebook → GitHub tab → this repo,
   branch `feature/safety`). Runtime → Change runtime type → **T4 GPU**. Runtime → **Run all**.
   To check everything works first, set `QUICK = True` in cell 1 (about 5 min).
4. Results land in `My Drive/HER360_safety_data/results_F1/`: `table1_clip_level.csv`, `table2_false_alarms.csv`,
   `table3_detection_walks.csv`, `fig1_tradeoff.png`, `leakage_check.json`, `summary.md`, and `export/`.

The notebook downloads ESC-50 (GitHub) and DESED public eval (Zenodo record 4560759, 890 MB, CC BY 4.0) itself.
If a download fails, download the file in a browser, put it in Drive and change the path in cell 2.

## 2. Run the backend and the demo

```bash
pip install -r safety/requirements.txt
# copy the notebook's export/ files into safety/models/  (or set HER360_SAFETY_MODEL_DIR)
uvicorn safety.backend.safety_app:app            # from the repo root; docs at http://127.0.0.1:8000/docs
python -m safety.backend.demo_mic                # live laptop mic (pip install sounddevice)
python -m safety.backend.demo_mic --file walk.wav  # or replay a recording
pytest safety/tests -q
```

Main routes: `GET /safety/health`, `POST /safety/audio/score`, `PUT|GET /safety/contacts/{user_id}`,
`POST /safety/walk/start` (optional `safety_pin`, `duress_pin`, `checkin_every_min`, `destination_fix`),
`POST /safety/walk/{id}/audio | /location | /cancel | /checkin | /arrived | /sos` (cancel, checkin and arrived take
`{"pin": "...."}` when a PIN is set), `GET /safety/walk/{id}`, `POST /safety/sos`, `GET /safety/help/image-abuse?age=`,
`GET /safety/help/report?situation=&age=`, `GET /safety/helplines`, `GET /safety/context/{user_id}`.

## F1 results so far (Kaggle, 13-14 Dec 2026)

Same 610 DESED home clips (1.68 h) as Stampa et al.; thresholds chosen on ESC-50 only.

| | v1 (files as published) | v2 (loudness normalised, background-mixed training, everyday negatives) |
| --- | --- | --- |
| False alarms/h at threshold 0.5, MFCC+RF | 175 | 111 |
| 3-of-4 vote, MFCC+RF: false alarms/h | ~120 | 57 (Stampa et al.: ~95) |
| 3-of-4 vote, MFCC+RF: screams caught at 0 / +10 dB | ~40% | 61% / 88% |
| Calibrated to 5/h, MFCC+RF: false alarms/h on DESED | 2.4 | 3.6 (budget held) |
| Calibrated to 5/h, MFCC+RF: screams caught | 4-13% | 9-34% |

Data findings: 241 of 5,777 original test clips are exact copies of training clips; 36 files are unreadable; the
WAV files store integer-scale samples (about +-32,768) as floats, which taught the v1 CNN a loudness shortcut
(`load_audio` now rescales them). Close prior work to cite: Sharma et al. (IIIT-Delhi, IEEE/ACM TASLP) report
false alarms per hour on about 250 h of volunteers' daily audio with a two-stage speech/context filter.

## Rules the code enforces

- Code never messages or calls emergency numbers (112, 100, 108, 181, 1091, 1098, 1930, ...). The app opens the
  dialler with 112 filled in; she presses Call. Demo contacts are stubs or teammates' phones.
- During a countdown the screen says only "Check-in pending"; contacts get "may need help" + location, never the reason.
- Audio is scored in memory and dropped; only the last few window scores (numbers) are kept.
- Other modules get only `commute_risk`, `recent_safety_event`, `support_mode`; a paused user passes nothing.
- Healthcare's self-harm flag is not a Safety emergency and never triggers SOS.
- F4 never asks for or uploads intimate images; its steps are marked needs_expert_review.

## Honest limitations

- Silent safeguards depend on the phone sending location and the app being open in the background; the off-route
  rule uses straight-line distance to the destination, not a road route.
- All "danger" audio is acted or taken from films (Fime et al. 2024). Results describe detector behaviour on proxies,
  not protection in real attacks.
- Walks in the notebook are simulated (screams mixed into everyday audio at set loudness levels).
- The calibrated budget only holds for audio that resembles the calibration audio; the DESED test checks how well it
  transfers.
- With no mobile signal at all, no alert can be sent. iPhones cannot send SMS without the user tapping Send.
