"""exec workbench query indexes

Revision ID: q4e7a2b9c1d3
Revises: p3c9d4a1e6f8
Create Date: 2026-12-24 16:30:00.000000

变更说明 (公司领导工作台查询加速):
- `t_wl_worklog` 补 `(deleted, submit_at)` 索引, MAX(submit_at) 不再全表扫 26 万行日志;
- `t_iss_issue` 补 `(deleted, issue_type, status, create_time, close_date)` 覆盖索引,
  问题未关闭/已关闭/本周新增/本周关闭合并后的条件聚合直接走覆盖索引 (Using index);
- `t_iss_issue` 补 `(project_id, deleted, status, issue_type)` 覆盖索引,
  未结项项目的未关闭问题分组统计不再逐行回表.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "q4e7a2b9c1d3"
down_revision: str | None = "p3c9d4a1e6f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEXES: list[tuple[str, str, list[str]]] = [
    ("t_wl_worklog", "ix_t_wl_worklog_deleted_submit", ["deleted", "submit_at"]),
    (
        "t_iss_issue",
        "ix_t_iss_issue_type_summary",
        ["deleted", "issue_type", "status", "create_time", "close_date"],
    ),
    (
        "t_iss_issue",
        "ix_t_iss_issue_project_status_cover",
        ["project_id", "deleted", "status", "issue_type"],
    ),
]


def _has_index(table: str, index: str) -> bool:
    """索引是否已存在 (MySQL DDL 非事务, 失败重跑时避免重复建索引)。"""
    return index in {item["name"] for item in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    for table, index, columns in INDEXES:
        if not _has_index(table, index):
            op.create_index(index, table, columns)


def downgrade() -> None:
    for table, index, _columns in INDEXES:
        if _has_index(table, index):
            op.drop_index(index, table_name=table)
