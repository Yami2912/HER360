# %% [markdown]
# # HER360 Safety F1 v3: a two-stage distress-sound detector with a false-alarm budget
#
# **Research question.** Can a phone-style distress detector, trained only on public data from several sources,
# keep false alarms on real everyday audio under a fixed budget (1 or 5 per hour) and still catch screams inside
# that audio? Earlier work: Stampa et al. (2026) measured about 95 false alarms/h on DESED for detectors trained on the
# Fime women-in-danger dataset; Sharma & Kaul (IEEE/ACM TASLP 2016) reported low false alarms on private volunteer
# audio with a two-stage speech/context filter. Our v1/v2 runs (13-14 Dec 2026) reached 57 FA/h with 61% detection, or
# 3.6 FA/h with 9-34% detection, training on Fime alone.
#
# **What v3 changes**
# 1. **Several sources per class** (fixes "all screams come from films"):
#    scream = Fime Women (rescaled) + Nonspeech7k scream; cry = Nonspeech7k crying; laugh = Nonspeech7k + ESC-50;
#    speech = LibriSpeech; other = Fime Normal, Nonspeech7k breath/cough/sneeze/yawn, ESC-50 everyday sounds.
# 2. **Two stages** (the idea behind Sharma & Kaul's low false alarms, with a pretrained network):
#    stage 1 = MFCC + spectral features + random forest ("could this be distress?"), cheap enough for a phone;
#    stage 2 = YAMNet embeddings + 5-class logistic regression (scream / cry / laugh / speech / other), which must agree.
# 3. **Joint tuning under a budget**: stage-1 threshold, stage-2 threshold and the vote rule (3/4, 4/6, 5/8) are chosen
#    together to catch the most screams in *validation* walks while staying under the false-alarm budget on
#    *calibration* audio (ESC-50 folds 4-5 + LibriSpeech speakers never used for training). DESED is never used for tuning.
# 4. **New analyses**: leave-one-source-out tests (does a model trained without one scream source still find its
#    screams?), and which DESED sound types cause the remaining false alarms.
#
# **Run on Kaggle:** add the her360-safety-data dataset (Fime zip + her360_safety_code.zip), Internet ON, optional
# GPU T4 (faster YAMNet), then Save Version → Save & Run All. Downloads about 4 GB (ESC-50, DESED, Nonspeech7k,
# LibriSpeech dev-clean). Expected time: 60-90 min on CPU. `QUICK = True` checks the pipeline in about 15 min.

# %% [markdown]
# ## 1. Settings

# %%
import os, sys, json, time, glob, random, shutil, subprocess, zipfile, tarfile, warnings
warnings.filterwarnings("ignore")

IN_COLAB = "google.colab" in sys.modules
IN_KAGGLE = os.path.isdir("/kaggle/input") and not IN_COLAB
QUICK = False
QUICK = QUICK or os.environ.get("HER360_QUICK") == "1"
SEED = 42
BUDGETS = [1.0, 5.0]                          # false alarms per hour
VOTE_OPTIONS = [(3, 4), (4, 6), (5, 8)]       # alarm if k of the last n windows (hop 0.5 s) pass
REFRACTORY_S = 10.0
SNRS_DB = [-5, 0, 5, 10]
N_WALKS = 200 if not QUICK else 30            # test walks per scream source and loudness
N_VAL_WALKS = 120 if not QUICK else 20        # validation walks for tuning (never the test screams or DESED)
CLASSES = ["scream", "cry", "laugh", "speech", "other"]
DISTRESS = ["scream", "cry"]
DANGERISH = {"crying_baby", "siren", "dog", "glass_breaking"}   # ESC-50 classes kept out of "everyday" audio
MAX_WIN_PER_FILE = 3                          # 1-s windows taken from each longer clip
CAP = 6000 if not QUICK else 600              # max training windows from each big everyday source
USE_YAMNET = True

if IN_COLAB:
    from google.colab import drive
    drive.mount("/content/drive")
    DATA_ROOT, WORK = "/content/drive/MyDrive/HER360_safety_data", "/content/work"
    OUT_ROOT = DATA_ROOT
elif IN_KAGGLE:
    DATA_ROOT = "/kaggle/input"
    WORK = "/kaggle/temp/her360_work" if os.path.isdir("/kaggle/temp") else "/tmp/her360_work"
    OUT_ROOT = "/kaggle/working"
else:
    DATA_ROOT = os.environ.get("HER360_DATA_ROOT", os.path.abspath("data"))
    WORK = os.environ.get("HER360_WORK", os.path.abspath("work"))
    OUT_ROOT = DATA_ROOT
