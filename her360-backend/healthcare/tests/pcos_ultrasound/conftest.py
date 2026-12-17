import io, json, pathlib, sys
import numpy as np, pytest, torch
from PIL import Image, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "models" / "pcos_ultrasound"))


class _Tiny(torch.nn.Module):
    """Stand-in for the trained network: output rises with the share of dark pixels (follicle-like)."""
    def forward(self, x):
        dark = (x[:, 0] < -1.0).float().mean(dim=(1, 2))
        return (dark * 40 - 2).unsqueeze(1)


@pytest.fixture(scope="session")
def model_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("deploy")
    torch.jit.trace(_Tiny(), torch.zeros(1, 3, 64, 64)).save(str(d / "pcos_us_model.pt"))
    json.dump(dict(model_version="test_v1", arch="tiny", img_size=64, threshold_higher=0.5,
                   metrics={"internal test": dict(auroc=0.9, ci=[0.8, 0.95], n=100),
                            "external: borna": dict(auroc=0.8, ci=[0.7, 0.9], n=157)}),
              open(d / "pcos_us_config.json", "w"))
    return str(d)


def scan_bytes(follicles=15, size=(300, 260), colour=False):
    rng = np.random.default_rng(1)
    a = np.clip(rng.normal(110, 20, size[::-1]), 0, 255).astype(np.uint8)
    im = Image.fromarray(a).convert("RGB" if colour else "L"); d = ImageDraw.Draw(im)
    for k in range(follicles):
        x, y = 60 + (k * 37) % 180, 60 + (k * 53) % 140
        d.ellipse((x - 9, y - 9, x + 9, y + 9), fill=(5, 5, 5) if colour else 5)
    if colour:
        im = Image.fromarray(np.dstack([np.asarray(im)[..., 0], np.asarray(im)[..., 1] // 2, np.asarray(im)[..., 2] // 4]))
    b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()
