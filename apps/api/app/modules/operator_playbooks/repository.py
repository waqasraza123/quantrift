from uuid import UUID

from sqlalchemy import Select, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.operator_playbooks.models import OperatorPlaybook, OperatorPlaybookEvaluation


class OperatorPlaybookRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_playbooks(self, enabled_only: bool = False) -> list[OperatorPlaybook]:
        statement: Select[tuple[OperatorPlaybook]] = (
            select(OperatorPlaybook)
            .where(OperatorPlaybook.workspace_id.is_(None))
            .order_by(
                OperatorPlaybook.priority.asc(),
                OperatorPlaybook.key.asc(),
            )
        )
        if enabled_only:
            statement = statement.where(OperatorPlaybook.is_enabled.is_(True))
        result = await self.session.execute(statement)
        return list(result.scalars().all())

    async def get_by_key(self, key: str) -> OperatorPlaybook | None:
        statement: Select[tuple[OperatorPlaybook]] = (
            select(OperatorPlaybook)
            .where(OperatorPlaybook.key == key, OperatorPlaybook.workspace_id.is_(None))
            .order_by(OperatorPlaybook.version.desc())
            .limit(1)
        )
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def seed_defaults(
        self, definitions: tuple[OperatorPlaybook, ...]
    ) -> list[OperatorPlaybook]:
        rows = [
            {
                "key": item.key,
                "version": item.version,
                "name": item.name,
                "description": item.description,
                "is_enabled": item.is_enabled,
                "priority": item.priority,
                "rules_json": item.rules_json,
            }
            for item in definitions
        ]
        await self.session.execute(
            insert(OperatorPlaybook)
            .values(rows)
            .on_conflict_do_nothing(
                index_elements=[OperatorPlaybook.key, OperatorPlaybook.version],
                index_where=OperatorPlaybook.workspace_id.is_(None),
            )
        )
        identities = [(item.key, item.version) for item in definitions]
        seeded = await self.session.scalars(
            select(OperatorPlaybook).where(
                OperatorPlaybook.workspace_id.is_(None),
                tuple_(OperatorPlaybook.key, OperatorPlaybook.version).in_(identities),
            )
        )
        by_identity = {(item.key, item.version): item for item in seeded}
        return [by_identity[key] for key in identities]

    async def create_evaluation(
        self,
        evaluation: OperatorPlaybookEvaluation,
    ) -> OperatorPlaybookEvaluation:
        self.session.add(evaluation)
        await self.session.flush()
        await self.session.refresh(evaluation)
        return evaluation

    async def list_evaluations(
        self,
        workspace_id: UUID,
        limit: int,
        offset: int,
    ) -> list[OperatorPlaybookEvaluation]:
        statement: Select[tuple[OperatorPlaybookEvaluation]] = (
            select(OperatorPlaybookEvaluation)
            .where(OperatorPlaybookEvaluation.workspace_id == workspace_id)
            .order_by(OperatorPlaybookEvaluation.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(statement)
        return list(result.scalars().all())
