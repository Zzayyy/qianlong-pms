"""issue rejectable flag

Revision ID: a2d5f8c1b7e4
Revises: d4e8b2c6f1a3
Create Date: 2026-12-11 10:20:00.000000

变更说明（问题可驳回）：
- `t_iss_issue` 增加 `rejectable`：建单时勾选“可驳回”，默认不勾选；
- 只有可驳回的问题，验证方（测试 / 券商 / 运维）才能驳回返工；
- 历史问题默认不可驳回（0）；已有驳回记录的问题回填为可驳回，保持原流程。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a2d5f8c1b7e4"
down_revision: str | None = "d4e8b2c6f1a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_column(table: str, column: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return column in {item["name"] for item in inspector.get_columns(table)}


def upgrade() -> None:
    if not _has_column("t_iss_issue", "rejectable"):
        op.add_column(
            "t_iss_issue",
            sa.Column(
                "rejectable",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("0"),
            ),
        )
    # 已经在走驳回返工的问题保持原行为，避免升级后突然不能再驳回
    op.execute("UPDATE t_iss_issue SET rejectable = 1 WHERE reject_count > 0")


def downgrade() -> None:
    if _has_column("t_iss_issue", "rejectable"):
        op.drop_column("t_iss_issue", "rejectable")
