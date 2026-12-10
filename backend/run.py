"""Start the API locally:  python run.py   ->  http://localhost:5000/api/health"""
import ctypes
import ctypes.util
import importlib.util
import sys
from pathlib import Path


def _preload_openmp_runtime():
    if not sys.platform.startswith("linux"):
        return

    library = ctypes.util.find_library("gomp")
    if library:
        ctypes.CDLL(library, mode=ctypes.RTLD_GLOBAL)
        return

    sklearn = importlib.util.find_spec("sklearn")
    if sklearn and sklearn.origin:
        libs_dir = Path(sklearn.origin).parent.parent / "scikit_learn.libs"
        bundled = sorted(libs_dir.glob("libgomp*.so*"))
        if bundled:
            ctypes.CDLL(str(bundled[0]), mode=ctypes.RTLD_GLOBAL)
            return

    raise RuntimeError(
        "LightGBM requires libgomp.so.1; no system or scikit-learn bundled copy was found"
    )


_preload_openmp_runtime()

from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(port=5000, debug=False)
