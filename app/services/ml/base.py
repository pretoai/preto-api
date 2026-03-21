"""Abstract base class for ML models."""

import pickle
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any


class MLModel(ABC):
    """Abstract base for ML models used in recommendations and forecasting."""

    def __init__(self, model_name: str, version: str = "1.0"):
        self.model_name = model_name
        self.version = version
        self._model: Any = None
        self._is_trained: bool = False

    @property
    def is_trained(self) -> bool:
        return self._is_trained

    @abstractmethod
    def train(self, data: Any) -> dict:
        """Train the model. Returns training metrics."""
        ...

    @abstractmethod
    def predict(self, data: Any) -> Any:
        """Make predictions."""
        ...

    def save(self, path: str | Path) -> None:
        """Save model artifact to path."""
        if not self._is_trained:
            raise ValueError("Cannot save untrained model")
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump(
                {
                    "model_name": self.model_name,
                    "version": self.version,
                    "model": self._model,
                },
                f,
            )

    def load(self, path: str | Path) -> None:
        """Load model artifact from path."""
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"Model artifact not found: {path}")
        with open(path, "rb") as f:
            data = pickle.load(f)  # noqa: S301
        self._model = data["model"]
        self.model_name = data["model_name"]
        self.version = data["version"]
        self._is_trained = True
