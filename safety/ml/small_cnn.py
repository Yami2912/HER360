"""
HER360 Safety F1: a small CNN that reads a 1-s log-mel image (64 x 101) and outputs a danger probability.

About 100k parameters, so it trains in minutes on Colab and runs on a laptop or phone CPU.
Input is normalised with the training set's mean and std (saved alongside the weights).
"""
from __future__ import annotations

import numpy as np
import torch
import torch.nn as nn


class SmallCNN(nn.Module):
    def __init__(self, n_mels: int = 64):
        super().__init__()

        def block(cin: int, cout: int) -> nn.Sequential:
            return nn.Sequential(
                nn.Conv2d(cin, cout, 3, padding=1), nn.BatchNorm2d(cout), nn.ReLU(),
                nn.Conv2d(cout, cout, 3, padding=1), nn.BatchNorm2d(cout), nn.ReLU(),
                nn.MaxPool2d(2),
            )

        self.features = nn.Sequential(block(1, 16), block(16, 32), block(32, 64))
        self.head = nn.Sequential(nn.AdaptiveAvgPool2d(1), nn.Flatten(), nn.Dropout(0.3), nn.Linear(64, 1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:  # x: (batch, 64, 101)
        return self.head(self.features(x.unsqueeze(1))).squeeze(1)  # logits


@torch.no_grad()
def predict_proba(model: SmallCNN, logmels: np.ndarray, mean: float, std: float,
                  batch_size: int = 256, device: str = "cpu") -> np.ndarray:
    model.eval().to(device)
    out = []
    for i in range(0, len(logmels), batch_size):
        x = torch.from_numpy((logmels[i:i + batch_size] - mean) / std).float().to(device)
        out.append(torch.sigmoid(model(x)).cpu().numpy())
    return np.concatenate(out) if out else np.zeros(0, dtype=np.float32)


def train(model: SmallCNN, X: np.ndarray, y: np.ndarray, X_val: np.ndarray, y_val: np.ndarray,
          epochs: int = 15, lr: float = 1e-3, batch_size: int = 128, device: str = "cpu",
          seed: int = 0, verbose: bool = True) -> dict:
    """Train with class-weighted BCE; keep the epoch with the lowest validation log-loss
    (log-loss rewards well-calibrated probabilities, which the alarm threshold relies on; AUROC alone can
    pick an early epoch whose probabilities all sit near 0.5).
    Returns {'mean','std','best_epoch','val_auc','val_logloss'}; model holds the best weights."""
    from sklearn.metrics import roc_auc_score, log_loss

    torch.manual_seed(seed)
    np.random.seed(seed)
    mean, std = float(X.mean()), float(X.std() + 1e-6)
    Xt = torch.from_numpy((X - mean) / std).float()
    yt = torch.from_numpy(y.astype(np.float32))
    pos = max(1.0, float(y.sum()))
    neg = max(1.0, float(len(y) - y.sum()))
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(neg / pos, device=device))
    model.to(device)
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    best = {"val_logloss": float("inf"), "val_auc": float("nan"), "best_epoch": -1, "state": None}
    g = torch.Generator().manual_seed(seed)
    for ep in range(epochs):
        model.train()
        perm = torch.randperm(len(Xt), generator=g)
        for i in range(0, len(perm), batch_size):
            idx = perm[i:i + batch_size]
            xb, yb = Xt[idx].to(device), yt[idx].to(device)
            # light augmentation: random gain in dB and a time shift
            xb = xb + (torch.rand(len(xb), 1, 1, device=device) - 0.5) * (6.0 / std)
            xb = torch.roll(xb, shifts=int(torch.randint(-10, 11, (1,), generator=g)), dims=2)
            opt.zero_grad()
            loss = loss_fn(model(xb), yb)
            loss.backward()
            opt.step()
        p = predict_proba(model, X_val, mean, std, device=device)
        auc = roc_auc_score(y_val, p) if len(np.unique(y_val)) > 1 else float("nan")
        ll = log_loss(y_val, np.clip(p, 1e-6, 1 - 1e-6), labels=[0, 1])
        if verbose:
            print(f"  epoch {ep + 1:2d}/{epochs}  val AUROC {auc:.4f}  val log-loss {ll:.4f}")
        if ll < best["val_logloss"]:
            best = {"val_logloss": float(ll), "val_auc": float(auc), "best_epoch": ep + 1,
                    "state": {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}}
    if best["state"] is not None:
        model.load_state_dict(best["state"])
    return {"mean": mean, "std": std, "best_epoch": best["best_epoch"],
            "val_auc": best["val_auc"], "val_logloss": best["val_logloss"]}
