"""person board permission and indexes

Revision ID: a9c4e7f2b6d1
Revises: f6b1c8d3a2e7
Create Date: 2026-12-04 12:00:00.000000

变更说明（人员看板 P1）：
- 新增权限点 `report:person:view`，授予 ADMIN / EXEC / PMO / DEPT_HEAD；
- 补人员维度聚合所需索引：项目成员、问题负责人、任务负责人、日志明细。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'a9c4e7f2b6d1'
down_revision: str | None = 'f6b1c8d3a2e7'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: (权限编码, 权限名称)
_PERMISSION: tuple[str, str] = ('report:person:view', '人员看板查看')

#: 可查看人员看板的角色
_GRANT_ROLES: tuple[str, ...] = ('ADMIN', 'EXEC', 'PMO', 'DEPT_HEAD')

#: (表名, 索引名, 列)
_INDEXES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ('t_prj_member', 'ix_t_prj_member_user', ('user_id',)),
    ('t_iss_issue', 'ix_t_iss_issue_owner_type', ('owner_id', 'issue_type')),
    ('t_prj_task', 'ix_t_prj_task_owner_status', ('owner_id', 'status')),
    ('t_wl_item', 'ix_t_wl_item_worklog', ('worklog_id',)),
)


def _has_table(table: str) -> bool:
    """表是否已存在。"""
    return table in sa.inspect(op.get_bind()).get_table_names()


def _has_index(table: str, index: str) -> bool:
    """索引是否已存在。"""
    return index in {
        item['name'] for item in sa.inspect(op.get_bind()).get_indexes(table)
    }


def _grant(role_code: str, perm_code: str) -> None:
    """给角色补权限（只补缺失组合，可重复执行）。"""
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
    for table, name, columns in _INDEXES:
        if _has_table(table) and not _has_index(table, name):
            op.create_index(name, table, list(columns))

    perm_code, perm_name = _PERMISSION
    op.execute(
        f"""
        INSERT INTO t_sys_permission
            (id, perm_code, perm_name, perm_type, parent_id, path, component, icon, sort,
             create_by, update_by, deleted, tenant_id)
        SELECT UUID_SHORT(), '{perm_code}', '{perm_name}', 'API', 0, '', '', '', 0,
               NULL, NULL, 0, 1
        FROM DUAL
        WHERE NOT EXISTS (
            SELECT 1 FROM t_sys_permission x
            WHERE x.perm_code = '{perm_code}' AND x.deleted = 0
        )
        """
    )
    for role_code in _GRANT_ROLES:
        _grant(role_code, perm_code)


def downgrade() -> None:
    perm_code = _PERMISSION[0]
    op.execute(
        f"""
        DELETE rp FROM t_sys_role_permission rp
        JOIN t_sys_permission p ON p.id = rp.perm_id
        WHERE p.perm_code = '{perm_code}'
        """
    )
    op.execute(
        f"DELETE FROM t_sys_permission WHERE perm_code = '{perm_code}'"
    )
    for table, name, _columns in _INDEXES:
        if _has_table(table) and _has_index(table, name):
            op.drop_index(name, table_name=table)
