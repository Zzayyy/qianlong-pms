"""seed personal weekly job configs

Revision ID: d4e8b2c6f1a3
Revises: c9f5d3b1e8a2
Create Date: 2026-12-10 17:55:00.000000

变更说明：补齐个人周总结自动生成 / 提醒的两个开关，便于后台直接关闭。

- `weekly.personal.auto.enabled`：每周五 12:10 为有日志的员工生成草稿；
- `weekly.personal.remind.enabled`：生成后是否自动发站内提醒。
"""

from collections.abc import Sequence

from alembic import op

revision: str = "d4e8b2c6f1a3"
down_revision: str | None = "c9f5d3b1e8a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_CONFIGS: tuple[tuple[str, str, str], ...] = (
    (
        "weekly.personal.auto.enabled",
        "true",
        "每周五 12:10 为有日志的员工自动生成个人周总结草稿的开关",
    ),
    (
        "weekly.personal.remind.enabled",
        "true",
        "个人周总结草稿生成后是否自动发送站内提醒（请编辑并确认）",
    ),
)


def upgrade() -> None:
    for key, value, remark in _CONFIGS:
        op.execute(
            f"""
            INSERT INTO t_sys_config
                (config_key, config_value, value_type, group_name, remark,
                 builtin, deleted, tenant_id)
            SELECT '{key}', '{value}', 'BOOL', '周报总结', '{remark}', 1, 0, 1
            WHERE NOT EXISTS (
                SELECT 1 FROM t_sys_config WHERE config_key = '{key}' AND deleted = 0
            )
            """
        )


def downgrade() -> None:
    keys = "', '".join(key for key, _value, _remark in _CONFIGS)
    op.execute(f"DELETE FROM t_sys_config WHERE config_key IN ('{keys}')")
