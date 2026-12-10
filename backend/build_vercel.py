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


def main():
    for source_name, destination_name in FILES:
        source = MODEL_ROOT / source_name
        destination = DESTINATION / destination_name
        if not source.is_file():
            raise FileNotFoundError(f"Required model deployment file is missing: {source}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)


if __name__ == "__main__":
    main()
