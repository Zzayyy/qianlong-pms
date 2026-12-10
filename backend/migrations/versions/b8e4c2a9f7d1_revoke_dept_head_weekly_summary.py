"""revoke dept head weekly summary permission

Revision ID: b8e4c2a9f7d1
Revises: a7c3e1f9b2d4
Create Date: 2026-12-10 16:20:00.000000

变更说明（周报汇总权限收口）：
- 周报汇总按「项目归属部门」统计，而多数项目归属总公司、项目经理分散在各部门，
  部门领导名下通常没有项目（测试部 / 销售部 / 运维部 / PMO 均为 0）；
- 部门领导也没有催办其他部门项目经理的抓手，页面只提供信息、无法行动；
- 因此把 `weekly:project:view`（周报汇总的页面与接口权限）从 DEPT_HEAD 收回，
  只保留 ADMIN / EXEC / PMO 三个全公司范围角色；
- 部门领导仍保留 `weekly:view`（周报列表、个人周总结）与部门 / 人员看板。
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b8e4c2a9f7d1"
down_revision: str | None = "a7c3e1f9b2d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ROLE_CODE = "DEPT_HEAD"
_PERM_CODE = "weekly:project:view"


def upgrade() -> None:
    op.execute(
        f"""
        UPDATE t_sys_role_permission rp
        JOIN t_sys_role r ON r.id = rp.role_id AND r.deleted = 0
        JOIN t_sys_permission p ON p.id = rp.perm_id AND p.deleted = 0
        SET rp.deleted = 1, rp.update_time = NOW()
        WHERE r.role_code = '{_ROLE_CODE}'
          AND p.perm_code = '{_PERM_CODE}'
          AND rp.deleted = 0
        """
    )


def downgrade() -> None:
    op.execute(
        f"""
        INSERT INTO t_sys_role_permission
            (id, role_id, perm_id, create_by, update_by, deleted, tenant_id)
        SELECT UUID_SHORT(), r.id, p.id, NULL, NULL, 0, 1
        FROM t_sys_role r
        JOIN t_sys_permission p
          ON p.deleted = 0
         AND p.perm_code = '{_PERM_CODE}'
        WHERE r.role_code = '{_ROLE_CODE}'
          AND r.deleted = 0
          AND NOT EXISTS (
              SELECT 1 FROM t_sys_role_permission rp
              WHERE rp.role_id = r.id AND rp.perm_id = p.id AND rp.deleted = 0
          )
        """
    )
