"""issue reject fields

Revision ID: b9e4c7a2d5f3
Revises: e6a8c1d3f5b7
Create Date: 2026-12-09 10:00:00.000000

变更说明（问题驳回）：
- `t_iss_issue` 增加驳回信息：来源、原因、驳回人、时间与累计次数；
- 驳回不是关闭结论：问题退回处理中，由负责人返工后重新提交；
- 历史问题默认无驳回记录（来源空串、次数 0），不影响原有统计。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b9e4c7a2d5f3"
down_revision: str | None = "e6a8c1d3f5b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS = ("reject_source", "reject_reason", "reject_by", "reject_at", "reject_count")


def _has_column(table: str, column: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return column in {item["name"] for item in inspector.get_columns(table)}


def upgrade() -> None:
    if not _has_column("t_iss_issue", "reject_source"):
        op.add_column(
            "t_iss_issue",
            sa.Column(
                "reject_source",
                sa.String(16),
                nullable=False,
                server_default=sa.text("''"),
            ),
        )
    if not _has_column("t_iss_issue", "reject_reason"):
        op.add_column(
            "t_iss_issue",
            sa.Column(
                "reject_reason",
                sa.String(500),
                nullable=False,
                server_default=sa.text("''"),
            ),
        )
    if not _has_column("t_iss_issue", "reject_by"):
        op.add_column(
            "t_iss_issue",
            sa.Column(
                "reject_by",
                sa.BigInteger(),
                nullable=False,
                server_default=sa.text("0"),
            ),
        )
    if not _has_column("t_iss_issue", "reject_at"):
        op.add_column(
            "t_iss_issue",
            sa.Column("reject_at", sa.DateTime(), nullable=True),
        )
    if not _has_column("t_iss_issue", "reject_count"):
        op.add_column(
            "t_iss_issue",
            sa.Column(
                "reject_count",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("0"),
            ),
        )


def downgrade() -> None:
    for column in _COLUMNS:
        if _has_column("t_iss_issue", column):
            op.drop_column("t_iss_issue", column)
