"""进度与指标计算（设计稿 05 §6、08 §2）。

纯函数，权重来自阶段与任务，归一化处理，便于单元测试。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Final, Sequence


@dataclass(slots=True, frozen=True)
class TaskProgress:
    """任务进度输入。"""

    weight: float
    progress: float


@dataclass(slots=True, frozen=True)
class StageProgress:
    """阶段进度输入。"""

    weight: float
    progress: float


_PERCENT: Final[float] = 100.0

#: 项目已启动的状态：只有这些状态下，阶段才按计划开始日自动进入「进行中」
_STARTED_PROJECT_STATUSES: Final[frozenset[str]] = frozenset(
    {"APPROVED", "IN_PROGRESS", "SUSPENDED"}
)


def normalize(values: Sequence[float]) -> list[float]:
    """归一化权重：全 0 或空时按等权处理（各占 1/n，保证加权和仍是百分比）。"""
    total = sum(value for value in values if value > 0)
    if total <= 0:
        if not values:
            return []
        share = 1.0 / len(values)
        return [share] * len(values)
    return [value / total for value in values]


def stage_progress(tasks: Sequence[TaskProgress]) -> float:
    """按任务权重计算阶段进度（0~100）。"""
    if not tasks:
        return 0.0
    weights = normalize([task.weight for task in tasks])
    return sum(weight * task.progress for weight, task in zip(weights, tasks, strict=True))


def project_progress(stages: Sequence[StageProgress]) -> float:
    """按阶段权重计算项目进度（0~100）。"""
    if not stages:
        return 0.0
    weights = normalize([stage.weight for stage in stages])
    return sum(weight * stage.progress for weight, stage in zip(weights, stages, strict=True))


@dataclass(slots=True, frozen=True)
class StageScheduleProgress:
    """项目总进度聚合入参（单阶段维度）。

    - `counted`: 是否参与权重归一化（仅已排期且未取消阶段为 True）；
    - `done`: 是否已完成或已取消（未取消且未完成的阶段为 False，用于 99% 封顶保护）。
    """

    weight: float
    progress: float
    counted: bool
    done: bool


def project_progress_from_schedule(items: Sequence[StageScheduleProgress]) -> float:
    """项目总进度：未排期/已取消阶段不参与加权，存在未完成的未取消阶段时最高 99%。

    - 未排期表示计划尚未确定，不等于进度 0%，不参与分母与权重分摊；
    - 100% 只代表所有未取消阶段均已完成（含填了实际结束日）；只要还有未完成的
      未取消阶段（含未排期），最高返回 99.0，避免出现「只排了一段做完就全项目 100%」；
    - 所有阶段均未排期（无参与加权项）时返回 0.0。
    """
    active = [
        StageProgress(weight=item.weight, progress=item.progress)
        for item in items
        if item.counted
    ]
    value = project_progress(active)
    if any(not item.done for item in items):
        return round(min(value, 99.0), 1)
    return value


def _as_date(value: object) -> date | None:
    """把阶段计划日期归一化成 `date`（列可能是 date，也可能来自接口的 ISO 字符串）。"""
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def plan_stage_status(
    *,
    status: str,
    plan_start: object = None,
    today: date | None = None,
    project_status: str = "",
) -> str:
    """按计划开始日推导阶段的「展示状态」。

    进度改成按时间计算后，状态也应由日历推进，避免出现「计划进度 80%、状态未开始」：

    - 已完成 / 已取消 → 保持原状态，不自动推进；
    - 项目还没启动（审批中、已结束等，由 `project_status` 判断）→ 保持原状态；
    - 其余情况：到了计划开始日就视为「进行中」，否则保持「未开始」。
    """
    if status in {"DONE", "CANCELLED"}:
        return status
    if project_status and project_status not in _STARTED_PROJECT_STATUSES:
        return status
    start = _as_date(plan_start)
    if start is not None and (today or date.today()) >= start:
        return "IN_PROGRESS"
    return status


def overdue_days(
    *,
    status: str,
    plan_end: object = None,
    project_status: str = "",
    today: date | None = None,
) -> int:
    """未完成且已过计划结束日时返回超期天数，否则返回 0。

    已完成 / 已取消的阶段不算超期；没有计划结束日（未排期）也无从判断；
    项目还没启动（审批中、已结束等）时同样不算，避免刚建的项目一上来就飘红。
    """
    if str(status or "").upper() in {"DONE", "CANCELLED"}:
        return 0
    if project_status and project_status not in _STARTED_PROJECT_STATUSES:
        return 0
    end = _as_date(plan_end)
    if end is None:
        return 0
    return max(((today or date.today()) - end).days, 0)


def plan_stage_progress(
    *,
    status: str,
    plan_start: object = None,
    plan_end: object = None,
    actual_end: object = None,
    today: date | None = None,
) -> float:
    """阶段「计划进度」按计划时间计算（0~100，未完成最多 99）。

    任务体系已从项目页移除后，进度只跟排期走，与阶段状态相互独立
    （状态仍由人工「开始 / 完成」流转，进度只看日历）：

    - 已完成（DONE 或已填实际结束日）→ 100；
    - 已取消（CANCELLED）→ 0，且不参与项目进度加权；
    - 其余情况按「已过天数 ÷ 计划工期」折算；
    - 计划日期缺失或工期非法（结束早于开始）时无法折算，返回 0；
    - 未完成最多 99：100 只代表阶段真正完成，超期没做完不会显示 100%。
    """
    if status == "DONE" or actual_end:
        return 100.0
    if status == "CANCELLED":
        return 0.0
    start = _as_date(plan_start)
    end = _as_date(plan_end)
    if start is None or end is None:
        return 0.0
    total = (end - start).days + 1
    if total <= 0:
        return 0.0
    elapsed = ((today or date.today()) - start).days + 1
    ratio = elapsed / total * 100
    return round(min(max(ratio, 0.0), 99.0), 1)


def spi(earned_value: float, planned_value: float) -> float:
    """进度绩效指数 SPI = EV / PV；PV 为 0 时返回 1.0（暂无偏差）。"""
    return 1.0 if planned_value <= 0 else earned_value / planned_value


def cpi(earned_value: float, actual_cost: float) -> float:
    """成本绩效指数 CPI = EV / AC；AC 为 0 时返回 1.0。"""
    return 1.0 if actual_cost <= 0 else earned_value / actual_cost


@dataclass(slots=True, frozen=True)
class HealthThresholds:
    """健康度阈值与各维度开关（来自系统参数，禁止硬编码）。

    `*_enabled` 为 False 时该维度整体不参与判定（红黄都不判），
    阈值仍保留在系统参数里，重新打开开关即恢复。
    """

    spi_red: float = 0.8
    spi_yellow: float = 0.9
    cpi_yellow: float = 0.9
    delay_red_days: int = 15
    delay_yellow_days: int = 1
    risk_high_open: bool = True
    log_fill_rate_red: float = 60.0
    log_fill_rate_yellow: float = 80.0
    open_issue_yellow: int = 5
    spi_enabled: bool = True
    cpi_enabled: bool = True
    delay_enabled: bool = True
    log_fill_rate_enabled: bool = True
    open_issue_enabled: bool = True


def evaluate_health(
    *,
    spi_value: float,
    cpi_value: float,
    delay_days: int,
    high_risk_open: bool,
    log_fill_rate: float,
    open_issue_count: int,
    thresholds: HealthThresholds,
) -> str:
    """项目健康度判定（设计稿 08 §2.4）：先判红，再判黄，其余为绿。

    每个维度都有独立开关：关闭后该维度既不判红也不判黄。
    """
    if (
        (thresholds.spi_enabled and spi_value < thresholds.spi_red)
        or (thresholds.cpi_enabled and cpi_value < thresholds.cpi_yellow)
        or (thresholds.delay_enabled and delay_days > thresholds.delay_red_days)
        or (thresholds.risk_high_open and high_risk_open)
        or (thresholds.log_fill_rate_enabled and log_fill_rate < thresholds.log_fill_rate_red)
    ):
        return "RED"
    if (
        (thresholds.spi_enabled and spi_value < thresholds.spi_yellow)
        or (thresholds.delay_enabled and delay_days > thresholds.delay_yellow_days)
        or (
            thresholds.log_fill_rate_enabled
            and log_fill_rate < thresholds.log_fill_rate_yellow
        )
        or (thresholds.open_issue_enabled and open_issue_count > thresholds.open_issue_yellow)
    ):
        return "YELLOW"
    return "GREEN"
