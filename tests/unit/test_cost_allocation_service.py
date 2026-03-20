"""Unit tests for cost allocation service."""

from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cost_center import CostCenter, CostCenterMapping
from app.services.cost_allocation_service import CostAllocationService


def _make_center(center_id: int, name: str, mappings: list[tuple[str, str]]) -> CostCenter:
    """Helper to create a mock CostCenter with mappings."""
    center = MagicMock(spec=CostCenter)
    center.id = center_id
    center.name = name
    center.owner_email = f"{name.lower().replace(' ', '_')}@example.com"
    center.mappings = []
    for match_type, match_value in mappings:
        m = MagicMock(spec=CostCenterMapping)
        m.match_type = match_type
        m.match_value = match_value
        center.mappings.append(m)
    return center


def _make_ch_result(rows: list[tuple]) -> MagicMock:
    """Helper to create a mock ClickHouse result."""
    result = MagicMock()
    result.result_rows = rows
    result.row_count = len(rows)
    return result


@pytest.mark.unit
class TestMatchToCostCenter:
    """Test the _match_to_cost_center logic."""

    def test_allocate_by_feature(self):
        """Test matching by feature name."""
        centers = [
            _make_center(1, "Chat", [("feature", "chat")]),
            _make_center(2, "Search", [("feature", "search")]),
            _make_center(3, "Analytics", [("feature", "analytics")]),
        ]
        service = CostAllocationService(MagicMock(spec=AsyncSession))

        assert service._match_to_cost_center(centers, "chat", "user1", "prod", "gpt-4") == 1
        assert service._match_to_cost_center(centers, "search", "user2", "prod", "gpt-4") == 2
        assert service._match_to_cost_center(centers, "analytics", "user3", "staging", "gpt-3.5") == 3

    def test_allocate_by_user(self):
        """Test matching by user ID."""
        centers = [
            _make_center(1, "Team A", [("user", "alice")]),
            _make_center(2, "Team B", [("user", "bob")]),
        ]
        service = CostAllocationService(MagicMock(spec=AsyncSession))

        assert service._match_to_cost_center(centers, "chat", "alice", "prod", "gpt-4") == 1
        assert service._match_to_cost_center(centers, "search", "bob", "prod", "gpt-4") == 2

    def test_allocate_by_environment(self):
        """Test matching by environment."""
        centers = [
            _make_center(1, "Production", [("environment", "production")]),
            _make_center(2, "Staging", [("environment", "staging")]),
        ]
        service = CostAllocationService(MagicMock(spec=AsyncSession))

        assert service._match_to_cost_center(centers, "chat", "user1", "production", "gpt-4") == 1
        assert service._match_to_cost_center(centers, "chat", "user1", "staging", "gpt-4") == 2

    def test_unmatched_requests_go_to_default(self):
        """Test that unmatched requests return 0 (Unassigned)."""
        centers = [
            _make_center(1, "Chat", [("feature", "chat")]),
        ]
        service = CostAllocationService(MagicMock(spec=AsyncSession))

        assert service._match_to_cost_center(centers, "unknown_feature", "user1", "prod", "gpt-4") == 0


@pytest.mark.unit
@pytest.mark.asyncio
class TestAllocateCosts:
    """Test the allocate_costs method."""

    @patch("app.services.cost_allocation_service.get_clickhouse_client")
    async def test_allocation_sums_equal_total(self, mock_get_ch, db_session: AsyncSession):
        """Test that allocated costs sum to the total."""
        # Mock ClickHouse
        mock_ch = MagicMock()
        mock_ch.query.return_value = _make_ch_result([
            ("chat", "user1", "prod", "gpt-4", 1000, 10),
            ("search", "user2", "prod", "gpt-4", 2000, 20),
            ("unknown", "user3", "staging", "gpt-3.5", 500, 5),
        ])
        mock_get_ch.return_value = mock_ch

        # Mock get_cost_centers to return centers
        service = CostAllocationService(db_session)
        centers = [
            _make_center(1, "Chat", [("feature", "chat")]),
            _make_center(2, "Search", [("feature", "search")]),
        ]

        with patch.object(service, "get_cost_centers", return_value=centers):
            result = await service.allocate_costs(workspace_id=1, period="2026-03")

        assert result["total_cost_cents"] == 3500
        alloc_sum = sum(a["total_cost_cents"] for a in result["allocations"])
        assert alloc_sum == result["total_cost_cents"]

    @patch("app.services.cost_allocation_service.get_clickhouse_client")
    async def test_unmatched_requests_go_to_unassigned(self, mock_get_ch, db_session: AsyncSession):
        """Test that unmatched requests go to the Unassigned bucket."""
        mock_ch = MagicMock()
        mock_ch.query.return_value = _make_ch_result([
            ("unknown_feature", "user1", "prod", "gpt-4", 500, 5),
        ])
        mock_get_ch.return_value = mock_ch

        service = CostAllocationService(db_session)
        centers = [
            _make_center(1, "Chat", [("feature", "chat")]),
        ]

        with patch.object(service, "get_cost_centers", return_value=centers):
            result = await service.allocate_costs(workspace_id=1, period="2026-03")

        unassigned = [a for a in result["allocations"] if a["cost_center_name"] == "Unassigned"]
        assert len(unassigned) == 1
        assert unassigned[0]["total_cost_cents"] == 500

    @patch("app.services.cost_allocation_service.get_clickhouse_client")
    async def test_generate_chargeback_csv(self, mock_get_ch, db_session: AsyncSession):
        """Test CSV generation format."""
        mock_ch = MagicMock()
        mock_ch.query.return_value = _make_ch_result([
            ("chat", "user1", "prod", "gpt-4", 1000, 10),
            ("search", "user2", "prod", "gpt-4", 2000, 20),
        ])
        mock_get_ch.return_value = mock_ch

        service = CostAllocationService(db_session)
        centers = [
            _make_center(1, "Chat", [("feature", "chat")]),
            _make_center(2, "Search", [("feature", "search")]),
        ]

        with patch.object(service, "get_cost_centers", return_value=centers):
            csv_content = await service.generate_chargeback_csv(workspace_id=1, period="2026-03")

        assert "Cost Center" in csv_content
        assert "Owner" in csv_content
        assert "Cost (USD)" in csv_content
        assert "Chat" in csv_content
        assert "Search" in csv_content
        assert "Total" in csv_content
        assert "$30.00" in csv_content  # total = 3000 cents = $30.00

    @patch("app.services.cost_allocation_service.get_clickhouse_client")
    async def test_generate_chargeback_pdf(self, mock_get_ch, db_session: AsyncSession):
        """Test PDF generation returns non-empty bytes."""
        mock_ch = MagicMock()
        mock_ch.query.return_value = _make_ch_result([
            ("chat", "user1", "prod", "gpt-4", 1000, 10),
        ])
        mock_get_ch.return_value = mock_ch

        service = CostAllocationService(db_session)
        centers = [
            _make_center(1, "Chat", [("feature", "chat")]),
        ]

        with patch.object(service, "get_cost_centers", return_value=centers):
            pdf_content = await service.generate_chargeback_pdf(workspace_id=1, period="2026-03")

        assert isinstance(pdf_content, bytes)
        assert len(pdf_content) > 0
