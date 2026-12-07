"""issue resolution

Revision ID: d3e5a7c9b1f4
Revises: c2f8a4d7e9b3
Create Date: 2026-12-07 10:00:00.000000

变更说明（Bug 关闭结论）：
- `t_iss_issue` 新增 `resolution`：FIXED / REJECTED / DUPLICATE / CANNOT_REPRO / DEFERRED；
- 历史已关闭问题统一回填 `FIXED`，与「关闭即解决」的旧口径保持一致；
- 未关闭问题保持空串。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'd3e5a7c9b1f4'
down_revision: str | None = 'c2f8a4d7e9b3'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_table(table: str) -> bool:
    """表是否已存在。"""
    return table in sa.inspect(op.get_bind()).get_table_names()


def _has_column(table: str, column: str) -> bool:
    """列是否已存在。"""
    return column in {
        item['name'] for item in sa.inspect(op.get_bind()).get_columns(table)
    }


def upgrade() -> None:
    if not _has_table('t_iss_issue'):
        return
    if not _has_column('t_iss_issue', 'resolution'):
        op.add_column(
            't_iss_issue',
            sa.Column(
                'resolution',
                sa.String(length=16),
                server_default='',
                nullable=False,
            ),
        )

    # 历史数据：已关闭的问题按旧的「关闭即解决」口径回填为 FIXED
    op.execute(
        """
        UPDATE t_iss_issue
        SET resolution = 'FIXED'
        WHERE status = 'CLOSED'
          AND (resolution IS NULL OR resolution = '')
        """
    )


def downgrade() -> None:
    if not _has_table('t_iss_issue'):
        return
    if _has_column('t_iss_issue', 'resolution'):
        op.drop_column('t_iss_issue', 'resolution')
