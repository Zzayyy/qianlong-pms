"""project detail and activity indexes

Revision ID: m9f6c1d8e2a3
Revises: l8e5b0c4d7f9
Create Date: 2026-12-23 15:40:00.000000

变更说明（项目详情加载优化）：
- `t_prj_attachment` / `t_prj_stage` / `t_prj_milestone` 补 `project_id` 索引，避免详情页全表扫描；
- `t_prj_risk` / `t_chg_request` / `t_chg_item` 补项目维度与时间排序索引，供近期动态按项目倒序取数；
- `t_wl_worklog` 补 `(project_id, deleted, log_date)`，避免风险预警按近 14 天全量扫描日志。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "m9f6c1d8e2a3"
down_revision: str | None = "l8e5b0c4d7f9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEXES: list[tuple[str, str, list[str]]] = [
    ("t_prj_attachment", "ix_t_prj_attachment_project", ["project_id", "deleted"]),
    ("t_prj_stage", "ix_t_prj_stage_project", ["project_id", "deleted"]),
    ("t_prj_milestone", "ix_t_prj_milestone_project", ["project_id", "deleted"]),
    (
        "t_prj_risk",
        "ix_t_prj_risk_project_time",
        ["project_id", "deleted", "update_time"],
    ),
    (
        "t_chg_request",
        "ix_t_chg_request_project_time",
        ["project_id", "deleted", "update_time"],
    ),
    ("t_chg_item", "ix_t_chg_item_request", ["request_id", "deleted"]),
    (
        "t_wl_worklog",
        "ix_t_wl_worklog_project_date",
        ["project_id", "deleted", "log_date"],
    ),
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
