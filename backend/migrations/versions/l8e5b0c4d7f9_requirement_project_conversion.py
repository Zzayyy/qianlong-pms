"""requirement project conversion

Revision ID: l8e5b0c4d7f9
Revises: k7f4a9d3c6e8
Create Date: 2026-12-23 10:00:00.000000

变更说明（原始需求直接转项目）：
- `t_crm_requirement` 新增 `project_id`，记录需求直接转成的项目；
- 需求状态新增 `PROJECT`（已转项目）与 `VOID`（作废）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "l8e5b0c4d7f9"
down_revision: str | None = "k7f4a9d3c6e8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_column(table: str, column: str) -> bool:
    """列是否已存在（MySQL DDL 非事务，失败重跑时避免重复加列）。"""
    return column in {item["name"] for item in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if not _has_column("t_crm_requirement", "project_id"):
        op.add_column(
            "t_crm_requirement",
            sa.Column("project_id", sa.BigInteger(), nullable=True),
        )


def downgrade() -> None:
    if _has_column("t_crm_requirement", "project_id"):
        op.drop_column("t_crm_requirement", "project_id")
