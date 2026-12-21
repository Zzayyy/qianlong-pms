"""grant opportunity convert permission

Revision ID: g3d1f8a2c5e7
Revises: e7f4b2a9c6d1
Create Date: 2026-12-21 16:30:00.000000

变更说明：
- 新增权限点 `crm:opp:convert`（商机转项目），与商机维护 `crm:opp:manage` 解耦。
- 授予 PMO 转项目权限（补齐转项目按钮），同时保留 ADMIN / SALES / PM 的转项目能力。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "g3d1f8a2c5e7"
down_revision: str | None = "e7f4b2a9c6d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PERMISSION: tuple[str, str] = ("crm:opp:convert", "商机转项目")

_GRANTS: tuple[tuple[str, str], ...] = (
    ("ADMIN", "crm:opp:convert"),
    ("PMO", "crm:opp:convert"),
    ("SALES", "crm:opp:convert"),
    ("PM", "crm:opp:convert"),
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
    perm_code, perm_name = _PERMISSION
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
    for role_code, role_perm in _GRANTS:
        _grant(role_code, role_perm)


def downgrade() -> None:
    perm_code, _perm_name = _PERMISSION
    op.execute(
        f"""
        DELETE FROM t_sys_role_permission
        WHERE perm_id IN (
            SELECT id FROM t_sys_permission WHERE perm_code = '{perm_code}'
        )
        """
    )
    op.execute(f"DELETE FROM t_sys_permission WHERE perm_code = '{perm_code}'")
