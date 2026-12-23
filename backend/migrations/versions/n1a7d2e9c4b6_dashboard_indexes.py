"""dashboard and workbench indexes

Revision ID: n1a7d2e9c4b6
Revises: m9f6c1d8e2a3
Create Date: 2026-12-23 16:10:00.000000

变更说明（工作台 / 公司看板 / 部门看板 / 人员看板加载优化）：
- `t_wl_item` 补 `(project_id, deleted, worklog_id, hours)`，看板实际工时汇总不再全表扫描；
- `t_iss_issue_log` 补 `(deleted, create_time, id)` 与 `(action, deleted, id)`，
  工作台/公司动态按时间倒序取数、部门驳回记录按 REJECT 过滤不再全表扫描 + 排序；
- `t_wl_worklog` 补 `(dept_id, deleted, status, log_date)`，部门会议统计按部门缩小范围；
- `t_st_project_daily` 补 `(stat_date, dept_id, deleted)`，趋势查询走日期索引；
- `t_prj_project` / `t_sys_user` / `t_sys_notice` / `t_chg_approval` / `t_wl_reminder`
  补工作台与人员看板过滤条件的组合索引。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "n1a7d2e9c4b6"
down_revision: str | None = "m9f6c1d8e2a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEXES: list[tuple[str, str, list[str]]] = [
    (
        "t_wl_item",
        "ix_t_wl_item_project_cover",
        ["project_id", "deleted", "worklog_id", "hours"],
    ),
    ("t_iss_issue_log", "ix_t_iss_issue_log_time", ["deleted", "create_time", "id"]),
    ("t_iss_issue_log", "ix_t_iss_issue_log_action", ["action", "deleted", "id"]),
    (
        "t_wl_worklog",
        "ix_t_wl_worklog_dept_date",
        ["dept_id", "deleted", "status", "log_date"],
    ),
    (
        "t_st_project_daily",
        "ix_t_st_project_daily_date",
        ["stat_date", "dept_id", "deleted"],
    ),
    (
        "t_prj_project",
        "ix_t_prj_project_status_dept",
        ["deleted", "status", "dept_id"],
    ),
    ("t_prj_project", "ix_t_prj_project_pm", ["pm_id", "deleted", "status"]),
    ("t_sys_user", "ix_t_sys_user_dept", ["dept_id", "deleted", "status"]),
    (
        "t_sys_notice",
        "ix_t_sys_notice_receiver",
        ["receiver_id", "deleted", "read_status", "notice_type"],
    ),
    (
        "t_chg_approval",
        "ix_t_chg_approval_request",
        ["request_id", "deleted", "status"],
    ),
    ("t_wl_reminder", "ix_t_wl_reminder_user", ["user_id", "deleted", "status"]),
]


def _has_index(table: str, index: str) -> bool:
    """索引是否已存在（MySQL DDL 非事务，失败重跑时避免重复建索引）。"""
    return index in {item["name"] for item in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    for table, index, columns in INDEXES:
        if not _has_index(table, index):
            op.create_index(index, table, columns)


def downgrade() -> None:
    for table, index, _columns in INDEXES:
        if _has_index(table, index):
            op.drop_index(index, table_name=table)
