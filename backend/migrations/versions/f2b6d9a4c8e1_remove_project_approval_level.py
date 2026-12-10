"""remove project approval level

Revision ID: f2b6d9a4c8e1
Revises: c1f5d8a3b7e2
Create Date: 2026-12-10 15:00:00.000000

变更说明（去掉立项审批层级）：
- 审批实际只有「提交 → 审批中 → 通过/驳回」单节点，任何有 `project:approve` 的角色都能批；
- L1/L2/L3 从未参与审批人判断，只做展示，容易让人误以为分级审批；
- 删除 `t_prj_project.approval_level` 与两个金额阈值参数，审批仍按金额提示与记录合同额。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f2b6d9a4c8e1"
down_revision: str | None = "c1f5d8a3b7e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KEYS = ("approval.project.amountL2", "approval.project.amountL3")


def _has_table(table: str) -> bool:
    return table in sa.inspect(op.get_bind()).get_table_names()


def _has_column(table: str, column: str) -> bool:
    return column in {
        item["name"] for item in sa.inspect(op.get_bind()).get_columns(table)
    }


def upgrade() -> None:
    if _has_table("t_prj_project") and _has_column("t_prj_project", "approval_level"):
        op.drop_column("t_prj_project", "approval_level")
    if _has_table("t_sys_config"):
        op.execute(
            sa.text(
                "DELETE FROM t_sys_config WHERE config_key IN "
                "('approval.project.amountL2', 'approval.project.amountL3')"
            )
        )


def downgrade() -> None:
    if _has_table("t_prj_project") and not _has_column("t_prj_project", "approval_level"):
        op.add_column(
            "t_prj_project",
            sa.Column(
                "approval_level",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("1"),
            ),
        )
    if _has_table("t_sys_config"):
        for key, value, remark in (
            (
                "approval.project.amountL2",
                "500000",
                "立项金额达到该值（元）需部门负责人审批（L2）",
            ),
            (
                "approval.project.amountL3",
                "2000000",
                "立项金额达到该值（元）需公司领导审批（L3）",
            ),
        ):
            op.execute(
                sa.text(
                    "INSERT INTO t_sys_config "
                    "(config_key, config_value, value_type, group_name, remark, builtin) "
                    "SELECT :key, :value, 'STRING', '审批', :remark, 1 "
                    "WHERE NOT EXISTS (SELECT 1 FROM t_sys_config WHERE config_key = :key)"
                ).bindparams(key=key, value=value, remark=remark)
            )
