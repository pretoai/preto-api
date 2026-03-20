"""
Unit tests for app/services/ml/base.py and app/services/ml/storage.py.

Tests ML model base class save/load roundtrip and ModelStorage filesystem operations.
"""

from pathlib import Path
from typing import Any

import pytest

from app.services.ml.base import MLModel
from app.services.ml.storage import ModelStorage


# ---------------------------------------------------------------------------
# Concrete test model
# ---------------------------------------------------------------------------


class DummyModel(MLModel):
    """Minimal concrete MLModel for testing."""

    def train(self, data: Any) -> dict:
        self._model = {"weights": [1.0, 2.0, 3.0], "bias": 0.5}
        self._is_trained = True
        return {"loss": 0.01, "epochs": 10}

    def predict(self, data: Any) -> Any:
        if not self._is_trained:
            raise ValueError("Model not trained")
        # Simple dot product prediction
        weights = self._model["weights"]
        bias = self._model["bias"]
        return sum(w * d for w, d in zip(weights, data)) + bias


# ---------------------------------------------------------------------------
# test_save_and_load_roundtrip
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_save_and_load_roundtrip(tmp_path: Path) -> None:
    """Create a concrete MLModel subclass, train, save, load, verify predictions match."""
    model = DummyModel(model_name="test-model", version="1.0")

    # Train
    metrics = model.train(data=None)
    assert metrics["loss"] == 0.01
    assert model.is_trained is True

    # Predict before save
    input_data = [1.0, 2.0, 3.0]
    prediction_before = model.predict(input_data)

    # Save
    artifact_path = tmp_path / "model.pkl"
    model.save(artifact_path)
    assert artifact_path.exists()

    # Load into a new instance
    loaded_model = DummyModel(model_name="empty", version="0.0")
    assert loaded_model.is_trained is False

    loaded_model.load(artifact_path)
    assert loaded_model.is_trained is True
    assert loaded_model.model_name == "test-model"
    assert loaded_model.version == "1.0"

    # Predict after load — should match
    prediction_after = loaded_model.predict(input_data)
    assert prediction_before == prediction_after


@pytest.mark.unit
def test_save_untrained_model_raises(tmp_path: Path) -> None:
    """Saving an untrained model raises ValueError."""
    model = DummyModel(model_name="untrained", version="1.0")
    with pytest.raises(ValueError, match="Cannot save untrained model"):
        model.save(tmp_path / "model.pkl")


@pytest.mark.unit
def test_load_missing_artifact_raises(tmp_path: Path) -> None:
    """Loading from non-existent path raises FileNotFoundError."""
    model = DummyModel(model_name="test", version="1.0")
    with pytest.raises(FileNotFoundError, match="Model artifact not found"):
        model.load(tmp_path / "nonexistent.pkl")


# ---------------------------------------------------------------------------
# test_storage_local_filesystem
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_storage_local_filesystem(tmp_path: Path) -> None:
    """Save/load from local path using ModelStorage."""
    storage = ModelStorage(base_path=str(tmp_path / "storage"))

    # Create a model and save its artifact
    model = DummyModel(model_name="cost-forecaster", version="2.1")
    model.train(data=None)

    source_path = tmp_path / "source_model.pkl"
    model.save(source_path)

    # Save to storage
    dest = storage.save_artifact("cost-forecaster", "2.1", source_path)
    assert Path(dest).exists()

    # Load from storage
    loaded_path = storage.load_artifact_path("cost-forecaster", "2.1")
    assert loaded_path.exists()

    # Verify we can load the model from storage
    loaded_model = DummyModel(model_name="empty", version="0.0")
    loaded_model.load(loaded_path)
    assert loaded_model.model_name == "cost-forecaster"
    assert loaded_model.version == "2.1"
    assert loaded_model.is_trained is True


@pytest.mark.unit
def test_storage_list_versions(tmp_path: Path) -> None:
    """list_versions returns sorted version directories."""
    storage = ModelStorage(base_path=str(tmp_path / "storage"))

    # Create a model artifact
    model = DummyModel(model_name="test-model", version="1.0")
    model.train(data=None)
    source_path = tmp_path / "source.pkl"
    model.save(source_path)

    # Save multiple versions
    storage.save_artifact("test-model", "1.0", source_path)
    storage.save_artifact("test-model", "2.0", source_path)
    storage.save_artifact("test-model", "1.5", source_path)

    versions = storage.list_versions("test-model")
    assert versions == ["1.0", "1.5", "2.0"]


@pytest.mark.unit
def test_storage_list_versions_empty(tmp_path: Path) -> None:
    """list_versions returns empty list for non-existent model."""
    storage = ModelStorage(base_path=str(tmp_path / "storage"))
    assert storage.list_versions("nonexistent") == []


# ---------------------------------------------------------------------------
# test_storage_missing_artifact_raises
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_storage_missing_artifact_raises(tmp_path: Path) -> None:
    """Load non-existent model raises FileNotFoundError."""
    storage = ModelStorage(base_path=str(tmp_path / "storage"))
    with pytest.raises(FileNotFoundError, match="Model artifact not found"):
        storage.load_artifact_path("nonexistent-model", "1.0")


@pytest.mark.unit
def test_storage_delete_artifact(tmp_path: Path) -> None:
    """delete_artifact removes the version directory."""
    storage = ModelStorage(base_path=str(tmp_path / "storage"))

    # Create and save a model
    model = DummyModel(model_name="to-delete", version="1.0")
    model.train(data=None)
    source_path = tmp_path / "source.pkl"
    model.save(source_path)
    storage.save_artifact("to-delete", "1.0", source_path)

    # Verify it exists
    assert storage.load_artifact_path("to-delete", "1.0").exists()

    # Delete it
    storage.delete_artifact("to-delete", "1.0")

    # Verify it's gone
    with pytest.raises(FileNotFoundError):
        storage.load_artifact_path("to-delete", "1.0")
