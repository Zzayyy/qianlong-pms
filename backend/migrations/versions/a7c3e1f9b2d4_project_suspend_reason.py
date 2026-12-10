"""project suspend reason

Revision ID: a7c3e1f9b2d4
Revises: f2b6d9a4c8e1
Create Date: 2026-12-10 16:00:00.000000

变更说明（暂停原因）：
- `t_prj_project` 增加 `suspend_reason`（原因编码）与 `suspend_note`（备注）；
- 暂停时必须选择原因，恢复或其他状态流转时清空，历史保留在变更记录；
- 历史已暂停项目两个字段为空，前端按「未记录」展示。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7c3e1f9b2d4"
down_revision: str | None = "f2b6d9a4c8e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_table(table: str) -> bool:
    return table in sa.inspect(op.get_bind()).get_table_names()


def _has_column(table: str, column: str) -> bool:
    return column in {
        item["name"] for item in sa.inspect(op.get_bind()).get_columns(table)
    }


def upgrade() -> None:
    if not _has_table("t_prj_project"):
        return
    if not _has_column("t_prj_project", "suspend_reason"):
        op.add_column(
            "t_prj_project",
            sa.Column(
                "suspend_reason",
                sa.String(32),
                nullable=False,
                server_default=sa.text("''"),
            ),
        )
    if not _has_column("t_prj_project", "suspend_note"):
        op.add_column(
            "t_prj_project",
            sa.Column(
                "suspend_note",
                sa.String(200),
                nullable=False,
                server_default=sa.text("''"),
            ),
        )


def downgrade() -> None:
    if not _has_table("t_prj_project"):
        return
    for column in ("suspend_reason", "suspend_note"):
        if _has_column("t_prj_project", column):
            op.drop_column("t_prj_project", column)
