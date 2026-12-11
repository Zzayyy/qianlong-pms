"""add weekly summary and personal weekly permissions

Revision ID: c9f5d3b1e8a2
Revises: b8e4c2a9f7d1
Create Date: 2026-12-10 17:40:00.000000

变更说明（个人周总结汇总）：
- 新增 `weekly:summary:view`（周报汇总查看）：页面入口 + 个人周总结汇总 / 催办，
  授予 ADMIN / EXEC / PMO / DEPT_HEAD（部门领导只开通个人周总结视角，仍无项目周报汇总）；
- 新增 `weekly:personal:read`（个人周总结查阅）：管理层可读他人个人周总结正文，
  非本人查阅会在操作审计中留痕，授予 ADMIN / EXEC / PMO。
"""

from collections.abc import Sequence

from alembic import op

revision: str = "c9f5d3b1e8a2"
down_revision: str | None = "b8e4c2a9f7d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: (权限编码, 权限名称)
_PERMISSIONS: tuple[tuple[str, str], ...] = (
    ("weekly:summary:view", "周报汇总查看"),
    ("weekly:personal:read", "个人周总结查阅"),
)

#: (角色编码, 权限编码)
_GRANTS: tuple[tuple[str, str], ...] = (
    ("ADMIN", "weekly:summary:view"),
    ("EXEC", "weekly:summary:view"),
    ("PMO", "weekly:summary:view"),
    ("DEPT_HEAD", "weekly:summary:view"),
    ("ADMIN", "weekly:personal:read"),
    ("EXEC", "weekly:personal:read"),
    ("PMO", "weekly:personal:read"),
)


def upgrade() -> None:
    for perm_code, perm_name in _PERMISSIONS:
        op.execute(
            f"""
            INSERT INTO t_sys_permission
                (perm_code, perm_name, perm_type, parent_id, path, component,
                 icon, sort, deleted, tenant_id)
            SELECT '{perm_code}', '{perm_name}', 'API', 0, '', '', '', 0, 0, 1
            WHERE NOT EXISTS (
                SELECT 1 FROM t_sys_permission
                WHERE perm_code = '{perm_code}' AND deleted = 0
            )
            """
        )
    for role_code, perm_code in _GRANTS:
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


def downgrade() -> None:
    codes = "', '".join(code for code, _name in _GRANTS)
    op.execute(
        f"""
        DELETE FROM t_sys_role_permission
        WHERE perm_id IN (
            SELECT id FROM t_sys_permission WHERE perm_code IN ('{codes}')
        )
        """
    )
    perm_codes = "', '".join(code for code, _name in _PERMISSIONS)
    op.execute(
        f"""
        DELETE FROM t_sys_permission WHERE perm_code IN ('{perm_codes}')
        """
    )
