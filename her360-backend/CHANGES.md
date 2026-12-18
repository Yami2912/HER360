# What was changed for integration (17 Dec 2026)

## Inside the teammates' modules (bug fixes only, nothing about what the modules do)
Finance code = the `finance_backend` folder Palak pushed on 17 Dec, 20:55 (branch `feature/finance-backend-update`),
plus her `finance_coordinator_adapter.py` and its test from the `finance` folder (they are not in `finance_backend`).

| Module | File | Change | Why |
|---|---|---|---|
| Finance | `finance_coordinator_adapter.py` (2 lines) | `flags & blocking_flags` → `set(flags) & blocking_flags` (same for `review_flags`) | `flags` is a list; list & set crashed on every call, so Finance could never send a Coordinator result. Its own test now passes (76/76). |
| Healthcare, Career | none | – | – |

(The broken "resolve document flag" route I had fixed in the old `finance` folder was removed by Palak in
`finance_backend`, so it is no longer offered through the gateway either.)

## Found but NOT changed (for the owners to decide)
| Module | What | How the gateway handles it meanwhile |
|---|---|---|
| Career | `from_healthcare()` returns `stress_level: "normal"`, but Career's own `CrossModuleContext` accepts only low / moderate / high | gateway passes "normal" on as "low" (cross_module.py, TRANSLATION 1) |
| Career | `requirements.txt` lacks packages `services.py` imports (faster-whisper, mediapipe, librosa, av) | listed in `requirements-career.txt` |
| Career | suggestion links `/finance/maternity-planner`, `/healthcare/wellness-checkin` do not exist | left as they are; the app should not open them as links yet |
| Career, Finance | no accounts: Career's `user_id` is a number from the request, Finance uses profile numbers; anyone could read anyone's data | gateway fills in the logged-in user's own ids; others' records give 404 (links.py) |
| Finance | `finance_backend` has no copy of `finance_coordinator_adapter.py`; it was taken from `finance` | – |
| Finance | no "edit profile" route; documents saved to a fixed `C:\Dev\her360_uploads` folder | saving again creates a new profile that becomes the user's; uploads go to `her360-backend/finance_uploads` |
| Finance → Career | Finance gives a budget band, Career wants rupees; Finance gives no runway | band → its upper limit in rupees (TRANSLATION 2); runway left empty |
| Fertility / Mental Health | see INTEGRATION_HEALTHCARE_details.md §2 (ovulation v1/v2, ultrasound data, USR_001 default, in-memory loss/postpartum state) | see that file |

## New (all in gateway/, services/, tools/, run_backend.py)
- one account for every module (`her360_users`), Finance profile / Career number per account (`her360_links`)
- Finance and Career started as their own servers by `run_backend.py`; the gateway forwards `/finance` and `/career`
- Healthcare → Career, Finance → Career, Career → Finance signals, each through the owners' own adapter functions
- `/integrated/me/all-modules`: every module's Coordinator result in one call
- 9 new tests (23 in total), smoke test extended to 25 checks

## 17 Dec (night): Mental Health psychiatrist finder connected, trends privacy fix

