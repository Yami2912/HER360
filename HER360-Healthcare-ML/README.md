# HER360-Healthcare-ML

Shared folder for the HER360 Healthcare module. Each submodule has its own folders under `models/`, `integration/`,
`notebooks/`, `preprocessing/` and `tests/`, plus `fertility/` and `mental_health/`.

## Menstrual + PCOS submodules (Gayatri Parelkar)
**Screening aid only, not for diagnosis.**

| Start here | For |
|---|---|
| `INTEGRATION.md` | team backend / app integration: routes, response format, user ids, database, model file, checklist |
| `RUN_DEMO.md` | running the demo and the tests on a laptop |
| `integration/api/README.md` | full route list |
| `results/pcos_ultrasound/README.md` | every ultrasound experiment and its results |
| `docs/` | research summary, report content and slide content for the Menstrual and PCOS submodules |

Menstrual + PCOS code: `models/menstrual`, `models/pcos`, `models/pcos_ultrasound`, `integration/api`, `integration/storage`,
`integration/services`, `integration/demo`, `integration/menstrual`, `integration/pcos`, `preprocessing/menstrual`,
`notebooks/menstrual`, `notebooks/pcos`, `notebooks/pcos_ultrasound`, `tests/menstrual`, `tests/pcos`, `tests/pcos_ultrasound`,
`tests/api`, `tests/new_features`.

Not in git: `pcos_us_model.pt` (87 MB, Drive; see `INTEGRATION.md` §3), GAN generators, local databases, Kaggle tokens.
