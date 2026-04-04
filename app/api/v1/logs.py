"""Request log endpoints with privacy enforcement."""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_member, get_current_workspace, get_db
from app.core.clickhouse import execute_query
from app.core.permissions import require_permission
from app.models.workspace import Workspace
from app.models.workspace_member import WorkspaceMember
from app.schemas.logs import (
    RequestLogDetailResponse,
    RequestLogExportRequest,
    RequestLogListResponse,
    RequestLogResponse,
)
from app.schemas.traces import TraceResponse
from app.services.log_service import LogService

router = APIRouter(prefix="/logs", tags=["logs"])


@router.get(
    "/filter-options",
    summary="Get distinct models and features for filter dropdowns",
)
@require_permission("logs:read")
async def get_log_filter_options(
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Return all distinct model and feature values seen in this workspace's logs.
    Used to populate filter dropdowns in the Request Logs UI.
    """
    result = execute_query(
        """
        SELECT
            groupUniqArray(model)   AS models,
            groupUniqArray(feature) AS features
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND model    != ''
          AND feature  != ''
        """,
        {"workspace_id": workspace.id},
    )
    row = result.result_rows[0] if result.result_rows else ([], [])
    models   = sorted(str(v) for v in row[0] if v)
    features = sorted(str(v) for v in row[1] if v)
    return {"models": models, "features": features}


@router.get(
    "",
    response_model=RequestLogListResponse,
    summary="Get request logs with privacy enforcement",
    description="Get request logs with filters and pagination. Privacy setting respected: prompts/completions hidden if logging disabled.",
)
@require_permission("logs:read")
async def get_request_logs(
    start_date: str,
    end_date: str,
    limit: int = 100,
    offset: int = 0,
    model: str | None = None,
    feature: str | None = None,
    end_user_id: str | None = None,
    environment: str | None = None,
    search: str | None = None,
    min_cost_cents: int | None = None,
    max_cost_cents: int | None = None,
    status_code: int | None = None,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> RequestLogListResponse:
    """
    Get request logs with filters and privacy enforcement.

    Privacy Enforcement:
    - If workspace.log_prompts_and_completions is False, prompts and completions
      will be returned as "[Privacy: Disabled]"

    Args:
        start_date: Start date (ISO 8601)
        end_date: End date (ISO 8601)
        limit: Max results (1-1000, default: 100)
        offset: Pagination offset (default: 0)
        model: Filter by model
        feature: Filter by feature
        end_user_id: Filter by end user
        environment: Filter by environment
        search: Search in metadata
        min_cost_cents: Min cost filter
        max_cost_cents: Max cost filter
        status_code: Filter by status code
    """
    from datetime import datetime

    # Parse dates
    try:
        start_dt = datetime.fromisoformat(start_date.replace("Z", "+00:00"))
        end_dt = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid date format. Use ISO 8601 format.",
        )

    # Cap limit
    if limit > 1000:
        limit = 1000
    if limit < 1:
        limit = 1

    service = LogService(db)
    logs, total = await service.get_request_logs(
        workspace=workspace,
        start_date=start_dt,
        end_date=end_dt,
        limit=limit,
        offset=offset,
        model=model,
        feature=feature,
        end_user_id=end_user_id,
        environment=environment,
        search=search,
        min_cost_cents=min_cost_cents,
        max_cost_cents=max_cost_cents,
        status_code=status_code,
    )

    return RequestLogListResponse(
        logs=[RequestLogResponse(**log) for log in logs],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{request_id}",
    response_model=RequestLogDetailResponse,
    summary="Get request log detail with privacy enforcement",
    description="Get detailed request log by ID. Privacy setting respected.",
)
@require_permission("logs:read")
async def get_request_log_detail(
    request_id: str,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> RequestLogDetailResponse:
    """
    Get detailed request log by ID with privacy enforcement.

    Privacy Enforcement:
    - If workspace.log_prompts_and_completions is False, prompts and completions
      will be returned as "[Privacy: Disabled]"

    Args:
        request_id: Request ID
    """
    service = LogService(db)
    log = await service.get_request_log_detail(workspace, request_id)

    if not log:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Request log not found",
        )

    return RequestLogDetailResponse(**log)


@router.get(
    "/{request_id}/trace",
    response_model=TraceResponse,
    summary="Get full request trace (pipeline visibility)",
    description=(
        "Returns per-stage timing, headers, PII entity list, and prompt/response content "
        "for a single request. Owner role required to include the pre-masking original prompt."
    ),
)
@require_permission("logs:read")
async def get_request_trace(
    request_id: str,
    include_original_prompt: bool = False,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> TraceResponse:
    """
    Get the full pipeline trace for a single request.

    include_original_prompt=true is Owner-only: returns the decrypted original
    prompt before PII masking was applied.
    """
    if include_original_prompt and current_member.role != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner role required to view original (pre-masking) prompt",
        )

    service = LogService(db)
    trace = await service.get_request_trace(workspace, request_id, include_original_prompt)

    if not trace:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Request not found or trace data unavailable (request predates trace deployment)",
        )

    return TraceResponse(**{
        "request_id": trace["request_id"],
        "timestamp": trace["timestamp"],
        "total_latency_ms": trace["total_latency_ms"],
        "pipeline": trace["pipeline"],
        "summary": trace["summary"],
        "latency_breakdown": trace["latency_breakdown"],
    })


@router.post(
    "/export",
    summary="Export request logs with privacy enforcement",
    description="Export request logs to CSV or JSON. Privacy setting respected.",
)
@require_permission("logs:read")
async def export_request_logs(
    request: RequestLogExportRequest,
    current_member: WorkspaceMember = Depends(get_current_member),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """
    Export request logs to CSV or JSON with privacy enforcement.

    Privacy Enforcement:
    - If workspace.log_prompts_and_completions is False, prompts and completions
      will be returned as "[Privacy: Disabled]"

    Args:
        request: Export request with date range and format
    """
    service = LogService(db)
    export_data = await service.export_request_logs(
        workspace=workspace,
        start_date=request.start_date,
        end_date=request.end_date,
        format=request.format,
    )

    # Determine content type and filename
    if request.format == "csv":
        media_type = "text/csv"
        filename = f"request_logs_{request.start_date.strftime('%Y%m%d')}_{request.end_date.strftime('%Y%m%d')}.csv"
    else:
        media_type = "application/json"
        filename = f"request_logs_{request.start_date.strftime('%Y%m%d')}_{request.end_date.strftime('%Y%m%d')}.json"

    return Response(
        content=export_data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
