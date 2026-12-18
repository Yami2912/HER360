# %% [markdown]
# # HER360 Safety F1: How often would it cry wolf?
# **Measuring and calibrating false alarms of women-in-danger audio detectors**
#
# What this notebook does, in order:
# 1. Loads the public women-in-danger audio dataset (Fime et al. 2024, Mendeley, CC BY 4.0) and two everyday-sound sets
#    (ESC-50 and the 610 DESED clips used by Stampa et al. 2026).
# 2. Checks the Fime train/test split for **leakage** (the same or nearly the same audio on both sides) and builds a
#    leakage-aware split that keeps clips from the same recording together.
# 3. Trains four models, simplest first: MFCC + Logistic Regression, MFCC + Random Forest, a small CNN on log-mel
#    images, and pretrained YAMNet embeddings + Logistic Regression.
# 4. Measures what matters for a real app: **false alarms per hour** on everyday audio the models never saw, with and
#    without a 3-of-4-window vote, and with a threshold **calibrated** to a false-alarm budget.
# 5. Measures how many simulated screams inside everyday audio are still caught at that budget.
# 6. Saves tables, figures and the trained models (for the FastAPI backend): to Google Drive on Colab, to the
#    Output tab on Kaggle.
#
# **Colab:** Runtime → Change runtime type → T4 GPU, put the Fime zip in Drive (see cell 2), then Runtime → Run all.
# **Kaggle:** add the Fime dataset and the code zip as inputs, turn Internet on, then Save Version → Save & Run All.
# Everything else downloads by itself. Expected time: about 30 to 60 minutes (a GPU is not required).

# %% [markdown]
# ## 1. Settings
# Change these only if you need to. `QUICK = True` runs a small version in about 5 minutes, to check everything works.

# %%
import os, sys, json, time, glob, random, shutil, subprocess, zipfile, tarfile, warnings
warnings.filterwarnings("ignore")

IN_COLAB = "google.colab" in sys.modules
IN_KAGGLE = os.path.isdir("/kaggle/input") and not IN_COLAB
QUICK = False                    # set True for a small, fast run (about 5 min) to test the pipeline
QUICK = QUICK or os.environ.get("HER360_QUICK") == "1"
SEED = 42
POSITIVE_CLASSES = ("women",)    # the "danger" class. Add "child" to treat children's screams as danger too.
USE_YAMNET = True                # needs TensorFlow + internet (Colab has both)
BUDGETS = [1.0, 5.0]             # false alarms per hour we calibrate to
VOTE_K, VOTE_N = 3, 4            # alarm only if >= 3 of the last 4 windows (2.5 s) are above threshold
REFRACTORY_S = 10.0              # one alarm per 10 s at most
SNRS_DB = [-5, 0, 5, 10]         # loudness of the simulated scream relative to the background
IMPROVE = True                   # v2: loudness normalisation + silence gate, background-mix augmentation, everyday-sound
                                 # negatives (ESC-50 folds 1-3), spectral-shape features, YAMNet zero-shot "Screaming".
                                 # False = the v1 run (results_F1). v2 writes to results_F1_v2 and trains on the group split only.
DANGERISH = {"crying_baby", "siren", "dog", "glass_breaking"}   # ESC-50 classes kept out of "everyday" audio
N_WALKS = 200 if not QUICK else 40

if IN_COLAB:
    from google.colab import drive
    drive.mount("/content/drive")
    DATA_ROOT = "/content/drive/MyDrive/HER360_safety_data"      # your Drive folder
    WORK = "/content/work"
    OUT_ROOT = DATA_ROOT
elif IN_KAGGLE:
    DATA_ROOT = "/kaggle/input"                                   # read-only: the datasets you added as inputs
    WORK = "/kaggle/temp/her360_work" if os.path.isdir("/kaggle/temp") else "/tmp/her360_work"
    OUT_ROOT = "/kaggle/working"                                  # shows up in the notebook's Output tab
else:
    DATA_ROOT = os.environ.get("HER360_DATA_ROOT", os.path.abspath("data"))
    WORK = os.environ.get("HER360_WORK", os.path.abspath("work"))
    OUT_ROOT = DATA_ROOT
OUT = os.path.join(OUT_ROOT, "results_F1_v2" if IMPROVE else "results_F1")
os.makedirs(WORK, exist_ok=True); os.makedirs(OUT, exist_ok=True)

FIME_ZIP = os.path.join(DATA_ROOT, "fime_danger_audio.zip")     # "Download All" zip from Mendeley, renamed
INDIAN_DIR = os.path.join(DATA_ROOT, "indian_noise")            # optional: your own street/auto/home recordings
if IN_KAGGLE:                                                     # Kaggle puts each input under its own folder
    found = [d for d in glob.glob("/kaggle/input/**/indian_noise", recursive=True) if os.path.isdir(d)]
    INDIAN_DIR = found[0] if found else INDIAN_DIR
print("Colab:", IN_COLAB, "| Kaggle:", IN_KAGGLE, "| QUICK:", QUICK, "| data:", DATA_ROOT, "| results:", OUT)

# %% [markdown]
# ## 2. Get the code and the data
# **You do this once, by hand:**
# 1. Open https://data.mendeley.com/datasets/gfvsdtnf3v/1 and click **Download All**.
# 2. Colab: put the zip (any name; no need to unzip) in `My Drive/HER360_safety_data/`.
#    Kaggle: upload the zip as a private Kaggle dataset and add it to this notebook (Add Input).
# 3. Optional: record 10 to 30 minutes of ordinary sound on your phone (road, auto, bus, market, home, TV) with
#    **no screaming**, and put the files in `My Drive/HER360_safety_data/indian_noise/`.
#
# The cell below loads the HER360 Safety code (from `her360_safety_code.zip` in your Drive folder if it is there,
# otherwise from GitHub branch feature/safety) and downloads ESC-50 (about 600 MB), DESED public evaluation
# (about 890 MB) and the Stampa et al. list of the 610 DESED clips they evaluated.

