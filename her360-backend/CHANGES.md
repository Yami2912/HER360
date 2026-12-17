# What was changed for integration (17 Dec 2026)

## Inside the teammates' modules (bug fixes only, nothing about what the modules do)
| Module | File | Change | Why |
|---|---|---|---|
| Finance | `finance_coordinator_adapter.py` (2 lines) | `flags & blocking_flags` → `set(flags) & blocking_flags` (and the same for `review_flags`) | `flags` is a list; list & set crashed on every call, so Finance could never send a Coordinator result. Its own test now passes (75/75). |
| Finance | `routes_documents.py` | the "resolve document flag" route moved below the blueprint it belongs to; same URL `/api/documents/<id>/flags/<id>/resolve` | it was attached to a blueprint that was replaced a few lines later (and used `db` before importing it), so the route never existed |
| Healthcare, Career | none | – | – |

## Found but NOT changed (for the owners to decide)
| Module | What | How the gateway handles it meanwhile |
|---|---|---|
| Career | `from_healthcare()` returns `stress_level: "normal"`, but Career's own `CrossModuleContext` accepts only low / moderate / high | gateway passes "normal" on as "low" (cross_module.py, TRANSLATION 1) |
| Career | `requirements.txt` lacks packages `services.py` imports (faster-whisper, mediapipe, librosa, av) | listed in `requirements-career.txt` |
| Career | suggestion links `/finance/maternity-planner`, `/healthcare/wellness-checkin` do not exist | left as they are; the app should not open them as links yet |
| Career, Finance | no accounts: Career's `user_id` is a number from the request, Finance uses profile numbers; anyone could read anyone's data | gateway fills in the logged-in user's own ids; others' records give 404 (links.py) |
| Finance | no "edit profile" route; documents saved to a fixed `C:\Dev\her360_uploads` folder | saving again creates a new profile that becomes the user's; uploads go to `her360-backend/finance_uploads` |
| Finance → Career | Finance gives a budget band, Career wants rupees; Finance gives no runway | band → its upper limit in rupees (TRANSLATION 2); runway left empty |
| Fertility / Mental Health | see INTEGRATION_HEALTHCARE_details.md §2 (ovulation v1/v2, ultrasound data, USR_001 default, in-memory loss/postpartum state) | see that file |

## New (all in gateway/, services/, tools/, run_backend.py)
- one account for every module (`her360_users`), Finance profile / Career number per account (`her360_links`)
- Finance and Career started as their own servers by `run_backend.py`; the gateway forwards `/finance` and `/career`
- Healthcare → Career, Finance → Career, Career → Finance signals, each through the owners' own adapter functions
- `/integrated/me/all-modules`: every module's Coordinator result in one call
- 9 new tests (23 in total), smoke test extended to 25 checks
