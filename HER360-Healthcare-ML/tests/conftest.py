"""Every test run uses its own empty SQLite file, never the demo database (her360_demo.db)."""
import os, tempfile, pathlib

_tmp = pathlib.Path(tempfile.mkdtemp(prefix="her360_test_")) / "test.db"
os.environ["HER360_DATABASE_URL"] = f"sqlite:///{_tmp}"

# Test files import the ultrasound fixtures with "from conftest import model_dir, scan_bytes"; that name now finds
# this file first, so re-export them from tests/pcos_ultrasound/conftest.py.
import importlib.util as _u
_spec = _u.spec_from_file_location("_us_conftest", pathlib.Path(__file__).parent / "pcos_ultrasound" / "conftest.py")
_us = _u.module_from_spec(_spec); _spec.loader.exec_module(_us)
model_dir, scan_bytes = _us.model_dir, _us.scan_bytes
