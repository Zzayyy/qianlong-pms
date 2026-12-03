"""inline status change type

Revision ID: f6b1c8d3a2e7
Revises: e5b9c3d7a1f2
Create Date: 2026-12-03 10:00:00.000000

项目状态变更属于进度类留痕：补正历史 INLINE 记录的 change_type，
避免变更台账继续显示「其他」。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f6b1c8d3a2e7"
down_revision: str | None = "e5b9c3d7a1f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE t_chg_request "
            "SET change_type = 'SCHEDULE' "
            "WHERE origin = 'INLINE' "
            "AND change_type = 'OTHER' "
            "AND title = '变更项目状态'"
        )
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE t_chg_request "
            "SET change_type = 'OTHER' "
            "WHERE origin = 'INLINE' "
            "AND change_type = 'SCHEDULE' "
            "AND title = '变更项目状态'"
        )
    )