**New file `gateway/mental_health_bridge.py`** (Yami's files unchanged)
- `GET /mental-health/me/psychiatrists/nearby?lat=..&lng=..` or `?place=..` (login required).
- Calls `PsychiatristLocatorService` from `healthcare/mental_health/psychiatrist_locator.py`, which had no route before.
- Typed place + no `GOOGLE_MAPS_API_KEY`: the place is turned into coordinates with the PCOS gynae finder's geocoder
  (OpenStreetMap), because her service needs coordinates for its OpenStreetMap search.
- Map service down: answers `status: service_unavailable` instead of crashing.
- Every answer adds a Google Maps backup link and the India helplines from her `INDIA_SUPPORT_RESOURCES`
  (Tele-MANAS 14416, KIRAN 1800-599-0019, emergency 112).

**Privacy fix in `gateway/main.py`**
- `GET /mental-health/trends/{user_id}` returned ANY user's mood trends to any logged-in user.
  The gateway now refuses it unless `{user_id}` is the logged-in user (403). Her route is unchanged.
- To check with Yami: partner routes take invitation/task/job ids; whether they check the owner is not yet audited.

**Tests** `gateway/tests/test_mental_health_bridge.py`: 7 tests, map services stubbed (no network).
Gateway tests now: SQLite 21 passed + 9 skipped; PostgreSQL 30 passed.

## 18 Dec: Safety module integrated (feature/safety @ 0ebe938)

**`safety/`** = the `feature/safety` branch's `safety` folder, **unchanged**. Its own tests: 72 passed.

**New `gateway/safety_bridge.py`**
- Safety's router (`/safety/...`) runs inside the gateway (it is FastAPI, like Healthcare).
- Trusted contacts are stored in PostgreSQL (`her360_safety_contacts`) instead of the module's in-memory dict, so they
  survive a restart. Done by giving the module a database-backed `CONTACTS`; no Safety file changed.
- Safety's Coordinator result added to `/integrated/me/all-modules` (its own adapter: coarse fields only).

**Identity rules in `gateway/main.py`**
- `/safety/...` needs login, EXCEPT `/safety/health`, `/safety/helplines`, `/safety/help/...`, `/safety/f4/...`
  (someone in trouble must reach help without an account; these store nothing).
- `/safety/contacts/{id}`, `/safety/context/{id}`: only your own id (403 otherwise).
- `user_id` in the body of `/safety/walk/start` and `/safety/sos` must be yours (403 otherwise).
- `/safety/walk/{walk_id}/...` (status, audio, location, cancel, check-in, arrived, SOS): another user's walk answers
  exactly like a walk that does not exist (WALK_NOT_FOUND), so walk ids cannot be probed.

**Found, not changed (for the Safety owner)**
- Walks are still in memory: an active walk is lost if the backend restarts. Persisting walks is the next step.
- Sound detection needs the notebook's export files in `safety/models/` (`alarm_config.json`, `model_mfcc_lr.joblib`);
  without them walks run with AUDIO_OFF (arrival, PIN and check-in safeguards still work).
- `requirements-safety.txt`: librosa, soundfile (only for sound detection).

**Tests**: `gateway/tests/test_safety_bridge.py` (8). Gateway: SQLite 29 passed + 9 skipped; PostgreSQL 38 passed.
Smoke test: 5 Safety checks added; live run ALL PASSED.

## 18 Dec: `tools/feature_test.py`
Live test of the features the smoke test skips: PCOS report explainer, lifestyle, summary, ultrasound scan (--scan),
gynae finder; psychiatrist finder; partner sharing with two users (+ a stranger who must see nothing); Finance document
upload (--doc), ownership, readiness; Career skills, recommendations, roadmaps (+ ownership), bookmarks, interview video
(--video); Safety walk with PIN, location, sound detector (--audio), Image-Abuse Shield. Sandbox run: 30 passed, 0 failed,
2 skipped (map services blocked in the sandbox; Career video needs the real Career service).

## 18 Dec (afternoon): Safety updated to feature/safety @ 3a3c5a8
`safety/` replaced with the new push (live demo, street evaluation, silent safeguards, v3 two-stage scorer), unchanged.
Its own tests: 83 passed.

Gateway rules for the new routes (`gateway/main.py`, `gateway/safety_bridge.py`):
- `/safety/personal/{user_id}/...` (her background and scream calibration): own id only (403).
- `/safety/live/score`: the `user_id` form field must be yours (403).
- `/safety/walk/{id}/speech`: covered by the walk ownership rule (another user's walk = WALK_NOT_FOUND).
- `/safety/demo`: open, served by the gateway with a HER360 login box added; the page then sends the token on every
  call and its user id field is filled with the logged-in user (read-only). Safety's demo file is unchanged.
- `/safety/demo/outbox`: lists alert messages for ALL users (the messages carry no user id), so it is off unless
  `HER360_DEMO=1` is set (see .env.example), and it needs login.

Still to do (Safety owner): model files in `safety/models/` (not in git); walks still in memory.
Tests: gateway SQLite 34 passed + 9 skipped, PostgreSQL 43 passed; smoke test ALL PASSED; feature test 30 passed.

## 18 Dec: demo pages for the review (`gateway/demo_pages.py`)
One login for all pages at http://127.0.0.1:8000/demo (rough demo screens; the app comes later):
- `/demo` hub with "every module in one call"; `/demo/healthcare` = the Healthcare team's demo page (file unchanged)
  with the login added; `/demo/wellbeing` (Fertility + Mental Health); `/demo/finance`; `/demo/career`;
  `/demo/safety` -> `/safety/demo`.
- Sample scans for the Healthcare page served at `/demo/samples` (PCOSGen held-out test images, CC BY 4.0).
- `GET /healthcare/users` now lists only your own profile (it was refused, which broke the Healthcare page's picker).
Checked by clicking through every page in a headless browser. Tests: SQLite 36 passed + 9 skipped; PostgreSQL 45 passed.

## 18 Dec: one wine theme, Google Maps finders
- All demo pages use one HER360 wine colour (#7a1f3d). The Healthcare page's colours changed in its file; the Safety
  page's file is unchanged (the gateway adds the colours and a "back to all modules" bar when serving it).
- Gynaecologist finder v2 (`healthcare/integration/services/gynae_finder.py`): no OpenStreetMap. It returns a Google
  Maps search to show on screen (`embed_url`) and an "Open in Google Maps" link; the backend makes no network call.
  Old OSM version kept out of the repo. Tests rewritten (4).
- Psychiatrist finder: the answer also has `map_embed_url` (Google Maps); Yami's service and its list are unchanged.
  The OSM geocoder it needs for a typed place without a Google key now lives in `gateway/mental_health_bridge.py`.
Tests: Healthcare 306, Safety 83, gateway SQLite 36 + 9 skipped, PostgreSQL 45; smoke ALL PASSED.

## 18 Dec: every user feature on the demo pages
- New page `/demo/safety-help`: helplines, trusted contacts, one-tap SOS (with the demo outbox), "what to do and where to
  report" (F5), image-abuse help (Bhoomika's F4: triage, StopNCII check, takedown timelines, evidence list, takedown-notice
  draft with copy button), and the safety context other modules see. The Walk With Me page links to it.
- Fertility + Mental Health: partner sharing (demo partner account, invite and accept, per-category sharing switches,
  cycle update showing what the partner actually sees, shared task with partner OK, reminder), daily check-in, mood
  trend, and feedback on the support plan.
- Finance: all schemes and portals. Career: skill chips, saved career profile (loads on open), roadmap steps with
  progress ticks and delete, bookmarks for rights citations. Hub: Coordinator payload.
Checked by clicking through every section in a headless browser (no JS errors). Gateway tests: SQLite 36 + 9 skipped,
PostgreSQL 45; smoke ALL PASSED.

## 18 Dec (evening): demo presentation
- Home page shows the four modules (Healthcare, Finance, Career, Safety) and the API docs; the Coordinator views were
  removed from the page (the routes are unchanged). One menu on every page, with Healthcare and Safety sub-pages.
- Clearer results, same data: Finance shows "likely eligible", "check these details" (what matched, what is still to
  check) and portals as cards; readiness as numbered steps with total time and cost; readable form options. Career
  shows each role as a card with match bar, skills, tools and a fold-out roadmap. Codes such as `action_required`
  are shown as "Action required"; the JSON is still there under "Technical details".
- Healthcare page (integrated): the extra-profile, profile picker and delete controls are hidden, because one HER360
  account has one Healthcare profile. Safety page uses the same menu.
- README_BACKEND.md: Safety packages, model files from the shared drive, `/demo`, current test counts.
No route, rule or model changed. Tests: gateway SQLite 36 + 9 skipped, PostgreSQL 45; smoke ALL PASSED; every demo
page clicked through with no JS errors.

## 18 Dec (night): Safety signal reaches Career; ultrasound app model moves to VGG16
- Safety -> Career: after a recent SOS or alert (Safety's `support_mode`, kept 7 days), Career lightens the roadmap the
  same way it does for recovery (`recovery_mode` = true). Read through Safety's own adapter (`to_career_inputs`); only
  yes/no reaches Career, never what happened, where or when. `gateway/cross_module.py`; test
  `test_safety_support_mode_reaches_career_without_details`.
- Ultrasound: the app model is now chosen by the unseen-hospital test. Fine-tuned VGG16 (v6 R1) 0.864 ± 0.006 vs
  ViT-small 0.786 ± 0.062 on Borna when Borna is never used in training. New notebook
  `healthcare/notebooks/pcos_ultrasound/HER360_PCOS_Ultrasound_v7_VGG16_AppModel.ipynb` trains it on PCOSGen + all Borna
  and writes `pcos_us_model.pt` + `pcos_us_config.json`. Until those two files are copied into
  `healthcare/models/pcos_ultrasound/deploy/`, the server keeps serving v3.1 (ViT-small). No route changed.
- `us_service.py`: the reliability text now shows the result on a never-seen hospital first, then the cross-fitted one
  (`describe_reliability`, with a test). Works with both the old and the new config.
Tests: gateway SQLite 36 + 10 skipped, PostgreSQL 46; Healthcare 288 (tests/).

## 19 Dec: VGG16 app model installed
- Notebook v7 ran on Kaggle (15 min). App setting, Borna 5-part cross-fitted: AUROC 0.938 (0.886–0.981), sensitivity
  1.00, specificity 0.76, balanced accuracy 0.88 (seed 11; 2-seed mean 0.936). Final model: 284 training scans,
  cut-off 0.3231, PCOSGen internal test AUROC 0.940. SHA-256 140704ad…3a3230.
- `pcos_us_config.json` (git) replaced by the v7 config; `pcos_us_model.pt` (Drive) must be replaced too: the config's
  cut-off belongs to the VGG16 model, so the old ViT file must not be used with the new config.
- Reliability text reads "AUROC 0.864, catching 67% of PCOS scans and correctly clearing 82% of normal scans".
- All 8 demo sample scans agree with their expert labels. Tests: Healthcare 307; smoke and feature tests pass.
