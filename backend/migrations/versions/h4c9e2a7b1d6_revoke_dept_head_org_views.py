"""revoke dept head org views

Revision ID: h4c9e2a7b1d6
Revises: g3d1f8a2c5e7
Create Date: 2026-12-22 10:00:00.000000

变更说明（组织管理菜单权限收口）：
- 人员管理、部门架构属于系统管理页面，部门经理 / 产品总监 / 项目经理不需要；
  人员信息通过人员看板、成员选择（/users/options 登录即可）获取，部门下拉走
  /depts/options（登录即可），收回 view 权限不影响业务表单。
- 收回角色权限：DEPT_HEAD、PRODUCT_DIRECTOR 的 `org:user:view` / `org:dept:view`，
  以及 PM 的 `org:user:view`。
- 公司领导（EXEC）与 PMO 保留只读查看，用于全局治理。
"""

from collections.abc import Sequence

from alembic import op

revision: str = "h4c9e2a7b1d6"
down_revision: str | None = "g3d1f8a2c5e7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REVOKES: tuple[tuple[str, str], ...] = (
    ("DEPT_HEAD", "org:dept:view"),
    ("DEPT_HEAD", "org:user:view"),
    ("PRODUCT_DIRECTOR", "org:dept:view"),
    ("PRODUCT_DIRECTOR", "org:user:view"),
    ("PM", "org:user:view"),
)


def _revoke(role_code: str, perm_code: str) -> None:
    op.execute(
        f"""
        UPDATE t_sys_role_permission rp
        JOIN t_sys_role r ON r.id = rp.role_id AND r.deleted = 0
        JOIN t_sys_permission p ON p.id = rp.perm_id AND p.deleted = 0
        SET rp.deleted = 1, rp.update_time = NOW()
        WHERE r.role_code = '{role_code}'
          AND p.perm_code = '{perm_code}'
          AND rp.deleted = 0
        """
    )


def _grant(role_code: str, perm_code: str) -> None:
    op.execute(
        f"""
        INSERT INTO t_sys_role_permission
            (id, role_id, perm_id, create_by, update_by, deleted, tenant_id)
        SELECT UUID_SHORT(), r.id, p.id, NULL, NULL, 0, 1
        FROM t_sys_role r
        JOIN t_sys_permission p
          ON p.deleted = 0
         AND p.perm_code = '{perm_code}'
        WHERE r.role_code = '{role_code}'
          AND r.deleted = 0
          AND NOT EXISTS (
              SELECT 1 FROM t_sys_role_permission rp
              WHERE rp.role_id = r.id AND rp.perm_id = p.id AND rp.deleted = 0
          )
        """
    )


def upgrade() -> None:
    for role_code, perm_code in _REVOKES:
        _revoke(role_code, perm_code)


def downgrade() -> None:
    for role_code, perm_code in _REVOKES:
        _grant(role_code, perm_code)