# %%
def sh(cmd):
    print("$", cmd); r = subprocess.run(cmd, shell=True, text=True, capture_output=True)
    if r.returncode != 0: print(r.stdout[-2000:], r.stderr[-2000:])
    return r.returncode

if IN_KAGGLE:
    import urllib.request, urllib.error
    try:
        urllib.request.urlopen("https://github.com", timeout=10)
    except urllib.error.HTTPError:
        pass                                                      # a reply of any kind means we are online
    except Exception:
        raise RuntimeError("No internet. Kaggle: open the right panel → Settings → turn Internet ON "
                           "(needs a phone-verified account), then run again.")

REPO = os.path.join(WORK, "HER360")
CODE_ZIP = os.path.join(DATA_ROOT, "her360_safety_code.zip")   # optional: code zip in your Drive folder
SAFETY_DIR = os.environ.get("HER360_SAFETY_DIR")          # set only when running outside Colab from a local clone
if not SAFETY_DIR and IN_KAGGLE:
    # Kaggle may keep the code zip as a zip, or unzip it into folders: accept either.
    zips = glob.glob("/kaggle/input/**/her360_safety_code*.zip", recursive=True)
    if zips:
        CODE_ZIP = zips[0]
    else:
        hits = glob.glob("/kaggle/input/**/safety/ml/audio_features.py", recursive=True)
        if hits:
            src = os.path.dirname(os.path.dirname(hits[0]))
            dst = os.path.join(WORK, "code", "safety")
            shutil.copytree(src, dst, dirs_exist_ok=True)
            SAFETY_DIR = dst
            print("Using the Safety code from", src)
if not SAFETY_DIR and os.path.exists(CODE_ZIP):
    zipfile.ZipFile(CODE_ZIP).extractall(os.path.join(WORK, "code"))
    SAFETY_DIR = os.path.join(WORK, "code", "safety")
    print("Using the Safety code from", CODE_ZIP)
if not SAFETY_DIR:
    if not os.path.isdir(REPO):
        sh(f"git clone --depth 1 -b feature/safety https://github.com/Yami2912/HER360 {REPO}")
    SAFETY_DIR = os.path.join(REPO, "safety")
assert os.path.isdir(os.path.join(SAFETY_DIR, "ml")), (
    "Safety code not found. Colab: put her360_safety_code.zip in your Drive folder. Kaggle: add it as an input.")
sys.path.insert(0, os.path.dirname(SAFETY_DIR))
if IN_COLAB or IN_KAGGLE:
    sh("pip -q install librosa soundfile")

from safety.ml import audio_features as AF, alarm as AL, leakage as LK
print("Safety code:", SAFETY_DIR)

def download(url, dest):
    if os.path.exists(dest) and os.path.getsize(dest) > 0: return dest
    sh(f'wget -q -O "{dest}" "{url}"'); return dest

# ESC-50 (everyday sounds, 2000 clips of 5 s)
ESC_DIR = os.path.join(WORK, "ESC-50-master")
if not os.path.isdir(ESC_DIR):
    z = download("https://github.com/karoldvl/ESC-50/archive/master.zip", os.path.join(WORK, "esc50.zip"))
    zipfile.ZipFile(z).extractall(WORK)

# DESED public evaluation (692 real 10-s home recordings) + Stampa et al. manifest of the 610 they used
DESED_DIR = os.path.join(WORK, "desed")
def index_wavs(root):
    """file name -> path for every .wav under root, wherever the archive put it."""
    idx = {}
    for d, _, fs in os.walk(root, followlinks=True):
        for f in fs:
            if f.lower().endswith(".wav"): idx[f] = os.path.join(d, f)
    return idx
DESED_INDEX = index_wavs(DESED_DIR)
if len(DESED_INDEX) < 100:
    os.makedirs(DESED_DIR, exist_ok=True)
    t = download("https://zenodo.org/records/4560759/files/DESED_public_eval.tar.gz?download=1",
                 os.path.join(WORK, "DESED_public_eval.tar.gz"))
    tarfile.open(t).extractall(DESED_DIR)
    DESED_INDEX = index_wavs(DESED_DIR)
print("DESED wav files found:", len(DESED_INDEX))
assert QUICK or len(DESED_INDEX) >= 500, "DESED did not download or unpack properly: run again."
MANIFEST = download("https://raw.githubusercontent.com/mcstampa/DangerDetective/main/data/external/desed_public_eval_manifest.csv",
                    os.path.join(WORK, "desed_public_eval_manifest.csv"))

# Fime women-in-danger dataset (from your Drive)
FIME_DIR = os.path.join(WORK, "fime")

def find_fime_source():
    """The Mendeley zip under any name, or an already-unzipped folder, anywhere in DATA_ROOT."""
    if os.path.exists(FIME_ZIP):
        return "zip", FIME_ZIP
    zips = [z for z in glob.glob(os.path.join(DATA_ROOT, "**", "*.zip"), recursive=True)
            if os.path.basename(z) != os.path.basename(CODE_ZIP) and "results_F1" not in z
            and "her360" not in os.path.basename(z).lower()]          # our own code / model zips are never Fime
    if len(zips) == 1:
        return "zip", zips[0]
    if len(zips) > 1:
        print("Several zips found; using the largest. Rename the Fime zip to fime_danger_audio.zip to choose it:", zips)
        return "zip", max(zips, key=os.path.getsize)
    for d, subdirs, _ in os.walk(DATA_ROOT):           # unzipped: a folder that holds Train/Test with Women inside
        if "results_F1" in d:
            continue
        low = {x.lower(): x for x in subdirs}
        if "women" in low and os.path.basename(d).lower().startswith(("train", "test")):
            return "dir", os.path.dirname(d)
    return None, None

if IN_KAGGLE and not os.path.isdir(FIME_DIR):
    kind, src = find_fime_source()
    if kind == "dir":
        FIME_DIR = src                                    # Kaggle inputs are local disk: no copy needed
        print("Fime dataset (read in place):", src)
