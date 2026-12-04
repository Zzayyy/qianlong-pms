"""issue resolved by

Revision ID: c2f8a4d7e9b3
Revises: a9c4e7f2b6d1
Create Date: 2026-12-04 15:00:00.000000

变更说明（人员看板 P2）：
- `t_iss_issue` 新增 `resolved_by` / `resolved_at`，关闭时记录真正的解决人；
- 历史已关闭问题从操作日志回填（取最后一次 STATUS→CLOSED 的操作人，缺失时回落负责人）；
- 补 `(resolved_by, issue_type)` 索引，支撑「我解决的」聚合。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'c2f8a4d7e9b3'
down_revision: str | None = 'a9c4e7f2b6d1'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEX_NAME = 'ix_t_iss_issue_resolved_type'


def _has_table(table: str) -> bool:
    """表是否已存在。"""
    return table in sa.inspect(op.get_bind()).get_table_names()


def _has_column(table: str, column: str) -> bool:
    """列是否已存在。"""
    return column in {
        item['name'] for item in sa.inspect(op.get_bind()).get_columns(table)
    }


def _has_index(table: str, index: str) -> bool:
    """索引是否已存在。"""
    return index in {
        item['name'] for item in sa.inspect(op.get_bind()).get_indexes(table)
    }


def upgrade() -> None:
    if not _has_table('t_iss_issue'):
        return
    if not _has_column('t_iss_issue', 'resolved_by'):
        op.add_column(
            't_iss_issue',
            sa.Column(
                'resolved_by',
                sa.BigInteger(),
                server_default='0',
                nullable=False,
            ),
        )
    if not _has_column('t_iss_issue', 'resolved_at'):
        op.add_column(
            't_iss_issue',
            sa.Column('resolved_at', sa.Date(), nullable=True),
        )

    # 历史回填：操作日志里最后一次“关闭”的操作人 + 操作日期；没有日志时回落负责人/关闭日
    op.execute(
        """
        UPDATE t_iss_issue i
        SET i.resolved_by = COALESCE(
                (
                    SELECT l.operator_id
                    FROM t_iss_issue_log l
                    WHERE l.issue_id = i.id
                      AND l.deleted = 0
                      AND l.action = 'STATUS'
                      AND l.field = 'status'
                      AND UPPER(l.new_value) = 'CLOSED'
                    ORDER BY l.id DESC
                    LIMIT 1
                ),
                i.owner_id,
                0
            ),
            i.resolved_at = COALESCE(
                (
                    SELECT DATE(l.create_time)
                    FROM t_iss_issue_log l
                    WHERE l.issue_id = i.id
                      AND l.deleted = 0
                      AND l.action = 'STATUS'
                      AND l.field = 'status'
                      AND UPPER(l.new_value) = 'CLOSED'
                    ORDER BY l.id DESC
                    LIMIT 1
                ),
                i.close_date
            )
        WHERE i.deleted = 0
          AND i.status = 'CLOSED'
          AND (i.resolved_by IS NULL OR i.resolved_by = 0)
        """
    )

    if not _has_index('t_iss_issue', _INDEX_NAME):
        op.create_index(
            _INDEX_NAME, 't_iss_issue', ['resolved_by', 'issue_type']
        )


def downgrade() -> None:
    if not _has_table('t_iss_issue'):
        return
    if _has_index('t_iss_issue', _INDEX_NAME):
        op.drop_index(_INDEX_NAME, table_name='t_iss_issue')
    if _has_column('t_iss_issue', 'resolved_at'):
        op.drop_column('t_iss_issue', 'resolved_at')
    if _has_column('t_iss_issue', 'resolved_by'):
        op.drop_column('t_iss_issue', 'resolved_by')
