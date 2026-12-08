"""issue datetime fields

Revision ID: e6a8c1d3f5b7
Revises: d3e5a7c9b1f4
Create Date: 2026-12-07 11:00:00.000000

变更说明（问题时间精确到分钟）：
- `t_iss_issue.found_date / close_date / resolved_at` 由 DATE 改为 DATETIME；
- 历史已关闭问题从操作日志回填真实关闭时刻，解决时间同步；
- 发现时间与创建时间同日的，回填创建时刻；否则保留原日期 00:00:00。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'e6a8c1d3f5b7'
down_revision: str | None = 'd3e5a7c9b1f4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS = ('found_date', 'close_date', 'resolved_at')


def _has_table(table: str) -> bool:
    """表是否已存在。"""
    return table in sa.inspect(op.get_bind()).get_table_names()


def _column_types(table: str) -> dict[str, object]:
    """列名 -> 数据库类型。"""
    return {
        item['name']: item['type']
        for item in sa.inspect(op.get_bind()).get_columns(table)
    }


def upgrade() -> None:
    if not _has_table('t_iss_issue'):
        return
    types = _column_types('t_iss_issue')
    for column in _COLUMNS:
        if column in types and not isinstance(types[column], sa.DateTime):
            op.alter_column(
                't_iss_issue',
                column,
                existing_type=sa.Date(),
                type_=sa.DateTime(),
                existing_nullable=True,
            )

    # 关闭时间：取最后一次 STATUS -> CLOSED 的操作时刻
    op.execute(
        """
        UPDATE t_iss_issue i
        SET i.close_date = (
            SELECT l.create_time
            FROM t_iss_issue_log l
            WHERE l.issue_id = i.id
              AND l.deleted = 0
              AND l.action = 'STATUS'
              AND l.field = 'status'
              AND UPPER(l.new_value) = 'CLOSED'
            ORDER BY l.id DESC
            LIMIT 1
        )
        WHERE i.status = 'CLOSED'
          AND i.close_date IS NOT NULL
          AND EXISTS (
              SELECT 1
              FROM t_iss_issue_log l2
              WHERE l2.issue_id = i.id
                AND l2.deleted = 0
                AND l2.action = 'STATUS'
                AND l2.field = 'status'
                AND UPPER(l2.new_value) = 'CLOSED'
          )
        """
    )

    # 解决时间与关闭时间同源，保持口径一致
    op.execute(
        """
        UPDATE t_iss_issue
        SET resolved_at = close_date
        WHERE resolution = 'FIXED'
          AND resolved_at IS NOT NULL
          AND close_date IS NOT NULL
        """
    )

    # 发现时间：同日创建的回填创建时刻；缺失的用创建时间兜底
    op.execute(
        """
        UPDATE t_iss_issue
        SET found_date = TIMESTAMP(DATE(found_date), TIME(create_time))
        WHERE found_date IS NOT NULL
          AND create_time IS NOT NULL
          AND DATE(found_date) = DATE(create_time)
        """
    )
    op.execute(
        """
        UPDATE t_iss_issue
        SET found_date = create_time
        WHERE found_date IS NULL AND create_time IS NOT NULL
        """
    )


def downgrade() -> None:
    if not _has_table('t_iss_issue'):
        return
    types = _column_types('t_iss_issue')
    for column in _COLUMNS:
        if column in types and isinstance(types[column], sa.DateTime):
            op.alter_column(
                't_iss_issue',
                column,
                existing_type=sa.DateTime(),
                type_=sa.Date(),
                existing_nullable=True,
            )
