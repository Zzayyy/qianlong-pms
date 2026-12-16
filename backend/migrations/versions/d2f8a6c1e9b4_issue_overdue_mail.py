"""issue overdue first mail record and config

Revision ID: d2f8a6c1e9b4
Revises: f6c2a9d4e1b8
Create Date: 2026-12-16 17:00:00.000000

变更说明（问题首次超期邮件提醒）：
- 新增 `t_iss_overdue_mail`：记录「问题 + 负责人」已发送首次超期汇总邮件，
  确保每个问题对每个负责人只发一次，后续靠站内每日提醒；
- 补齐开关 `issue.remind.mailEnabled`，后台可单独关闭邮件。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d2f8a6c1e9b4"
down_revision: str | None = "f6c2a9d4e1b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CONFIG = (
    "issue.remind.mailEnabled",
    "true",
    "问题首次超期汇总邮件开关（与站内提醒同任务执行；每个问题对负责人只发一次）",
)


def _has_table(table: str) -> bool:
    return table in sa.inspect(op.get_bind()).get_table_names()


def _has_index(table: str, index: str) -> bool:
    return index in {
        item["name"] for item in sa.inspect(op.get_bind()).get_indexes(table)
    }


def upgrade() -> None:
    if not _has_table("t_iss_overdue_mail"):
        op.create_table(
            "t_iss_overdue_mail",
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
            sa.Column("issue_id", sa.BigInteger(), server_default="0", nullable=False),
            sa.Column("owner_id", sa.BigInteger(), server_default="0", nullable=False),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_t_iss_overdue_mail")),
        )
    if not _has_index("t_iss_overdue_mail", "ix_t_iss_overdue_mail_issue"):
        op.create_index(
            "ix_t_iss_overdue_mail_issue", "t_iss_overdue_mail", ["issue_id"]
        )
    if not _has_index("t_iss_overdue_mail", "ix_t_iss_overdue_mail_owner"):
        op.create_index(
            "ix_t_iss_overdue_mail_owner", "t_iss_overdue_mail", ["owner_id"]
        )
    key, value, remark = _CONFIG
    op.execute(
        f"""
        INSERT INTO t_sys_config
            (config_key, config_value, value_type, group_name, remark,
             builtin, deleted, tenant_id)
        SELECT '{key}', '{value}', 'BOOL', '问题跟踪', '{remark}', 1, 0, 1
        WHERE NOT EXISTS (
            SELECT 1 FROM t_sys_config
            WHERE config_key = '{key}' AND deleted = 0
        )
        """
    )


def downgrade() -> None:
    op.execute(
        f"DELETE FROM t_sys_config WHERE config_key = '{_CONFIG[0]}'"
    )
    if _has_table("t_iss_overdue_mail"):
        if _has_index("t_iss_overdue_mail", "ix_t_iss_overdue_mail_issue"):
            op.drop_index(
                "ix_t_iss_overdue_mail_issue", table_name="t_iss_overdue_mail"
            )
        if _has_index("t_iss_overdue_mail", "ix_t_iss_overdue_mail_owner"):
            op.drop_index(
                "ix_t_iss_overdue_mail_owner", table_name="t_iss_overdue_mail"
            )
        op.drop_table("t_iss_overdue_mail")
