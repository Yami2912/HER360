# %% [markdown]
# # HER360 Safety F1: how often would Walk With Me cry wolf on a real Indian walk?
#
# **Data:** about 50 minutes recorded by the module owner on 18 Dec 2026, walking from the railway station to college
# (autos, horns, cars, dogs, tempos, trucks, buses, some talking). It contains no screams. Kept private: it has
# bystanders' voices, so it is used only to compute scores and is never published.
#
# **What this notebook measures (no training of new models):**
# 1. **Out of the box:** false alarms per hour on the street walk for the v3 detectors exactly as calibrated before
#    (on ESC-50 + LibriSpeech), plus YAMNet's own AudioSet scream score and the fused score used in the live demo.
# 2. **Route calibration:** thresholds and vote rule set on the **odd minutes** of the walk, false alarms counted on
#    the **even minutes** (so both contain traffic, quiet stretches and talking). This is what the app's background
#    calibration does, measured honestly.
# 3. **Screams on a real Indian street:** held-out test screams (Fime test split + Nonspeech7k test set, never used
#    in training) mixed into 30-s stretches of the even minutes at -5/0/+5/+10 dB, scored with the route-calibrated rules.
# 4. **What triggers it:** 3-s clips around each false alarm are saved so you can listen and name the cause
#    (horn, dog, brakes, ...). Fill in `street_false_alarms/labels.csv` and re-run the last cell for the table.
#
# **Run on Kaggle:** add your her360-safety-data dataset (Fime zip, code zip) **and** a dataset with the street
# recording(s) (any format: m4a, mp3, wav, ...) **and** the v3 export (`stage1_rf.joblib`, `stage2_lr.joblib`,
# `alarm_config.json`; the her360_safety_models_v3.zip). Internet ON. About 20-30 min on CPU.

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
BUDGETS = [1.0, 5.0]                     # false alarms per hour
VOTE_OPTIONS = [(2, 4), (3, 4), (4, 6), (5, 8)]
REFRACTORY_S = 10.0
SNRS_DB = [-5, 0, 5, 10]
N_WALKS = 150 if not QUICK else 20       # per scream source and loudness
MIN_STREET_S = 60                        # audio files at least this long count as street recordings
NEW_PLACE_WORDS = ["campus"]             # recordings whose file name contains one of these: a NEW place, test only
OWN_SCREAM_WORDS = ["scream", "help", "bachao", "chhodo"]   # your own consented recordings of screams / help calls
MAX_STREET_MIN = None                    # e.g. 10 to use only the first 10 minutes (QUICK uses 6)
STREET_EXT = (".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".opus", ".amr", ".3gp", ".mp4", ".webm")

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
OUT = os.path.join(OUT_ROOT, "results_F1_street")
os.makedirs(WORK, exist_ok=True); os.makedirs(OUT, exist_ok=True)
FIME_ZIP = os.path.join(DATA_ROOT, "fime_danger_audio.zip")
print("Colab:", IN_COLAB, "| Kaggle:", IN_KAGGLE, "| QUICK:", QUICK, "| results:", OUT)

# %% [markdown]
# ## 2. Get the code and the data
# **You do this once, by hand:**
# 1. Open https://data.mendeley.com/datasets/gfvsdtnf3v/1 and click **Download All**.
# 2. Colab: put the zip (any name; no need to unzip) in `My Drive/HER360_safety_data/`.
#    Kaggle: upload the zip as a private Kaggle dataset and add it to this notebook (Add Input).
# 3. Add your street recording(s) and the v3 export as inputs too (see the top of the notebook).
#
# The cell below loads the HER360 Safety code (her360_safety_code.zip) and finds the Fime dataset. Nonspeech7k's
# test set (222 MB) is downloaded in step 3. ESC-50 and DESED are not needed here.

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

def index_wavs(root):
    """file name -> path for every .wav under root, wherever the archive put it."""
    idx = {}
    for d, _, fs in os.walk(root, followlinks=True):
        for f in fs:
            if f.lower().endswith(".wav"): idx[f] = os.path.join(d, f)
    return idx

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
# ## 2b. Fime test screams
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



# %%
def extract(archive, dest):
    os.makedirs(dest, exist_ok=True)
    if archive.endswith(".zip"):
        zipfile.ZipFile(archive).extractall(dest)
    else:
        tarfile.open(archive).extractall(dest)

# %% [markdown]
# ## 3. The street recording(s), the v3 models and the held-out test screams

# %%
from joblib import Parallel, delayed
import joblib, librosa
rng = np.random.default_rng(SEED)
FFMPEG = shutil.which("ffmpeg")
if not FFMPEG:
    sh("pip -q install imageio-ffmpeg")
    import imageio_ffmpeg; FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

def ffmpeg_decode(path, seconds=None):
    """Any phone format (m4a, mp3, aac, opus, ...) -> 16 kHz mono float32, via ffmpeg."""
    cmd = [FFMPEG, "-v", "error", "-i", path] + (["-t", str(seconds)] if seconds else []) + \
          ["-ac", "1", "-ar", str(AF.SR), "-f", "f32le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()

def duration_s(path):
    try:
        return float(sf.info(path).duration)
    except Exception:
        return len(ffmpeg_decode(path)) / AF.SR

# street recordings: long audio files anywhere in the inputs, except the Fime / Nonspeech7k / code folders
skip = (os.path.abspath(FIME_DIR), os.path.join(WORK, ""), "her360_safety_code")
cands = [f for f in glob.glob(os.path.join(DATA_ROOT, "**", "*"), recursive=True)
         if f.lower().endswith(STREET_EXT) and not any(s in os.path.abspath(f) for s in skip)
         and "Danger Detection" not in f]
STREET, NEW_PLACE, OWN = [], [], []
for f in sorted(cands):
    name = os.path.basename(f).lower()
    if any(w in name for w in OWN_SCREAM_WORDS):
        OWN.append(f); continue                           # any length
    try:
        d = duration_s(f)
    except Exception:
        continue
    if d >= MIN_STREET_S:
        (NEW_PLACE if any(w in name for w in NEW_PLACE_WORDS) else STREET).append((f, d))
print("street recordings (calibration + test):", [(os.path.basename(f), round(d / 60, 1)) for f, d in STREET])
print("new place (test only):", [(os.path.basename(f), round(d / 60, 1)) for f, d in NEW_PLACE])
print("own scream / help recordings:", len(OWN))
assert STREET, "No street recording found: add the dataset with your recording (any audio file over 1 minute)."

def load_any(path):
    return AF.fix_scale(ffmpeg_decode(path))
street = np.concatenate([load_any(f) for f, _ in STREET])
lim = 6 if QUICK else MAX_STREET_MIN
if lim: street = street[: int(lim * 60 * AF.SR)]
# Alternate minutes: odd minutes calibrate, even minutes test. Both then contain every kind of stretch of the walk
# (the first full run split the walk in halves, and nearly all the talking fell in the second half, so thresholds
# tuned on the quiet first half did not hold; see the findings log, 18 Dec 2026).
SPLIT = "alternate minutes"
mins = [street[i:i + 60 * AF.SR] for i in range(0, len(street), 60 * AF.SR)]
CAL_AUDIO = np.concatenate(mins[0::2]); TEST_AUDIO = np.concatenate(mins[1::2])
print(f"street audio: {len(street) / AF.SR / 60:.1f} min -> route calibration {len(CAL_AUDIO) / AF.SR / 60:.1f} min "
      f"(odd minutes), test {len(TEST_AUDIO) / AF.SR / 60:.1f} min (even minutes); RMS {AF.rms(street):.4f}")

# v3 export
cfgs = [p for p in glob.glob(os.path.join(DATA_ROOT, "**", "alarm_config.json"), recursive=True)
        if json.load(open(p)).get("version") == "v3"]
assert cfgs, "No v3 export found: add her360_safety_models_v3.zip (alarm_config.json + stage1/stage2 .joblib) as an input."
EXP = os.path.dirname(cfgs[0]); CFG = json.load(open(cfgs[0]))
S1 = joblib.load(os.path.join(EXP, CFG["stage1_model"])); S2 = joblib.load(os.path.join(EXP, CFG["stage2_model"]))
CLASSES, DISTRESS = CFG["classes"], CFG["distress"]
print("v3 export:", EXP, "| created", CFG["created"])

# YAMNet: embeddings for stage 2, and its own AudioSet distress scores
AUDIOSET_DISTRESS = ["Screaming", "Yell", "Crying, sobbing", "Wail, moan", "Battle cry", "Whimper"]
if os.environ.get("HER360_FAKE_YAMNET") == "1":
    # offline pipeline test only (never on Kaggle): a stand-in with YAMNet's output shapes
    YNAMES = [f"class {i}" for i in range(521)]; YNAMES[11] = "Screaming"; YNAMES[0] = "Speech"
    def yam(w):
        m = AF.logmel(w); sc = np.zeros(521, np.float32); sc[11] = float(np.clip(m[40:].mean() / 80 + 1, 0, 1))
        return np.resize(np.concatenate([m.mean(1), m.std(1)]), 1024).astype(np.float32), sc
else:
    try:
        import tensorflow_hub as hub
    except ImportError:
        sh("pip -q install tensorflow_hub"); import tensorflow_hub as hub
    import tensorflow as tf, csv
    yamnet = hub.load("https://tfhub.dev/google/yamnet/1")
    YNAMES = [r["display_name"] for r in csv.DictReader(open(yamnet.class_map_path().numpy().decode()))]
    @tf.function(input_signature=[tf.TensorSpec(shape=[None], dtype=tf.float32)])
    def _yam_tf(w):
        sc, emb, _ = yamnet(w)
        return tf.reduce_mean(emb, axis=0), tf.reduce_max(sc, axis=0)
    def yam(w):
        e, sc = _yam_tf(tf.constant(np.asarray(w, np.float32)))
        return e.numpy(), sc.numpy()
YD = [YNAMES.index(c) for c in AUDIOSET_DISTRESS if c in YNAMES]

# held-out test screams: Nonspeech7k test set (official split) and the Fime test part of v3's group split
def windows_of(y, max_n=3):
    if len(y) <= AF.SR: return [AF.fix_length(y)]
    w = AF.frame_windows(y)
    return list(w) if len(w) <= max_n else [w[i] for i in np.linspace(0, len(w) - 1, max_n).round().astype(int)]
def load_windows(path, max_n=3):
    try:
        y = AF.load_audio(path)
        return [w for w in windows_of(y, max_n) if not AF.quiet_mask([w])[0]] if len(y) else []
    except Exception:
        return []

NS_DIR = os.path.join(WORK, "nonspeech7k")
if len(index_wavs(NS_DIR)) < (100 if QUICK else 500):
    z = download("https://zenodo.org/records/6967442/files/test.zip?download=1", os.path.join(WORK, "ns7k_test.zip"))
    extract(z, os.path.join(NS_DIR, "test"))
meta_p = download("https://zenodo.org/records/6967442/files/metadata%20of%20test%20set.csv?download=1",
                  os.path.join(NS_DIR, "meta_test.csv"))
m = pd.read_csv(meta_p)
fcol = next(c for c in m.columns if m[c].astype(str).str.lower().str.endswith(".wav").mean() > 0.5)
lcol = next(c for c in m.columns if c != fcol and m[c].astype(str).str.lower().str.contains("scream|cry|laugh").mean() > 0.3)
NS_INDEX = index_wavs(NS_DIR)
ns_scream_files = [NS_INDEX[os.path.basename(f)] for f, l in zip(m[fcol], m[lcol])
                   if "scream" in str(l).lower() and os.path.basename(str(f)) in NS_INDEX]
POOLS = {"nonspeech7k": np.stack([w for f in ns_scream_files for w in load_windows(f)])}

# reproduce v3's Fime group split (same code and seed) so only its test part is used
fime_use = fime[fime.label.isin(["women", "normal"])].reset_index(drop=True)
loaded = Parallel(n_jobs=-1)(delayed(load_windows)(p, 1) for p in fime_use.path)
ok = np.array([len(x) > 0 for x in loaded])
groups, how = LK.choose_grouping(fime_use.path.tolist(), fime_use.label.tolist(), block=50)
gtr, gte = LK.group_split(np.array(groups)[ok], fime_use.label.values[ok], test_size=0.3, seed=SEED)
idx_ok = np.where(ok)[0]
women = fime_use.label.values == "women"
POOLS["fime"] = np.stack([loaded[i][0] for i in idx_ok[gte] if women[i]])
VAL_POOL = np.stack([loaded[i][0] for i in idx_ok[gtr] if women[i]])   # training-side screams: only to pick the vote rule
# your own screams: the loudest 1-s windows of each recording (consented recordings, kept private)
OWN_AUDIO = []
for f in OWN:
    try:
        y = load_any(f)
    except Exception:
        continue
    if len(y) >= AF.SR // 2:
        OWN_AUDIO.append((os.path.basename(f), y))
own_w = []
for _, y in OWN_AUDIO:
    w = AF.frame_windows(AF.fix_length(y, max(len(y), AF.SR)))
    own_w += [w[i] for i in np.argsort([AF.rms(x) for x in w])[::-1][:2]]
if len(own_w) >= 3:
    POOLS["own recordings"] = np.stack(own_w)
print({k: len(v) for k, v in POOLS.items()}, "| validation screams (Fime train side):", len(VAL_POOL))

# %% [markdown]
# ## 4. Score everything once
# For every 1-s window (hop 0.5 s): stage 1 (MFCC+ random forest), stage 2 (YAMNet embedding + 5-class LR, scream+cry
# probability), YAMNet's AudioSet distress score. Near-silent windows score 0.

# %%
def stage1_feats(y):
    w = AF.frame_windows(AF.fix_length(y, max(len(y), AF.SR)))
    return AF.batch_features(w, "mfcc_plus", normalize=True), AF.quiet_mask(w)

def score_many(ys, batch=60):
    out = []
    for b in range(0, len(ys), batch):
        part = ys[b:b + batch]
        f1 = Parallel(n_jobs=-1)(delayed(stage1_feats)(y) for y in part)
        sizes = [len(q) for _, q in f1]
        s1 = S1.predict_proba(np.concatenate([f for f, _ in f1]))[:, 1]
        embs, ascores = [], []
        for y in part:
            for w in AF.frame_windows(AF.fix_length(y, max(len(y), AF.SR))):
                e, _ = yam(AF.normalize_rms(w))
                _, sc = yam(np.clip(w, -1, 1).astype(np.float32))
                embs.append(e); ascores.append(sc)
        P = S2.predict_proba(np.stack(embs))
        s2 = P[:, [CLASSES.index(c) for c in DISTRESS]].sum(axis=1)
        A = np.stack(ascores)
        aud, top = A[:, YD].max(axis=1), A.argmax(axis=1)
        q = np.concatenate([q for _, q in f1])
        s1[q] = s2[q] = aud[q] = 0.0
        i = 0
        for n in sizes:
            out.append({"s1": s1[i:i + n], "s2": s2[i:i + n], "aud": aud[i:i + n], "top": top[i:i + n]}); i += n
    return out

def segments(y, seconds=60):
    n = int(seconds * AF.SR)
    return [y[i:i + n] for i in range(0, len(y), n) if len(y[i:i + n]) >= AF.SR]

t0 = time.time()
CAL = score_many(segments(CAL_AUDIO)); TST = score_many(segments(TEST_AUDIO))
cal_durs = [AL.stream_duration_s(len(s["s1"])) for s in CAL]; tst_durs = [AL.stream_duration_s(len(s["s1"])) for s in TST]
print(f"street scored in {time.time() - t0:.0f}s")

T1_V3 = CFG["rules"].get("two-stage@5", {}).get("t1", 0.2) if CFG["rules"].get("two-stage@5") else 0.2
METHODS = {
    "stage 1 only": lambda s, t1: s["s1"],
    "stage 2 only": lambda s, t1: s["s2"],
    "two-stage": lambda s, t1: np.where(s["s1"] >= t1, s["s2"], 0.0),
    "YAMNet AudioSet only": lambda s, t1: s["aud"],
    "fused (two-stage or AudioSet)": lambda s, t1: np.maximum(np.where(s["s1"] >= t1, s["s2"], 0.0), s["aud"]),
}

# walks: 30-s stretches of street audio with a 3-s test scream mixed in
def make_walks(bg, pool, n, seed, source):
    r = np.random.default_rng(seed); L = 30 * AF.SR
    out = []
    for i in range(n):
        st = int(r.integers(0, max(1, len(bg) - L))); ev = r.choice(len(pool), 3, replace=len(pool) < 3)
        start = float(r.uniform(5, 22))
        for snr in SNRS_DB:
            out.append({"bg": st, "ev": ev, "start": start, "snr": snr, "source": source})
    return out
def render(w, bg, pool):
    b = AF.fix_length(bg[w["bg"]: w["bg"] + 30 * AF.SR], 30 * AF.SR)
    return AF.mix_at_snr(b, np.concatenate([pool[j] for j in w["ev"]]), int(w["start"] * AF.SR), w["snr"])
def score_walks(walks, bg, pools):
    out = []
    for i in range(0, len(walks), 60):
        part = walks[i:i + 60]
        out += score_many([render(w, bg, pools[w["source"]]) for w in part])
    return out

VAL_WALKS = [w for w in make_walks(CAL_AUDIO, VAL_POOL, max(20, N_WALKS // 2), SEED + 1, "val") if w["snr"] in (0, 5)]
VALS = score_walks(VAL_WALKS, CAL_AUDIO, {"val": VAL_POOL})
TEST_WALKS = []
for k, (src, pool) in enumerate(POOLS.items()):
    TEST_WALKS += make_walks(TEST_AUDIO, pool, N_WALKS, SEED + 2 + k, src)
t0 = time.time()
TW = score_walks(TEST_WALKS, TEST_AUDIO, POOLS)
print(f"walks scored: {len(VAL_WALKS)} validation, {len(TEST_WALKS)} test in {time.time() - t0:.0f}s")

def detection(scored, walks, method, t1, rule, snr=None, source=None):
    f = METHODS[method]
    hits = [AL.event_detected(f(s, t1), rule, w["start"], w["start"] + 3.0) for s, w in zip(scored, walks)
            if (snr is None or w["snr"] == snr) and (source is None or w["source"] == source)]
    return float(np.mean(hits)) if hits else float("nan")

# %% [markdown]
# ## 5. Out of the box: v3 as calibrated before (on ESC-50 + LibriSpeech), on this street walk

# %%
rows = []
for key, r in CFG["rules"].items():
    if not r: continue
    method, b = key.split("@")
    rule = AL.AlarmRule(r["threshold"], r["k"], r["n"], r["refractory_s"])
    allst = CAL + TST; alld = cal_durs + tst_durs
    st = AL.false_alarm_stats([METHODS[method](s, r["t1"]) for s in allst], rule, alld)
    rows.append({"method": method, "calibrated_for_per_h": float(b), "vote": f"{r['k']}/{r['n']}", "threshold": r["threshold"],
                 "street_FA_per_h": round(st["fa_per_hour"], 2), "false_alarms": st["n_alarms"],
                 "minutes": round(sum(alld) / 60, 1),
                 "screams_caught_0dB": round(detection(TW, TEST_WALKS, method, r["t1"], rule, snr=0), 3)})
oob = pd.DataFrame(rows)
print(oob.to_string(index=False))
oob.to_csv(os.path.join(OUT, "table1_out_of_the_box.csv"), index=False)

# %% [markdown]
# ## 6. Route calibration: tune on the odd minutes of the walk, test on the even minutes
# For each detector and budget: every vote rule (and, for two-stage, a few stage-1 levels) gets the lowest threshold
# that keeps the odd minutes within budget; we keep the one that catches most validation screams (training-side Fime
# screams mixed into the odd minutes). Then false alarms and test-scream detection are counted on the even minutes.

# %%
GRID = np.unique(np.concatenate([np.linspace(0.05, 0.99, 95), 1 - np.logspace(-2, -5, 31)]))
T1S = sorted({0.1, 0.2, 0.3, round(float(T1_V3), 3)})
CHOSEN, rc_rows, walk_rows = {}, [], []
for method in METHODS:
    uses_t1 = method in ("two-stage", "fused (two-stage or AudioSet)")
    for b in BUDGETS:
        best = None
        for k, n in VOTE_OPTIONS:
            for t1 in (T1S if uses_t1 else [0.0]):
                streams = [METHODS[method](s, t1) for s in CAL]
                rule = AL.calibrate_threshold(streams, b, k, n, REFRACTORY_S, grid=GRID, durations_s=cal_durs)
                if rule.threshold >= 1.0: continue
                det = detection(VALS, VAL_WALKS, method, t1, rule)
                if best is None or det > best[0]:
                    best = (det, rule, t1)
        if not best:
            rc_rows.append({"method": method, "budget_per_h": b, "note": "budget not reachable on the calibration minutes"}); continue
        det, rule, t1 = best
        CHOSEN[(method, b)] = (rule, t1)
        st = AL.false_alarm_stats([METHODS[method](s, t1) for s in TST], rule, tst_durs)
        rc_rows.append({"method": method, "budget_per_h": b, "vote": f"{rule.k}/{rule.n}", "threshold": round(rule.threshold, 4),
                        "t1": t1, "test_half_FA_per_h": round(st["fa_per_hour"], 2), "false_alarms": st["n_alarms"],
                        "budget_met": "yes" if st["fa_per_hour"] <= b else "no", "validation_detection": round(det, 3)})
        for src in POOLS:
            for snr in SNRS_DB:
                walk_rows.append({"method": method, "budget_per_h": b, "scream_source": src, "snr_db": snr,
                                  "detected": detection(TW, TEST_WALKS, method, t1, rule, snr, src)})
rc = pd.DataFrame(rc_rows)
walks = pd.DataFrame(walk_rows).pivot_table(index=["method", "budget_per_h", "scream_source"], columns="snr_db", values="detected").round(3)
print(rc.to_string(index=False)); print(walks)
rc.to_csv(os.path.join(OUT, "table2_route_calibrated.csv"), index=False)
walks.to_csv(os.path.join(OUT, "table3_screams_on_street.csv"))

# %% [markdown]
# ## 6b. A new place, and your own recordings
# **New place:** rules calibrated on the **whole** station walk (no tuning at the new place), then false alarms and
# mixed-in test screams on the new recording. Short recordings give wide uncertainty: 0 alarms in 5 minutes still
# allows up to about 36/h (95% upper bound, rule of three). **Own recordings:** each of your scream / help recordings
# is scored as recorded (nothing mixed in), with the route-calibrated rules.

# %%
def upper95(n_alarms, hours):
    """95% upper bound on the false-alarm rate (exact Poisson; 3/h-hours when there were none)."""
    from scipy.stats import chi2
    return float(chi2.ppf(0.975, 2 * (n_alarms + 1)) / 2 / hours) if hours > 0 else float("nan")

FULL = {}
for method in METHODS:
    uses_t1 = method in ("two-stage", "fused (two-stage or AudioSet)")
    for b in BUDGETS:
        best = None
        for k, n in VOTE_OPTIONS:
            for t1 in (T1S if uses_t1 else [0.0]):
                rule = AL.calibrate_threshold([METHODS[method](s, t1) for s in CAL + TST], b, k, n, REFRACTORY_S,
                                              grid=GRID, durations_s=cal_durs + tst_durs)
                if rule.threshold >= 1.0: continue
                det = detection(VALS, VAL_WALKS, method, t1, rule)
                if best is None or det > best[0]:
                    best = (det, rule, t1)
        if best: FULL[(method, b)] = best[1:]

np_rows = []
if NEW_PLACE:
    NEW_AUDIO = np.concatenate([load_any(f) for f, _ in NEW_PLACE])
    NEW = score_many(segments(NEW_AUDIO)); new_durs = [AL.stream_duration_s(len(s["s1"])) for s in NEW]
    NEW_WALKS = []
    for k, (src, pool) in enumerate(POOLS.items()):
        NEW_WALKS += make_walks(NEW_AUDIO, pool, max(20, N_WALKS // 3), SEED + 10 + k, src)
    NW = score_walks(NEW_WALKS, NEW_AUDIO, POOLS)
    hours = sum(new_durs) / 3600
    for (method, b), (rule, t1) in FULL.items():
        st = AL.false_alarm_stats([METHODS[method](s, t1) for s in NEW], rule, new_durs)
        np_rows.append({"method": method, "budget_per_h": b, "minutes": round(hours * 60, 1), "false_alarms": st["n_alarms"],
                        "FA_per_h": round(st["fa_per_hour"], 2), "FA_per_h_95pct_upper": round(upper95(st["n_alarms"], hours), 1),
                        **{f"caught_{snr}dB": round(detection(NW, NEW_WALKS, method, t1, rule, snr), 3) for snr in SNRS_DB}})
    new_place = pd.DataFrame(np_rows)
    print(new_place.to_string(index=False))
    new_place.to_csv(os.path.join(OUT, "table5_new_place.csv"), index=False)
else:
    print("No new-place recording (file name containing", NEW_PLACE_WORDS, ") - skipped.")

own_rows = []
if OWN_AUDIO:
    OWNS = score_many([y for _, y in OWN_AUDIO])
    for (method, b), (rule, t1) in FULL.items():
        for (name, y), s in zip(OWN_AUDIO, OWNS):
            sc = METHODS[method](s, t1)
            own_rows.append({"method": method, "budget_per_h": b, "file": name,
                             "peak_score": round(float(sc.max()) if len(sc) else 0.0, 3),
                             "detected": bool(len(AL.alarm_times(sc, rule)))})
    own = pd.DataFrame(own_rows)
    own.to_csv(os.path.join(OUT, "table6_own_recordings.csv"), index=False)
    print(own.groupby(["method", "budget_per_h"]).detected.mean().round(3).rename("share detected as recorded").to_string())
else:
    print("No own scream / help recordings (file names containing", OWN_SCREAM_WORDS, ") - skipped.")

# %% [markdown]
# ## 7. What does the street sound like to the detectors, and what triggers them?
# YAMNet's top label for every window (what the walk is made of), and 3-s clips around each false alarm of the
# out-of-the-box fused detector (and the two-stage 5/h rule) for you to listen to.

# %%
allst = CAL + TST
labels = pd.Series([YNAMES[i] for s in allst for i in s["top"]]).value_counts()
labels.head(25).rename("windows").to_csv(os.path.join(OUT, "table4_street_sound_types.csv"))
print("most common sounds on the walk (YAMNet top label):\n", labels.head(12).to_string())

FA_DIR = os.path.join(OUT, "street_false_alarms"); os.makedirs(FA_DIR, exist_ok=True)
segs = segments(CAL_AUDIO) + segments(TEST_AUDIO)
order = list(range(0, len(mins), 2)) + list(range(1, len(mins), 2))   # walk minute of each 60-s segment
offsets = np.array([60.0 * m for m in order[:len(segs)]])
fa_rows = []
for method, key in [("fused (two-stage or AudioSet)", None), ("two-stage", 5.0)]:
    if key is None:
        rule, t1 = AL.AlarmRule(0.6, 2, 4, REFRACTORY_S), T1_V3      # the live demo's default before calibration
    elif (method, key) in CHOSEN:
        rule, t1 = CHOSEN[(method, key)]
    else:
        continue
    for si, (s, seg) in enumerate(zip(allst, segs)):
        for t in AL.alarm_times(METHODS[method](s, t1), rule):
            i = int(t * 2) - 2
            lab = YNAMES[int(s["top"][max(0, min(i, len(s["top"]) - 1))])]
            name = f"{len(fa_rows):03d}_{method.split()[0]}_{int(offsets[si] + t)}s.wav"
            a, bnd = max(0, int((t - 2.5) * AF.SR)), int((t + 0.5) * AF.SR)
            if len(fa_rows) < 60:
                sf.write(os.path.join(FA_DIR, name), seg[a:bnd], AF.SR)
            fa_rows.append({"file": name, "detector": method, "rule": f"{rule.k}/{rule.n} @ {rule.threshold:.3f}",
                            "walk_time_s": round(offsets[si] + t, 1), "yamnet_label": lab, "your_label": ""})
fa = pd.DataFrame(fa_rows)
fa.to_csv(os.path.join(FA_DIR, "labels.csv"), index=False)
print(f"{len(fa)} false alarms saved for listening" + (":\n" + fa.groupby(["detector", "yamnet_label"]).size().rename("n").to_string() if len(fa) else ""))

# %% [markdown]
# ## 8. Figure and summary

# %%
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
fig, ax = plt.subplots(figsize=(7, 5))
for method in ["stage 1 only", "two-stage", "YAMNet AudioSet only", "fused (two-stage or AudioSet)"]:
    c = CHOSEN.get((method, BUDGETS[-1]))
    if not c: continue
    rule0, t1 = c
    xs, ys = [], []
    for thr in GRID[::3]:
        rule = AL.AlarmRule(float(thr), rule0.k, rule0.n, REFRACTORY_S)
        xs.append(AL.false_alarm_stats([METHODS[method](s, t1) for s in TST], rule, tst_durs)["fa_per_hour"])
        ys.append(detection(TW, TEST_WALKS, method, t1, rule, snr=0))
    ax.plot(xs, ys, marker=".", label=f"{method} (vote {rule0.k}/{rule0.n})")
for b in BUDGETS: ax.axvline(b, ls=":", c="k")
ax.set_xscale("symlog", linthresh=1); ax.set_xlabel("false alarms per hour on the street walk (test minutes)")
ax.set_ylabel("test screams caught at 0 dB on the street"); ax.set_ylim(0, 1); ax.legend(fontsize=8)
ax.set_title("Walk With Me on a real Indian walk (station to college)")
fig.tight_layout(); fig.savefig(os.path.join(OUT, "fig1_street_tradeoff.png"), dpi=150)

def det_mean(method, b, snr):
    try: return f"{100 * walks.loc[(method, b)][snr].mean():.0f}%"
    except Exception: return "n/a"
lines = [f"## F1 street evaluation {time.strftime('%Y-%m-%d')} ({'QUICK' if QUICK else 'full'})",
         f"- Street audio: {len(street) / AF.SR / 60:.1f} min ({SPLIT}: odd minutes calibrate, even minutes test); "
         f"test screams: {', '.join(f'{k} {len(v)} windows' for k, v in POOLS.items())}.",
         "- Out of the box (v3 rules from ESC-50 + LibriSpeech): " + "; ".join(
             f"{r.method} @{r.calibrated_for_per_h:g}/h -> {r.street_FA_per_h}/h" for r in oob.itertuples()),
         "- Route-calibrated (odd minutes), measured on the even minutes; screams caught at 0 / +5 dB:"]
for r in rc.itertuples():
    if hasattr(r, "test_half_FA_per_h") and not pd.isna(getattr(r, "test_half_FA_per_h", np.nan)):
        lines.append(f"  - {r.method}, budget {r.budget_per_h:g}/h: {r.test_half_FA_per_h}/h "
                     f"(budget {'met' if r.budget_met == 'yes' else 'NOT met'}); caught {det_mean(r.method, r.budget_per_h, 0)} / {det_mean(r.method, r.budget_per_h, 5)}")
if np_rows:
    for r in new_place.itertuples():
        if r.method == "fused (two-stage or AudioSet)":
            lines.append(f"- New place ({r.minutes} min, rules from the whole station walk), fused @{r.budget_per_h:g}/h: "
                         f"{r.false_alarms} false alarms (95% upper bound {r.FA_per_h_95pct_upper}/h); caught "
                         f"{100 * r.caught_0dB:.0f}% at 0 dB, {100 * r.caught_10dB:.0f}% at +10 dB")
if own_rows:
    o = own[own.method == "fused (two-stage or AudioSet)"].groupby("budget_per_h").detected.agg(["mean", "size"])
    for b, r in o.iterrows():
        lines.append(f"- Own recordings, fused @{b:g}/h: {100 * r['mean']:.0f}% of {int(r['size'])} detected as recorded")
lines.append(f"\nEverything saved in {OUT}. Listen to street_false_alarms/ and fill in your_label in labels.csv.")
summary = "\n".join(lines)
open(os.path.join(OUT, "summary.md"), "w").write(summary + "\n"); print(summary)
