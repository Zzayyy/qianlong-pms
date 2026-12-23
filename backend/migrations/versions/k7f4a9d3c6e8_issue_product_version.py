"""issue product version

Revision ID: k7f4a9d3c6e8
Revises: j6e3f9c8a2b5
Create Date: 2026-12-22 15:00:00.000000

变更说明（生产问题增加版本信息）：
- `t_iss_issue` 新增 `product_version`，人工填写、可选，记录问题发生时的产品/发布版本；
- Bug 与生产问题共用表结构，前端只在生产问题表单展示和填写。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "k7f4a9d3c6e8"
down_revision: str | None = "j6e3f9c8a2b5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_column(table: str, column: str) -> bool:
    """列是否已存在（MySQL DDL 非事务，失败重跑时避免重复加列）。"""
    return column in {item["name"] for item in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if not _has_column("t_iss_issue", "product_version"):
        op.add_column(
            "t_iss_issue",
            sa.Column("product_version", sa.String(64), server_default="", nullable=False),
        )


def downgrade() -> None:
    if _has_column("t_iss_issue", "product_version"):
        op.drop_column("t_iss_issue", "product_version")