if not os.path.isdir(FIME_DIR):
    kind, src = find_fime_source()
    if kind is None:
        print("Files in", DATA_ROOT, ":", os.listdir(DATA_ROOT) if os.path.isdir(DATA_ROOT) else "folder missing")
        raise FileNotFoundError("Fime dataset not found. Put the Mendeley 'Download All' zip (any name) "
                                f"or its unzipped folder in {DATA_ROOT}. Colab: wait for the Drive upload to finish. "
                                "Kaggle: add the dataset with Add Input (right panel).")
    print("Fime dataset:", src)
    if kind == "zip":
        zipfile.ZipFile(src).extractall(FIME_DIR)
    else:
        shutil.copytree(src, FIME_DIR)                    # local copy: reading from Drive is slow
    # Mendeley sometimes nests zips inside the zip
    for inner in glob.glob(os.path.join(FIME_DIR, "**", "*.zip"), recursive=True):
        zipfile.ZipFile(inner).extractall(os.path.dirname(inner))
print("data ready")

# %% [markdown]
# ## 3. What is in the Fime dataset?
# We find every audio file, read its split (train/test) and class (Women/Child/Normal) from its folder names, and
# print counts, sample rates, lengths and example file names. **Look at the file names**: they decide how we group
# clips from the same recording in step 4.

# %%
import numpy as np, pandas as pd, soundfile as sf

AUDIO_EXT = (".wav", ".mp3", ".flac", ".ogg", ".m4a")
def parse_fime(path):
    parts = [p.lower() for p in path.split(os.sep)]
    split = "train" if any(p.startswith("train") for p in parts) else ("test" if any(p.startswith("test") for p in parts) else "?")
    lab = "?"
    for p in reversed(parts[:-1]):
        if "women" in p or "woman" in p or "female" in p: lab = "women"; break
        if "child" in p or "kid" in p: lab = "child"; break
        if "normal" in p or "non" in p: lab = "normal"; break
    return split, lab

files = sorted(f for f in glob.glob(os.path.join(FIME_DIR, "**", "*"), recursive=True) if f.lower().endswith(AUDIO_EXT))
fime = pd.DataFrame([{"path": f, "split": parse_fime(f)[0], "label": parse_fime(f)[1]} for f in files])
print(fime.groupby(["split", "label"]).size().unstack(fill_value=0))
assert (fime["label"] != "?").all() and (fime["split"] != "?").all(), "Some files have no split/class; check folder names above."

info = []
for p in fime["path"].sample(min(200, len(fime)), random_state=SEED):
    try: info.append(sf.info(p))
    except Exception: pass
if info:
    print("sample rates:", pd.Series([i.samplerate for i in info]).value_counts().to_dict())
    print("durations (s):", pd.Series([round(i.duration, 2) for i in info]).describe()[["min", "50%", "max"]].to_dict())
for lab in ["women", "child", "normal"]:
    print(lab, "examples:", [os.path.basename(p) for p in fime[fime["label"] == lab].path.head(8)])

if QUICK:
    fime = fime.groupby(["split", "label"]).head(150).reset_index(drop=True)

# %% [markdown]
# ## 4. Load audio and check for leakage
# Each clip becomes 1 s of 16 kHz mono audio. Then:
# - **Exact duplicates**: identical audio in both train and test.
# - **Near duplicates**: a test clip almost identical to a training clip.
# - **Group split**: clips that probably come from the same recording stay on one side.

# %%
from joblib import Parallel, delayed

def load_fixed(p):
    # A few files in the Mendeley download are empty or damaged; return None for those instead of stopping.
    try:
        y = AF.load_audio(p)
        return AF.fix_length(y) if len(y) > 0 else None
    except Exception:
        return None

t0 = time.time()
loaded = Parallel(n_jobs=-1)(delayed(load_fixed)(p) for p in fime["path"])
bad = [i for i, y in enumerate(loaded) if y is None]
if bad:
    bad_df = fime.iloc[bad][["path", "split", "label"]].assign(file=lambda d: d["path"].map(os.path.basename))
    bad_df.to_csv(os.path.join(OUT, "unreadable_files.csv"), index=False)
    print(f"Skipped {len(bad)} unreadable files (empty or damaged); list saved to unreadable_files.csv")
    print(bad_df.groupby(["split", "label"]).size().to_dict())
    assert len(bad) < 0.05 * len(fime), "More than 5% of files are unreadable: the zip may not have finished uploading."
keep = [i for i, y in enumerate(loaded) if y is not None]
fime = fime.iloc[keep].reset_index(drop=True)
audio = np.stack([loaded[i] for i in keep]).astype(np.float32)
N_UNREADABLE = len(bad)
print(f"loaded {len(audio)} clips in {time.time() - t0:.0f}s")

fime["hash"] = [LK.audio_hash(a) for a in audio]
X_mfcc = np.stack(Parallel(n_jobs=-1)(delayed(AF.mfcc_stats)(a) for a in audio))
tr0, te0 = np.where(fime["split"] == "train")[0], np.where(fime["split"] == "test")[0]

leak = {"exact": LK.exact_duplicates(fime["hash"].values[tr0], fime["hash"].values[te0]),
        "near": LK.near_duplicates(X_mfcc[tr0], X_mfcc[te0]),
        "by_file_name": LK.name_leakage(fime["path"].tolist(), tr0, te0)}
base_groups, how = LK.choose_grouping(fime["path"].tolist(), fime["label"].tolist(), block=50)
# The Fime authors augmented (volume scaling, pitch shift) BEFORE splitting 70/30 (paper Sec. 4.1), so a test
# clip can be a pitch-shifted copy of a training clip. A pitch-shift-aware fingerprint finds likely copies.
SIG = np.stack(Parallel(n_jobs=-1)(delayed(LK.shift_signatures)(a) for a in audio))
leak["augmented_twins"] = LK.cross_split_twins(SIG, tr0, te0)
# Save the 10 best-matching pairs so a person can LISTEN and confirm they really are copies (do this before the viva)
PAIRS = os.path.join(OUT, "listen_twin_pairs"); os.makedirs(PAIRS, exist_ok=True)
for r, pr in enumerate(leak["augmented_twins"]["top_pairs"]):
    sf.write(os.path.join(PAIRS, f"{r:02d}_test.wav"), audio[pr["test"]], AF.SR)
    sf.write(os.path.join(PAIRS, f"{r:02d}_train_shift{pr['shift_semitones']:+d}_sim{pr['similarity']}.wav"), audio[pr["train"]], AF.SR)
