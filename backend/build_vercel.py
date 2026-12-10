import ctypes
import ctypes.util
from pathlib import Path
import shutil


BACKEND_ROOT = Path(__file__).resolve().parent
REPO_ROOT = BACKEND_ROOT.parent
MODEL_ROOT = REPO_ROOT / "model"
DESTINATION = BACKEND_ROOT / "model"

FILES = (
    ("src/config.py", "src/config.py"),
    ("src/features.py", "src/features.py"),
    ("src/predict.py", "src/predict.py"),
    ("artifacts/model.joblib", "artifacts/model.joblib"),
    ("reports/metrics.json", "reports/metrics.json"),
)


def find_system_libgomp():
    library = ctypes.util.find_library("gomp")
    if not library:
        raise FileNotFoundError("The build environment does not provide libgomp.so.1")
    ctypes.CDLL(library, mode=ctypes.RTLD_GLOBAL)

    for line in Path("/proc/self/maps").read_text().splitlines():
        mapped = Path(line.rsplit(maxsplit=1)[-1])
        if mapped.name.startswith("libgomp.so.1") and mapped.is_file():
            return mapped
    raise FileNotFoundError("Could not resolve the loaded libgomp.so.1 file")


def main():
    for source_name, destination_name in FILES:
        source = MODEL_ROOT / source_name
        destination = DESTINATION / destination_name
        if not source.is_file():
            raise FileNotFoundError(f"Required model deployment file is missing: {source}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)

    shutil.copy2(find_system_libgomp(), BACKEND_ROOT / "libgomp.so.1")


if __name__ == "__main__":
    main()
