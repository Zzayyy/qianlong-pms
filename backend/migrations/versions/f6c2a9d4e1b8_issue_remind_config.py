"""seed issue overdue remind config

Revision ID: f6c2a9d4e1b8
Revises: c7e2a4b9d1f3
Create Date: 2026-12-16 15:00:00.000000

变更说明：补齐问题超期提醒开关，便于后台直接关闭。

- `issue.remind.enabled`：工作日 09:10 给问题负责人发站内超期提醒；
- 同一问题同一负责人每天最多提醒一次。
"""

from collections.abc import Sequence

from alembic import op

revision: str = "f6c2a9d4e1b8"
down_revision: str | None = "c7e2a4b9d1f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO t_sys_config
            (config_key, config_value, value_type, group_name, remark,
             builtin, deleted, tenant_id)
        SELECT 'issue.remind.enabled', 'true', 'BOOL', '问题跟踪',
               '问题超期提醒开关（工作日 09:10 给负责人发站内通知）；仅提醒，不阻断其他流程',
               1, 0, 1
        WHERE NOT EXISTS (
            SELECT 1 FROM t_sys_config
            WHERE config_key = 'issue.remind.enabled' AND deleted = 0
        )
        """
    )


def downgrade() -> None:
    op.execute("DELETE FROM t_sys_config WHERE config_key = 'issue.remind.enabled'")
