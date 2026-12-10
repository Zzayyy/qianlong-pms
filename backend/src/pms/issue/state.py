"""问题跟踪枚举：类型、状态、严重程度、优先级。"""

from __future__ import annotations

from typing import Final


class IssueType:
    """问题类型。

    - `BUG`：开发/测试/验收阶段发现的功能缺陷，项目内闭环；
    - `PROD`：上线或交付后在真实环境出现的生产问题，线上闭环。
    """

    BUG: Final[str] = "BUG"
    PROD: Final[str] = "PROD"


class IssueStatus:
    """问题状态：待处理 → 已关闭（可重开 / 驳回退回到待处理）。

    状态只回答「结没结」：谁在处理看 `owner_id`，被打回看 `reject_source`，
    不再单独维护「处理中」，避免与「已指派」重复表达。
    """

    OPEN: Final[str] = "OPEN"
    CLOSED: Final[str] = "CLOSED"


class IssueResolution:
    """关闭结论：只有 FIXED 计入「解决」，其余是关闭但不解决。"""

    FIXED: Final[str] = "FIXED"
    REJECTED: Final[str] = "REJECTED"
    DUPLICATE: Final[str] = "DUPLICATE"
    CANNOT_REPRO: Final[str] = "CANNOT_REPRO"
    DEFERRED: Final[str] = "DEFERRED"


class IssueRejectSource:
    """驳回来源：验证方打回负责人的交付，要其返工后重新提交。

    - `TEST`：测试驳回（Bug 验证不通过）；
    - `BROKER`：券商驳回（生产问题在券商一侧未通过）；
    - `OPS`：运维驳回（生产问题上线验证不通过）。
    """

    TEST: Final[str] = "TEST"
    BROKER: Final[str] = "BROKER"
    OPS: Final[str] = "OPS"


class Severity:
    """严重程度。"""

    LOW: Final[str] = "LOW"
    MEDIUM: Final[str] = "MEDIUM"
    HIGH: Final[str] = "HIGH"
    URGENT: Final[str] = "URGENT"


class Priority:
    """处理优先级。"""

    LOW: Final[str] = "LOW"
    MEDIUM: Final[str] = "MEDIUM"
    HIGH: Final[str] = "HIGH"


ISSUE_TYPES: Final[tuple[str, ...]] = (IssueType.BUG, IssueType.PROD)
ISSUE_STATUSES: Final[tuple[str, ...]] = (
    IssueStatus.OPEN,
    IssueStatus.CLOSED,
)
ISSUE_RESOLUTIONS: Final[tuple[str, ...]] = (
    IssueResolution.FIXED,
    IssueResolution.REJECTED,
    IssueResolution.DUPLICATE,
    IssueResolution.CANNOT_REPRO,
    IssueResolution.DEFERRED,
)
#: 各问题类型允许的驳回来源：Bug 只由测试驳回，生产问题分券商 / 运维
REJECT_SOURCES: Final[dict[str, tuple[str, ...]]] = {
    IssueType.BUG: (IssueRejectSource.TEST,),
    IssueType.PROD: (IssueRejectSource.BROKER, IssueRejectSource.OPS),
}
ISSUE_REJECT_SOURCES: Final[tuple[str, ...]] = (
    IssueRejectSource.TEST,
    IssueRejectSource.BROKER,
    IssueRejectSource.OPS,
)
SEVERITIES: Final[tuple[str, ...]] = (
    Severity.LOW,
    Severity.MEDIUM,
    Severity.HIGH,
    Severity.URGENT,
)
PRIORITIES: Final[tuple[str, ...]] = (
    Priority.LOW,
    Priority.MEDIUM,
    Priority.HIGH,
)
