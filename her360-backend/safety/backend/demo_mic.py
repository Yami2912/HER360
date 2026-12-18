"""
HER360 Safety: viva demo client for Walk Me Home.

Starts a walk on the local Safety API, then sends audio every 2 seconds and prints what the phone would show.

  1) In one terminal (repo root):   uvicorn safety.backend.safety_app:app
  2) In another:
       python -m safety.backend.demo_mic                 # live laptop microphone (needs: pip install sounddevice)
       python -m safety.backend.demo_mic --file x.wav    # replay a recording instead (works with no microphone)
Ctrl+C stops. Contacts are stubs: alerts are printed by the server, nothing is really sent.
"""
from __future__ import annotations

import argparse
import io
import sys
import time

import numpy as np
import requests
import soundfile as sf

SR = 16_000
CHUNK_S = 2.0


def post_chunk(api: str, walk_id: str, y: np.ndarray) -> dict:
    buf = io.BytesIO()
    sf.write(buf, y.astype(np.float32), SR, format="WAV")
    return requests.post(f"{api}/safety/walk/{walk_id}/audio", files={"file": ("c.wav", buf.getvalue(), "audio/wav")},
                         timeout=10).json()


def show(env: dict) -> str:
    r = env["result"]
    left = f" ({r['countdown_seconds_left']} s to cancel)" if r.get("countdown_seconds_left") is not None else ""
    return f"[{r['state']:>9}] {r['screen_message']}{left} | contacts notified: {r['contacts_notified']}"


def chunks_from_file(path: str):
    import librosa
    y, _ = librosa.load(path, sr=SR, mono=True)
    n = int(SR * CHUNK_S)
    for i in range(0, len(y), n):
        yield y[i:i + n]
        time.sleep(CHUNK_S)


def chunks_from_mic():
    import sounddevice as sd
    n = int(SR * CHUNK_S)
    with sd.InputStream(samplerate=SR, channels=1, dtype="float32") as stream:
        while True:
            data, _ = stream.read(n)
            yield data[:, 0]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--file", help="replay this audio file instead of the microphone")
    ap.add_argument("--eta", type=int, default=15, help="ETA in minutes")
    a = ap.parse_args()

    health = requests.get(f"{a.api}/safety/health", timeout=5).json()
    print("model:", health.get("audio_model") or health.get("audio_model_error"))
    start = requests.post(f"{a.api}/safety/walk/start", timeout=5, json={
        "user_id": "demo-user", "display_name": "Demo", "destination_label": "Home", "eta_minutes": a.eta,
        "contacts": [{"name": "Teammate (stub)", "phone": "+91 90000 00000"}],
        "start_fix": {"lat": 18.5204, "lon": 73.8567, "accuracy_m": 15}}).json()
    wid = start["result"]["walk_id"]
    print("walk started:", wid, "| share link:", start["result"]["share_link"])
    print("Speak normally, then scream or play a scream. Press Ctrl+C to stop.\n")
    source = chunks_from_file(a.file) if a.file else chunks_from_mic()
    asked = False
    try:
        for y in source:
            env = post_chunk(a.api, wid, y)
            print(show(env), flush=True)
            state = env["result"]["state"]
            if state == "countdown" and not asked:
                asked = True
                try:
                    ans = input("  Type y + Enter to cancel (I'm OK), or just Enter to let it alert: ")
                except EOFError:
                    ans = ""
                if ans.strip().lower() == "y":
                    print(show(requests.post(f"{a.api}/safety/walk/{wid}/cancel", timeout=5).json()))
            elif state == "active":
                asked = False
            if env["result"]["state"] == "alerted":
                print("  -> contacts were alerted (see the server log). Dialler would open with 112; she presses Call.")
                break
    except KeyboardInterrupt:
        pass
    print(show(requests.post(f"{a.api}/safety/walk/{wid}/arrived", timeout=5).json()))


if __name__ == "__main__":
    sys.exit(main())
