import pandas as pd, numpy as np
from sklearn.metrics import roc_auc_score
R = "/home/claude/build/HER360-Healthcare-ML/results/pcos_ultrasound/"
def m(y, s, c):
    y = np.asarray(y).astype(int); p = (np.asarray(s) >= np.asarray(c)).astype(int)
    tp = int(((p == 1) & (y == 1)).sum()); fn = int(((p == 0) & (y == 1)).sum()); fp = int(((p == 1) & (y == 0)).sum()); tn = int(((p == 0) & (y == 0)).sum())
    prec = tp / (tp + fp) if tp + fp else np.nan; rec = tp / (tp + fn); spec = tn / (tn + fp)
    return dict(n=len(y), TP=tp, FN=fn, FP=fp, TN=tn, accuracy=(tp + tn) / len(y), precision=prec, recall=rec, specificity=spec,
                f1=2 * prec * rec / (prec + rec) if prec + rec else 0.0, bal_acc=(rec + spec) / 2, auroc=roc_auc_score(y, s))
rows = []
def pooled(f, version, test, exp, by_seed=False):
    d = pd.read_csv(R + f)
    if by_seed:
        for (st, ar), g in d.groupby(["setup", "arch"]):
            per = pd.DataFrame([m(gg.y, gg.score, gg.cutoff) for _, gg in g.groupby("seed")])
            r = dict(version=version, experiment=exp, setup=st, arch=ar, test=test, seeds=len(per))
            for k in per: r[k] = per[k].mean() if k not in ("n",) else per[k].iloc[0]
            for k in ("accuracy", "precision", "recall", "specificity", "f1", "bal_acc", "auroc"): r[k + "_sd"] = per[k].std()
            rows.append(r)
    else:
        for (st, ar), g in d.groupby(["setup", "arch"]):
            rows.append(dict(version=version, experiment=exp, setup=st, arch=ar, test=test, seeds=1, **m(g.y, g.score, g.cutoff)))
pooled("v3.1_2026-12-13/borna_scores_v3.csv", "v3/v3.1", "Borna, 5-part cross-fitted (same hospital in training for C/C2)", "multi-source + balancing")
pooled("v3.2_2026-12-13/unseen_scores_v3_2.csv", "v3.2", "Borna, unseen hospital", "unseen hospital", by_seed=True)
pooled("v3.2_2026-12-13/copies_scores_v3_2.csv", "v3.2", "Borna, 5-part cross-fitted", "more copies (C3)")
pooled("v3.3_2026-12-13/gan_unseen_scores_v3_3.csv", "v3.3", "Borna, unseen hospital", "GAN (collapsed)", by_seed=True)
pooled("v3.3_2026-12-13/gan_app_scores_v3_3.csv", "v3.3", "Borna, 5-part cross-fitted", "GAN (collapsed)")
pooled("v3.3.1A_2026-12-13/gan_unseen_scores_v3_3_1A.csv", "v3.3.1A", "Borna, unseen hospital", "GAN fixed", by_seed=True)
pooled("v3.3.1B_2026-12-14/gan_hospital_scores_v3_3_1B.csv", "v3.3.1B", "Borna, 2-part cross-fitted", "GAN saw half the hospital")
# v2: from summary metrics (counts reconstructed from sensitivity/specificity)
v2 = pd.read_csv(R + "v2_2026-12-12/results.csv")
for _, r in v2[v2.n > 0].iterrows():
    npos = int(r.n_pcos); nneg = int(r.n - npos); tp = round(r.sensitivity * npos); tn = round(r.specificity * nneg); fn, fp = npos - tp, nneg - tn
    prec = tp / (tp + fp) if tp + fp else np.nan; rec = tp / npos
    rows.append(dict(version="v2", experiment=f"{r.train_source} {r.setting} split", setup=f"{r.train_source}/{r.setting}", arch=r.arch, test=r.test, seeds=1, n=int(r.n),
                     TP=tp, FN=fn, FP=fp, TN=tn, accuracy=(tp + tn) / r.n, precision=prec, recall=rec, specificity=tn / nneg,
                     f1=2 * prec * rec / (prec + rec) if prec + rec else 0.0, bal_acc=(rec + tn / nneg) / 2, auroc=r.auroc))
cal = pd.read_csv(R + "v2_2026-12-12/threshold_calibration_borna_v2.csv")
for _, r in cal.iterrows():
    if pd.isna(r.seed42_tp): continue
    tp, fn, fp, tn = int(r.seed42_tp), int(r.seed42_fn), int(r.seed42_fp), int(r.seed42_tn); n = tp + fn + fp + tn
    prec = tp / (tp + fp) if tp + fp else np.nan; rec = tp / (tp + fn)
    rows.append(dict(version="v2 calibration", experiment="threshold calibration", setup=r.rule, arch="vit_small_patch16_224", test="Borna (seed 42)", seeds=1, n=n,
                     TP=tp, FN=fn, FP=fp, TN=tn, accuracy=(tp + tn) / n, precision=prec, recall=rec, specificity=tn / (tn + fp),
                     f1=2 * prec * rec / (prec + rec), bal_acc=(rec + tn / (tn + fp)) / 2, auroc=np.nan))
out = pd.DataFrame(rows); out.to_csv("/tmp/metrics/all_metrics.csv", index=False)
# sanity: v3.1 C2 vit vs stored results
chk = pd.read_csv(R + "v3.1_2026-12-13/results_v3.csv"); c = chk[(chk.setup == "C2") & (chk.arch.str.startswith("vit"))].iloc[0]
o = out[(out.version == "v3/v3.1") & (out.setup == "C2") & (out.arch.str.startswith("vit"))].iloc[0]
print("check C2 ViT stored tp/fn/fp/tn", c.tp, c.fn, c.fp, c.tn, "auroc", round(c.auroc, 3), "| recomputed", o.TP, o.FN, o.FP, o.TN, round(o.auroc, 3))
pd.set_option("display.width", 250); pd.set_option("display.max_rows", 200)
print(out[["version", "setup", "arch", "test", "n", "TP", "FN", "FP", "TN", "accuracy", "precision", "recall", "specificity", "f1", "bal_acc", "auroc"]].round(3).to_string())