groups, aug_info = LK.augmentation_groups(SIG, fime["label"].tolist(), base_groups)
largest_share = aug_info["largest_group"] / fime["label"].value_counts().min()
if largest_share > 0.3:   # chaining merged too much: a group split would be impossible, so keep the base groups
    print(f"augmentation merging made one group of {aug_info['largest_group']} clips; using base grouping only")
    groups = base_groups
else:
    how = how + f" + augmentation-aware merging ({aug_info['augmentation_links']} links)"
leak["augmentation_grouping"] = aug_info
fime["group"] = groups
# groups that appear in both the original train and test folders = evidence of cross-split leakage
g_tr, g_te = set(fime["group"].values[tr0]), set(fime["group"].values[te0])
leak["grouping"] = how
leak["unreadable_files_skipped"] = N_UNREADABLE
leak["groups_in_both_original_splits"] = len(g_tr & g_te)
leak["groups_total"] = fime["group"].nunique()
print(json.dumps(leak, indent=2))
json.dump(leak, open(os.path.join(OUT, "leakage_check.json"), "w"), indent=2)

# %% [markdown]
# ## 5. Two ways to split, and the features
# - **Original split**: the dataset's own train/test folders (what earlier papers report).
# - **Group split**: our leakage-aware 70/30 split where no recording group is on both sides.
#
# Only the `POSITIVE_CLASSES` (default: women) are "danger"; "normal" is no danger. Children's clips are left out of
# training and scored separately at the end.

# %%
use = fime["label"].isin(list(POSITIVE_CLASSES) + ["normal"]).values
y_all = fime["label"].isin(POSITIVE_CLASSES).astype(int).values

gtr, gte = LK.group_split(fime["group"].values[use], y_all[use], test_size=0.3, seed=SEED)
idx_use = np.where(use)[0]
SPLITS = {
    "original": (np.intersect1d(tr0, idx_use), np.intersect1d(te0, idx_use)),
    "group": (idx_use[gtr], idx_use[gte]),
}
for k, (a, b) in SPLITS.items():
    print(f"{k:8s} train {len(a):6d} (danger {y_all[a].mean():.2f})  test {len(b):6d} (danger {y_all[b].mean():.2f})")

FEAT_KIND = "mfcc_plus" if IMPROVE else "mfcc"
def feats(windows, kind):
    """Features as the models see them (v2: each window scaled to the same loudness first)."""
    return AF.batch_features(windows, kind, normalize=IMPROVE)
def par_feats(windows, kind, chunk=256):
    parts = Parallel(n_jobs=-1)(delayed(feats)(windows[i:i + chunk], kind) for i in range(0, len(windows), chunk))
    return np.concatenate(parts).astype(np.float32)

t0 = time.time()
X_feat = par_feats(audio, FEAT_KIND) if IMPROVE else X_mfcc
X_mel = par_feats(audio, "logmel")
print(f"features ready: {FEAT_KIND} {X_feat.shape}, logmel {X_mel.shape} in {time.time() - t0:.0f}s")

# %% [markdown]
# ### 5b. (v2) Make the training audio look more like real life
# Two problems from the v1 run: the models fired on almost all everyday audio, and the CNN called even silence
# "danger" (the Fime clips are very loud, so it learned loudness). v2 fixes the data, not the model:
# - **Loudness normalisation**: every 1-s window is scaled to the same loudness before features; near-silent windows
#   are scored 0 (a silent second cannot be a scream).
# - **Background mixing**: each training clip gets a copy mixed with real everyday sound (ESC-50 folds 1-3) at a
#   random loudness ratio from -5 to +15 dB, so screams are learned *inside* noise, as on a real walk.
# - **Everyday-sound negatives**: windows of ESC-50 folds 1-3 are added as "not danger" examples.
# ESC-50 folds 4-5 stay unseen for calibration, and DESED stays unseen for testing.

