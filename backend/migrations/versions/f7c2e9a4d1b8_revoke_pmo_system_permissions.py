"""revoke pmo system management permissions

Revision ID: f7c2e9a4d1b8
Revises: e8f3c1a7d2b4
Create Date: 2026-12-21 10:00:00.000000

变更说明（回收 PMO 系统管理类权限）：
- 组织/用户维护、角色查看与授权、系统参数、字典维护、日志审计属系统管理员职责，
  从 PMO 角色收回，统一归 ADMIN；
- PMO 只保留项目/变更/问题/日志/周报/看板等业务管理与只读查看权限
  （部门查看、人员查看继续保留但为只读）。
"""

from collections.abc import Sequence

from alembic import op

revision: str = "f7c2e9a4d1b8"
down_revision: str | None = "e8f3c1a7d2b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ROLE_CODE = "PMO"
_PERM_CODES: tuple[str, ...] = (
    "org:dept:manage",
    "org:user:manage",
    "org:role:view",
    "org:role:manage",
    "sys:config",
    "sys:dict:manage",
    "sys:log:view",
)


def upgrade() -> None:
    for perm_code in _PERM_CODES:
        op.execute(
            f"""
            UPDATE t_sys_role_permission rp
            JOIN t_sys_role r ON r.id = rp.role_id AND r.deleted = 0
            JOIN t_sys_permission p ON p.id = rp.perm_id AND p.deleted = 0
            SET rp.deleted = 1, rp.update_time = NOW()
            WHERE r.role_code = '{_ROLE_CODE}'
              AND p.perm_code = '{perm_code}'
              AND rp.deleted = 0
            """
        )


def downgrade() -> None:
    for perm_code in _PERM_CODES:
        op.execute(
            f"""
            INSERT INTO t_sys_role_permission
                (id, role_id, perm_id, create_by, update_by, deleted, tenant_id)
            SELECT UUID_SHORT(), r.id, p.id, NULL, NULL, 0, 1
            FROM t_sys_role r
            JOIN t_sys_permission p
              ON p.deleted = 0
             AND p.perm_code = '{perm_code}'
            WHERE r.role_code = '{_ROLE_CODE}'
              AND r.deleted = 0
              AND NOT EXISTS (
                  SELECT 1 FROM t_sys_role_permission rp
                  WHERE rp.role_id = r.id AND rp.perm_id = p.id AND rp.deleted = 0
              )
            """
        )
