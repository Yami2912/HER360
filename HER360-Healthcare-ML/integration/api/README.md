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

## Ultrasound model files
The training notebook (`notebooks/pcos_ultrasound/`) writes `deploy/pcos_us_model.pt` and `deploy/pcos_us_config.json`.
Put them in `models/pcos_ultrasound/deploy/` or set `HER360_US_MODEL_DIR`. If the model file is over GitHub's 100 MB limit,
keep it in Drive and download it when the server starts. Without it, `/pcos/scan` answers `MODEL_NOT_AVAILABLE`
and everything else still works.

## Storage (backend, PostgreSQL)
Save period dates, symptom logs, screen results with dates (for trends). For scans, save the returned result and
`model_version`, not the image, unless the user agrees.