# %%
AUG_AUDIO = AUG_Y = AUG_SRC = None
if IMPROVE:
    t0 = time.time()
    meta = pd.read_csv(os.path.join(ESC_DIR, "meta", "esc50.csv"))
    meta = meta[~meta.category.isin(DANGERISH) & (meta.fold <= 3)]
    if QUICK: meta = meta.sample(min(60, len(meta)), random_state=SEED)
    def esc_windows(f):
        w = AF.frame_windows(AF.load_audio(os.path.join(ESC_DIR, "audio", f)))
        return w[~AF.quiet_mask(w)]
    BGW = np.concatenate(Parallel(n_jobs=-1)(delayed(esc_windows)(f) for f in meta.filename)).astype(np.float32)
    rng_aug = np.random.default_rng(SEED)
    tr_g = SPLITS["group"][0]
    mixed = np.stack([AF.mix_at_snr(BGW[rng_aug.integers(len(BGW))], audio[i], 0, float(rng_aug.uniform(-5, 15)))
                      for i in tr_g]).astype(np.float32)
    hard = BGW[rng_aug.choice(len(BGW), min(len(BGW), len(tr_g) // 2), replace=False)]
    AUG_AUDIO = np.concatenate([mixed, hard])
    AUG_Y = np.concatenate([y_all[tr_g], np.zeros(len(hard), int)])
    AUG_SRC = np.concatenate([tr_g, -np.ones(len(hard), int)])     # which training clip each copy came from
    X_feat_aug = par_feats(AUG_AUDIO, FEAT_KIND)
    X_mel_aug = par_feats(AUG_AUDIO, "logmel")
    print(f"v2 extra training audio: {len(mixed)} background-mixed copies + {len(hard)} everyday-sound windows "
          f"(from {len(BGW)} ESC-50 windows) in {time.time() - t0:.0f}s")

# %% [markdown]
# ## 6. Optional: YAMNet embeddings
# YAMNet is Google's sound-event model, pretrained on AudioSet (millions of YouTube clips). We use it as a fixed
# feature extractor: every 1-s window becomes 1,024 numbers, and a Logistic Regression learns danger on top.

# %%
yamnet = None
if USE_YAMNET:
    try:
        try:
            import tensorflow_hub as hub
        except ImportError:
            sh("pip -q install tensorflow_hub"); import tensorflow_hub as hub
        import tensorflow as tf
        yamnet = hub.load("https://tfhub.dev/google/yamnet/1")
        @tf.function(input_signature=[tf.TensorSpec(shape=[None], dtype=tf.float32)])
        def _yam(w):
            _, emb, _ = yamnet(w)
            return tf.reduce_mean(emb, axis=0)
        def yam_embed(windows):
            ws = [AF.normalize_rms(w) for w in windows] if IMPROVE else windows
            return np.stack([_yam(tf.constant(np.asarray(w, np.float32))).numpy() for w in ws])
        # Zero-shot: YAMNet's own AudioSet scores for screaming-like classes, no training on Fime at all
        ZS_OK = False
        try:
            import csv as _csv
            _names = [r["display_name"] for r in _csv.DictReader(open(yamnet.class_map_path().numpy().decode()))]
            ZS_CLASSES = [c for c in ("Screaming", "Yell", "Shout", "Children shouting") if c in _names]
            _zs_idx = tf.constant([_names.index(c) for c in ZS_CLASSES])
            @tf.function(input_signature=[tf.TensorSpec(shape=[None], dtype=tf.float32)])
            def _yam_zs(w):
                sc, _, _ = yamnet(w)
                return tf.reduce_max(tf.gather(sc, _zs_idx, axis=1))
            def yam_zeroshot(windows):
                return np.array([float(_yam_zs(tf.constant(np.asarray(w, np.float32)))) for w in windows])
            yam_zeroshot(np.zeros((1, AF.SR), np.float32)); ZS_OK = True
        except Exception as e:
            print("YAMNet zero-shot skipped:", repr(e)[:200])
        t0 = time.time(); X_yam = yam_embed(audio); print("YAMNet", X_yam.shape, f"{time.time() - t0:.0f}s")
        if IMPROVE:
            X_yam_aug = yam_embed(AUG_AUDIO)
            if ZS_OK: print("YAMNet zero-shot classes:", ZS_CLASSES)
    except Exception as e:
        print("YAMNet skipped:", repr(e)[:200]); yamnet = None

# %% [markdown]
# ## 7. Train and compare the models (clip level)
# For each split we report accuracy, F1 (balance of missed screams and false alarms) and AUROC (how well the
# model ranks danger above normal; 1.0 = perfect, 0.5 = guessing). The gap between "original" and "group"
# shows how much leakage inflates the published style of evaluation.

# %%
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score, recall_score, precision_score
from safety.ml.small_cnn import SmallCNN, train as train_cnn, predict_proba as cnn_proba

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
CNN_EPOCHS = (15 if DEVICE == "cuda" else 10) if not QUICK else 3   # 10 on CPU: about 65 s per epoch

def fit_sklearn(kind, X, y):
    if kind == "lr":
        m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced", C=1.0))
    else:
        m = RandomForestClassifier(n_estimators=300, class_weight="balanced", n_jobs=-1, random_state=SEED, min_samples_leaf=2)
    return m.fit(X, y)

def metrics(y, p, thr=0.5):
    yh = (p >= thr).astype(int)
    return {"accuracy": accuracy_score(y, yh), "f1": f1_score(y, yh), "precision": precision_score(y, yh, zero_division=0),
            "recall": recall_score(y, yh), "auroc": roc_auc_score(y, p)}

MODELS = {}   # (split, name) -> dict with 'kind' and what is needed to score new windows
rows = []
for split, (tr, te) in SPLITS.items():
    if IMPROVE and split != "group":
        continue                                   # v2 trains on the leakage-free split only (v1 has both)
    ytr, yte = y_all[tr], y_all[te]
    feat_sets = [("MFCC+LR", X_feat, "X_feat_aug"), ("MFCC+RF", X_feat, "X_feat_aug")]
    if yamnet is not None: feat_sets.append(("YAMNet+LR", X_yam, "X_yam_aug"))
    for name, X, aug_name in feat_sets:
        Xtr, Ytr = X[tr], ytr
        if IMPROVE:
            Xtr, Ytr = np.concatenate([Xtr, globals()[aug_name]]), np.concatenate([ytr, AUG_Y])
        m = fit_sklearn("lr" if name.endswith("LR") else "rf", Xtr, Ytr)
        p = m.predict_proba(X[te])[:, 1]
        rows.append({"split": split, "model": name, **metrics(yte, p)})
        MODELS[(split, name)] = {"kind": "yamnet" if name.startswith("YAMNet") else "mfcc", "model": m}
    if IMPROVE and yamnet is not None and ZS_OK:   # zero-shot: nothing is trained
        p = yam_zeroshot(audio[te])
        rows.append({"split": split, "model": "YAMNet zero-shot", **metrics(yte, p)})
        MODELS[(split, "YAMNet zero-shot")] = {"kind": "yamzs", "model": None}
    # CNN: validation = 15% of training groups
    vtr, vva = LK.group_split(fime["group"].values[tr], ytr, test_size=0.15, seed=SEED)
    Xm_tr, Ym_tr = X_mel[tr][vtr], ytr[vtr]
    if IMPROVE:                                    # add the extra audio, except copies made from validation clips
        ok = ~np.isin(AUG_SRC, tr[vva])
        Xm_tr, Ym_tr = np.concatenate([Xm_tr, X_mel_aug[ok]]), np.concatenate([Ym_tr, AUG_Y[ok]])
    cnn = SmallCNN()
    info = train_cnn(cnn, Xm_tr, Ym_tr, X_mel[tr][vva], ytr[vva], epochs=CNN_EPOCHS if not IMPROVE else min(CNN_EPOCHS, 8),
                     device=DEVICE, seed=SEED)
    p = cnn_proba(cnn, X_mel[te], info["mean"], info["std"], device=DEVICE)
    rows.append({"split": split, "model": "LogMel+CNN", **metrics(yte, p)})
    MODELS[(split, "LogMel+CNN")] = {"kind": "cnn", "model": cnn.cpu(), "mean": info["mean"], "std": info["std"]}

clip_table = pd.DataFrame(rows).round(4)
clip_table.to_csv(os.path.join(OUT, "table1_clip_level.csv"), index=False)
clip_table

# %% [markdown]
# ## 8. Score long audio window by window
# A real app hears a continuous stream, not neat 1-s clips. We cut each recording into 1-s windows every 0.5 s and get
# a danger probability for each window. From here on we use the **group-split** models only, so the screams used later
# were never seen in training.

# %%
def stream_features(y):
    """Features of every 1-s window of one recording, computed once per kind and shared by all models."""
    w = AF.frame_windows(y)
    kinds = {e["kind"] for e in STREAM_MODELS.values()}
    f = {"mfcc": feats(w, FEAT_KIND), "quiet": AF.quiet_mask(w)}
    if "cnn" in kinds: f["cnn"] = feats(w, "logmel")
    if "yamnet" in kinds: f["yamnet"] = yam_embed(w)
    if "yamzs" in kinds: f["yamzs"] = yam_zeroshot(w)
    return f

def score_all(y):
    """Danger probability per window for every model: {model name: array}."""
    f = stream_features(y); out = {}
    for name, e in STREAM_MODELS.items():
        if e["kind"] == "cnn":
            out[name] = cnn_proba(e["model"], f["cnn"], e["mean"], e["std"], device=DEVICE)
        elif e["kind"] == "yamzs":
            out[name] = f["yamzs"]
        else:
            out[name] = e["model"].predict_proba(f[e["kind"]])[:, 1]
        if IMPROVE: out[name] = np.where(f["quiet"], 0.0, out[name])   # silence gate
    return out

STREAM_MODELS = {name: e for (split, name), e in MODELS.items() if split == "group"}

def score_files(paths):
    out = {name: [] for name in STREAM_MODELS}; durs = []
    for p in paths:
        y = AF.load_audio(p); durs.append(len(y) / AF.SR)
        for name, s in score_all(y).items(): out[name].append(s)
    return out, durs

# Calibration audio: ESC-50 everyday classes (danger-like classes left out) + first half of your Indian recordings
esc = pd.read_csv(os.path.join(ESC_DIR, "meta", "esc50.csv"))
esc = esc[~esc.category.isin(DANGERISH)]
if IMPROVE and (esc.fold >= 4).sum() >= 50:
    esc = esc[esc.fold >= 4]                  # folds 1-3 were used for training in v2; calibrate on unseen folds
elif IMPROVE:
    print("WARNING: ESC-50 folds 4-5 missing; calibrating on all folds (overlaps with v2 training audio)")
if QUICK: esc = esc.sample(min(120, len(esc)), random_state=SEED)
cal_paths = [os.path.join(ESC_DIR, "audio", f) for f in esc.filename]
cal_scores, cal_durs = score_files(cal_paths)

# Test audio 1: the 610 DESED clips evaluated by Stampa et al. (2026)
man = pd.read_csv(MANIFEST)
man = man[man.included_in_evaluation.astype(str).str.lower() == "true"]
want = man.relative_path.map(os.path.basename)
desed_paths = [DESED_INDEX[f] for f in want if f in DESED_INDEX]   # match by file name, not by folder layout
missing = [f for f in want if f not in DESED_INDEX]
print(f"DESED clips found {len(desed_paths)} of {len(man)} (missing {len(missing)})")
assert QUICK or len(desed_paths) >= 0.9 * len(man), f"Too few DESED clips matched; first missing: {missing[:3]}"
if QUICK: desed_paths = desed_paths[:80]
desed_scores, desed_durs = score_files(desed_paths)

# Test audio 2 (optional): your Indian recordings, second half of each file
indian_files = sorted(f for f in glob.glob(os.path.join(INDIAN_DIR, "**", "*"), recursive=True) if f.lower().endswith(AUDIO_EXT)) if os.path.isdir(INDIAN_DIR) else []
ind_cal, ind_test = {n: [] for n in STREAM_MODELS}, {n: [] for n in STREAM_MODELS}
ind_cal_d, ind_test_d = [], []
for p in indian_files:
    y = AF.load_audio(p); h = len(y) // 2
    for part, store, dstore in [(y[:h], ind_cal, ind_cal_d), (y[h:], ind_test, ind_test_d)]:
        dstore.append(len(part) / AF.SR)
        for name, sc in score_all(part).items(): store[name].append(sc)
print("Indian recordings:", len(indian_files), f"({sum(ind_test_d) / 60:.1f} min held out for testing)")
for n in STREAM_MODELS:
    cal_scores[n] += ind_cal[n]
cal_durs += ind_cal_d
print(f"calibration audio: {sum(cal_durs) / 3600:.2f} h | DESED test audio: {sum(desed_durs) / 3600:.2f} h")

# %% [markdown]
# ## 9. False alarms on everyday audio (the comparison with Stampa et al.)
# For each model we compare three alarm rules on the 610 DESED clips:
# - **single window**: alarm as soon as one window is above 0.5 (how most papers would deploy a classifier);
# - **vote**: at least 3 of the last 4 windows above 0.5;
# - **vote + calibrated**: the threshold chosen on the *calibration* audio (ESC-50, not DESED) so that false alarms stay
#   within the budget. "Budget met on DESED?" tells us whether that promise carried over to new audio.
#
# Stampa et al. (2026) reported 161 of 610 DESED clips flagged (26.4%), about 95 false alarms per hour.

# %%
# thresholds to try: 0.05 ... 0.99, then ever closer to 1 (v1 stopped at 0.995, too low for confident models)
CAL_GRID = np.unique(np.concatenate([np.linspace(0.05, 0.99, 95), 1 - np.logspace(-2, -5, 31)]))
RULES = {"single window @0.5": AL.AlarmRule(0.5, 1, 1, REFRACTORY_S),
         f"vote {VOTE_K}/{VOTE_N} @0.5": AL.AlarmRule(0.5, VOTE_K, VOTE_N, REFRACTORY_S)}
fa_rows, CAL_RULES = [], {}
for name in STREAM_MODELS:
    rules = dict(RULES)
    for b in BUDGETS:
        r = AL.calibrate_threshold(cal_scores[name], b, VOTE_K, VOTE_N, REFRACTORY_S, durations_s=cal_durs, grid=CAL_GRID)
        rules[f"vote + calibrated to {b:g}/h"] = r
        CAL_RULES[(name, b)] = r
    for rname, rule in rules.items():
        st = AL.false_alarm_stats(desed_scores[name], rule, desed_durs)
        flags = [len(AL.alarm_times(s, rule)) > 0 for s in desed_scores[name]]
        lo, hi = AL.bootstrap_ci(np.array(flags, float) * 100)
        row = {"model": name, "rule": rname, "threshold": round(rule.threshold, 3),
               "DESED clips flagged %": round(st["clips_flagged_pct"], 1), "95% CI": f"{lo:.1f}-{hi:.1f}",
               "DESED FA/h": round(st["fa_per_hour"], 1)}
        if "calibrated" in rname:
            b = float(rname.split("to ")[1].split("/")[0])
            row["budget met on DESED?"] = "yes" if st["fa_per_hour"] <= b else "no"
            row["calibration FA/h"] = round(AL.false_alarm_stats(cal_scores[name], rule, cal_durs)["fa_per_hour"], 2)
        if indian_files:
            row["Indian FA/h"] = round(AL.false_alarm_stats(ind_test[name], rule, ind_test_d)["fa_per_hour"], 1)
        fa_rows.append(row)
fa_rows.append({"model": "Stampa et al. 2026 (reported)", "rule": "CNN + captioning fusion", "DESED clips flagged %": 26.4,
                "DESED FA/h": 95.0})
fa_table = pd.DataFrame(fa_rows)
fa_table.to_csv(os.path.join(OUT, "table2_false_alarms.csv"), index=False)
fa_table

# %% [markdown]
# ## 10. Are screams still caught? (simulated walks)
# We build short "walks": 30 s of everyday DESED audio with one 3-s scream inserted at a random moment. The scream is
# made of three women-in-danger clips from the **group-split test set** (never seen in training), mixed at different
# loudness levels (SNR: -5 dB = quieter than the background, +10 dB = clearly louder).
# A scream counts as detected if an alarm fires during it or within 2 s after it ends.
# This is a simulation: the screams are acted or taken from films, not real attacks. The paper must say so.

# %%
rng = np.random.default_rng(SEED)
te_group = SPLITS["group"][1]
scream_pool = te_group[y_all[te_group] == 1]
bg_pool = desed_paths
_BG = {}
def bg_audio(p):
    if p not in _BG: _BG[p] = AF.fix_length(AF.load_audio(p), 10 * AF.SR)
    return _BG[p]
walk_rows = []
walk_scores = {n: {} for n in STREAM_MODELS}
for i in range(N_WALKS):
    bgs = [bg_audio(bg_pool[j]) for j in rng.choice(len(bg_pool), 3, replace=False)]
    bg = np.concatenate([AF.fix_length(b, 10 * AF.SR) for b in bgs])
    ev = np.concatenate([audio[j] for j in rng.choice(scream_pool, 3, replace=False)])
    start = int(rng.integers(2 * AF.SR, len(bg) - len(ev) - 2 * AF.SR))
    for snr in SNRS_DB:
        y = AF.mix_at_snr(bg, ev, start, snr)
        for n, sc in score_all(y).items():
            walk_scores[n][(i, snr)] = (sc, start / AF.SR, (start + len(ev)) / AF.SR)

for n in STREAM_MODELS:
    rules = dict(RULES); rules.update({f"vote + calibrated to {b:g}/h": CAL_RULES[(n, b)] for b in BUDGETS})
    for rname, rule in rules.items():
        for snr in SNRS_DB:
            hits = [AL.event_detected(s, rule, a, b) for (i, sn), (s, a, b) in walk_scores[n].items() if sn == snr]
            walk_rows.append({"model": n, "rule": rname, "SNR dB": snr, "screams caught %": round(100 * np.mean(hits), 1)})
walk_table = pd.DataFrame(walk_rows).pivot_table(index=["model", "rule"], columns="SNR dB", values="screams caught %")
walk_table.to_csv(os.path.join(OUT, "table3_detection_walks.csv"))
walk_table

# %% [markdown]
# ## 11. The trade-off in one picture
# Each line sweeps the threshold. Left = fewer false alarms per hour on DESED, up = more screams caught (at 0 dB).
# The best model is the one whose line sits highest at the left. The dotted line marks 1 false alarm per hour.

# %%
import matplotlib.pyplot as plt
grid = CAL_GRID
fig, ax = plt.subplots(figsize=(6.5, 4.5))
for n in STREAM_MODELS:
    xs, ys = [], []
    for t in grid:
        rule = AL.AlarmRule(float(t), VOTE_K, VOTE_N, REFRACTORY_S)
        xs.append(AL.false_alarm_stats(desed_scores[n], rule, desed_durs)["fa_per_hour"])
        ys.append(100 * np.mean([AL.event_detected(s, rule, a, b) for (i, sn), (s, a, b) in walk_scores[n].items() if sn == 0]))
    ax.plot(np.maximum(xs, 0.1), ys, marker=".", label=n)
ax.axvline(1, ls=":", c="grey"); ax.set_xscale("log")
ax.set_xlabel("False alarms per hour on everyday audio (DESED, log scale)")
ax.set_ylabel("Screams caught at 0 dB SNR (%)")
ax.set_title(f"Detection vs false alarms (vote {VOTE_K}/{VOTE_N})")
ax.legend(frameon=False); ax.grid(alpha=0.3)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "fig1_tradeoff.png"), dpi=200)
plt.show()

# %% [markdown]
# ## 12. Children's screams (extra check)
# Children's clips were not used for training. How often does each model call them danger? A high rate is good in
# practice (a child screaming nearby is worth an alert) but shows the model reacts to screaming in general.

# %%
child_idx = np.where(fime["label"].values == "child")[0]
child_rows = []
if len(child_idx):
    for n, e in STREAM_MODELS.items():
        if e["kind"] == "mfcc": p = e["model"].predict_proba(X_feat[child_idx])[:, 1]
        elif e["kind"] == "yamnet": p = e["model"].predict_proba(X_yam[child_idx])[:, 1]
        elif e["kind"] == "yamzs": p = yam_zeroshot(audio[child_idx])
        else: p = cnn_proba(e["model"], X_mel[child_idx], e["mean"], e["std"], device=DEVICE)
        child_rows.append({"model": n, "child clips scored as danger %": round(100 * float(np.mean(p >= 0.5)), 1)})
pd.DataFrame(child_rows)

# %% [markdown]
# ## 13. Save the models for the backend, and a summary for the findings log
# The backend (`safety/backend`) loads `model_mfcc_lr.joblib` by default: it needs no GPU or TensorFlow.
# `alarm_config.json` holds the calibrated thresholds.

# %%
import joblib
EXPORT = os.path.join(OUT, "export"); os.makedirs(EXPORT, exist_ok=True)
joblib.dump(STREAM_MODELS["MFCC+LR"]["model"], os.path.join(EXPORT, "model_mfcc_lr.joblib"))
joblib.dump(STREAM_MODELS["MFCC+RF"]["model"], os.path.join(EXPORT, "model_mfcc_rf.joblib"))
c = STREAM_MODELS["LogMel+CNN"]
torch.save({"state_dict": c["model"].state_dict(), "mean": c["mean"], "std": c["std"]}, os.path.join(EXPORT, "model_cnn.pt"))
# Default for the backend: the scikit-learn model that catches most screams at 0 dB with the 5/h rule,
# among those whose 5/h budget held on DESED (falls back to MFCC+RF).
DEFAULT_MODEL, DEFAULT_BUDGET = "MFCC+RF", BUDGETS[-1]
cands = []
for n in ("MFCC+LR", "MFCC+RF"):
    rname = f"vote + calibrated to {BUDGETS[-1]:g}/h"
    met = fa_table[(fa_table.model == n) & (fa_table.rule == rname)]["budget met on DESED?"].eq("yes").any()
    if met: cands.append((walk_table.loc[(n, rname), 0], n))
if cands: DEFAULT_MODEL = max(cands)[1]
cfg = {
    "created": time.strftime("%Y-%m-%d %H:%M"), "quick_run": QUICK, "positive_classes": list(POSITIVE_CLASSES),
    "sample_rate": AF.SR, "window_s": AF.WIN_S, "hop_s": AF.HOP_S,
    "rules": {n: {f"{b:g}_per_hour": CAL_RULES[(n, b)].to_dict() for b in BUDGETS} for n in STREAM_MODELS},
    "default_model": DEFAULT_MODEL, "default_budget_per_hour": DEFAULT_BUDGET,
    "features": {"mfcc_kind": FEAT_KIND, "normalize": IMPROVE, "silence_gate": IMPROVE,
                 "target_rms": AF.TARGET_RMS, "silence_rms": AF.SILENCE_RMS},
    "calibration_audio_hours": round(sum(cal_durs) / 3600, 3),
    "training_data": "Fime et al. 2024 (Mendeley 10.17632/gfvsdtnf3v.1, CC BY 4.0), group split",
}
json.dump(cfg, open(os.path.join(EXPORT, "alarm_config.json"), "w"), indent=2)

best = clip_table[clip_table.split == "group"].sort_values("auroc", ascending=False).iloc[0]
_o = clip_table[(clip_table.split == "original") & (clip_table.model == best.model)]
orig = _o.iloc[0] if len(_o) else best
summary = f"""## F1 run {time.strftime('%Y-%m-%d')} ({'QUICK test' if QUICK else 'full'}, {'v2 improved' if IMPROVE else 'v1'})
- Leakage: {leak['exact']['test_clips_also_in_train']} of {leak['exact']['test_clips']} original test clips are exact copies of training clips;
  {100 * leak['near']['near_duplicate_share']:.1f}% are near-duplicates (cosine >= 0.999);
  {100 * leak['augmented_twins']['test_clips_with_train_twin_share']:.1f}% have a likely augmented twin (pitch-shift-aware fingerprint) in training.
  From file names: {100 * leak['by_file_name'].get('test_second_also_in_train_share', float('nan')):.1f}% of test clips are another version of a second that is in training, and {100 * leak['by_file_name'].get('test_recording_also_in_train_share', float('nan')):.1f}% come from a recording that is in training.
  Grouping used: {leak['grouping']}. Unreadable files skipped: {leak['unreadable_files_skipped']}.
- Best clip-level model on the group split: {best.model}, AUROC {best.auroc:.3f} (original split: {orig.auroc:.3f}).
- Calibration audio: {sum(cal_durs) / 3600:.2f} h (ESC-50{' + Indian recordings' if indian_files else ''}); DESED test: {len(desed_paths)} clips.
- Backend default: {DEFAULT_MODEL} at {DEFAULT_BUDGET:g} false alarms/hour.
- See table2_false_alarms.csv for FA/h vs Stampa et al. (26.4% of clips, ~95/h) and table3 for screams caught.
"""
open(os.path.join(OUT, "summary.md"), "w").write(summary)
print(summary)
print("Everything saved in", OUT)
