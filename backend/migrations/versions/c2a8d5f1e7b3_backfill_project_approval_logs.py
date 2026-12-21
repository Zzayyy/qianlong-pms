"""backfill project approval logs

Revision ID: c2a8d5f1e7b3
Revises: b7f2c4d8e1a9
Create Date: 2026-12-21 19:00:00.000000

变更说明：
- 从操作日志 `t_sys_operate_log` 回填历史成功的立项审批通过 / 驳回动作到
  `t_prj_approval_log`，使上线前已审批的项目也能出现在「我审批过」筛选中；
- 按「项目 + 动作 + 操作人 + 操作时间」去重，已由新逻辑写入的记录不会重复。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c2a8d5f1e7b3"
down_revision: str | None = "b7f2c4d8e1a9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_table(table: str) -> bool:
    return table in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    tables = set(sa.inspect(op.get_bind()).get_table_names())
    if "t_sys_operate_log" not in tables or "t_prj_approval_log" not in tables:
        return

    # 历史审批通过
    op.execute(
        """
        INSERT INTO t_prj_approval_log
            (id, create_by, create_time, update_by, update_time, deleted, tenant_id,
             project_id, action, operator_id, reason, from_status, to_status)
        SELECT UUID_SHORT(), o.user_id, o.create_time, NULL, o.create_time, 0, 1,
               p.id, 'APPROVE', o.user_id, '', 'APPROVING',
               CASE WHEN p.retro_approval = 2 THEN 'IN_PROGRESS' ELSE 'APPROVED' END
        FROM t_sys_operate_log o
        JOIN t_prj_project p
          ON p.id = CAST(
              SUBSTRING_INDEX(SUBSTRING_INDEX(o.operation, '/', 5), '/', -1) AS UNSIGNED
          )
         AND p.deleted = 0
        WHERE o.deleted = 0
          AND o.result = 'SUCCESS'
          AND o.operation LIKE 'POST /api/v1/projects/%/approve'
          AND NOT EXISTS (
              SELECT 1
              FROM t_prj_approval_log l
              WHERE l.deleted = 0
                AND l.project_id = p.id
                AND l.action = 'APPROVE'
                AND l.operator_id = o.user_id
                AND l.create_time = o.create_time
          )
        """
    )

    # 历史审批驳回
    op.execute(
        """
        INSERT INTO t_prj_approval_log
            (id, create_by, create_time, update_by, update_time, deleted, tenant_id,
             project_id, action, operator_id, reason, from_status, to_status)
        SELECT UUID_SHORT(), o.user_id, o.create_time, NULL, o.create_time, 0, 1,
               p.id, 'REJECT', o.user_id, '', 'APPROVING',
               CASE WHEN p.retro_approval = 2 THEN 'IN_PROGRESS' ELSE 'DRAFT' END
        FROM t_sys_operate_log o
        JOIN t_prj_project p
          ON p.id = CAST(
              SUBSTRING_INDEX(SUBSTRING_INDEX(o.operation, '/', 5), '/', -1) AS UNSIGNED
          )
         AND p.deleted = 0
        WHERE o.deleted = 0
          AND o.result = 'SUCCESS'
          AND o.operation LIKE 'POST /api/v1/projects/%/reject'
          AND NOT EXISTS (
              SELECT 1
              FROM t_prj_approval_log l
              WHERE l.deleted = 0
                AND l.project_id = p.id
                AND l.action = 'REJECT'
                AND l.operator_id = o.user_id
                AND l.create_time = o.create_time
          )
        """
    )


def downgrade() -> None:
    # 回填数据与实时审批记录同表且无来源标记，不回删以免误伤真实审批记录
    pass
