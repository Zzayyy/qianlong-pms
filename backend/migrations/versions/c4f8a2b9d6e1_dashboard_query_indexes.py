"""dashboard query indexes

Revision ID: c4f8a2b9d6e1
Revises: d2f8a6c1e9b4
Create Date: 2026-12-17 10:00:00.000000

变更说明（看板查询性能优化）：
- 项目日志明细补覆盖索引 `(worklog_id, deleted, project_id, hours)`，加速看板「项目实际工时」汇总；
- 日志主表补时间索引 `(log_date, deleted, status, dept_id, user_id)`，把近 30 天统计从全表扫描降为范围扫描；
- 日志主表补状态索引 `(status, deleted)`，加速按状态筛选的聚合；
- 项目任务补 `(project_id, deleted, plan_hours)`，加速看板「计划工时」聚合；
- 项目成员补 `(project_id, deleted, user_id)`，加速看板「成员与填写率」聚合。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'c4f8a2b9d6e1'
down_revision: str | None = 'd2f8a6c1e9b4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: (表名, 索引名, 列)
_INDEXES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        't_wl_item',
        'ix_t_wl_item_worklog_cover',
        ('worklog_id', 'deleted', 'project_id', 'hours'),
    ),
    (
        't_wl_worklog',
        'ix_t_wl_worklog_log_date',
        ('log_date', 'deleted', 'status', 'dept_id', 'user_id'),
    ),
    ('t_wl_worklog', 'ix_t_wl_worklog_status_deleted', ('status', 'deleted')),
    ('t_prj_task', 'ix_t_prj_task_project', ('project_id', 'deleted', 'plan_hours')),
    ('t_prj_member', 'ix_t_prj_member_project', ('project_id', 'deleted', 'user_id')),
)


def _has_table(table: str) -> bool:
    """表是否已存在。"""
    return table in sa.inspect(op.get_bind()).get_table_names()


def _has_index(table: str, index: str) -> bool:
    """索引是否已存在。"""
    return index in {
        item['name'] for item in sa.inspect(op.get_bind()).get_indexes(table)
    }


def upgrade() -> None:
    for table, name, columns in _INDEXES:
        if _has_table(table) and not _has_index(table, name):
            op.create_index(name, table, list(columns))


def downgrade() -> None:
    for table, name, _columns in _INDEXES:
        if _has_table(table) and _has_index(table, name):
            op.drop_index(name, table_name=table)
