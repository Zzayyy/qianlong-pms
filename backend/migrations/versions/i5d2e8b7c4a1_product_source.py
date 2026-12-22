"""product source

Revision ID: i5d2e8b7c4a1
Revises: h4c9e2a7b1d6
Create Date: 2026-12-22 11:00:00.000000

变更说明（产品列表默认只展示自建新品）：
- `t_crm_product` 新增 `source`：`LOCAL` 自建新品（默认）/ `ZENTAO` 禅道迁移；
- 历史禅道迁移产品按备注前缀 `禅道产品ID:` 回填为 `ZENTAO`；
- 产品列表页默认仅展示 `LOCAL`，可通过开关查看禅道迁移产品；
  接口不传 `source` 时保持返回全部，避免影响客户中心关注产品下拉。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "i5d2e8b7c4a1"
down_revision: str | None = "h4c9e2a7b1d6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_column(table: str, column: str) -> bool:
    """列是否已存在（MySQL DDL 非事务，失败重跑时避免重复加列）。"""
    return column in {item["name"] for item in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if not _has_column("t_crm_product", "source"):
        op.add_column(
            "t_crm_product",
            sa.Column("source", sa.String(16), server_default="LOCAL", nullable=False),
        )
    op.execute(
        """
        UPDATE t_crm_product
        SET source = 'ZENTAO'
        WHERE source = 'LOCAL'
          AND remark LIKE '禅道产品ID:%'
        """
    )


def downgrade() -> None:
    if _has_column("t_crm_product", "source"):
        op.drop_column("t_crm_product", "source")
