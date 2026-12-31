# HER360 Healthcare module: integration handover (Menstrual + PCOS)

Owner: Gayatri Parelkar · Branch: `feature/healthcare` · Handover version: **v1.0 (17 Dec 2026)**

This file is the contract between the Healthcare module and the team backend / Flutter app.
Routes and response formats in v1.0 are **frozen**. If the ultrasound model is improved later, only the model file
and its config change (see "Updating the ultrasound model"); no route or field changes.

---

## 1. What is in the module

| Feature | Route (prefix `/healthcare`) | Model / method | Version string |
|---|---|---|---|
| Next-period range, FIGO regularity, guidance | `POST /menstrual/analyse` | recency-weighted average + calibrated 90% range | `menstrual_recency_v2_window12` |
| PCOS 6-question screen (+ management plan) | `POST /pcos/screen` | logistic regression, band only | `pcos_lr_6q_v2` |
| Adaptive question order | `POST /pcos/next-question` | early stopping, same band guaranteed | — |
| Repeated screens over time | `POST /pcos/track` | rules | — |
| Ultrasound image | `POST /pcos/scan` (multipart) | fine-tuned VGG16 (last block), TorchScript (v7) | `pcos_us_multisource_vgg16_lastblock_v7` |
| Radiologist report values | `POST /pcos/report-explain` | 2023 guideline thresholds | — |
| Three-feature guideline summary | `POST /pcos/summary` | 2-of-3 rule with adolescent rules | — |
| Lifestyle advice / log trends | `POST /pcos/lifestyle`, `POST /pcos/lifestyle-trends` | rules with citations | — |
| Gynaecologists nearby | `GET /gynae/nearby` | OpenStreetMap | — |
| Health check | `GET /health` | — | — |

Two ways to use it (pick one per feature, both use the same services):
- **Stateless routes** (table above): the team backend stores the data and sends the full history each call.
- **Saved-user routes** under `/healthcare/users/...`: the module stores the data in its own `hc_*` tables
  (full list in `integration/api/README.md`). **Recommended for integration**, because the app then sends only new entries.

## 2. Add it to the team backend (FastAPI)

```python
import sys
sys.path.insert(0, "<repo>/HER360-Healthcare-ML/integration/api")
from healthcare_api import router as healthcare_router
from healthcare_user_api import router as healthcare_user_router
app.include_router(healthcare_router)        # /healthcare/...
app.include_router(healthcare_user_router)   # /healthcare/users/...
```

Install: `pip install -r HER360-Healthcare-ML/requirements-demo.txt` (CPU torch is enough;
`pip install "torch<2.16" --index-url https://download.pytorch.org/whl/cpu` for the small build).

### Environment variables

| Variable | Default | Set in the team backend to |
|---|---|---|
| `HER360_DATABASE_URL` | SQLite file `her360_demo.db` in the repo | `postgresql+psycopg://user:password@host:5432/her360` (`pip install psycopg[binary]`); tables `hc_*` are created if missing |
| `HER360_US_MODEL_DIR` | `models/pcos_ultrasound/deploy/` | folder holding `pcos_us_model.pt` + `pcos_us_config.json` |

Never put the database password in code or git: use the server's environment or a `.env` file that is gitignored.

### User ids (no mapping table needed)
Create the Healthcare profile with **the team's own user id**:
```
POST /healthcare/users   {"id": "<team user id>", "age": 24, "age_at_first_period": 12}
```
`id` may contain letters, digits and `_ . : -` (max 40). A second create with the same id returns **409**.
If `id` is left out, the module makes one (`u_xxxxxxxxxx`).

## 3. The ultrasound model file (not in git)

`pcos_us_model.pt` is 87 MB, so it is kept out of git (`.gitignore`) and shared through Drive.

| File | Size | SHA-256 |
|---|---|---|
| `pcos_us_model.pt` (v7, app model, VGG16) | 58,936,905 bytes | `140704ad0dc5b850a7804f9a8e33f67b5d85e98158346caa5df8cb57c13a3230` |

Place it in `models/pcos_ultrasound/deploy/` (next to `pcos_us_config.json`, which is in git) or point
`HER360_US_MODEL_DIR` at its folder. Check: `GET /healthcare/health` → `"ultrasound_model_loaded": true`.
Without the file, `/pcos/scan` answers `MODEL_NOT_AVAILABLE` and everything else still works.

Check the file after download (Windows): `certutil -hashfile pcos_us_model.pt SHA256`.

## 4. Response format (every route)

Each feature returns the shared envelope:

```json
{
  "user_id": "team_user_42",
  "feature": "pcos_screening",
  "status": "success",
  "data_quality": "sufficient",
  "result": { "risk_band": "higher", "main_reasons_raising": ["irregular periods", "recent weight gain", "your age"],
              "suggest_doctor": true, "model_version": "pcos_lr_6q_v2" },
  "warnings": [{"code": "SCREENING_ONLY", "message": "This is a screening hint, not a diagnosis."}],
  "generated_at": "2026-12-17T11:30:52+05:30",
  "version": "v1"
}
```

