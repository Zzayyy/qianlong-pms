"""issue log content

Revision ID: e8f3c1a7d2b4
Revises: d5f9b3c0e7a2
Create Date: 2026-12-18 10:00:00.000000

变更说明：`t_iss_issue_log` 增加 `content` 字段，保存问题历史中的备注正文
（禅道迁移的评论/处理说明，纯文本），供问题详情页历史记录展示。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'e8f3c1a7d2b4'
down_revision: str | None = 'd5f9b3c0e7a2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_column(table: str, column: str) -> bool:
    """字段是否已存在。"""
    return column in {
        item['name'] for item in sa.inspect(op.get_bind()).get_columns(table)
    }


def upgrade() -> None:
    if not _has_column('t_iss_issue_log', 'content'):
        op.add_column('t_iss_issue_log', sa.Column('content', sa.Text(), nullable=True))
        op.execute("UPDATE t_iss_issue_log SET content = '' WHERE content IS NULL")
        op.alter_column(
            't_iss_issue_log',
            'content',
            existing_type=sa.Text(),
            nullable=False,
            existing_nullable=True,
        )


def downgrade() -> None:
    if _has_column('t_iss_issue_log', 'content'):
        op.drop_column('t_iss_issue_log', 'content')
