"""Cross-provider cost comparison and what-if analysis."""

from app.core.clickhouse import get_clickhouse_client
from app.services.provider_pricing import PROVIDER_PRICING, get_equivalent_models, get_model_pricing


class CostComparisonService:
    """Compares costs across providers and generates migration plans."""

    async def compare_workspace_costs(self, workspace_id: int) -> dict:
        """Compare current workspace costs with alternatives."""
        ch_client = get_clickhouse_client()

        query = """
        SELECT
            model,
            provider,
            COUNT(*) as request_count,
            SUM(prompt_tokens) as total_input_tokens,
            SUM(completion_tokens) as total_output_tokens,
            SUM(total_cost_cents) as total_cost_cents
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND timestamp >= now() - INTERVAL 30 DAY
        GROUP BY model, provider
        ORDER BY total_cost_cents DESC
        """

        result = ch_client.query(query, parameters={"workspace_id": workspace_id})

        comparisons = []
        total_current_cost = 0
        total_best_alternative_cost = 0

        for row in result.result_rows:
            model, provider, count, input_tokens, output_tokens, cost_cents = row
            total_current_cost += cost_cents

            equivalents = get_equivalent_models(model)
            alternatives = []

            for eq in equivalents:
                eq_pricing = eq["pricing"]
                # Calculate hypothetical cost
                alt_cost = (
                    input_tokens / 1_000_000 * eq_pricing["input"] +
                    output_tokens / 1_000_000 * eq_pricing["output"]
                ) * 100  # Convert to cents

                savings_cents = cost_cents - alt_cost
                savings_pct = (savings_cents / cost_cents * 100) if cost_cents > 0 else 0

                alternatives.append({
                    "provider": eq["provider"],
                    "model": eq["model"],
                    "hypothetical_cost_cents": round(alt_cost),
                    "savings_cents": round(savings_cents),
                    "savings_percentage": round(savings_pct, 1),
                })

            # Sort by savings
            alternatives.sort(key=lambda x: x["savings_cents"], reverse=True)

            best_alt_cost = min(a["hypothetical_cost_cents"] for a in alternatives) if alternatives else cost_cents
            total_best_alternative_cost += best_alt_cost

            comparisons.append({
                "current_model": model,
                "current_provider": provider,
                "request_count": count,
                "current_cost_cents": cost_cents,
                "alternatives": alternatives,
            })

        return {
            "models": comparisons,
            "total_current_cost_cents": total_current_cost,
            "total_best_alternative_cents": round(total_best_alternative_cost),
            "potential_savings_cents": round(total_current_cost - total_best_alternative_cost),
            "potential_savings_percentage": round(
                (total_current_cost - total_best_alternative_cost) / total_current_cost * 100, 1
            ) if total_current_cost > 0 else 0,
        }

    async def what_if_analysis(self, workspace_id: int, target_provider: str) -> dict:
        """What-if: what would costs be if using a single provider?"""
        ch_client = get_clickhouse_client()

        query = """
        SELECT
            model,
            SUM(prompt_tokens) as total_input_tokens,
            SUM(completion_tokens) as total_output_tokens,
            SUM(total_cost_cents) as total_cost_cents
        FROM llm_requests
        WHERE workspace_id = {workspace_id:UInt32}
          AND timestamp >= now() - INTERVAL 30 DAY
        GROUP BY model
        """

        result = ch_client.query(query, parameters={"workspace_id": workspace_id})

        current_total = 0
        hypothetical_total = 0
        model_mapping = []

        target_models = PROVIDER_PRICING.get(target_provider, {})

        for row in result.result_rows:
            model, input_tokens, output_tokens, cost_cents = row
            current_total += cost_cents

            # Find best equivalent in target provider
            equivalents = get_equivalent_models(model)
            target_eq = next(
                (eq for eq in equivalents if eq["provider"] == target_provider),
                None
            )

            if target_eq:
                alt_cost = (
                    input_tokens / 1_000_000 * target_eq["pricing"]["input"] +
                    output_tokens / 1_000_000 * target_eq["pricing"]["output"]
                ) * 100
                hypothetical_total += alt_cost
                model_mapping.append({
                    "from_model": model,
                    "to_model": target_eq["model"],
                    "current_cost_cents": cost_cents,
                    "hypothetical_cost_cents": round(alt_cost),
                })
            else:
                hypothetical_total += cost_cents
                model_mapping.append({
                    "from_model": model,
                    "to_model": None,
                    "current_cost_cents": cost_cents,
                    "hypothetical_cost_cents": cost_cents,
                    "note": "No equivalent found",
                })

        return {
            "target_provider": target_provider,
            "current_total_cents": current_total,
            "hypothetical_total_cents": round(hypothetical_total),
            "savings_cents": round(current_total - hypothetical_total),
            "savings_percentage": round(
                (current_total - hypothetical_total) / current_total * 100, 1
            ) if current_total > 0 else 0,
            "model_mapping": model_mapping,
        }

    async def get_migration_plan(self, workspace_id: int, target_provider: str) -> dict:
        """Generate a step-by-step migration plan."""
        what_if = await self.what_if_analysis(workspace_id, target_provider)

        steps = []
        for i, mapping in enumerate(what_if["model_mapping"], 1):
            if mapping.get("to_model"):
                steps.append({
                    "step": i,
                    "action": f"Replace {mapping['from_model']} with {mapping['to_model']}",
                    "savings_cents": mapping["current_cost_cents"] - mapping["hypothetical_cost_cents"],
                    "risk": "low" if mapping["hypothetical_cost_cents"] < mapping["current_cost_cents"] else "medium",
                })

        # Sort by savings (highest first)
        steps.sort(key=lambda s: s["savings_cents"], reverse=True)
        for i, step in enumerate(steps, 1):
            step["step"] = i

        return {
            "target_provider": target_provider,
            "total_savings_cents": what_if["savings_cents"],
            "steps": steps,
        }
