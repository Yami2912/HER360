# HER360 Healthcare API (Menstrual + PCOS)

FastAPI router for the Healthcare submodules owned by Gayatri: Menstrual, PCOS questionnaire, PCOS ultrasound,
and the three-feature PCOS summary. Every route returns the shared HER360 envelope
(`status`, `data_quality`, `result`, `warnings`, `generated_at`, `version`).

## Add to the team backend
```python
import sys; sys.path.insert(0, "<repo>/integration/api")
from healthcare_api import router
app.include_router(router)          # all routes under /healthcare
```
Needs: `fastapi`, `pydantic>=2`, `python-multipart`, `numpy`, `scipy`, `opencv-python-headless`, `pillow`, `torch` (CPU is enough).

## Try it alone
```
cd integration/api
uvicorn healthcare_app:app --reload
```
Open http://127.0.0.1:8000/docs to call every route from the browser.

## Routes
| Method | Route | Input | Returns |
|---|---|---|---|
| GET | `/healthcare/health` | – | which models are loaded |
| POST | `/healthcare/menstrual/analyse` | period start dates, age, optional symptom days | next-period window, regularity, guidance, Coordinator format |
| POST | `/healthcare/pcos/screen` | age + 5 yes/no answers | risk band + reasons, management plan |
| POST | `/healthcare/pcos/next-question` | answers so far | next question to ask, or the settled band |
| POST | `/healthcare/pcos/track` | past screens | band change, new symptoms, alerts (diagnosed / tracking mode) |
| POST | `/healthcare/pcos/scan` | ultrasound image (multipart) + age, age at first period | likely / unlikely PCOS ovarian pattern, never a probability |
| POST | `/healthcare/pcos/summary` | period dates + answers + scan result | 2023 guideline three-feature summary to take to a doctor |
| POST | `/healthcare/pcos/report-explain` | numbers from a radiologist's report (follicles per ovary, per section, volume, scan route) | PCOM met / not met / not assessed, with the guideline threshold used (rec 1.4.4-1.4.7) |
| POST | `/healthcare/pcos/lifestyle` | age, diagnosed, goal, symptoms, diet preference, optional weekly averages | rule-based exercise, diet, symptom and wellbeing items, each with its guideline source |
| POST | `/healthcare/pcos/lifestyle-trends` | daily lifestyle log | weekly values, trend per measure (improving / stable / worse), activity-target streak |
| GET | `/healthcare/gynae/nearby` | `lat`+`lon` or `place`, `radius_km` | gynaecology clinics from OpenStreetMap, nearest first, with Google Maps links; a Maps link if offline |

### Saved-user routes (`healthcare_user_api.py`, prefix `/healthcare/users`)
The same features, with the data saved in a database, so the app sends only new entries.

| Method | Route | What it does |
|---|---|---|
| POST / GET | `` (list) , `/{uid}` | create a profile (name, age, age at first period, goal, diet) / read it with counts |
| PATCH / DELETE | `/{uid}` | edit / delete a profile and all its data |
| POST | `/{uid}/diagnosed` | switch on diagnosed mode |
| POST, DELETE | `/{uid}/periods`, `/{uid}/periods/{date}` | add period start dates / remove one |
| POST | `/{uid}/symptoms` | save one day of symptoms (flow, pain, sleep, exercise) |
| GET | `/{uid}/menstrual` | cycle prediction, symptom summary, guidance, cycle-length history |
| POST, GET | `/{uid}/pcos/screen`, `/{uid}/pcos/history` | screen (cycle pattern taken from the log) / past screens and trend |
| POST | `/{uid}/pcos/scan` | ultrasound image check; saves the result only, never the image |
| POST | `/{uid}/pcos/report` | report explainer; saved as the latest ultrasound evidence |
| GET | `/{uid}/pcos/summary` | three-feature summary (report preferred over image when both exist) |
| POST, GET | `/{uid}/lifestyle`, `/{uid}/lifestyle/log` | save a day of the diagnosed-mode log / read it |
| GET | `/{uid}/lifestyle/trends`, `/{uid}/lifestyle/recommendations` | trends of the log / personal recommendations |
| POST | `/{uid}/demo-data?weeks=8&irregular=true` | fill a profile with made-up data (demo only) |

`healthcare_app.py` also serves the demo page at `/` (from `integration/demo/`). Run it with `python run_demo.py`.

## Ultrasound model files
The training notebook (`notebooks/pcos_ultrasound/`) writes `deploy/pcos_us_model.pt` and `deploy/pcos_us_config.json`.
Put them in `models/pcos_ultrasound/deploy/` or set `HER360_US_MODEL_DIR`. If the model file is over GitHub's 100 MB limit,
keep it in Drive and download it when the server starts. Without it, `/pcos/scan` answers `MODEL_NOT_AVAILABLE`
and everything else still works.

## Storage
`integration/storage/her360_db.py` (SQLAlchemy Core). Default: SQLite file `her360_demo.db` in the repo folder.
For the team backend, set `HER360_DATABASE_URL=postgresql+psycopg://user:pass@host/db` (and `pip install psycopg[binary]`);
the same code creates the `hc_*` tables. Tables: `hc_users`, `hc_periods`, `hc_symptom_logs`, `hc_pcos_screens`,
`hc_scans`, `hc_lifestyle_logs`.

Save period dates, symptom logs, screen results with dates (for trends). For scans, save the returned result and
`model_version`, not the image, unless the user agrees.
