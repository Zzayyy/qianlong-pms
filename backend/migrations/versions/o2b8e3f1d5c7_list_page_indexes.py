"""remaining list page indexes

Revision ID: o2b8e3f1d5c7
Revises: n1a7d2e9c4b6
Create Date: 2026-12-23 16:45:00.000000

变更说明（其余列表页索引补齐）：
- CRM 客户 / 商机 / 原始需求 / 联系人 / 跟进按数据范围（部门、负责人）与关联外键补索引；
- 审计操作日志 / 登录日志按时间、模块、操作人、状态补索引，列表筛选不再全表扫描；
- 周报列表按范围、周次、项目、人员补组合索引；
- 站内通知列表按接收人 + 主键倒序补索引；邮件记录补接收箱查询索引；
- 项目列表补部门筛选索引；问题列表补提报人索引。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "o2b8e3f1d5c7"
down_revision: str | None = "n1a7d2e9c4b6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEXES: list[tuple[str, str, list[str]]] = [
    ("t_crm_customer", "ix_t_crm_customer_scope", ["deleted", "owner_dept_id", "id"]),
    ("t_crm_customer", "ix_t_crm_customer_owner", ["deleted", "owner_user_id"]),
    ("t_crm_contact", "ix_t_crm_contact_customer", ["customer_id", "deleted"]),
    ("t_crm_opportunity", "ix_t_crm_opportunity_scope", ["deleted", "owner_dept_id", "id"]),
    ("t_crm_opportunity", "ix_t_crm_opportunity_customer", ["deleted", "customer_id"]),
    ("t_crm_opportunity", "ix_t_crm_opportunity_owner", ["deleted", "owner_user_id"]),
    ("t_crm_follow", "ix_t_crm_follow_opp", ["opp_id", "deleted"]),
    (
        "t_crm_requirement",
        "ix_t_crm_requirement_scope",
        ["deleted", "owner_dept_id", "id"],
    ),
    ("t_crm_requirement", "ix_t_crm_requirement_owner", ["deleted", "owner_user_id"]),
    ("t_crm_product", "ix_t_crm_product_deleted", ["deleted", "status"]),
    (
        "t_sys_operate_log",
        "ix_t_sys_operate_log_time",
        ["deleted", "create_time", "id"],
    ),
    (
        "t_sys_operate_log",
        "ix_t_sys_operate_log_module",
        ["deleted", "module", "id"],
    ),
    (
        "t_sys_operate_log",
        "ix_t_sys_operate_log_user",
        ["deleted", "user_id", "id"],
    ),
    ("t_sys_login_log", "ix_t_sys_login_log_time", ["deleted", "create_time", "id"]),
    ("t_sys_login_log", "ix_t_sys_login_log_status", ["deleted", "status", "id"]),
    (
        "t_wk_weekly",
        "ix_t_wk_weekly_list",
        ["scope", "deleted", "week_start", "project_id"],
    ),
    (
        "t_wk_weekly",
        "ix_t_wk_weekly_personal",
        ["scope", "deleted", "user_id", "week_start"],
    ),
    ("t_sys_notice", "ix_t_sys_notice_list", ["receiver_id", "deleted", "id"]),
    (
        "t_sys_mail_log",
        "ix_t_sys_mail_log_inbox",
        ["deleted", "status", "sent_at", "id"],
    ),
    ("t_prj_project", "ix_t_prj_project_dept", ["deleted", "dept_id", "id"]),
    ("t_iss_issue", "ix_t_iss_issue_reporter", ["reporter_id", "deleted", "id"]),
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