OUT = os.path.join(OUT_ROOT, "results_F1_v3")
os.makedirs(WORK, exist_ok=True); os.makedirs(OUT, exist_ok=True)
FIME_ZIP = os.path.join(DATA_ROOT, "fime_danger_audio.zip")
print("Colab:", IN_COLAB, "| Kaggle:", IN_KAGGLE, "| QUICK:", QUICK, "| results:", OUT)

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
# ## 2b. What is in the Fime dataset?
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
# ## 3. More data: Nonspeech7k (screams, crying, laughter) and LibriSpeech (ordinary speech)
# - **Nonspeech7k** (Rashid et al., IET Signal Processing 2023; Zenodo 6967442; CC BY-NC-SA 4.0, academic use):
#   7,014 human non-speech sounds in 7 classes, with the authors' own train/test split.
# - **LibriSpeech dev-clean** (OpenSLR 12; CC BY 4.0): read English speech, 40 speakers. Speech is the most common
#   sound in homes, so the detector must learn to ignore it. Speakers are split: some for training, the rest only
#   for calibration.

# %%
def extract(archive, dest):
    os.makedirs(dest, exist_ok=True)
    if archive.endswith(".zip"):
        zipfile.ZipFile(archive).extractall(dest)
    else:
        tarfile.open(archive).extractall(dest)

NS_DIR = os.path.join(WORK, "nonspeech7k")
NS_FILES = ["test.zip"] + ([] if QUICK else ["train.zip"])
NS_META = {"test": "metadata%20of%20test%20set.csv", "train": "metadata%20of%20train%20set%20.csv"}
if len(index_wavs(NS_DIR)) < (100 if QUICK else 5000):
    for f in NS_FILES:
        z = download(f"https://zenodo.org/records/6967442/files/{f}?download=1", os.path.join(WORK, "ns7k_" + f))
        extract(z, os.path.join(NS_DIR, f.split(".")[0]))
for part, name in NS_META.items():
    download(f"https://zenodo.org/records/6967442/files/{name}?download=1", os.path.join(NS_DIR, f"meta_{part}.csv"))
NS_INDEX = index_wavs(NS_DIR)
print("Nonspeech7k wav files:", len(NS_INDEX))

LS_DIR = os.path.join(WORK, "librispeech")
if not glob.glob(os.path.join(LS_DIR, "**", "*.flac"), recursive=True):
    for url in ["https://www.openslr.org/resources/12/dev-clean.tar.gz",
                "https://us.openslr.org/resources/12/dev-clean.tar.gz"]:
        t = download(url, os.path.join(WORK, "dev-clean.tar.gz"))
        try:
            extract(t, LS_DIR); break
        except Exception as e:
            print("LibriSpeech mirror failed:", repr(e)[:120]); os.remove(t)
LS_FLAC = sorted(glob.glob(os.path.join(LS_DIR, "**", "*.flac"), recursive=True))
print("LibriSpeech utterances:", len(LS_FLAC))
assert len(NS_INDEX) > 50 and len(LS_FLAC) > 50, "Nonspeech7k or LibriSpeech did not download: check Internet is ON."

# %% [markdown]
# ## 4. Build the multi-source training, validation and test sets
# Every example is a 1-second window at 16 kHz. Each window keeps its **class**, its **source** dataset and a
# **group** (recording or file) so that no recording is split across train and test.

# %%
from joblib import Parallel, delayed
rng = np.random.default_rng(SEED)

def windows_of(y, max_n=MAX_WIN_PER_FILE):
    """Up to max_n 1-s windows spread over a clip (short clips are padded)."""
    if len(y) <= AF.SR:
        return [AF.fix_length(y)]
    w = AF.frame_windows(y)
    if len(w) <= max_n:
        return list(w)
    return [w[i] for i in np.linspace(0, len(w) - 1, max_n).round().astype(int)]

def load_windows(path, max_n=MAX_WIN_PER_FILE):
    try:
        y = AF.load_audio(path)                     # also rescales integer-scale float WAVs (Fime)
        if len(y) == 0: return []
        return [w for w in windows_of(y, max_n) if not AF.quiet_mask([w])[0]]
    except Exception:
        return []

rows, wins = [], []
def add(ws, cls, source, group, part):
    for w in ws:
        wins.append(w.astype(np.float32)); rows.append({"cls": cls, "source": source, "group": group, "part": part})

# --- Fime: Women -> scream, Normal -> other (Child left out: mixed content when we listened, 14 Dec 2026)
fime_use = fime[fime.label.isin(["women", "normal"])].reset_index(drop=True)
loaded = Parallel(n_jobs=-1)(delayed(load_windows)(p, 1) for p in fime_use.path)
fime_use["n"] = [len(x) for x in loaded]
print("Fime unreadable/empty files skipped:", int((fime_use.n == 0).sum()))
groups, how = LK.choose_grouping(fime_use.path.tolist(), fime_use.label.tolist(), block=50)
fime_use["group"] = groups
ok = fime_use.n.values > 0
gtr, gte = LK.group_split(fime_use.group.values[ok], fime_use.label.values[ok], test_size=0.3, seed=SEED)
part = np.array(["?"] * len(fime_use), dtype=object)
idx_ok = np.where(ok)[0]; part[idx_ok[gtr]] = "train"; part[idx_ok[gte]] = "test"
for i, ws in enumerate(loaded):
    if ws:
        add(ws, "scream" if fime_use.label[i] == "women" else "other", "fime", "fime:" + fime_use.group[i], part[i])
