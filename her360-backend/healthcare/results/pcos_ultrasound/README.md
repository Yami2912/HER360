# PCOS ultrasound results

Each folder holds the outputs of one notebook run. Notebooks are in `notebooks/pcos_ultrasound/`.

| Folder | Notebook | What it is |
|---|---|---|
| `v2_2026-12-12/` | `HER360_PCOS_Ultrasound_Research.ipynb` (Kaggle run) | Duplicate audit: detector validation, scan groups, usual vs scan-grouped training, 5-fold cross-validation, Borna external test |
| `v3_2026-12-13/` | `HER360_PCOS_Ultrasound_v3_MultiSource.ipynb` | Setups A (v2 settings), B (+ robust training, balanced sampling), C (B + part of Borna in training) |
| `v3.1_2026-12-13/` | `HER360_PCOS_Ultrasound_v3.1_Balanced.ipynb` | As v3, plus B2 and C2 (equal PCOS/normal counts by augmented copies, after the split); trains the app model |

## Datasets
- PCOSGen train and test parts, Zenodo records 14592001 and 14591782 (CC BY 4.0).
- Borna 2025 ovarian ultrasound dataset, https://github.com/HananSaadat/ovarian_ultrasound_dataset (CC BY 4.0), paper https://doi.org/10.3389/fphys.2025.1520898.
- Kaggle PCOS archive (11,784 images, `infected` / `noninfected`): used for the audit only. **Source page and licence still to be recorded.**

## Key numbers
- Duplicate detector (v2): 99.5% of 2,000 known copies found (best simple method 70.3%); 10 of 45,150 Borna pairs matched, checked by eye.
- Original scans: PCOSGen 4,668 files → 586 scans; Kaggle 11,784 files → 323 scans, all also in PCOSGen; Kaggle `noninfected` 5,000 files → 812 distinct pictures (8 sizes) → 4 scans.
- Kaggle model, usual random split: AUROC 0.999 on its own test set, 0.552 on clean PCOSGen scans, 0.779 on Borna.
- Borna threshold calibration (v2 ViT, cross-fitted): balanced accuracy 64% → 72% (`threshold_calibration_borna_v2.csv`).
- App model (v3.1, ViT-small, setup C2): Borna AUROC 0.942 (95% CI 0.892–0.982), sensitivity 95.6%, specificity 84.2%, balanced accuracy 89.9%; PCOSGen internal AUROC 0.932.
  This is a 5-part cross-fitted estimate on **new patients of a hospital whose other scans were used in training**; scans from other clinics may score lower.

## Notes
- `duplicate_groups.csv`, `splits.csv` and `catalog.csv` carry Kaggle notebook paths (`/kaggle/working/...`); the v3 notebooks map them to their own data folder.
- Some v2 figures (`preprocessing_examples.png`, `dedup_largest_group.png`) show images from the Kaggle archive. Check its licence before using them outside the team; the same scans are also in PCOSGen (CC BY 4.0).
- The model file `models/pcos_ultrasound/deploy/pcos_us_model.pt` (about 85 MB) is not in git; get it from the team Drive. Its config, `pcos_us_config.json`, is.

## v3.2 (13 Dec 2026): truly unseen hospital, and more copies
- Part 1: trained on PCOSGen only, tested on all 151 Borna scans (never seen), 3 seeds. Best: ViT-small, AUROC
  0.797 +/- 0.092 (U1). Internal PCOSGen test AUROC 0.94-0.96 for the same models, so the cross-hospital drop is
  about 0.15. Equal copies (U2) and robust augmentation (U3) did not help beyond seed noise. ResNet-50 fell to
  0.42-0.61 on Borna despite 0.82-0.90 internally. Cut-offs set on PCOSGen validation do not carry over (U3 ViT:
  sensitivity 0.37, specificity 0.95).
- Part 2: ViT C2 (copies to the larger class) AUROC 0.939 (0.884-0.981) vs C3 (1,000 per class) 0.918
  (0.842-0.976). No gain from more copies, and 7x slower. App model stays v3.1 C2.

## v3.3 (13 Dec 2026): first GAN, collapsed
- Conditional GAN with DiffAugment on the 171 PCOSGen training scans (20,000 steps, 41 min). **Mode collapse**: every synthetic
  scan of a class is the same image (FID synthetic vs train 364, real held-out vs train 76; pixel variety near 0).
- So the classifier results are not GAN augmentation: ViT unseen-hospital AUROC G0 0.745, G1 0.805 (p = 0.22), G2 0.747;
  app setting C2 0.937 vs C2+GAN 0.917. G0 reproduced v3.2 U2 (0.746).
- Fixed in v3.3.1 (minibatch std, mode-seeking loss, FID/variety monitoring with best checkpoint). Generator weights not kept (24 MB, collapsed).

## v3.3.1A (13 Dec 2026): fixed GAN works; does not help on an unseen hospital
- With minibatch std + mode-seeking loss the GAN no longer collapses: FID synthetic vs train 109 (real vs real 76; v3.3: 364),
  synthetic variety 70/61 vs real 65/60, label fidelity AUROC 0.988, no near-copies (max similarity 0.936 < limit 0.946).
