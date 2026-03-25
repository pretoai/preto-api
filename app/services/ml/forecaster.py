"""Cost forecasting using statistical time series models."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd

from app.core.clickhouse import get_clickhouse_client
from app.services.ml.base import MLModel


class InsufficientDataError(Exception):
    """Raised when there isn't enough historical data for forecasting."""
    pass


class CostForecaster(MLModel):
    """Forecasts future LLM costs using historical spending data."""

    MIN_DAYS = 14  # Minimum days of data required

    def __init__(self):
        super().__init__("cost_forecaster", "1.0")

    def train(self, data: dict) -> dict:
        """Train on historical daily cost data.

        data: dict with 'dates' (list of date strings) and 'costs' (list of floats in USD)
        """
        dates = data.get("dates", [])
        costs = data.get("costs", [])

        if len(dates) < self.MIN_DAYS:
            raise InsufficientDataError(
                f"Need at least {self.MIN_DAYS} days of data, got {len(dates)}"
            )

        df = pd.DataFrame({"date": pd.to_datetime(dates), "cost": costs})
        df = df.sort_values("date").reset_index(drop=True)

        # Simple exponential smoothing + trend decomposition
        # Store the model parameters
        costs_arr = np.array(costs, dtype=float)

        # Calculate trend using linear regression
        x = np.arange(len(costs_arr))
        coeffs = np.polyfit(x, costs_arr, 1)
        trend_slope = coeffs[0]
        trend_intercept = coeffs[1]

        # Calculate residual std for confidence intervals
        predicted = np.polyval(coeffs, x)
        residual_std = np.std(costs_arr - predicted)

        # Weekly seasonality (if enough data)
        seasonality = np.zeros(7)
        if len(costs_arr) >= 14:
            for i in range(7):
                day_values = costs_arr[i::7]
                if len(day_values) > 0:
                    seasonality[i] = np.mean(day_values) - np.mean(costs_arr)

        self._model = {
            "trend_slope": float(trend_slope),
            "trend_intercept": float(trend_intercept),
            "residual_std": float(residual_std),
            "seasonality": seasonality.tolist(),
            "last_date": str(dates[-1]),
            "n_days": len(dates),
            "mean_cost": float(np.mean(costs_arr)),
        }
        self._is_trained = True

        return {
            "status": "trained",
            "n_days": len(dates),
            "mean_daily_cost": round(float(np.mean(costs_arr)), 2),
            "trend_direction": "increasing" if trend_slope > 0 else "decreasing",
        }

    def predict(self, data: dict) -> dict:
        """Predict future costs with confidence intervals.

        data: dict with 'days' (int, forecast horizon)
        Returns: dict with 'dates', 'point', 'lower', 'upper' lists
        """
        if not self._is_trained:
            raise ValueError("Model not trained. Call train() first.")

        horizon = data.get("days", 30)
        model = self._model

        last_date = pd.to_datetime(model["last_date"])
        n = model["n_days"]
        slope = model["trend_slope"]
        intercept = model["trend_intercept"]
        std = model["residual_std"]
        seasonality = model["seasonality"]

        dates = []
        point_forecast = []
        lower_bound = []
        upper_bound = []

        for i in range(1, horizon + 1):
            forecast_date = last_date + timedelta(days=i)
            dates.append(forecast_date.strftime("%Y-%m-%d"))

            # Trend component
            x = n + i
            trend = slope * x + intercept

            # Seasonality component
            day_of_week = forecast_date.weekday()
            seasonal = seasonality[day_of_week] if len(seasonality) == 7 else 0

            point = max(0, trend + seasonal)

            # Confidence intervals widen with forecast horizon
            ci_width = 1.96 * std * np.sqrt(1 + i / n)

            point_forecast.append(round(point, 2))
            lower_bound.append(round(max(0, point - ci_width), 2))
            upper_bound.append(round(point + ci_width, 2))

        return {
            "dates": dates,
            "point": point_forecast,
            "lower": lower_bound,
            "upper": upper_bound,
        }

    def detect_anomalies(self, data: dict) -> list[dict]:
        """Detect cost anomalies in historical data.

        data: dict with 'dates' and 'costs'
        Returns: list of anomaly dicts
        """
        dates = data.get("dates", [])
        costs = data.get("costs", [])

        if len(costs) < 7:
            return []

        costs_arr = np.array(costs, dtype=float)

        # Rolling 7-day mean and std
        anomalies = []
        for i in range(7, len(costs_arr)):
            window = costs_arr[i-7:i]
            mean = np.mean(window)
            std = np.std(window)

            if std > 0 and abs(costs_arr[i] - mean) > 3 * std:
                anomalies.append({
                    "date": dates[i],
                    "cost": round(float(costs_arr[i]), 2),
                    "expected": round(float(mean), 2),
                    "deviation": round(float((costs_arr[i] - mean) / std), 2),
                    "type": "spike" if costs_arr[i] > mean else "drop",
                })

        return anomalies


async def get_workspace_cost_history(workspace_id: int, days: int = 90) -> dict:
    """Fetch daily cost data from ClickHouse for a workspace."""
    ch_client = get_clickhouse_client()

    query = """
    SELECT
        toDate(timestamp) as date,
        SUM(total_cost_cents) / 100.0 as daily_cost_usd
    FROM llm_requests
    WHERE workspace_id = {workspace_id:UInt32}
      AND timestamp >= now() - INTERVAL {days:UInt32} DAY
    GROUP BY toDate(timestamp)
    ORDER BY toDate(timestamp)
    """

    result = ch_client.query(query, parameters={"workspace_id": workspace_id, "days": days})

    dates = []
    costs = []
    for row in result.result_rows:
        dates.append(str(row[0]))
        costs.append(float(row[1]))

    return {"dates": dates, "costs": costs}