print("Fime grouping:", how)

# --- Nonspeech7k: the authors' train/test split; class from their metadata
def ns_meta(p):
    m = pd.read_csv(p)
    fcol = next(c for c in m.columns if m[c].astype(str).str.lower().str.endswith(".wav").mean() > 0.5)
    lcol = next(c for c in m.columns if c != fcol and m[c].astype(str).str.lower().str.contains(
        "scream|cry|laugh|breath|cough|sneez|yawn").mean() > 0.5)
    return m[[fcol, lcol]].rename(columns={fcol: "file", lcol: "label"})
def ns_class(lab):
    l = str(lab).lower()
    return "scream" if "scream" in l else "cry" if "cry" in l else "laugh" if "laugh" in l else "other"
ns = pd.concat([ns_meta(os.path.join(NS_DIR, f"meta_{p}.csv")).assign(part=p) for p in NS_META
                if os.path.exists(os.path.join(NS_DIR, f"meta_{p}.csv"))])
ns["path"] = ns.file.map(lambda f: NS_INDEX.get(os.path.basename(str(f))))
ns = ns.dropna(subset=["path"]).reset_index(drop=True)
if QUICK and (ns.part == "train").sum() == 0:      # QUICK downloads only test.zip: split it 70/30 instead
    ns["part"] = np.where(rng.random(len(ns)) < 0.7, "train", "test")
ns["cls"] = ns.label.map(ns_class)
print("Nonspeech7k files by class:\n", ns.groupby(["part", "cls"]).size().unstack(fill_value=0))
ns_w = Parallel(n_jobs=-1)(delayed(load_windows)(p) for p in ns.path)
for i, ws in enumerate(ns_w):
    # files from the same YouTube/Freesound recording share the prefix before the first "_"
    add(ws, ns.cls[i], "nonspeech7k", "ns:" + os.path.basename(ns.path[i]).split("_")[0], ns.part[i])

