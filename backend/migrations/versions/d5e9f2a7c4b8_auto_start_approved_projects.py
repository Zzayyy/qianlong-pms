"""auto start legacy approved projects

Revision ID: d5e9f2a7c4b8
Revises: c2a8d5f1e7b3
Create Date: 2026-12-21 20:00:00.000000

变更说明：
- 按新口径「审批通过即进入进行中」，把历史上仍停留在 `APPROVED`（已立项未启动）的项目
  统一迁移为 `IN_PROGRESS`，并补齐 `actual_start`（优先取原最后更新时间）；
- 迁移后不再有新的 `APPROVED` 项目产生，项目列表不再需要单独的「已立项」筛选页签。
"""

from collections.abc import Sequence

from alembic import op

revision: str = "d5e9f2a7c4b8"
down_revision: str | None = "c2a8d5f1e7b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE t_prj_project
        SET status = 'IN_PROGRESS',
            actual_start = COALESCE(actual_start, DATE(update_time), CURDATE()),
            update_time = NOW()
        WHERE deleted = 0
          AND status = 'APPROVED'
        """
    )


def downgrade() -> None:
    # 历史状态已合并为进行中，无法区分原本已立项与本就进行中的项目，不回退
    pass
