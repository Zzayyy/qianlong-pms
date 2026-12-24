"""进度与健康度计算测试（设计稿 05 §6、08 §2）。"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from pms.common.exceptions import BizRuleError
from pms.project.progress import (
    HealthThresholds,
    StageProgress,
    StageScheduleProgress,
    TaskProgress,
    cpi,
    evaluate_health,
    normalize,
    plan_stage_progress,
    plan_stage_status,
    project_progress,
    project_progress_from_schedule,
    spi,
    stage_progress,
)
from pms.project.service import _validate_stage_window


def test_normalize_weights() -> None:
    """权重归一化；全 0 时等权（各 1/n，加权和仍为 100%）。"""
    assert sum(normalize([1, 1, 2])) == 1.0
    assert normalize([0, 0]) == [0.5, 0.5]


def test_stage_progress_weighted() -> None:
    """阶段进度按任务权重加权。"""
    value = stage_progress(
        [TaskProgress(weight=3, progress=100), TaskProgress(weight=1, progress=0)]
    )
    assert value == 75.0


def test_project_progress_weighted() -> None:
    """项目进度按阶段权重加权；权重全 0 时等权，不会超过 100%。"""
    value = project_progress(
        [StageProgress(weight=1, progress=50), StageProgress(weight=1, progress=100)]
    )
    assert value == 75.0
    assert (
        project_progress(
            [StageProgress(weight=0, progress=50), StageProgress(weight=0, progress=100)]
        )
        == 75.0
    )


def test_empty_progress() -> None:
    """无阶段/任务时进度为 0。"""
    assert project_progress([]) == 0.0
    assert stage_progress([]) == 0.0


def test_spi_cpi() -> None:
    """SPI / CPI 计算与 0 值保护。"""
    assert spi(80, 100) == 0.8
    assert cpi(90, 100) == 0.9
    assert spi(0, 0) == 1.0
    assert cpi(0, 0) == 1.0


def test_health_red_by_spi() -> None:
    """SPI 低于红线判红。"""
    assert (
        evaluate_health(
            spi_value=0.75,
            cpi_value=1.0,
            delay_days=0,
            high_risk_open=False,
            log_fill_rate=100,
            open_issue_count=0,
            thresholds=HealthThresholds(),
        )
        == "RED"
    )


def test_health_yellow_by_log_fill_rate() -> None:
    """日志填写率低于黄线判黄。"""
    assert (
        evaluate_health(
            spi_value=1.0,
            cpi_value=1.0,
            delay_days=0,
            high_risk_open=False,
            log_fill_rate=70,
            open_issue_count=0,
            thresholds=HealthThresholds(),
        )
        == "YELLOW"
    )


def test_health_green() -> None:
    """全部达标判绿。"""
    assert (
        evaluate_health(
            spi_value=1.0,
            cpi_value=1.0,
            delay_days=0,
            high_risk_open=False,
            log_fill_rate=95,
            open_issue_count=1,
            thresholds=HealthThresholds(),
        )
        == "GREEN"
    )


def test_health_thresholds_configurable() -> None:
    """阈值可调：放宽后同一指标由红变绿。"""
    relaxed = HealthThresholds(spi_red=0.5, spi_yellow=0.7, delay_red_days=60)
    assert (
        evaluate_health(
            spi_value=0.75,
            cpi_value=1.0,
            delay_days=0,
            high_risk_open=False,
            log_fill_rate=100,
            open_issue_count=0,
            thresholds=relaxed,
        )
        == "GREEN"
    )


def test_health_dimensions_can_be_switched_off() -> None:
    """关闭 SPI / CPI / 日志填写率后，对应指标不再影响健康度（红黄都不判）。"""
    disabled = HealthThresholds(
        spi_enabled=False, cpi_enabled=False, log_fill_rate_enabled=False
    )
    assert (
        evaluate_health(
            spi_value=0.5,
            cpi_value=0.5,
            delay_days=0,
            high_risk_open=False,
            log_fill_rate=10,
            open_issue_count=0,
            thresholds=disabled,
        )
        == "GREEN"
    )
    # 关掉开关不影响其它维度：延期仍按原阈值判红
    assert (
        evaluate_health(
            spi_value=1.0,
            cpi_value=1.0,
            delay_days=30,
            high_risk_open=False,
            log_fill_rate=100,
            open_issue_count=0,
            thresholds=disabled,
        )
        == "RED"
    )


def test_plan_progress_by_date() -> None:
    """阶段进度按计划起止日期折算：含开始日，保留 1 位小数。"""
    start = date(2026, 11, 1)
    value = plan_stage_progress(
        status="IN_PROGRESS",
        plan_start=start,
        plan_end=start + timedelta(days=9),
        today=start + timedelta(days=4),
    )
    assert value == 50.0


def test_plan_progress_done_and_independent_of_status() -> None:
    """进度只看日历：未开始但已到排期同样按日期折算；完成/填实际结束恒为 100。"""
    start = date(2026, 11, 1)
    assert (
        plan_stage_progress(
            status="NOT_STARTED",
            plan_start=start,
            plan_end=start + timedelta(days=9),
            today=start + timedelta(days=4),
        )
        == 50.0
    )
    assert plan_stage_progress(status="DONE", today=start) == 100.0
    assert plan_stage_progress(status="IN_PROGRESS", actual_end=start, today=start) == 100.0


def test_plan_progress_capped_below_100() -> None:
    """超期但未完成最多 99，100 只留给真正完成的阶段。"""
    start = date(2026, 11, 1)
    assert (
        plan_stage_progress(
            status="IN_PROGRESS",
            plan_start=start,
            plan_end=start + timedelta(days=9),
            today=start + timedelta(days=60),
        )
        == 99.0
    )


def test_plan_progress_missing_schedule() -> None:
    """没排期、工期非法或还没到开始日时无法折算，返回 0。"""
    start = date(2026, 11, 10)
    assert plan_stage_progress(status="IN_PROGRESS") == 0.0
    assert (
        plan_stage_progress(
            status="IN_PROGRESS",
            plan_start=start,
            plan_end=start - timedelta(days=1),
            today=start,
        )
        == 0.0
    )
    assert (
        plan_stage_progress(
            status="IN_PROGRESS",
            plan_start=start,
            plan_end=start + timedelta(days=9),
            today=start - timedelta(days=3),
        )
        == 0.0
    )


def test_plan_progress_cancelled() -> None:
    """已取消阶段进度为 0（不参与项目加权）。"""
    start = date(2026, 11, 1)
    assert (
        plan_stage_progress(
            status="CANCELLED",
            plan_start=start,
            plan_end=start + timedelta(days=9),
            today=start + timedelta(days=3),
        )
        == 0.0
    )


def test_plan_status_auto_start() -> None:
    """到了计划开始日自动进入进行中；未到开始日、项目未启动或已完成/取消时保持原状态。"""
    start = date(2026, 11, 10)
    assert (
        plan_stage_status(
            status="NOT_STARTED", plan_start=start, today=start, project_status="APPROVED"
        )
        == "IN_PROGRESS"
    )
    assert (
        plan_stage_status(
            status="NOT_STARTED",
            plan_start=start,
            today=start - timedelta(days=1),
            project_status="IN_PROGRESS",
        )
        == "NOT_STARTED"
    )
    assert (
        plan_stage_status(
            status="NOT_STARTED", plan_start=start, today=start, project_status="APPROVING"
        )
        == "NOT_STARTED"
    )
    assert (
        plan_stage_status(status="DONE", plan_start=start, today=start, project_status="APPROVED")
        == "DONE"
    )
    assert (
        plan_stage_status(
            status="CANCELLED", plan_start=start, today=start, project_status="APPROVED"
        )
        == "CANCELLED"
    )
    assert plan_stage_status(status="NOT_STARTED", project_status="APPROVED") == "NOT_STARTED"


def _stage_entry(
    weight: float,
    progress: float,
    *,
    counted: bool = True,
    done: bool = False,
) -> StageScheduleProgress:
    return StageScheduleProgress(
        weight=weight, progress=progress, counted=counted, done=done
    )


def test_project_schedule_excludes_unscheduled_stages() -> None:
    """只排 1 个阶段(36.4%) + 4 个未排期: 总进度为 36.4%, 不被未排期 0% 稀释成 7.2%."""
    items = [
        _stage_entry(20, 36.4),
        _stage_entry(20, 0.0, counted=False),
        _stage_entry(20, 0.0, counted=False),
        _stage_entry(20, 0.0, counted=False),
        _stage_entry(20, 0.0, counted=False),
    ]
    assert project_progress_from_schedule(items) == 36.4


def test_project_schedule_weights_renormalize_among_scheduled() -> None:
    """已排期的阶段之间重新归一化权重, 未排期与已取消不占权重."""
    items = [
        _stage_entry(1, 30.0),
        _stage_entry(3, 20.0),
        _stage_entry(1, 0.0, counted=False),
    ]
    assert project_progress_from_schedule(items) == 22.5


def test_project_schedule_caps_99_until_all_stages_done() -> None:
    """还有未排期/未完成阶段时最高 99, 全部未取消阶段完成才为 100; 全未排期为 0."""
    partial_done = [
        _stage_entry(20, 100.0, counted=True, done=True),
        _stage_entry(20, 0.0, counted=False, done=False),
    ]
    assert project_progress_from_schedule(partial_done) == 99.0
    all_done = [
        _stage_entry(1, 100.0, counted=True, done=True),
        _stage_entry(3, 100.0, counted=True, done=True),
    ]
    assert project_progress_from_schedule(all_done) == 100.0
    assert (
        project_progress_from_schedule([_stage_entry(20, 0.0, counted=False, done=False)])
        == 0.0
    )


def test_validate_stage_window() -> None:
    """阶段计划须落在项目计划周期内; 未排期或项目未排期时不强制."""
    _validate_stage_window("设计", "2026-12-21", "2026-12-31", "2026-12-21", "2026-12-31")
    _validate_stage_window("开发", None, None, "2026-12-21", "2026-12-31")
    _validate_stage_window("开发", "2026-12-20", "2027-01-05", None, None)

    with pytest.raises(BizRuleError, match="晚于项目计划结束"):
        _validate_stage_window("设计", "2026-12-21", "2026-12-31", "2026-12-21", "2026-12-30")
    with pytest.raises(BizRuleError, match="早于项目计划开始"):
        _validate_stage_window("设计", "2026-12-20", "2026-12-25", "2026-12-21", "2026-12-30")
    with pytest.raises(BizRuleError, match="不能早于计划开始"):
        _validate_stage_window("设计", "2026-12-25", "2026-12-20", "2026-12-21", "2026-12-30")

