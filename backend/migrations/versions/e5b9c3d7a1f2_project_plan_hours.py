"""project plan hours

Revision ID: e5b9c3d7a1f2
Revises: c3f6a9d2e8b1
Create Date: 2026-12-01 10:00:00.000000

项目工时口径（v1.2）：
- `t_prj_project` 新增 `plan_hours`：项目级「预计工时」（小时），在「编辑项目信息」里手填；
- 默认 0，老项目不填时前端回落到任务计划工时合计，历史数据无需回填。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5b9c3d7a1f2"
down_revision: str | None = "c3f6a9d2e8b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_column(table: str, column: str) -> bool:
    """列是否已存在（MySQL DDL 非事务，失败重跑时避免重复加列）。"""
    return column in {item["name"] for item in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if not _has_column("t_prj_project", "plan_hours"):
        op.add_column(
            "t_prj_project",
            sa.Column(
                "plan_hours",
                sa.Numeric(precision=10, scale=2),
                server_default="0",
                nullable=False,
            ),
        )


def downgrade() -> None:
    if _has_column("t_prj_project", "plan_hours"):
        op.drop_column("t_prj_project", "plan_hours")
