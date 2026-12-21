"""remove project draft status

Revision ID: e7f4b2a9c6d1
Revises: d5e9f2a7c4b8
Create Date: 2026-12-21 21:00:00.000000

变更说明（项目状态去掉「草稿」）：
- 项目不再有草稿态：创建即提交审批（`APPROVING`）或直接进入执行（`IN_PROGRESS`），
  审批驳回进入 `REJECTED`（已驳回，终态），不再退回草稿；
- 历史残留的 `DRAFT` 项目统一转为 `TERMINATED`（草稿状态取消，自动终止）；
- 项目状态字典同步：移除「草稿」，新增「已驳回」。
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e7f4b2a9c6d1"
down_revision: str | None = "d5e9f2a7c4b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 历史草稿项目：从未提交审批，统一按「草稿状态取消」终止归档
    op.execute(
        """
        UPDATE t_prj_project
        SET status = 'TERMINATED',
            terminate_reason = CASE
                WHEN terminate_reason IS NULL OR terminate_reason = ''
                    THEN '草稿状态已取消，历史草稿自动终止'
                ELSE terminate_reason
            END,
            update_time = NOW()
        WHERE deleted = 0
          AND status = 'DRAFT'
        """
    )

    # 字典：移除草稿项
    op.execute(
        """
        UPDATE t_sys_dict_item i
        JOIN t_sys_dict d ON d.id = i.dict_id AND d.dict_code = 'dict_project_status'
        SET i.deleted = 1, i.status = 'DISABLED', i.update_time = NOW()
        WHERE i.deleted = 0
          AND i.item_value = 'DRAFT'
        """
    )

    # 字典：新增已驳回项
    op.execute(
        """
        INSERT INTO t_sys_dict_item
            (dict_id, dict_code, item_value, item_label, sort, status, deleted, tenant_id)
        SELECT d.id, d.dict_code, 'REJECTED', '已驳回', 8, 'ENABLED', 0, 1
        FROM t_sys_dict d
        WHERE d.dict_code = 'dict_project_status'
          AND d.deleted = 0
          AND NOT EXISTS (
              SELECT 1 FROM t_sys_dict_item i
              WHERE i.dict_id = d.id AND i.item_value = 'REJECTED' AND i.deleted = 0
          )
        """
    )

    # 字典排序：已驳回插在已验收之后，后续状态顺延
    op.execute(
        """
        UPDATE t_sys_dict_item i
        JOIN t_sys_dict d ON d.id = i.dict_id AND d.dict_code = 'dict_project_status'
        SET i.sort = CASE i.item_value
            WHEN 'TERMINATED' THEN 9
            WHEN 'CLOSED' THEN 10
            ELSE i.sort
        END
        WHERE i.deleted = 0
        """
    )


def downgrade() -> None:
    # 草稿项目已合并为终止状态，无法区分原本草稿与已终止项目，不回退
    pass
