"""issue two states

Revision ID: c1f5d8a3b7e2
Revises: b9e4c7a2d5f3
Create Date: 2026-12-10 10:00:00.000000

变更说明（问题状态收敛为两态）：
- 去掉「处理中」：状态只表达「结没结」，谁在处理看负责人，被打回看驳回来源；
- 历史 `IN_PROGRESS` 统一并到 `OPEN`，避免出现已删除的状态值；
- 合并不可逆：降级不再恢复处理中，避免把已关闭/在办的单误标成处理中。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c1f5d8a3b7e2"
down_revision: str | None = "b9e4c7a2d5f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_table(table: str) -> bool:
    return table in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if not _has_table("t_iss_issue"):
        return
    op.execute("UPDATE t_iss_issue SET status = 'OPEN' WHERE status = 'IN_PROGRESS'")


def downgrade() -> None:
    """状态合并不可逆：不恢复「处理中」，只保留两态。"""
    return