# --- ESC-50: folds 1-3 for training (laughing -> laugh, others -> other); folds 4-5 kept for calibration
meta = pd.read_csv(os.path.join(ESC_DIR, "meta", "esc50.csv"))
meta = meta[~meta.category.isin(DANGERISH)]
esc_tr = meta[meta.fold <= 3]
esc_tr = esc_tr.sample(min(len(esc_tr), CAP // 2), random_state=SEED)
esc_w = Parallel(n_jobs=-1)(delayed(load_windows)(os.path.join(ESC_DIR, "audio", f), 2) for f in esc_tr.filename)
for (_, r), ws in zip(esc_tr.iterrows(), esc_w):
    add(ws, "laugh" if r.category == "laughing" else "other", "esc50", f"esc:{r.filename}", "train")

# --- LibriSpeech: 70% of speakers for training speech windows, the rest only for calibration streams
spk = sorted({os.path.basename(os.path.dirname(os.path.dirname(f))) for f in LS_FLAC})
rng.shuffle(spk)
spk_tr = set(spk[: max(1, int(0.7 * len(spk)))])
ls_tr = [f for f in LS_FLAC if os.path.basename(os.path.dirname(os.path.dirname(f))) in spk_tr]
_ls_tr = set(ls_tr)
ls_cal = [f for f in LS_FLAC if f not in _ls_tr]
ls_pick = list(rng.choice(ls_tr, min(len(ls_tr), CAP // 2), replace=False))
ls_w = Parallel(n_jobs=-1)(delayed(load_windows)(f, 2) for f in ls_pick)
for f, ws in zip(ls_pick, ls_w):
    add(ws, "speech", "librispeech", "ls:" + os.path.basename(f).split("-")[0], "train")

WIN = np.stack(wins)
D = pd.DataFrame(rows)
# validation = 15% of training groups (for tuning thresholds and choosing the vote rule)
trg = D.index[D.part == "train"].values
vtr, vva = LK.group_split(D.group.values[trg], D.cls.values[trg], test_size=0.15, seed=SEED)
D.loc[trg[vva], "part"] = "val"
print("\nWindows by part and class:\n", D.groupby(["part", "cls"]).size().unstack(fill_value=0))
print("\nWindows by source and class:\n", D.groupby(["source", "cls"]).size().unstack(fill_value=0))
D.groupby(["part", "source", "cls"]).size().rename("windows").reset_index().to_csv(os.path.join(OUT, "data_inventory.csv"), index=False)

# %% [markdown]
# ## 5. Features
# - Stage 1: MFCC + spectral-shape features (184 numbers) of the loudness-normalised window.
# - Stage 2: YAMNet embeddings (1,024 numbers; pretrained on AudioSet). If YAMNet cannot load, a 128-number log-mel
#   summary is used instead and the summary says so.

# %%
def feats(windows, kind):
    return AF.batch_features(windows, kind, normalize=True)
def par_feats(windows, kind, chunk=256):
    if len(windows) == 0:
        return np.zeros((0, 184 if kind == "mfcc_plus" else 1), np.float32)
    parts = Parallel(n_jobs=-1)(delayed(feats)(windows[i:i + chunk], kind) for i in range(0, len(windows), chunk))
    return np.concatenate(parts).astype(np.float32)

EMB_KIND = "melstats"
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
        _yam(tf.zeros(AF.SR, tf.float32))
        EMB_KIND = "yamnet"
    except Exception as e:
        print("YAMNet unavailable, using log-mel summary instead:", repr(e)[:200])

def melstats(w):
    m = AF.logmel(AF.normalize_rms(w))
    return np.concatenate([m.mean(axis=1), m.std(axis=1)]).astype(np.float32)

def embed(windows):
    if len(windows) == 0:
        return np.zeros((0, 1024 if EMB_KIND == "yamnet" else 128), np.float32)
    if EMB_KIND == "yamnet":
        return np.stack([_yam(tf.constant(AF.normalize_rms(w))).numpy() for w in windows]).astype(np.float32)
    return np.stack(Parallel(n_jobs=-1)(delayed(melstats)(w) for w in windows)).astype(np.float32)

t0 = time.time()
X1 = par_feats(WIN, "mfcc_plus")
X2 = embed(WIN)
print(f"features: stage 1 {X1.shape}, stage 2 ({EMB_KIND}) {X2.shape} in {time.time() - t0:.0f}s")

# %% [markdown]
# ## 6. Train the two stages and test them on held-out clips
# Stage 1 answers "distress or not" (scream or cry vs everything else); stage 2 names the sound (5 classes).
# Both use class weights so the smaller classes count as much as the big ones.

# %%
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import roc_auc_score, f1_score, confusion_matrix, classification_report

y_dis = D.cls.isin(DISTRESS).astype(int).values
y_cls = D.cls.map({c: i for i, c in enumerate(CLASSES)}).values
TR, VA, TE = (np.where(D.part == p)[0] for p in ("train", "val", "test"))

def fit_stage1(idx):
    m = RandomForestClassifier(n_estimators=300, min_samples_leaf=2, class_weight="balanced_subsample",
                               n_jobs=-1, random_state=SEED)
    return m.fit(X1[idx], y_dis[idx])
def fit_stage2(idx):
    m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, C=0.5, class_weight="balanced"))
    return m.fit(X2[idx], y_cls[idx])
def s2_distress(m, X):
    p = m.predict_proba(X)
    return p[:, [CLASSES.index(c) for c in DISTRESS]].sum(axis=1)

S1, S2 = fit_stage1(TR), fit_stage2(TR)
rows = []
for src in ["all", "fime", "nonspeech7k"]:
    idx = TE if src == "all" else TE[D.source.values[TE] == src]
    if len(np.unique(y_dis[idx])) < 2: continue
    for name, p in [("stage 1: MFCC+ RF", S1.predict_proba(X1[idx])[:, 1]),
                    (f"stage 2: {EMB_KIND} LR", s2_distress(S2, X2[idx]))]:
        rows.append({"test_source": src, "model": name, "n": len(idx), "auroc_distress": roc_auc_score(y_dis[idx], p),
                     "recall@0.5": float((p[y_dis[idx] == 1] >= 0.5).mean()),
                     "false_pos@0.5": float((p[y_dis[idx] == 0] >= 0.5).mean())})
clip_table = pd.DataFrame(rows).round(3)
pred = S2.predict(X2[TE])
cm = pd.DataFrame(confusion_matrix(y_cls[TE], pred, labels=range(len(CLASSES))), index=CLASSES, columns=CLASSES)
macro_f1 = f1_score(y_cls[TE], pred, average="macro")
print(clip_table.to_string(index=False)); print(f"\nstage 2 macro-F1 over 5 classes: {macro_f1:.3f}\n", cm)
clip_table.to_csv(os.path.join(OUT, "table1_clip_level.csv"), index=False)
cm.to_csv(os.path.join(OUT, "table1b_confusion_stage2.csv"))

# %% [markdown]
# ## 7. Leave-one-source-out: does it work on screams from a source it never saw?
# We retrain without one scream source and test on that source's screams (against its own non-distress clips).
# A big drop means the model learned the dataset, not the sound.

# %%
loso = []
for held in ["fime", "nonspeech7k"]:
    tr_idx = TR[~((D.source.values[TR] == held) & (y_dis[TR] == 1))]          # drop that source's distress only
    te_idx = TE[D.source.values[TE] == held]
    if len(np.unique(y_dis[te_idx])) < 2: continue
    m1, m2 = fit_stage1(tr_idx), fit_stage2(tr_idx)
    for name, full, part_m in [("stage 1: MFCC+ RF", S1.predict_proba(X1[te_idx])[:, 1], m1.predict_proba(X1[te_idx])[:, 1]),
                               (f"stage 2: {EMB_KIND} LR", s2_distress(S2, X2[te_idx]), s2_distress(m2, X2[te_idx]))]:
        loso.append({"held_out_scream_source": held, "model": name,
                     "auroc_with_source": roc_auc_score(y_dis[te_idx], full),
                     "auroc_without_source": roc_auc_score(y_dis[te_idx], part_m)})
loso_table = pd.DataFrame(loso).round(3)
print(loso_table.to_string(index=False))
loso_table.to_csv(os.path.join(OUT, "table5_leave_one_source_out.csv"), index=False)

# %% [markdown]
# ## 8. Streams: calibration audio, DESED test audio, validation and test walks
# Every long recording is cut into 1-s windows (hop 0.5 s); both stages score every window. Near-silent windows
# score 0. **Calibration audio** = ESC-50 folds 4-5 + LibriSpeech speakers never used in training (about 1-2 h).
# **Test audio** = the 610 DESED clips Stampa et al. used. Walks = 30 s of background with a 3-s scream mixed in.

# %%
def _stream_windows(y):
    return AF.frame_windows(AF.fix_length(y, max(len(y), AF.SR)))

def _stage1_feats(y):
    w = _stream_windows(y)
    return feats(w, "mfcc_plus"), AF.quiet_mask(w)

def score_many(ys, batch=100):
    """Both stages for many recordings, in batches (memory): stage-1 features in parallel, then each model once."""
    if len(ys) > batch:
        out = []
        for i in range(0, len(ys), batch):
            out += score_many(ys[i:i + batch], batch)
        return out
    f1 = Parallel(n_jobs=-1)(delayed(_stage1_feats)(y) for y in ys)
    sizes = [len(q) for _, q in f1]
    all_w = np.concatenate([_stream_windows(y) for y in ys]) if ys else np.zeros((0, AF.SR), np.float32)
    s1 = S1.predict_proba(np.concatenate([f for f, _ in f1]))[:, 1]
    s2 = s2_distress(S2, embed(all_w))
    q = np.concatenate([q for _, q in f1])
    s1[q], s2[q] = 0.0, 0.0
    out, i = [], 0
    for n in sizes:
        out.append((s1[i:i + n], s2[i:i + n])); i += n
    return out

# calibration audio
esc_cal = meta[meta.fold >= 4]
if QUICK: esc_cal = esc_cal.sample(min(len(esc_cal), 80), random_state=SEED)
cal_audio = [AF.load_audio(os.path.join(ESC_DIR, "audio", f)) for f in esc_cal.filename]
ls_cal_files = list(rng.permutation(ls_cal))
chunk, total = [], 0.0
LS_CAL_S = 3600 if not QUICK else 300
for f in ls_cal_files:                      # LibriSpeech calibration streams of about 60 s each
    chunk.append(AF.load_audio(f))
    if sum(len(c) for c in chunk) >= 60 * AF.SR:
        cal_audio.append(np.concatenate(chunk)); total += len(cal_audio[-1]) / AF.SR; chunk = []
    if total >= LS_CAL_S: break
t0 = time.time()
CAL = score_many(cal_audio)
cal_durs = [AL.stream_duration_s(len(s[0])) for s in CAL]
print(f"calibration audio {sum(cal_durs) / 3600:.2f} h scored in {time.time() - t0:.0f}s")

# DESED test audio (the 610 clips in Stampa et al.'s manifest)
man = pd.read_csv(MANIFEST)
if "included_in_evaluation" in man.columns:
    man = man[man.included_in_evaluation.astype(str).str.lower().isin(["true", "1", "yes"])]
want = man.relative_path.map(os.path.basename)
desed_names = [f for f in want if f in DESED_INDEX]
if QUICK: desed_names = desed_names[:80]
desed_audio = [AF.load_audio(DESED_INDEX[f]) for f in desed_names]
t0 = time.time()
DES = score_many(desed_audio)
des_durs = [AL.stream_duration_s(len(s[0])) for s in DES]
print(f"DESED: {len(DES)} clips, {sum(des_durs) / 3600:.2f} h scored in {time.time() - t0:.0f}s")

# walks: kept as recipes (which background clips, which scream windows, where, how loud) and mixed only when
# scored, so thousands of walks never sit in memory at once
def make_walks(n_bg, n_scream, n, snrs, seed, source=None):
    r = np.random.default_rng(seed)
    out = []
    for i in range(n):
        bg_idx = r.choice(n_bg, 3)
        ev_idx = r.choice(n_scream, 3, replace=n_scream < 3)
        start = float(r.uniform(5, 22))
        for snr in snrs:
            out.append({"snr": snr, "start": start, "bg": bg_idx, "ev": ev_idx, "source": source})
    return out

def render(w, bg_pool, scream_wins):
    bg = np.concatenate([AF.fix_length(bg_pool[j], 10 * AF.SR) for j in w["bg"]])
    ev = np.concatenate([scream_wins[j] for j in w["ev"]])
    return AF.mix_at_snr(bg, ev, int(w["start"] * AF.SR), w["snr"])

def score_walks(walks, bg_pool, pools, batch=100):
    out = []
    for i in range(0, len(walks), batch):
        part = walks[i:i + batch]
        out += score_many([render(w, bg_pool, pools[w["source"]]) for w in part], batch)
    return out

val_scream = WIN[np.where((D.part == "val") & (D.cls == "scream"))[0]]
VAL_WALKS = make_walks(len(cal_audio), len(val_scream), N_VAL_WALKS, [0, 5], SEED + 1, source="val")
t0 = time.time()
VAL = score_walks(VAL_WALKS, cal_audio, {"val": val_scream})
print(f"validation walks: {len(VAL_WALKS)} scored in {time.time() - t0:.0f}s")

TEST_POOLS, TEST_WALKS = {}, []
for k, src in enumerate(["fime", "nonspeech7k"]):
    pool = WIN[np.where((D.part == "test") & (D.cls == "scream") & (D.source == src))[0]]
    if len(pool) >= 3:
        TEST_POOLS[src] = pool
        TEST_WALKS += make_walks(len(desed_audio), len(pool), N_WALKS, SNRS_DB, SEED + 2 + k, source=src)
t0 = time.time()
TW = score_walks(TEST_WALKS, desed_audio, TEST_POOLS)
print(f"test walks: {len(TEST_WALKS)} scored in {time.time() - t0:.0f}s")

# %% [markdown]
# ## 9. Joint tuning under a false-alarm budget (calibration audio + validation walks only)
# Three detectors are tuned the same way:
# - **Stage 1 only** (one random forest), - **Stage 2 only** (YAMNet + LR), - **Two-stage** (stage 2 counts only
#   where stage 1 also fired).
# For every vote rule (and, for two-stage, every stage-1 setting) we pick the lowest stage-2 threshold that keeps
# false alarms on calibration audio within the budget, then keep the setting that catches the most validation screams.

# %%
CAL_GRID = np.unique(np.concatenate([np.linspace(0.05, 0.99, 95), 1 - np.logspace(-2, -5, 31)]))
val_dis_s1 = S1.predict_proba(X1[VA][y_dis[VA] == 1])[:, 1]
# stage-1 settings to try: fixed low values (permissive gate) plus the levels that keep 99/95/90% of clean
# validation distress windows
T1_OPTIONS = sorted({0.1, 0.2, 0.3} | {round(float(np.quantile(val_dis_s1, q)), 3) for q in (0.01, 0.05, 0.10)})

def combine(s, method, t1):
    s1, s2 = s
    if method == "stage 1 only": return s1
    if method == "stage 2 only": return s2
    return np.where(s1 >= t1, s2, 0.0)

def detection(scored, walks, rule, method, t1, snr=None):
    hits = [AL.event_detected(combine(s, method, t1), rule, w["start"], w["start"] + 3.0)
            for s, w in zip(scored, walks) if snr is None or w["snr"] == snr]
    return float(np.mean(hits)) if hits else float("nan")

CHOSEN = {}
for method in ["stage 1 only", "stage 2 only", "two-stage"]:
    for b in BUDGETS:
        best = None
        for (k, n) in VOTE_OPTIONS:
            for t1 in (T1_OPTIONS if method == "two-stage" else [0.0]):
                streams = [combine(s, method, t1) for s in CAL]
                rule = AL.calibrate_threshold(streams, b, k, n, REFRACTORY_S, grid=CAL_GRID, durations_s=cal_durs)
                if rule.threshold >= 1.0: continue
                det = detection(VAL, VAL_WALKS, rule, method, t1)
                cal_fa = AL.false_alarm_stats(streams, rule, cal_durs)["fa_per_hour"]
                key = (det, -cal_fa)                   # most screams caught; ties -> fewer calibration false alarms
                if best is None or key > best["key"]:
                    best = {"rule": rule, "t1": t1, "val_detection": det, "cal_fa": cal_fa, "key": key}
        if best:
            CHOSEN[(method, b)] = best
            r = best["rule"]
            print(f"{method:13s} budget {b:g}/h -> vote {r.k}/{r.n}, t2 {r.threshold:.4f}, t1 {best['t1']:.3f}, "
                  f"validation detection {best['val_detection']:.2f}")
        else:
            print(f"{method:13s} budget {b:g}/h -> no setting meets the budget on calibration audio")

# %% [markdown]
# ## 10. Test: false alarms per hour on DESED and screams caught in test walks
# Nothing here was used for tuning. Stampa et al. (2026) reported about 95 false alarms/h on the same 610 clips.

# %%
fa_rows, walk_rows = [], []
for (method, b), c in CHOSEN.items():
    rule, t1 = c["rule"], c["t1"]
    st = AL.false_alarm_stats([combine(s, method, t1) for s in DES], rule, des_durs)
    per_clip = [len(AL.alarm_times(combine(s, method, t1), rule)) / (d / 3600) for s, d in zip(DES, des_durs)]
    lo, hi = AL.bootstrap_ci(per_clip)
    fa_rows.append({"method": method, "budget_per_h": b, "vote": f"{rule.k}/{rule.n}", "t1": round(t1, 3),
                    "t2": round(rule.threshold, 4), "DESED_FA_per_h": round(st["fa_per_hour"], 2),
                    "CI95": f"{lo:.1f}-{hi:.1f}", "clips_flagged_pct": round(st["clips_flagged_pct"], 1),
                    "budget_met": "yes" if st["fa_per_hour"] <= b else "no"})
    for src in sorted({w["source"] for w in TEST_WALKS}):
        sel = [i for i, w in enumerate(TEST_WALKS) if w["source"] == src]
        for snr in SNRS_DB:
            walk_rows.append({"method": method, "budget_per_h": b, "scream_source": src, "snr_db": snr,
                              "detected": detection([TW[i] for i in sel], [TEST_WALKS[i] for i in sel], rule, method, t1, snr)})
fa_rows.append({"method": "Stampa et al. 2026 (reported)", "DESED_FA_per_h": 95, "clips_flagged_pct": 26.4})
fa_table = pd.DataFrame(fa_rows)
walk_table = pd.DataFrame(walk_rows).pivot_table(index=["method", "budget_per_h", "scream_source"], columns="snr_db",
                                                 values="detected").round(3)
print(fa_table.to_string(index=False)); print(walk_table)
fa_table.to_csv(os.path.join(OUT, "table2_false_alarms.csv"), index=False)
walk_table.to_csv(os.path.join(OUT, "table3_detection_walks.csv"))

# %% [markdown]
# ## 11. What causes the remaining false alarms? (DESED event labels)
# DESED marks when each sound happens (speech, dishes, dog, vacuum cleaner, ...). For every false alarm of the
# two-stage detector we look up which sounds were active in the 3 s before it.

# %%
tsvs = [p for p in glob.glob(os.path.join(DESED_DIR, "**", "*.tsv"), recursive=True)]
ev = None
for p in tsvs:
    t = pd.read_csv(p, sep="\t")
    if {"filename", "onset", "offset", "event_label"} <= set(t.columns):
        ev = t if ev is None else pd.concat([ev, t])
cause_rows = []
if ev is not None:
    ev["filename"] = ev.filename.map(os.path.basename)
    by_file = {f: g for f, g in ev.groupby("filename")}
    for (method, b), c in CHOSEN.items():
        if method != "two-stage": continue
        for name, s in zip(desed_names, DES):
            for t in AL.alarm_times(combine(s, method, c["t1"]), c["rule"]):
                g = by_file.get(name)
                act = sorted(set(g[(g.onset <= t) & (g.offset >= t - 3.0)].event_label)) if g is not None else []
                cause_rows.append({"budget_per_h": b, "file": name, "alarm_s": t, "active_sounds": "+".join(act) or "none labelled"})
    causes = pd.DataFrame(cause_rows)
    if len(causes):
        summary_causes = causes.assign(sound=causes.active_sounds.str.split("+")).explode("sound") \
            .groupby(["budget_per_h", "sound"]).size().rename("false_alarms").reset_index() \
            .sort_values(["budget_per_h", "false_alarms"], ascending=[True, False])
        print(summary_causes.to_string(index=False))
        summary_causes.to_csv(os.path.join(OUT, "table4_false_alarm_causes.csv"), index=False)
    else:
        print("No false alarms on DESED for the two-stage detector.")
else:
    print("No DESED event-label file (.tsv) found; cause analysis skipped.")

# %% [markdown]
# ## 12. Trade-off figure (for reporting only: sweeps the threshold on test data)

# %%
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
fig, ax = plt.subplots(figsize=(7, 5))
sel0 = [i for i, w in enumerate(TEST_WALKS) if w["snr"] == 0]
for method in ["stage 1 only", "stage 2 only", "two-stage"]:
    c = CHOSEN.get((method, BUDGETS[-1]))
    if not c: continue
    xs, ys = [], []
    for thr in CAL_GRID[::3]:
        rule = AL.AlarmRule(float(thr), c["rule"].k, c["rule"].n, REFRACTORY_S)
        xs.append(AL.false_alarm_stats([combine(s, method, c["t1"]) for s in DES], rule, des_durs)["fa_per_hour"])
        ys.append(detection([TW[i] for i in sel0], [TEST_WALKS[i] for i in sel0], rule, method, c["t1"]))
    ax.plot(xs, ys, marker=".", label=f"{method} (vote {c['rule'].k}/{c['rule'].n})")
ax.axvline(95, ls="--", c="grey"); ax.text(96, 0.05, "Stampa et al.\n~95/h", fontsize=8)
for b in BUDGETS: ax.axvline(b, ls=":", c="k")
ax.set_xscale("symlog", linthresh=1); ax.set_xlabel("false alarms per hour on DESED (log scale)")
ax.set_ylabel("screams caught in test walks at 0 dB"); ax.set_ylim(0, 1); ax.legend(fontsize=8)
ax.set_title("HER360 F1 v3: detection vs false alarms")
fig.tight_layout(); fig.savefig(os.path.join(OUT, "fig1_tradeoff_v3.png"), dpi=150)

# %% [markdown]
# ## 13. Export for the backend, and a summary
# The backend gets the two-stage detector at the 5/h budget (stage 1 alone as a fallback if YAMNet cannot load there).

# %%
import joblib
EXP = os.path.join(OUT, "export"); os.makedirs(EXP, exist_ok=True)
joblib.dump(S1, os.path.join(EXP, "stage1_rf.joblib"))
joblib.dump(S2, os.path.join(EXP, "stage2_lr.joblib"))
def rule_dict(method, b):
    c = CHOSEN.get((method, b))
    return None if not c else {"threshold": c["rule"].threshold, "k": c["rule"].k, "n": c["rule"].n,
                               "refractory_s": REFRACTORY_S, "t1": c["t1"]}
cfg = {
    "created": time.strftime("%Y-%m-%d %H:%M"), "version": "v3", "mode": "two_stage", "quick_run": QUICK,
    "classes": CLASSES, "distress": DISTRESS, "embedding": EMB_KIND,
    "features": {"mfcc_kind": "mfcc_plus", "normalize": True, "silence_gate": True},
    "stage1_model": "stage1_rf.joblib", "stage2_model": "stage2_lr.joblib",
    "rules": {f"{m}@{b:g}": rule_dict(m, b) for m in ["stage 1 only", "stage 2 only", "two-stage"] for b in BUDGETS},
    "default": {"method": "two-stage", "budget_per_hour": BUDGETS[-1]},
    "fallback": {"method": "stage 1 only", "budget_per_hour": BUDGETS[-1]},
}
json.dump(cfg, open(os.path.join(EXP, "alarm_config.json"), "w"), indent=2)

def fa(method, b):
    r = fa_table[(fa_table.method == method) & (fa_table.budget_per_h == b)]
    return f"{r.DESED_FA_per_h.iloc[0]:.1f}/h (budget {'met' if r.budget_met.iloc[0] == 'yes' else 'NOT met'})" if len(r) else "n/a"
def det(method, b, snr):
    try: return f"{100 * walk_table.loc[(method, b)][snr].mean():.0f}%"
    except Exception: return "n/a"
lines = [f"## F1 v3 run {time.strftime('%Y-%m-%d')} ({'QUICK test' if QUICK else 'full'}; stage 2 = {EMB_KIND})",
         f"- Training windows: {int((D.part == 'train').sum())} from {D.source.nunique()} sources; "
         f"stage-2 macro-F1 over 5 classes on test clips: {macro_f1:.3f}.",
         "- DESED false alarms (Stampa et al.: ~95/h) and screams caught at 0 / +5 dB (mean over scream sources):"]
for m in ["stage 1 only", "stage 2 only", "two-stage"]:
    for b in BUDGETS:
        lines.append(f"  - {m}, budget {b:g}/h: {fa(m, b)}; caught {det(m, b, 0)} / {det(m, b, 5)}")
if len(loso_table):
    lines.append("- Leave-one-source-out AUROC (with -> without that source's screams in training): " + "; ".join(
        f"{r.held_out_scream_source} {r.model.split(':')[0]}: {r.auroc_with_source:.2f} -> {r.auroc_without_source:.2f}"
        for r in loso_table.itertuples()))
lines.append(f"\nEverything saved in {OUT}")
summary = "\n".join(lines)
open(os.path.join(OUT, "summary.md"), "w").write(summary + "\n")
print(summary)
