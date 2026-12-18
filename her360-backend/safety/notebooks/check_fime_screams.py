# HER360 Safety: does the Fime dataset's "Women" class actually contain screams?
# Paste this whole file into ONE cell of a new Kaggle notebook (Internet ON, the her360-safety-data dataset added
# as input) and run it. About 3-5 minutes on CPU. Results go to /kaggle/working/scream_check (Output tab).
#
# Three checks:
#  1. LISTEN: 20 random clips per class copied to listen/ so you can play them yourself (the real test).
#  2. LOOK: spectrograms of 12 random Women clips and 12 Normal clips (screams show bright, high, wavy lines).
#  3. ASK AN INDEPENDENT MODEL: YAMNet (trained on AudioSet, millions of real YouTube clips, never on Fime) lists
#     what it hears in each clip. If "Music" or "Speech" wins for most Women clips, the class is not mostly screams.
#  4. LOUDNESS: how loud each class is, and how many clips are clipped (peaks at the maximum), which explains the
#     loudness shortcut the v1 CNN learned.
import os, glob, random, shutil, csv, json
import numpy as np, pandas as pd

OUT = "/kaggle/working/scream_check" if os.path.isdir("/kaggle/working") else os.path.abspath("scream_check")
ROOT = "/kaggle/input" if os.path.isdir("/kaggle/input") else os.environ.get("FIME_ROOT", ".")
N_YAMNET = 300                      # clips per class that YAMNet labels
random.seed(0); np.random.seed(0)
os.makedirs(OUT, exist_ok=True)

try:
    import librosa
except ImportError:
    os.system("pip -q install librosa"); import librosa
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt

# ---- find the clips: the class is the nearest Women/Child/Normal folder, the split the nearest train/test folder
rows = []
for p in glob.glob(os.path.join(ROOT, "**", "*.wav"), recursive=True):
    parts = [x.lower() for x in p.split(os.sep)[:-1]]
    lab = next((x for x in reversed(parts) if x in ("women", "child", "normal")), None)
    spl = next((x for x in reversed(parts) if x in ("train", "test")), None)
    if lab and spl:
        rows.append({"path": p, "label": lab, "split": spl})
df = pd.DataFrame(rows)
assert len(df), f"No Fime clips found under {ROOT}: add the dataset as an input."
print(df.groupby(["split", "label"]).size().unstack())

RAW_PEAKS = []
def load(p):
    try:
        y, _ = librosa.load(p, sr=16000, mono=True)
        if not len(y): return None
        raw_peak = float(np.max(np.abs(y)))
        if raw_peak > 1.5:                      # integer-scale float WAV: bring back to +-1 (see fix_scale)
            y = y / 32768.0 if raw_peak <= 40000 else y / raw_peak
        RAW_PEAKS.append(raw_peak)
        return y
    except Exception:
        return None

# ---- 1. LISTEN
for lab, g in df.groupby("label"):
    d = os.path.join(OUT, "listen", lab); os.makedirs(d, exist_ok=True)
    for p in g.sample(min(20, len(g)), random_state=0).path:
        shutil.copy(p, os.path.join(d, os.path.basename(p)))

# ---- 4. LOUDNESS (also gives the clips for 2 and 3)
samp = pd.concat([g.sample(min(N_YAMNET, len(g)), random_state=1) for _, g in df.groupby("label")])
audio, keep = [], []
for i, p in enumerate(samp.path):
    y = load(p)
    if y is not None:
        audio.append(y); keep.append(i)
samp = samp.iloc[keep].reset_index(drop=True)
samp["rms"] = [float(np.sqrt(np.mean(y ** 2))) for y in audio]
samp["peak"] = [float(np.max(np.abs(y))) for y in audio]
samp["clipped"] = samp.peak >= 0.99
loud = samp.groupby("label").agg(median_rms=("rms", "median"), clipped_share=("clipped", "mean")).round(3)
print("\nLoudness by class (RMS 0.05 is a normal recording level; 0.3+ is very loud):\n", loud)

# ---- 2. LOOK
fig, axes = plt.subplots(4, 6, figsize=(18, 9))
for r, lab in enumerate(["women", "women", "normal", "normal"]):
    idx = samp.index[samp.label == lab].tolist()
    pick = idx[(r % 2) * 6:(r % 2) * 6 + 6]
    for c, i in enumerate(pick):
        S = librosa.power_to_db(librosa.feature.melspectrogram(y=audio[i], sr=16000, n_mels=64), ref=np.max)
        axes[r, c].imshow(S, origin="lower", aspect="auto", cmap="magma")
        axes[r, c].set_title(f"{lab}: {os.path.basename(samp.path[i])}", fontsize=8); axes[r, c].axis("off")
fig.suptitle("Top two rows: Women (danger) clips. Bottom two rows: Normal clips. Screams = bright, high, wavy lines.")
fig.tight_layout(); fig.savefig(os.path.join(OUT, "spectrograms.png"), dpi=110)

# ---- 3. ASK YAMNET
summary = {"loudness_after_rescaling": loud.reset_index().to_dict("records"),
           "raw_peak_median": float(np.median(RAW_PEAKS)), "raw_files_out_of_range_pct": round(100 * float(np.mean(np.array(RAW_PEAKS) > 1.5)), 1)}
print(f"Raw files: median peak {np.median(RAW_PEAKS):.0f} (normal audio peaks at 1.0 or less); "
      f"{summary['raw_files_out_of_range_pct']}% out of range, rescaled before the checks below.")
import soundfile as sf
summary["wav_subtype_example"] = sf.info(df.path.iloc[0]).subtype
try:
    import tensorflow as tf, tensorflow_hub as hub
except ImportError:
    os.system("pip -q install tensorflow_hub"); import tensorflow as tf, tensorflow_hub as hub
try:
    yam = hub.load("https://tfhub.dev/google/yamnet/1")
    names = [r["display_name"] for r in csv.DictReader(open(yam.class_map_path().numpy().decode()))]
    SCREAMY = {"Screaming", "Yell", "Shout", "Children shouting", "Crying, sobbing", "Wail, moan", "Whimper",
               "Baby cry, infant cry", "Battle cry"}
    top1, top3, screamy = [], [], []
    for y in audio:
        sc = yam(tf.constant(y.astype(np.float32)))[0].numpy().mean(axis=0)
        order = np.argsort(sc)[::-1]
        top1.append(names[order[0]])
        top3.append(", ".join(f"{names[j]} {sc[j]:.2f}" for j in order[:3]))
        screamy.append(any(names[j] in SCREAMY for j in order[:5]))
    samp["yamnet_top1"], samp["yamnet_top3"], samp["screamy_in_top5"] = top1, top3, screamy
    samp.drop(columns=["path"]).assign(file=samp.path.map(os.path.basename)).to_csv(
        os.path.join(OUT, "yamnet_labels.csv"), index=False)
    for lab, g in samp.groupby("label"):
        common = g.yamnet_top1.value_counts().head(6)
        print(f"\n{lab}: scream-like sound in YAMNet's top 5 for {100 * g.screamy_in_top5.mean():.0f}% of clips;"
              f" most common top label:\n{common.to_string()}")
        summary[lab] = {"screamy_in_top5_pct": round(100 * g.screamy_in_top5.mean(), 1),
                        "top1_counts": common.to_dict()}
except Exception as e:
    print("YAMNet step skipped (turn Internet ON):", repr(e)[:200])

json.dump(summary, open(os.path.join(OUT, "summary.json"), "w"), indent=2)
print("\nSaved to", OUT, ": listen/, spectrograms.png, yamnet_labels.csv, summary.json")
