"""grant project create to staff roles

Revision ID: e9b4c7a1d2f6
Revises: a4d8e2c6b9f1
Create Date: 2026-12-21 15:00:00.000000

变更说明（普通人员可提交立项申请）：
- 为普通业务角色补齐基础 `project:create`（仅「先审批后开工 PRE」，
  不含 `project:create:retro` / `project:create:direct`），
  提交后由 PMO / 公司领导审批；
- 覆盖角色：PRODUCT_DIRECTOR、SALES、DEV、TEST、OPS、STAFF（若存在）。
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e9b4c7a1d2f6"
down_revision: str | None = "a4d8e2c6b9f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ROLE_CODES: tuple[str, ...] = (
    "PRODUCT_DIRECTOR",
    "SALES",
    "DEV",
    "TEST",
    "OPS",
    "STAFF",
)
_PERM_CODE = "project:create"


def upgrade() -> None:
    for role_code in _ROLE_CODES:
        op.execute(
            f"""
            INSERT INTO t_sys_role_permission
                (id, role_id, perm_id, create_by, update_by, deleted, tenant_id)
            SELECT UUID_SHORT(), r.id, p.id, NULL, NULL, 0, 1
            FROM t_sys_role r
            JOIN t_sys_permission p
              ON p.deleted = 0
             AND p.perm_code = '{_PERM_CODE}'
            WHERE r.role_code = '{role_code}'
              AND r.deleted = 0
              AND NOT EXISTS (
                  SELECT 1 FROM t_sys_role_permission rp
                  WHERE rp.role_id = r.id AND rp.perm_id = p.id AND rp.deleted = 0
              )
            """
        )


def downgrade() -> None:
    for role_code in _ROLE_CODES:
        op.execute(
            f"""
            UPDATE t_sys_role_permission rp
            JOIN t_sys_role r ON r.id = rp.role_id AND r.deleted = 0
            JOIN t_sys_permission p ON p.id = rp.perm_id AND p.deleted = 0
            SET rp.deleted = 1, rp.update_time = NOW()
            WHERE r.role_code = '{role_code}'
              AND p.perm_code = '{_PERM_CODE}'
              AND rp.deleted = 0
            """
        )