| `status` | Meaning | App should |
|---|---|---|
| `success` | result is valid | show `result` and every `warnings[].message` |
| `insufficient_data` | not enough history or answers (includes the cycle predictor's refusals) | show the warning message, ask for more data; never show an empty result as "normal" |
| `paused` | pregnancy, postpartum, loss or paused | show nothing for this feature; the reason is never returned on purpose |
| `error` | bad input or model missing | show a generic error; log `warnings[].code` |

Routes that combine features return several envelopes plus a **`coordinator`** block for the HER360 Coordinator
(`submodule`, `assessment`, `risk_band`, `confidence_label`, `contributing_factors`, `flags`, `recommendations`,
`limitations`, `source.model_version`, `source.contract_version = "coordinator-draft-0.1"`). Example:
`/menstrual/analyse` → `{cycle, symptoms, guidance, coordinator}`; `/pcos/screen` → `{screen, plan, coordinator}`.

Rules the app must keep:
- PCOS: show the **band** (`low` / `moderate` / `higher`), never a percentage; the module never returns one.
- Menstrual: show the **date range** (`next_start_low` – `next_start_high`), never a single date.
- Show every `warnings[].message` and the "not a diagnosis" wording.
- Guidance items carry `source` and `review_status: needs_clinical_review`: keep the source visible.
- `reproductive_state` (`cycle_tracking`, `active_pregnancy`, `loss_confirmed`, `postpartum`, `unknown`, `paused`)
  must be sent or stored on the profile; it switches features to `paused`.

Full request fields: open `http://127.0.0.1:8000/docs` after starting the module (section 5).

## 5. Check it works (before and after merging)

```
cd HER360-Healthcare-ML
python -m pytest tests/menstrual tests/pcos tests/pcos_ultrasound tests/api tests/new_features -q   # Menstrual + PCOS only
python -m pytest -q                  # whole Healthcare folder (all submodules)
python run_demo.py                   # demo page at http://127.0.0.1:8000, API docs at /docs
```

Integration checklist (team backend):
- [ ] `GET /healthcare/health` returns `ok` and `ultrasound_model_loaded: true`
- [ ] create a user with the team id → add 5 period dates → `GET /healthcare/users/{id}/menstrual` gives a date range
- [ ] `POST /healthcare/users/{id}/pcos/screen` uses the logged cycle pattern (`irregular_cycles_source: "cycle_log"`)
- [ ] upload a scan → `GET /healthcare/users/{id}/pcos/summary` shows the three features
- [ ] set `reproductive_state = active_pregnancy` → menstrual and PCOS routes return `paused`
- [ ] PostgreSQL: same checks with `HER360_DATABASE_URL` set; `hc_*` tables created

## 6. Updating the ultrasound model later

Team decision (18 Dec): the app model is chosen by the **unseen-hospital test** (train on PCOSGen, test on all of Borna),
because new users' scans come from clinics the model has never seen. On that test the fine-tuned VGG16 (v6 recipe R1, last
convolutional block trained) scored 0.864 ± 0.006 over 5 seeds against 0.786 ± 0.062 for ViT-small, so the app model moves
from ViT-small (v3.1) to VGG16. Notebook v7 (`HER360_PCOS_Ultrasound_v7_VGG16_AppModel.ipynb`) trains it on PCOSGen + all of
Borna, measures it in the app setting and writes the two deploy files. Result (19 Dec): Borna 5-part cross-fitted AUROC
0.938 (0.886–0.981), sensitivity 1.00, specificity 0.76 (seed 11; mean of 2 seeds 0.936), above ViT-small (0.932) and
ResNet-50 (0.921) in the same setting. The v7 files are now the app model. To switch models later:
1. Replace `pcos_us_model.pt` (Drive) and `pcos_us_config.json` (git) with the new pair. The config carries the new
   `model_version`, cut-off and preprocessing; the service reads them, so **no code or route changes**.
2. Update the SHA-256 in section 3 and the version in this file.
3. Saved scan results keep the `model_version` they were made with, so old and new results can be told apart.

## 7. Known limits (also in the report)

- Screening aids only, not diagnoses; all guidance needs clinical review before release.
- Cycle model: trained on women aged 21–43 (FedCycleData, not Indian); refuses for irregular cycles by design.
- PCOS questionnaire: one Kerala hospital sample (541 patients), nobody under 20 (ages 16–19 scored as 20).
- Ultrasound, **read first** (v9 notebook): the Borna figures below and in section 6 are partly inflated. All 113 polycystic
  Borna scans come from one machine, but only 10 of the 38 normal ones do. On that machine alone, 12 VGG16 settings scored mean
  AUROC 0.66-0.79 (only 10 normal scans, so uncertain). The app text now says this first (`reliability_caution` in the config).
- Ultrasound: VGG16 app model setting 0.838 mean AUROC on a hospital never seen in training (10 runs, range 0.676-0.915):
  v6 gave 0.864 +/- 0.006 and its repeat in v8 gave 0.812 +/- 0.095, so single runs vary a lot. The setting was picked after
  seeing the v6 results, so the figure is optimistic. In v8, MobileNetV2 scored 0.880 +/- 0.024; the app model is not changed yet. The cut-off may need re-setting for a new hospital. Not used within 8 years of the first period (guideline rule).
