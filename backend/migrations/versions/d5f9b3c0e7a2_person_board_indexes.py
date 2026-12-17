"""person board covering indexes

Revision ID: d5f9b3c0e7a2
Revises: c4f8a2b9d6e1
Create Date: 2026-12-17 10:30:00.000000

变更说明（人员看板查询性能优化）：
- 问题单按负责人聚合补覆盖索引 `(owner_id, issue_type, deleted, status, close_date)`；
- 问题单按解决人聚合补覆盖索引 `(resolved_by, issue_type, deleted, resolved_at)`；
- 任务按负责人聚合补覆盖索引 `(owner_id, deleted, status, plan_end)`。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'd5f9b3c0e7a2'
down_revision: str | None = 'c4f8a2b9d6e1'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: (表名, 索引名, 列)
_INDEXES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        't_iss_issue',
        'ix_t_iss_issue_owner_cover',
        ('owner_id', 'issue_type', 'deleted', 'status', 'close_date'),
    ),
    (
        't_iss_issue',
        'ix_t_iss_issue_resolved_cover',
        ('resolved_by', 'issue_type', 'deleted', 'resolved_at'),
    ),
    (
        't_prj_task',
        'ix_t_prj_task_owner_cover',
        ('owner_id', 'deleted', 'status', 'plan_end'),
    ),
)


def _has_table(table: str) -> bool:
    """表是否已存在。"""
    return table in sa.inspect(op.get_bind()).get_table_names()


def _has_index(table: str, index: str) -> bool:
    """索引是否已存在。"""
    return index in {
        item['name'] for item in sa.inspect(op.get_bind()).get_indexes(table)
    }


def upgrade() -> None:
    for table, name, columns in _INDEXES:
        if _has_table(table) and not _has_index(table, name):
            op.create_index(name, table, list(columns))


def downgrade() -> None:
    for table, name, _columns in _INDEXES:
        if _has_table(table) and _has_index(table, name):
            op.drop_index(name, table_name=table)
