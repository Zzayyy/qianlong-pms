"""requirement free maintenance end date

Revision ID: p3c9d4a1e6f8
Revises: o2b8e3f1d5c7
Create Date: 2026-12-23 17:20:00.000000

变更说明（原始需求新增免费维护截止日）：
- `t_crm_requirement` 新增 `free_maintenance_end_date`（DATE，可空）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "p3c9d4a1e6f8"
down_revision: str | None = "o2b8e3f1d5c7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_column(table: str, column: str) -> bool:
    """列是否已存在（MySQL DDL 非事务，失败重跑时避免重复加列）。"""
    return column in {item["name"] for item in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if not _has_column("t_crm_requirement", "free_maintenance_end_date"):
        op.add_column(
            "t_crm_requirement",
            sa.Column("free_maintenance_end_date", sa.Date(), nullable=True),
        )


def downgrade() -> None:
    if _has_column("t_crm_requirement", "free_maintenance_end_date"):
        op.drop_column("t_crm_requirement", "free_maintenance_end_date")