- ViT unseen hospital (Borna, 3 seeds): G0 0.776 +/- 0.025, G1 (+100/class) 0.736 +/- 0.035, G2 (+400/class) 0.737 +/- 0.046
  (G1 lower on all 3 seeds; p = 0.19). PCOSGen internal test: 0.950 -> 0.958 / 0.964.
- Reading: synthetic scans learned from PCOSGen add more PCOSGen, not other hospitals. Same-run G0 varied 0.745-0.776 across
  notebooks, so differences under ~0.05 are noise. Generator (24 MB) in models/pcos_ultrasound/gan/ (gitignored).

## v3.3.1B (14 Dec 2026): GAN that saw half of the hospital, still no gain
- Borna in 2 halves; GAN + ViT trained on PCOSGen train + 3/4 of the other half (56-57 Borna scans), tested on this half.
- GANs healthy: FID 107 / 100 vs real-vs-real 81 / 80; variety at real levels; label fidelity 0.974 / 0.989; no near-copies.
- H0 (no synthetic) AUROC 0.942 (0.892-0.979); H1 (+100/class synthetic) 0.907 (0.823-0.975). Same cut-off counts
  (sensitivity 0.98 vs 0.99, specificity 0.68 both). No gain.
- Also: only ~57 Borna scans in training already give 0.942, the same as C2 with ~90 (0.937-0.942).

## v4 (16 Dec 2026): audit of the figshare "PCOS Dataset" (doi:10.6084/m9.figshare.27682557)
- Page claims 12,680 images; the zip holds 11,784 (infected 6,784 / noninfected 5,000), the same counts as the Kaggle PCOS archive.
- Detector: 11,784 files -> 3,996 distinct images -> 323 scans, all already in PCOSGen; 0 new scans.
- Its 4 'noninfected' scans (5,000 files) ALSO appear in the 'infected' folder: 1,548 'infected' files are copies of them
  (515 / 349 / 253 / 431 per scan). Every 'normal' scan is also labelled PCOS.
- The 323 "infected" scans: PCOSGen experts call 117 PCO visible, 206 abnormal-other, 0 normal.
- No licence given. Clean rerun (16 Dec, figshare only) reproduced these numbers exactly; the first run's "kaggle_ovarian"
  rows (our own notebook output copied by a search bug, now fixed) were discarded. The Kaggle ovarian dataset still needs auditing.

## v4 (16 Dec 2026): audit of Kaggle "Ovarian Ultrasound Image Dataset" (ucimachinelearning)
| Folder | Files | Distinct | Real scans | Already in | New |
|---|---|---|---|---|---|
| healthy | 1,464 | 488 | **1** | PCOSGen (experts: normal / abnormal-other, conflicting) | 0 |
| poly_cyst | 1,422 | 474 | **3** | PCOSGen (PCO visible) | 0 |
| dominant_follicle | 1,296 | 426 | 141 | Borna (all 141 dominant-follicle scans, 9 copies each) | 0 |
| simple_cyst | 1,326 | 440 | 205 | none | 205 |
| complex_cyst | 1,368 | 456 | 205 | none | 205 |
| ALL | 6,876 | 2,284 | 555 | | 410 |
- 0 new PCOS or normal scans. The 410 new scans are ovarian cysts (6 copies each, checked by eye: real, distinct scans),
  not usable for PCOS vs normal. Source and licence not stated; it re-uploads Borna's dominant-follicle scans.

## v5 · Fine-tuning pretrained models (17 Dec 2026) — `v5_finetune_2026-12-17/`
Stage A: VGG16, ResNet-50, EfficientNet-B0, ViT-small × 6 freezing strategies (head only, last 1-2 blocks, gradual unfreezing,
layer-wise learning rates, full), trained on PCOSGen only, Borna = unseen hospital. Head-only was worst for every model (0.50-0.69);
best single runs: EfficientNet-B0 gradual 0.837, ViT-small full 0.82-0.83, VGG16 full 0.807. Two identical runs differed by up to
0.16 for ViT (GPU randomness). Stage B (more copies / 1,000 per class): no consistent gain; D3 overfits (train loss 0.004, val loss rising).
Logs of both runs included. The app model is unchanged (v3.1). v6 (5-seed repeats + app setting) pending.

## v6 · 5-seed repeats + app setting (17 Dec 2026) — `v6_seed_repeats_2026-12-17/`
Part 1 (PCOSGen training, Borna unseen, mean ± SD of 5 seeds): VGG16 last block 0.864 ± 0.006 (best, most stable);
ResNet-50 gradual 0.819 ± 0.039 (winner by the pre-set rule: highest mean validation AUROC, 0.989); ViT-small full 0.786 ± 0.062;
EfficientNet-B0 gradual 0.766 ± 0.058; VGG16 full 0.683 ± 0.116; VGG16 layer-wise D2 0.682 ± 0.202 (its single v5 run of 0.901 was luck).
Earlier best in this setting: 0.776 ± 0.025. Part 2 (app setting, 2 seeds): ViT-small full 0.932 ± 0.028, ResNet-50 gradual 0.921 ± 0.015,
vs the deployed v3.1 model 0.942 → **deployed model kept**. Fine-tuning helps most on a hospital never seen in training.
