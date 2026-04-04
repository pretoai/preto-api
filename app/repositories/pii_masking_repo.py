"""Repository for PII masking rules and document types."""

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.pii_masking import DocumentType, PIIMaskingRule


class PIIMaskingRepo:
    """Data access layer for pii_masking_rules and document_types."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ------------------------------------------------------------------ rules

    async def get_rules_by_level(
        self,
        workspace_id: int,
        level: str,
        scope_value: str | None = None,
    ) -> PIIMaskingRule | None:
        result = await self.db.execute(
            select(PIIMaskingRule).where(
                and_(
                    PIIMaskingRule.workspace_id == workspace_id,
                    PIIMaskingRule.rule_level == level,
                    PIIMaskingRule.scope_value == scope_value,
                )
            )
        )
        return result.scalar_one_or_none()

    async def list_rules(self, workspace_id: int) -> list[PIIMaskingRule]:
        result = await self.db.execute(
            select(PIIMaskingRule)
            .where(PIIMaskingRule.workspace_id == workspace_id)
            .order_by(PIIMaskingRule.rule_level, PIIMaskingRule.scope_value)
        )
        return list(result.scalars().all())

    async def upsert_rule(
        self,
        workspace_id: int,
        level: str,
        scope_value: str | None,
        entity_rules: dict,
        created_by: int | None = None,
    ) -> PIIMaskingRule:
        rule = await self.get_rules_by_level(workspace_id, level, scope_value)
        if rule is None:
            rule = PIIMaskingRule(
                workspace_id=workspace_id,
                rule_level=level,
                scope_value=scope_value,
                entity_rules=entity_rules,
                created_by=created_by,
            )
            self.db.add(rule)
        else:
            rule.entity_rules = entity_rules
        await self.db.flush()
        await self.db.refresh(rule)
        return rule

    async def delete_rule(self, workspace_id: int, rule_id: int) -> bool:
        result = await self.db.execute(
            select(PIIMaskingRule).where(
                and_(
                    PIIMaskingRule.id == rule_id,
                    PIIMaskingRule.workspace_id == workspace_id,
                )
            )
        )
        rule = result.scalar_one_or_none()
        if rule is None:
            return False
        await self.db.delete(rule)
        await self.db.flush()
        return True

    # ------------------------------------------------------ document types

    async def list_document_types(self, workspace_id: int) -> list[DocumentType]:
        result = await self.db.execute(
            select(DocumentType)
            .where(DocumentType.workspace_id == workspace_id)
            .order_by(DocumentType.is_predefined.desc(), DocumentType.type_key)
        )
        return list(result.scalars().all())

    async def get_document_type(
        self, workspace_id: int, type_key: str
    ) -> DocumentType | None:
        result = await self.db.execute(
            select(DocumentType).where(
                and_(
                    DocumentType.workspace_id == workspace_id,
                    DocumentType.type_key == type_key,
                )
            )
        )
        return result.scalar_one_or_none()

    async def count_custom_document_types(self, workspace_id: int) -> int:
        result = await self.db.execute(
            select(func.count(DocumentType.id)).where(
                and_(
                    DocumentType.workspace_id == workspace_id,
                    DocumentType.is_predefined == False,  # noqa: E712
                )
            )
        )
        return result.scalar_one() or 0

    async def create_document_type(
        self,
        workspace_id: int,
        type_key: str,
        display_name: str,
        is_predefined: bool = False,
    ) -> DocumentType:
        doc_type = DocumentType(
            workspace_id=workspace_id,
            type_key=type_key,
            display_name=display_name,
            is_predefined=is_predefined,
        )
        self.db.add(doc_type)
        await self.db.flush()
        await self.db.refresh(doc_type)
        return doc_type

    async def delete_document_type(self, workspace_id: int, type_key: str) -> bool:
        doc_type = await self.get_document_type(workspace_id, type_key)
        if doc_type is None or doc_type.is_predefined:
            return False
        await self.db.delete(doc_type)
        await self.db.flush()
        return True
