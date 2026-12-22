"""project product association

Revision ID: j6e3f9c8a2b5
Revises: i5d2e8b7c4a1
Create Date: 2026-12-22 14:00:00.000000

变更说明（项目关联产品）：
- 新增 `t_prj_product`：项目与产品档案（`t_crm_product`）的多对多关联；
- 立项、编辑项目基础信息、完善立项信息可维护关联产品，项目详情返回产品清单；
- 历史项目不自动回填，可在项目详情后续补录关联。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "j6e3f9c8a2b5"
down_revision: str | None = "i5d2e8b7c4a1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_table(table: str) -> bool:
    """表是否已存在（MySQL DDL 非事务，失败重跑时避免重复建表）。"""
    return sa.inspect(op.get_bind()).has_table(table)


def upgrade() -> None:
    if _has_table("t_prj_product"):
        return
    op.create_table(
        "t_prj_product",
        sa.Column("project_id", sa.BigInteger(), nullable=False),
        sa.Column("product_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("create_by", sa.BigInteger(), nullable=True),
        sa.Column("create_time", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.Column("update_by", sa.BigInteger(), nullable=True),
        sa.Column("update_time", sa.DateTime(), server_default=sa.text("now()"), nullable=True),
        sa.Column("deleted", sa.BigInteger(), nullable=False),
        sa.Column("tenant_id", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_t_prj_product")),
    )
    op.create_index(
        op.f("ix_t_prj_product_project_id"),
        "t_prj_product",
        ["project_id"],
        unique=False,
    )


def downgrade() -> None:
    if _has_table("t_prj_product"):
        op.drop_index(op.f("ix_t_prj_product_project_id"), table_name="t_prj_product")
        op.drop_table("t_prj_product")
