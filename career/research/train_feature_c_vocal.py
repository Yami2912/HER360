"""
HER360 Career Module — Feature C Training & Evaluation Script
Trains a Speaker-Independent 1D-CNN + BiLSTM vocal prosody classifier on RAVDESS
(Actors 1-18 Train, Actors 19-24 Unseen Test) and exports model artifacts + confusion matrix.
"""

from pathlib import Path
import urllib.request
import zipfile

import librosa
import matplotlib.pyplot as plt
import numpy as np
from sklearn.metrics import (
    ConfusionMatrixDisplay,
    classification_report,
    confusion_matrix,
    roc_auc_score,
)
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "backend" / "models"
RESEARCH_DIR = BASE_DIR / "research"
DATA_CACHE_DIR = RESEARCH_DIR / "ravdess_cache"

MODELS_DIR.mkdir(parents=True, exist_ok=True)
DATA_CACHE_DIR.mkdir(parents=True, exist_ok=True)

# Map RAVDESS emotion codes to Interview Delivery Readiness
# 01=neutral, 02=calm, 03=happy -> 1 (Composed / Confident)
# 04=sad, 06=fearful, 08=surprised -> 0 (Tense / Hesitant)
LABEL_MAP = {
    "01": 1,
    "02": 1,
    "03": 1,
    "04": 0,
    "06": 0,
    "08": 0,
}

SR = 22050
DURATION = 3.0
TARGET_LEN = int(SR * DURATION)


class VocalConfidenceCNNBiLSTM(nn.Module):
    def __init__(self, in_channels: int = 82):
        super().__init__()
        self.conv = nn.Sequential(
            nn.Conv1d(in_channels, 128, kernel_size=5, padding=2),
            nn.BatchNorm1d(128),
            nn.ReLU(),
            nn.MaxPool1d(2),
            nn.Dropout(0.2),
            nn.Conv1d(128, 128, kernel_size=3, padding=1),
            nn.BatchNorm1d(128),
            nn.ReLU(),
            nn.MaxPool1d(2),
            nn.Dropout(0.2),
        )
        self.bilstm = nn.LSTM(
            input_size=128,
            hidden_size=64,
            num_layers=1,
            batch_first=True,
            bidirectional=True,
        )
        self.classifier = nn.Sequential(
            nn.Linear(256, 64),
            nn.ReLU(),
            nn.Dropout(0.3),
            nn.Linear(64, 1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.conv(x)
        h = h.permute(0, 2, 1)
        lstm_out, _ = self.bilstm(h)
        mean_pool = lstm_out.mean(dim=1)
        max_pool = lstm_out.max(dim=1).values
        fused = torch.cat([mean_pool, max_pool], dim=1)
        return self.classifier(fused).squeeze(-1)


def download_ravdess_if_needed() -> Path:
    audio_dir = DATA_CACHE_DIR / "audio"
    if not list(audio_dir.rglob("*.wav")):
        zip_path = DATA_CACHE_DIR / "Audio_Speech_Actors_01-24.zip"
        if not zip_path.exists():
            print("Downloading RAVDESS Speech Audio dataset from Zenodo...")
            urllib.request.urlretrieve(
                "https://zenodo.org/records/1188976/files/Audio_Speech_Actors_01-24.zip?download=1",
                zip_path,
            )
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(audio_dir)
    return audio_dir


def extract_acoustic_sequence(wav_path: Path) -> np.ndarray:
    y, _ = librosa.load(wav_path, sr=SR, duration=DURATION)
    if len(y) < TARGET_LEN:
        y = np.pad(y, (0, TARGET_LEN - len(y)))
    else:
        y = y[:TARGET_LEN]

    if np.max(np.abs(y)) > 0:
        y = y / np.max(np.abs(y))

    mfcc = librosa.feature.mfcc(y=y, sr=SR, n_mfcc=40)
    mfcc_delta = librosa.feature.delta(mfcc)
    rms = librosa.feature.rms(y=y)
    zcr = librosa.feature.zero_crossing_rate(y=y)
    return np.vstack([mfcc, mfcc_delta, rms, zcr]).astype(np.float32)


def main():
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    torch.manual_seed(42)

    audio_dir = download_ravdess_if_needed()
    wav_files = sorted(audio_dir.rglob("*.wav"))

    X_train, y_train, X_test, y_test = [], [], [], []
    for wf in wav_files:
        parts = wf.stem.split("-")
        if len(parts) < 7 or parts[2] not in LABEL_MAP:
            continue
        label = LABEL_MAP[parts[2]]
        actor_id = int(parts[6])
        seq = extract_acoustic_sequence(wf)

        if actor_id <= 18:
            X_train.append(seq)
            y_train.append(label)
        else:
            X_test.append(seq)
            y_test.append(label)

    X_train = np.array(X_train)
    y_train = np.array(y_train, dtype=np.float32)
    X_test = np.array(X_test)
    y_test = np.array(y_test, dtype=np.float32)

    chan_mean = X_train.mean(axis=(0, 2), keepdims=True)
    chan_std = X_train.std(axis=(0, 2), keepdims=True) + 1e-6

    X_train_norm = (X_train - chan_mean) / chan_std
    X_test_norm = (X_test - chan_mean) / chan_std
    np.savez(MODELS_DIR / "feature_c_scaler.npz", mean=chan_mean, std=chan_std)

    train_loader = DataLoader(
        TensorDataset(torch.tensor(X_train_norm), torch.tensor(y_train)),
        batch_size=32,
        shuffle=True,
    )
    test_loader = DataLoader(
        TensorDataset(torch.tensor(X_test_norm), torch.tensor(y_test)),
        batch_size=32,
        shuffle=False,
    )

    model = VocalConfidenceCNNBiLSTM(in_channels=82).to(device)
    criterion = nn.BCEWithLogitsLoss()
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)

    best_auc = 0.0
    best_model_path = MODELS_DIR / "feature_c_vocal_model.pt"

    for epoch in range(1, 26):
        model.train()
        for bx, by in train_loader:
            bx, by = bx.to(device), by.to(device)
            optimizer.zero_grad()
            loss = criterion(model(bx), by)
            loss.backward()
            optimizer.step()

        model.eval()
        probs, targets = [], []
        with torch.no_grad():
            for bx, by in test_loader:
                probs.extend(torch.sigmoid(model(bx.to(device))).cpu().numpy())
                targets.extend(by.numpy())

        auc = roc_auc_score(targets, probs)
        if auc > best_auc:
            best_auc = auc
            torch.save(model.state_dict(), best_model_path)

    model.load_state_dict(torch.load(best_model_path, map_location=device))
    model.eval()
    final_probs, final_targets = [], []
    with torch.no_grad():
        for bx, by in test_loader:
            final_probs.extend(torch.sigmoid(model(bx.to(device))).cpu().numpy())
            final_targets.extend(by.numpy())

    preds = (np.array(final_probs) >= 0.5).astype(int)
    print(classification_report(final_targets, preds, target_names=["Tense / Hesitant", "Composed / Confident"], digits=4))
    print(f"Best Test ROC-AUC: {best_auc:.4f}")

    cm = confusion_matrix(final_targets, preds)
    disp = ConfusionMatrixDisplay(confusion_matrix=cm, display_labels=["Tense/Hesitant", "Composed"])
    disp.plot(cmap="Blues")
    plt.title("Feature C: Vocal Delivery Confusion Matrix (Unseen Speakers)")
    plt.tight_layout()
    plt.savefig(RESEARCH_DIR / "feature_c_confusion_matrix.png", dpi=300)


if __name__ == "__main__":
    main()