"""项目与任务状态机测试（设计稿 05 §3 / §5）。"""

from __future__ import annotations

import pytest

from pms.common.exceptions import StateInvalidError
from pms.project.state import (
    ProjectStatus,
    TaskStatus,
    assert_task_transit,
    assert_transit,
    can_transit,
)


def test_approving_can_reject() -> None:
    """无草稿态：审批中可直接驳回进入「已驳回」终态。"""
    assert can_transit(ProjectStatus.APPROVING, ProjectStatus.REJECTED) is True
    assert assert_transit("APPROVING", "REJECTED") is ProjectStatus.REJECTED


def test_approved_to_in_progress() -> None:
    """立项通过后可启动。"""
    assert can_transit(ProjectStatus.APPROVED, ProjectStatus.IN_PROGRESS) is True


def test_illegal_transition_raises() -> None:
    """已驳回的项目不可再流转。"""
    with pytest.raises(StateInvalidError):
        assert_transit(ProjectStatus.REJECTED, ProjectStatus.COMPLETED)


def test_rejected_is_terminal() -> None:
    """已驳回为终态：不能重新提交审批。"""
    assert can_transit(ProjectStatus.REJECTED, ProjectStatus.APPROVING) is False


def test_terminated_is_terminal() -> None:
    """终止后不可再流转。"""
    assert can_transit(ProjectStatus.TERMINATED, ProjectStatus.IN_PROGRESS) is False


def test_completed_can_close_directly() -> None:
    """验收不再必经：完成的项目可直接关闭归档，也可退回进行中。"""
    assert can_transit(ProjectStatus.COMPLETED, ProjectStatus.CLOSED) is True
    assert can_transit(ProjectStatus.COMPLETED, ProjectStatus.IN_PROGRESS) is True
    # 历史「已验收」数据仍保留关闭出口
    assert can_transit(ProjectStatus.ACCEPTED, ProjectStatus.CLOSED) is True


def test_task_transitions() -> None:
    """任务状态流转与非法回退。"""
    assert assert_task_transit("NOT_STARTED", "IN_PROGRESS") is TaskStatus.IN_PROGRESS
    with pytest.raises(StateInvalidError):
        assert_task_transit(TaskStatus.DONE, TaskStatus.CANCELLED)
