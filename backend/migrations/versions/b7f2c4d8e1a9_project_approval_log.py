"""project approval log

Revision ID: b7f2c4d8e1a9
Revises: e9b4c7a1d2f6
Create Date: 2026-12-21 18:00:00.000000

变更说明（立项审批全量留痕）：
- 新增 `t_prj_approval_log`：记录立项提交、审批通过、审批驳回的动作、操作人、
  原因、前后状态与时间，用于项目列表「我审批过」筛选和项目详情审批记录展示。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7f2c4d8e1a9"
down_revision: str | None = "e9b4c7a1d2f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_table(table: str) -> bool:
    return table in sa.inspect(op.get_bind()).get_table_names()


def _has_index(table: str, index: str) -> bool:
    return index in {item["name"] for item in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    if not _has_table("t_prj_approval_log"):
        op.create_table(
            "t_prj_approval_log",
            sa.Column("id", sa.BigInteger(), nullable=False),
            sa.Column("create_by", sa.BigInteger(), nullable=True),
            sa.Column(
                "create_time",
                sa.DateTime(),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=True,
            ),
            sa.Column("update_by", sa.BigInteger(), nullable=True),
            sa.Column(
                "update_time",
                sa.DateTime(),
                server_default=sa.text("CURRENT_TIMESTAMP"),
                nullable=True,
            ),
            sa.Column("deleted", sa.BigInteger(), server_default="0", nullable=False),
            sa.Column("tenant_id", sa.BigInteger(), server_default="1", nullable=False),
            sa.Column("project_id", sa.BigInteger(), server_default="0", nullable=False),
            sa.Column("action", sa.String(length=16), server_default="", nullable=False),
            sa.Column("operator_id", sa.BigInteger(), server_default="0", nullable=False),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("from_status", sa.String(length=32), server_default="", nullable=False),
            sa.Column("to_status", sa.String(length=32), server_default="", nullable=False),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_t_prj_approval_log")),
        )
    if not _has_index("t_prj_approval_log", "ix_t_prj_approval_log_project"):
        op.create_index(
            "ix_t_prj_approval_log_project", "t_prj_approval_log", ["project_id"]
        )
    if not _has_index("t_prj_approval_log", "ix_t_prj_approval_log_operator"):
        op.create_index(
            "ix_t_prj_approval_log_operator",
            "t_prj_approval_log",
            ["operator_id", "action"],
        )


def downgrade() -> None:
    if not _has_table("t_prj_approval_log"):
        return
    if _has_index("t_prj_approval_log", "ix_t_prj_approval_log_operator"):
        op.drop_index("ix_t_prj_approval_log_operator", table_name="t_prj_approval_log")
    if _has_index("t_prj_approval_log", "ix_t_prj_approval_log_project"):
        op.drop_index("ix_t_prj_approval_log_project", table_name="t_prj_approval_log")
    op.drop_table("t_prj_approval_log")
