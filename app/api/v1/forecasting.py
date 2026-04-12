"""Forecasting API endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import get_current_workspace
from app.services.ml.forecaster import (
    CostForecaster,
    InsufficientDataError,
    get_workspace_cost_history,
)

router = APIRouter(prefix="/forecast", tags=["forecasting"])


@router.get("")
async def get_forecast(
    days: int = Query(default=30, ge=7, le=90),
    workspace=Depends(get_current_workspace),
):
    """Get cost forecast for the workspace."""
    try:
        history = await get_workspace_cost_history(workspace.id, days=90)

        forecaster = CostForecaster()
        forecaster.train(history)
        forecast = forecaster.predict({"days": days})

        return {
            "forecast": forecast,
            "training_days": len(history["dates"]),
        }
    except InsufficientDataError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/anomalies")
async def get_anomalies(
    workspace=Depends(get_current_workspace),
):
    """Get cost anomalies from historical data."""
    history = await get_workspace_cost_history(workspace.id, days=90)

    forecaster = CostForecaster()
    anomalies = forecaster.detect_anomalies(history)

    return {"anomalies": anomalies}


@router.get("/budget-projection")
async def get_budget_projection(
    workspace=Depends(get_current_workspace),
):
    """Project when the monthly budget will be exhausted."""
    if not workspace.monthly_spend_cap or workspace.monthly_spend_cap <= 0:
        return {"exhaustion_date": None, "projected_monthly_spend": None}

    try:
        history = await get_workspace_cost_history(workspace.id, days=90)

        if not history["costs"]:
            return {"exhaustion_date": None, "projected_monthly_spend": None}

        forecaster = CostForecaster()
        forecaster.train(history)
        forecast = forecaster.predict({"days": 30})

        # Calculate projected monthly spend
        projected_monthly = sum(forecast["point"])

        # Find exhaustion date
        cumulative = 0
        exhaustion_date = None
        budget = float(workspace.monthly_spend_cap)

        for i, daily_cost in enumerate(forecast["point"]):
            cumulative += daily_cost
            if cumulative >= budget:
                exhaustion_date = forecast["dates"][i]
                break

        return {
            "exhaustion_date": exhaustion_date,
            "projected_monthly_spend": round(projected_monthly, 2),
            "budget_usd": budget,
            "days_remaining": forecast["dates"].index(exhaustion_date) + 1 if exhaustion_date else None,
        }
    except InsufficientDataError:
        return {"exhaustion_date": None, "projected_monthly_spend": None}
