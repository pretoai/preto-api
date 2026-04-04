"""Phase B analytics: trend, breakdown, and post-implementation tracking for recommendations."""

from datetime import date, datetime, timedelta
from typing import Any

from app.core.clickhouse import execute_query


def _build_where(rec_type: str, evidence: dict[str, Any], workspace_id: int) -> tuple[str, dict[str, Any]]:
    """
    Build a WHERE fragment + params dict that targets the relevant ClickHouse rows for a rec.

    Returns (extra_conditions_str, extra_params_dict).
    The caller must always include:
        workspace_id = {workspace_id:UInt32}
        toDate(timestamp) >= {start_date:Date}
        toDate(timestamp) <= {end_date:Date}
    """
    extra = ""
    params: dict[str, Any] = {}

    if rec_type in ("rate_limit_waste", "retry_storm"):
        extra = "AND status = 429"

    elif rec_type == "model_downgrade":
        model = evidence.get("current_model") or evidence.get("model")
        if model:
            extra = "AND model = {filter_model:String}"
            params["filter_model"] = model

    elif rec_type == "context_stuffing":
        feature = evidence.get("feature")
        if feature:
            extra = "AND feature = {filter_feature:String}"
            params["filter_feature"] = feature

    elif rec_type in (
        "prompt_optimization",
        "token_waste",
        "context_window_waste",
        "streaming_waste",
        "off_peak_batch",
    ):
        model = evidence.get("model") or evidence.get("current_model")
        if model:
            extra = "AND model = {filter_model:String}"
            params["filter_model"] = model

    elif rec_type in ("duplicate_caching", "semantic_caching", "prompt_template_dedup"):
        model = evidence.get("model") or evidence.get("current_model")
        if model:
            extra = "AND model = {filter_model:String}"
            params["filter_model"] = model

    elif rec_type in ("cross_provider_savings", "model_version_lag"):
        model = evidence.get("deprecated_model") or evidence.get("current_model") or evidence.get("model")
        if model:
            extra = "AND model = {filter_model:String}"
            params["filter_model"] = model

    elif rec_type in ("tts_model_downgrade", "tts_duplicate"):
        model = evidence.get("model") or evidence.get("current_model")
        if model:
            extra = "AND model = {filter_model:String}"
            params["filter_model"] = model

    elif rec_type == "agent_run_cost_anomaly":
        agent_run_id = evidence.get("agent_run_id")
        if agent_run_id:
            extra = "AND agent_run_id = {filter_agent_run_id:String}"
            params["filter_agent_run_id"] = str(agent_run_id)

    return extra, params


# ---------------------------------------------------------------------------
# Trend endpoint
# ---------------------------------------------------------------------------

# Maps rec_type → (aggregate expression, metric_label)
_TREND_METRIC: dict[str, tuple[str, str]] = {
    "rate_limit_waste": ("countIf(status = 429) * 100.0 / greatest(count(), 1)", "Error rate (%)"),
    "retry_storm": ("countIf(status = 429) * 100.0 / greatest(count(), 1)", "Retry rate (%)"),
    "agent_run_cost_anomaly": ("sum(total_cost_cents) / 100.0", "Daily cost ($)"),
}
_DEFAULT_TREND_METRIC = ("sum(total_cost_cents) / 100.0", "Daily cost ($)")


def get_trend(
    workspace_id: int,
    rec_type: str,
    evidence: dict[str, Any],
    lookback_days: int = 30,
) -> dict[str, Any]:
    """Return 30-day daily metric time series for a recommendation."""
    agg_expr, metric_label = _TREND_METRIC.get(rec_type, _DEFAULT_TREND_METRIC)
    extra_where, extra_params = _build_where(rec_type, evidence, workspace_id)

    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=lookback_days - 1)

    query = f"""
    SELECT
        toDate(timestamp) AS day,
        {agg_expr} AS value
    FROM llm_requests
    WHERE workspace_id = {{workspace_id:UInt32}}
      AND toDate(timestamp) >= {{start_date:Date}}
      AND toDate(timestamp) <= {{end_date:Date}}
      {extra_where}
    GROUP BY day
    ORDER BY day ASC
    """

    params = {
        "workspace_id": workspace_id,
        "start_date": start_date,
        "end_date": end_date,
        **extra_params,
    }

    result = execute_query(query, params)

    # Build a date → value map
    data: dict[str, float] = {}
    for row in result.result_rows:
        day_str = row[0].strftime("%Y-%m-%d") if hasattr(row[0], "strftime") else str(row[0])
        data[day_str] = float(row[1])

    # Fill every day in the range with 0 for missing days
    points = []
    for i in range(lookback_days):
        d = start_date + timedelta(days=i)
        d_str = d.strftime("%Y-%m-%d")
        points.append({"date": d_str, "value": data.get(d_str, 0.0)})

    return {"points": points, "metric_label": metric_label}


