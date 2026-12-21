"""project create modes and self approval guard

Revision ID: a4d8e2c6b9f1
Revises: f7c2e9a4d1b8
Create Date: 2026-12-21 12:00:00.000000

变更说明（立项权限分层 + 立项审批回避 + 变更审批功能暂停）：
- 新增权限点 `project:create:retro`（先开工后补审批立项）、`project:create:direct`（直接立项）；
  `project:create` 作为基础立项申请（先审批后开工）。
- 角色调整：
  - PMO：可三种方式立项（基础 + retro + direct）；
  - DEPT_HEAD：可走「先审批后开工 / 先开工后补审批」（补 `project:create`、`project:create:retro`），
    不再参与立项审批（收回 `project:approve`）；
  - ADMIN：保留兜底（三种方式 + 立项审批）；
  - 立项审批仅保留 ADMIN / PMO / EXEC。
- 变更审批功能暂停：业务角色（PM / PMO / DEPT_HEAD / EXEC / OPS）收回
  `change:create`、`change:approve`、`change:execute`，保留 `change:view` 查看编辑留痕。
- `t_prj_project.submit_by`：记录待审批立项的提交人，用于禁止本人审批自己提交的
  PRE / 补审批立项（需由公司领导或其他 PMO 审批）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a4d8e2c6b9f1"
down_revision: str | None = "f7c2e9a4d1b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PERMISSIONS: tuple[tuple[str, str], ...] = (
    ("project:create:retro", "先开工后补审批立项"),
    ("project:create:direct", "直接立项"),
)

_GRANTS: tuple[tuple[str, str], ...] = (
    ("ADMIN", "project:create:retro"),
    ("ADMIN", "project:create:direct"),
    ("PMO", "project:create:retro"),
    ("PMO", "project:create:direct"),
    ("DEPT_HEAD", "project:create"),
    ("DEPT_HEAD", "project:create:retro"),
)

_REVOKES: tuple[tuple[str, str], ...] = (
    ("DEPT_HEAD", "project:approve"),
    ("DEPT_HEAD", "change:approve"),
    ("EXEC", "change:approve"),
    ("PMO", "change:create"),
    ("PMO", "change:approve"),
    ("PMO", "change:execute"),
    ("PM", "change:create"),
    ("PM", "change:execute"),
    ("OPS", "change:execute"),
)


def _columns(table: str) -> set[str]:
    """现有列名集合（MySQL DDL 非事务，失败重跑时避免重复加列）。"""
    return {item["name"] for item in sa.inspect(op.get_bind()).get_columns(table)}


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


def upgrade() -> None:
    if "submit_by" not in _columns("t_prj_project"):
        op.add_column(
            "t_prj_project",
            sa.Column("submit_by", sa.BigInteger(), nullable=False, server_default="0"),
        )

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
        _grant(role_code, perm_code)
    for role_code, perm_code in _REVOKES:
        _revoke(role_code, perm_code)


def downgrade() -> None:
    for role_code, perm_code in _GRANTS:
        _revoke(role_code, perm_code)
    for role_code, perm_code in _REVOKES:
        _grant(role_code, perm_code)

    for perm_code, _perm_name in _PERMISSIONS:
        op.execute(
            f"DELETE FROM t_sys_role_permission WHERE perm_id IN "
            f"(SELECT id FROM t_sys_permission WHERE perm_code = '{perm_code}')"
        )
        op.execute(f"DELETE FROM t_sys_permission WHERE perm_code = '{perm_code}'")

    if "submit_by" in _columns("t_prj_project"):
        op.drop_column("t_prj_project", "submit_by")
