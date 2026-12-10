"""Start the API locally:  python run.py   ->  http://localhost:5000/api/health"""
import ctypes
import ctypes.util
import sys
from pathlib import Path


def _preload_openmp_runtime():
    if not sys.platform.startswith("linux"):
        return

    bundled = Path(__file__).resolve().with_name("libgomp.so.1")
    if bundled.is_file():
        ctypes.CDLL(str(bundled), mode=ctypes.RTLD_GLOBAL)
        return

    library = ctypes.util.find_library("gomp")
    if library:
        ctypes.CDLL(library, mode=ctypes.RTLD_GLOBAL)
        return

    raise RuntimeError(
        "LightGBM requires libgomp.so.1; no bundled or system copy was found"
    )


_preload_openmp_runtime()

from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(port=5000, debug=False)
