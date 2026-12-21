"""项目与任务状态机（设计稿 05 §3 / §5）。

纯函数实现，便于单元测试；状态流转非法时抛 `StateInvalidError`。
"""

from __future__ import annotations

from enum import StrEnum

from pms.common.exceptions import StateInvalidError


class ProjectStatus(StrEnum):
    """项目状态（无草稿态：创建即提交审批或直接进入执行/审批）。"""

    APPROVING = "APPROVING"
    APPROVED = "APPROVED"
    IN_PROGRESS = "IN_PROGRESS"
    SUSPENDED = "SUSPENDED"
    COMPLETED = "COMPLETED"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    TERMINATED = "TERMINATED"
    CLOSED = "CLOSED"


class TaskStatus(StrEnum):
    """任务状态。"""

    NOT_STARTED = "NOT_STARTED"
    IN_PROGRESS = "IN_PROGRESS"
    DONE = "DONE"
    CANCELLED = "CANCELLED"


class SuspendReason(StrEnum):
    """项目暂停原因：恢复前用来判断阻塞是否解除。"""

    ENV_NOT_READY = "ENV_NOT_READY"
    REQUIREMENT_CHANGE = "REQUIREMENT_CHANGE"
    RESOURCE_SHORTAGE = "RESOURCE_SHORTAGE"
    CUSTOMER_REASON = "CUSTOMER_REASON"
    PRIORITY_ADJUST = "PRIORITY_ADJUST"
    OTHER = "OTHER"


#: 前端下拉顺序
SUSPEND_REASONS: tuple[str, ...] = (
    SuspendReason.ENV_NOT_READY,
    SuspendReason.REQUIREMENT_CHANGE,
    SuspendReason.RESOURCE_SHORTAGE,
    SuspendReason.CUSTOMER_REASON,
    SuspendReason.PRIORITY_ADJUST,
    SuspendReason.OTHER,
)


class TaskType(StrEnum):
    """任务类型：需求 / 开发 / 测试 / 文档 / 运维。

    只做分类标签，不参与进度与工时计算；空值表示未分类（历史数据）。
    """

    REQ = "REQ"
    DEV = "DEV"
    TEST = "TEST"
    DOC = "DOC"
    OPS = "OPS"


#: 前端下拉顺序
TASK_TYPES: tuple[str, ...] = (
    TaskType.REQ,
    TaskType.DEV,
    TaskType.TEST,
    TaskType.DOC,
    TaskType.OPS,
)


class MilestoneStatus(StrEnum):
    """里程碑状态。"""

    PENDING = "PENDING"
    DELAYED = "DELAYED"
    REACHED = "REACHED"
    CANCELLED = "CANCELLED"


PROJECT_TRANSITIONS: dict[ProjectStatus, tuple[ProjectStatus, ...]] = {
    ProjectStatus.APPROVING: (
        ProjectStatus.APPROVED,
        # 补审批（先开工后补审批）：通过/驳回都回到执行中，不打断交付
        ProjectStatus.IN_PROGRESS,
        # 审批驳回：结束立项流程（不再退回草稿）
        ProjectStatus.REJECTED,
        ProjectStatus.TERMINATED,
    ),
    ProjectStatus.APPROVED: (ProjectStatus.IN_PROGRESS, ProjectStatus.TERMINATED),
    ProjectStatus.IN_PROGRESS: (
        # 补审批：已开工项目可回溯进入审批中
        ProjectStatus.APPROVING,
        ProjectStatus.SUSPENDED,
        ProjectStatus.COMPLETED,
        ProjectStatus.TERMINATED,
    ),
    ProjectStatus.SUSPENDED: (ProjectStatus.IN_PROGRESS, ProjectStatus.TERMINATED),
    # 「验收」不再是必经步骤：交付完成即可直接关闭归档，也可退回进行中。
    # ACCEPTED 只保留给历史数据，出口仅剩关闭。
    ProjectStatus.COMPLETED: (ProjectStatus.CLOSED, ProjectStatus.IN_PROGRESS),
    ProjectStatus.ACCEPTED: (ProjectStatus.CLOSED,),
    ProjectStatus.REJECTED: (),
    ProjectStatus.TERMINATED: (),
    ProjectStatus.CLOSED: (),
}

TASK_TRANSITIONS: dict[TaskStatus, tuple[TaskStatus, ...]] = {
    TaskStatus.NOT_STARTED: (TaskStatus.IN_PROGRESS, TaskStatus.CANCELLED),
    TaskStatus.IN_PROGRESS: (
        TaskStatus.DONE,
        TaskStatus.NOT_STARTED,
        TaskStatus.CANCELLED,
    ),
    TaskStatus.DONE: (TaskStatus.IN_PROGRESS,),
    TaskStatus.CANCELLED: (TaskStatus.NOT_STARTED,),
}


def can_transit(current: ProjectStatus | str, target: ProjectStatus | str) -> bool:
    """判断项目状态是否允许流转。"""
    return ProjectStatus(target) in PROJECT_TRANSITIONS[ProjectStatus(current)]


def assert_transit(current: ProjectStatus | str, target: ProjectStatus | str) -> ProjectStatus:
    """校验项目状态流转，非法时抛异常并返回目标状态。"""
    next_status = ProjectStatus(target)
    if next_status not in PROJECT_TRANSITIONS[ProjectStatus(current)]:
        raise StateInvalidError(f"{ProjectStatus(current)} 不允许流转到 {next_status}")
    return next_status


def assert_task_transit(current: TaskStatus | str, target: TaskStatus | str) -> TaskStatus:
    """校验任务状态流转，非法时抛异常并返回目标状态。"""
    next_status = TaskStatus(target)
    if next_status not in TASK_TRANSITIONS[TaskStatus(current)]:
        raise StateInvalidError(f"{TaskStatus(current)} 不允许流转到 {next_status}")
    return next_status
