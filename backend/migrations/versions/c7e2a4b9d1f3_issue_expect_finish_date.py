"""issue expect finish date

Revision ID: c7e2a4b9d1f3
Revises: a2d5f8c1b7e4
Create Date: 2026-12-16 10:00:00.000000

变更说明（问题预计处理完成时间）：
- `t_iss_issue` 增加 `expect_finish_date`（DATE，可空），由负责人填写/调整；
- 历史问题保持为空，不回填；关闭问题时不强制填写。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c7e2a4b9d1f3"
down_revision: str | None = "a2d5f8c1b7e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_column(table: str, column: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return column in {item["name"] for item in inspector.get_columns(table)}


def upgrade() -> None:
    if not _has_column("t_iss_issue", "expect_finish_date"):
        op.add_column(
            "t_iss_issue",
            sa.Column("expect_finish_date", sa.Date(), nullable=True),
        )


def downgrade() -> None:
    if _has_column("t_iss_issue", "expect_finish_date"):
        op.drop_column("t_iss_issue", "expect_finish_date")
