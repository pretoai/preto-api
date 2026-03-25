"""Cost allocation engine for chargeback reporting."""

import csv
import io
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.clickhouse import get_clickhouse_client
from app.models.cost_center import CostCenter, CostCenterMapping


class CostAllocationService:
    """Allocates LLM costs to cost centers and generates chargeback reports."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_cost_centers(self, workspace_id: int) -> list[CostCenter]:
        """Get all cost centers for a workspace."""
        result = await self.db.execute(
            select(CostCenter)
            .where(CostCenter.workspace_id == workspace_id)
            .options(selectinload(CostCenter.mappings))
            .order_by(CostCenter.name)
        )
        return list(result.scalars().all())

    async def create_cost_center(
        self,
        workspace_id: int,
        name: str,
        description: str | None = None,
        owner_email: str | None = None,
        mappings: list[dict] | None = None,
    ) -> CostCenter:
        """Create a new cost center with optional mappings."""
        center = CostCenter(
            workspace_id=workspace_id,
            name=name,
            description=description,
            owner_email=owner_email,
        )
        self.db.add(center)
        await self.db.flush()

        if mappings:
            for m in mappings:
                mapping = CostCenterMapping(
                    cost_center_id=center.id,
                    match_type=m["match_type"],
                    match_value=m["match_value"],
                )
                self.db.add(mapping)

        await self.db.commit()
        await self.db.refresh(center)
        return center

    async def update_cost_center(self, center_id: int, **kwargs) -> CostCenter:
        """Update a cost center."""
        result = await self.db.execute(
            select(CostCenter).where(CostCenter.id == center_id)
        )
        center = result.scalar_one_or_none()
        if not center:
            raise ValueError("Cost center not found")

        for key, value in kwargs.items():
            if hasattr(center, key):
                setattr(center, key, value)

        await self.db.commit()
        await self.db.refresh(center)
        return center

    async def delete_cost_center(self, center_id: int) -> None:
        """Delete a cost center."""
        result = await self.db.execute(
            select(CostCenter).where(CostCenter.id == center_id)
        )
        center = result.scalar_one_or_none()
        if not center:
            raise ValueError("Cost center not found")
        await self.db.delete(center)
        await self.db.commit()

    async def allocate_costs(self, workspace_id: int, period: str) -> dict:
        """Allocate costs to cost centers for a given period (YYYY-MM)."""
        # Get cost centers with mappings
        centers = await self.get_cost_centers(workspace_id)

        # Query ClickHouse for cost data
        ch_client = get_clickhouse_client()
        year, month = period.split("-")

        query = """
        SELECT
            feature,
            end_user_id,
            environment,
            model,
            SUM(total_cost_cents) as cost_cents,
            COUNT(*) as request_count
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND toYear(timestamp) = {year:UInt32}
          AND toMonth(timestamp) = {month:UInt32}
        GROUP BY feature, end_user_id, environment, model
        """

        result = ch_client.query(
            query,
            parameters={
                "workspace_id": workspace_id,
                "year": int(year),
                "month": int(month),
            },
        )

        # Build allocation
        allocations: dict[int, dict] = {
            center.id: {
                "cost_center_id": center.id,
                "cost_center_name": center.name,
                "owner_email": center.owner_email,
                "total_cost_cents": 0,
                "request_count": 0,
            }
            for center in centers
        }

        # Add "Unassigned" bucket
        allocations[0] = {
            "cost_center_id": None,
            "cost_center_name": "Unassigned",
            "owner_email": None,
            "total_cost_cents": 0,
            "request_count": 0,
        }

        total_cost = 0

        for row in result.result_rows:
            feature, user_id, environment, model, cost_cents, req_count = row
            total_cost += cost_cents

            # Find matching cost center
            matched_center_id = self._match_to_cost_center(
                centers, feature, user_id, environment, model
            )

            target = allocations.get(matched_center_id, allocations[0])
            target["total_cost_cents"] += cost_cents
            target["request_count"] += req_count

        # Calculate percentages
        for alloc in allocations.values():
            alloc["percentage"] = (
                round(alloc["total_cost_cents"] / total_cost * 100, 2)
                if total_cost > 0
                else 0
            )

        return {
            "period": period,
            "total_cost_cents": total_cost,
            "allocations": list(allocations.values()),
        }

    def _match_to_cost_center(
        self,
        centers: list[CostCenter],
        feature: str | None,
        user_id: str | None,
        environment: str | None,
        model: str | None,
    ) -> int:
        """Match a request to a cost center based on mapping rules."""
        for center in centers:
            for mapping in center.mappings:
                if (
                    mapping.match_type == "feature"
                    and mapping.match_value == feature
                ):
                    return center.id
                elif (
                    mapping.match_type == "user"
                    and mapping.match_value == user_id
                ):
                    return center.id
                elif (
                    mapping.match_type == "environment"
                    and mapping.match_value == environment
                ):
                    return center.id
                elif (
                    mapping.match_type == "model"
                    and mapping.match_value == model
                ):
                    return center.id
        return 0  # Unassigned

    async def get_time_series(self, workspace_id: int, period: str) -> dict:
        """Get daily cost breakdown by cost center for a given period."""
        centers = await self.get_cost_centers(workspace_id)
        ch_client = get_clickhouse_client()
        year, month = period.split("-")

        query = """
        SELECT
            toDate(timestamp) as date,
            feature,
            end_user_id,
            environment,
            model,
            SUM(total_cost_cents) as cost_cents
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND toYear(timestamp) = {year:UInt32}
          AND toMonth(timestamp) = {month:UInt32}
        GROUP BY toDate(timestamp), feature, end_user_id, environment, model
        ORDER BY toDate(timestamp)
        """

        result = ch_client.query(
            query,
            parameters={
                "workspace_id": workspace_id,
                "year": int(year),
                "month": int(month),
            },
        )

        by_date: dict[str, dict[str, float]] = {}
        center_names: set[str] = set()

        for row in result.result_rows:
            date, feature, user_id, environment, model, cost_cents = row
            date_str = date.strftime("%Y-%m-%d") if hasattr(date, "strftime") else str(date)[:10]
            if date_str not in by_date:
                by_date[date_str] = {}
            center_id = self._match_to_cost_center(centers, feature, user_id, environment, model)
            center_name = next((c.name for c in centers if c.id == center_id), "Unassigned")
            center_names.add(center_name)
            by_date[date_str][center_name] = by_date[date_str].get(center_name, 0) + cost_cents / 100

        series = [{"date": d, **costs} for d, costs in sorted(by_date.items())]

        return {
            "period": period,
            "cost_centers": sorted(center_names),
            "series": series,
        }

    async def get_breakdown(self, workspace_id: int, center_id: int, period: str) -> dict:
        """Get cost breakdown by model for a specific cost center."""
        centers = await self.get_cost_centers(workspace_id)
        center = next((c for c in centers if c.id == center_id), None)
        if not center:
            raise ValueError("Cost center not found")

        ch_client = get_clickhouse_client()
        year, month = period.split("-")

        col_map = {
            "feature": "feature",
            "user": "end_user_id",
            "environment": "environment",
            "model": "model",
        }
        conditions: list[str] = []
        params: dict = {
            "workspace_id": workspace_id,
            "year": int(year),
            "month": int(month),
        }
        for i, mapping in enumerate(center.mappings):
            col = col_map.get(mapping.match_type)
            if col:
                key = f"val_{i}"
                conditions.append(f"({col} = {{{key}:String}})")
                params[key] = mapping.match_value

        where_mapping = f"AND ({' OR '.join(conditions)})" if conditions else ""

        query = f"""
        SELECT
            model,
            SUM(total_cost_cents) as cost_cents,
            COUNT(*) as request_count
        FROM llm_requests
        WHERE workspace_id = {{workspace_id:UInt32}}
          AND toYear(timestamp) = {{year:UInt32}}
          AND toMonth(timestamp) = {{month:UInt32}}
          {where_mapping}
        GROUP BY model
        ORDER BY cost_cents DESC
        """

        result = ch_client.query(query, parameters=params)

        breakdown = []
        total_cents = 0
        for row in result.result_rows:
            model, cost_cents, req_count = row
            total_cents += cost_cents
            breakdown.append({
                "model": model,
                "cost_usd": round(cost_cents / 100, 4),
                "request_count": int(req_count),
            })

        for item in breakdown:
            item["percentage"] = round(item["cost_usd"] / (total_cents / 100) * 100, 2) if total_cents > 0 else 0

        return {
            "cost_center_id": center_id,
            "cost_center_name": center.name,
            "period": period,
            "breakdown": breakdown,
        }

    async def generate_chargeback_csv(
        self, workspace_id: int, period: str
    ) -> str:
        """Generate CSV chargeback report."""
        allocation = await self.allocate_costs(workspace_id, period)

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            ["Cost Center", "Owner", "Cost (USD)", "Requests", "Percentage"]
        )

        for alloc in allocation["allocations"]:
            writer.writerow(
                [
                    alloc["cost_center_name"],
                    alloc["owner_email"] or "",
                    f"${alloc['total_cost_cents'] / 100:.2f}",
                    alloc["request_count"],
                    f"{alloc['percentage']:.1f}%",
                ]
            )

        writer.writerow([])
        writer.writerow(
            [
                "Total",
                "",
                f"${allocation['total_cost_cents'] / 100:.2f}",
                "",
                "100%",
            ]
        )

        return output.getvalue()

    async def generate_chargeback_pdf(
        self, workspace_id: int, period: str
    ) -> bytes:
        """Generate PDF chargeback report (simple text-based)."""
        allocation = await self.allocate_costs(workspace_id, period)

        # Simple text-based PDF using reportlab if available, else plaintext
        try:
            from reportlab.lib.pagesizes import letter
            from reportlab.pdfgen import canvas

            buffer = io.BytesIO()
            c = canvas.Canvas(buffer, pagesize=letter)

            c.setFont("Helvetica-Bold", 16)
            c.drawString(72, 750, f"Chargeback Report - {period}")
            c.setFont("Helvetica", 10)
            c.drawString(72, 730, f"Workspace ID: {workspace_id}")
            c.drawString(
                72,
                715,
                f"Generated: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}",
            )

            y = 680
            c.setFont("Helvetica-Bold", 10)
            c.drawString(72, y, "Cost Center")
            c.drawString(250, y, "Owner")
            c.drawString(380, y, "Cost (USD)")
            c.drawString(460, y, "Requests")

            y -= 20
            c.setFont("Helvetica", 10)
            for alloc in allocation["allocations"]:
                c.drawString(72, y, alloc["cost_center_name"])
                c.drawString(250, y, alloc["owner_email"] or "—")
                c.drawString(
                    380, y, f"${alloc['total_cost_cents'] / 100:.2f}"
                )
                c.drawString(460, y, str(alloc["request_count"]))
                y -= 15

            y -= 10
            c.setFont("Helvetica-Bold", 10)
            c.drawString(72, y, "TOTAL")
            c.drawString(
                380, y, f"${allocation['total_cost_cents'] / 100:.2f}"
            )

            c.save()
            return buffer.getvalue()
        except ImportError:
            # Fallback to plain text
            return repr(allocation).encode()
