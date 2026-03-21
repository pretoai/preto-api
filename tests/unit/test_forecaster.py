"""
Unit tests for app/services/ml/forecaster.py.

Covers:
- Training with sufficient data
- Prediction with confidence intervals
- Prediction for 30/60/90 day horizons
- Insufficient data error
- Confidence interval widening over horizon
- Anomaly detection
"""

from datetime import datetime, timedelta

import numpy as np
import pytest

from app.services.ml.forecaster import CostForecaster, InsufficientDataError


def _make_daily_data(n_days: int, base_cost: float = 50.0, trend: float = 0.1, noise_std: float = 2.0, seed: int = 42):
    """Generate synthetic daily cost data."""
    rng = np.random.RandomState(seed)
    start = datetime(2025, 1, 1)
    dates = [(start + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(n_days)]
    costs = [
        max(0, base_cost + trend * i + rng.normal(0, noise_std))
        for i in range(n_days)
    ]
    return {"dates": dates, "costs": costs}


# ---------------------------------------------------------------------------
# test_train_with_90day_data
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_train_with_90day_data():
    """Train with 90 days of synthetic data succeeds and returns metrics."""
    data = _make_daily_data(90)
    forecaster = CostForecaster()
    metrics = forecaster.train(data)

    assert metrics["status"] == "trained"
    assert metrics["n_days"] == 90
    assert metrics["mean_daily_cost"] > 0
    assert metrics["trend_direction"] in ("increasing", "decreasing")
    assert forecaster.is_trained is True


# ---------------------------------------------------------------------------
# test_predict_returns_confidence_intervals
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_predict_returns_confidence_intervals():
    """Prediction returns dates, point, lower, and upper arrays."""
    data = _make_daily_data(30)
    forecaster = CostForecaster()
    forecaster.train(data)

    result = forecaster.predict({"days": 14})

    assert len(result["dates"]) == 14
    assert len(result["point"]) == 14
    assert len(result["lower"]) == 14
    assert len(result["upper"]) == 14

    # Lower <= point <= upper for each day
    for i in range(14):
        assert result["lower"][i] <= result["point"][i]
        assert result["point"][i] <= result["upper"][i]


# ---------------------------------------------------------------------------
# test_predict_30_60_90_days
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_predict_30_60_90_days():
    """Predictions work for 30, 60, and 90 day horizons."""
    data = _make_daily_data(60)
    forecaster = CostForecaster()
    forecaster.train(data)

    for horizon in [30, 60, 90]:
        result = forecaster.predict({"days": horizon})
        assert len(result["dates"]) == horizon
        assert len(result["point"]) == horizon
        # All point forecasts should be non-negative
        assert all(p >= 0 for p in result["point"])


# ---------------------------------------------------------------------------
# test_train_insufficient_data
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_train_insufficient_data():
    """Training with fewer than 14 days raises InsufficientDataError."""
    data = _make_daily_data(10)
    forecaster = CostForecaster()

    with pytest.raises(InsufficientDataError, match="Need at least 14 days"):
        forecaster.train(data)


# ---------------------------------------------------------------------------
# test_forecast_monotonic_confidence_widening
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_forecast_monotonic_confidence_widening():
    """Confidence intervals widen monotonically over the forecast horizon."""
    data = _make_daily_data(30, noise_std=5.0)
    forecaster = CostForecaster()
    forecaster.train(data)

    result = forecaster.predict({"days": 30})

    widths = [result["upper"][i] - result["lower"][i] for i in range(30)]

    # Each width should be >= previous (monotonically increasing)
    for i in range(1, len(widths)):
        assert widths[i] >= widths[i - 1] - 0.01, (
            f"CI width at day {i+1} ({widths[i]:.2f}) < day {i} ({widths[i-1]:.2f})"
        )


# ---------------------------------------------------------------------------
# test_anomaly_detection
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_anomaly_detection():
    """A large spike is detected as an anomaly."""
    # Create steady data then inject a massive spike
    data = _make_daily_data(30, base_cost=50.0, noise_std=1.0, trend=0.0)
    # Inject a 10x spike at day 20
    data["costs"][20] = 500.0

    forecaster = CostForecaster()
    anomalies = forecaster.detect_anomalies(data)

    assert len(anomalies) >= 1
    spike = next((a for a in anomalies if a["date"] == data["dates"][20]), None)
    assert spike is not None
    assert spike["type"] == "spike"
    assert spike["cost"] == 500.0
    assert spike["deviation"] > 3.0


# ---------------------------------------------------------------------------
# test_predict_without_training
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_predict_without_training():
    """Predicting without training raises ValueError."""
    forecaster = CostForecaster()

    with pytest.raises(ValueError, match="Model not trained"):
        forecaster.predict({"days": 7})


# ---------------------------------------------------------------------------
# test_anomaly_detection_short_data
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_anomaly_detection_short_data():
    """Anomaly detection on < 7 days returns empty list."""
    data = _make_daily_data(5)
    forecaster = CostForecaster()
    anomalies = forecaster.detect_anomalies(data)
    assert anomalies == []
