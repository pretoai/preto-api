"""Model artifact storage (local filesystem or S3)."""

import shutil
from pathlib import Path

from app.config import settings


class ModelStorage:
    """Storage backend for ML model artifacts."""

    def __init__(self, base_path: str | None = None):
        self.base_path = Path(base_path or getattr(settings, "ml_model_path", "ml_models"))

    def save_artifact(self, model_name: str, version: str, source_path: str | Path) -> str:
        """Save model artifact to storage. Returns storage path."""
        dest = self.base_path / model_name / version / "model.pkl"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(source_path), str(dest))
        return str(dest)

    def load_artifact_path(self, model_name: str, version: str) -> Path:
        """Get path to a stored model artifact."""
        path = self.base_path / model_name / version / "model.pkl"
        if not path.exists():
            raise FileNotFoundError(f"Model artifact not found: {path}")
        return path

    def list_versions(self, model_name: str) -> list[str]:
        """List all versions of a model."""
        model_dir = self.base_path / model_name
        if not model_dir.exists():
            return []
        return sorted([d.name for d in model_dir.iterdir() if d.is_dir()])

    def delete_artifact(self, model_name: str, version: str) -> None:
        """Delete a model artifact."""
        path = self.base_path / model_name / version
        if path.exists():
            shutil.rmtree(str(path))