# ---------------------------------------------------------------------------
# Breakdown endpoint
# ---------------------------------------------------------------------------

_NUMERIC_DIMENSIONS = {"api_key_id"}


def _breakdown_query(
    dimension: str,
    workspace_id: int,
    start_date: date,
    end_date: date,
    extra_where: str,
    extra_params: dict[str, Any],
) -> list[dict[str, Any]]:
    """Run a GROUP BY query on one dimension and return breakdown rows."""
    null_check = f"AND {dimension} != 0" if dimension in _NUMERIC_DIMENSIONS else f"AND {dimension} != ''"
    query = f"""
    SELECT
        {dimension} AS label,
        count() AS request_count,
        sum(total_cost_cents) AS cost_cents
    FROM llm_requests
    WHERE workspace_id = {{workspace_id:UInt32}}
      AND toDate(timestamp) >= {{start_date:Date}}
      AND toDate(timestamp) <= {{end_date:Date}}
      {null_check}
      {extra_where}
    GROUP BY {dimension}
    ORDER BY cost_cents DESC
    LIMIT 10
    """

    params = {
        "workspace_id": workspace_id,
        "start_date": start_date,
        "end_date": end_date,
        **extra_params,
    }

    result = execute_query(query, params)

    rows = []
    for row in result.result_rows:
        rows.append({"label": str(row[0]), "request_count": int(row[1]), "cost_cents": int(row[2])})

    # Add percentage
    total_cost = sum(r["cost_cents"] for r in rows) or 1
    for r in rows:
        r["pct"] = round(r["cost_cents"] / total_cost * 100, 1)

    return rows


def get_breakdown(
    workspace_id: int,
    rec_type: str,
    evidence: dict[str, Any],
    lookback_days: int = 30,
) -> dict[str, Any]:
    """Return affected request breakdown by feature, model, user, and api_key."""
    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=lookback_days - 1)
    extra_where, extra_params = _build_where(rec_type, evidence, workspace_id)

    return {
        "by_feature": _breakdown_query("feature", workspace_id, start_date, end_date, extra_where, extra_params),
        "by_model": _breakdown_query("model", workspace_id, start_date, end_date, extra_where, extra_params),
        "by_user": _breakdown_query("end_user_id", workspace_id, start_date, end_date, extra_where, extra_params),
        "by_api_key": _breakdown_query("api_key_id", workspace_id, start_date, end_date, extra_where, extra_params),
    }


# ---------------------------------------------------------------------------
# Post-implementation tracking endpoint
# ---------------------------------------------------------------------------

def get_tracking(
    workspace_id: int,
    rec_type: str,
    evidence: dict[str, Any],
    implemented_at: datetime,
    window_days: int = 14,
) -> dict[str, Any]:
    """Return before/after daily cost comparison split at implemented_at."""
    after_end = datetime.now().date()
    before_start = implemented_at.date() - timedelta(days=window_days)
    impl_date = implemented_at.date()
    extra_where, extra_params = _build_where(rec_type, evidence, workspace_id)

    query = f"""
    SELECT
        toDate(timestamp) AS day,
        sum(total_cost_cents) / 100.0 AS value
    FROM llm_requests
    WHERE workspace_id = {{workspace_id:UInt32}}
      AND toDate(timestamp) >= {{before_start:Date}}
      AND toDate(timestamp) <= {{after_end:Date}}
      {extra_where}
    GROUP BY day
    ORDER BY day ASC
    """

    params = {
        "workspace_id": workspace_id,
        "before_start": before_start,
        "after_end": after_end,
        **extra_params,
    }

    result = execute_query(query, params)

    data: dict[str, float] = {}
    for row in result.result_rows:
        day_str = row[0].strftime("%Y-%m-%d") if hasattr(row[0], "strftime") else str(row[0])
        data[day_str] = float(row[1])

    points = []
    before_vals: list[float] = []
    after_vals: list[float] = []

    # Before window: window_days before implementation
    for i in range(window_days):
        d = before_start + timedelta(days=i)
        d_str = d.strftime("%Y-%m-%d")
        val = data.get(d_str, 0.0)
        points.append({"date": d_str, "value": val, "period": "before"})
        before_vals.append(val)

    # After window: from impl_date to today (up to window_days)
    after_days = min(window_days, (after_end - impl_date).days + 1)
    for i in range(after_days):
        d = impl_date + timedelta(days=i)
        d_str = d.strftime("%Y-%m-%d")
        val = data.get(d_str, 0.0)
        points.append({"date": d_str, "value": val, "period": "after"})
        after_vals.append(val)

    avg_before = round(sum(before_vals) / max(len(before_vals), 1), 4)
    avg_after = round(sum(after_vals) / max(len(after_vals), 1), 4)

    return {
        "points": points,
        "implemented_at": implemented_at.isoformat(),
        "avg_before": avg_before,
        "avg_after": avg_after,
        "metric_label": "Daily cost ($)",
    }
