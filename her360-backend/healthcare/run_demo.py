"""
HER360 Healthcare demo (Menstrual + PCOS): run   python run_demo.py   from this folder, then open http://127.0.0.1:8000

Data is saved in her360_demo.db in this folder (SQLite). To use PostgreSQL instead, set HER360_DATABASE_URL first.
The ultrasound model must be at models/pcos_ultrasound/deploy/pcos_us_model.pt (from the team Drive / Kaggle v3.1 run).
"""
import os
import pathlib
import sys
import threading
import webbrowser

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "integration" / "api"))
os.chdir(HERE / "integration" / "api")

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    model = HERE / "models" / "pcos_ultrasound" / "deploy" / "pcos_us_model.pt"
    if not model.exists():
        print(f"NOTE: {model} not found. Everything works except the ultrasound image check.")
    print(f"Starting HER360 Healthcare demo at http://127.0.0.1:{port}   (API docs: /docs)   Stop with Ctrl+C")
    if os.environ.get("NO_BROWSER") != "1":
        threading.Timer(3, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    uvicorn.run("healthcare_app:app", host="127.0.0.1", port=port)
