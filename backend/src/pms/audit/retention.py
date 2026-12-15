"""审计日志保留期清理（设计稿 03 §7 / 11 §4：留痕可查、主表可控）。

策略：
- 操作审计 / 登录日志各保留最近 `audit.keepMonths` 个月（含当月，默认 12 个月）
- 早于保留期的过期行直接从主表删除，不再按月份建归档表
- 支持 `dry_run` 预演（只统计不删除）
- 每月 1 日 03:00 由定时任务自动执行，带分布式锁；也可用 CLI 手工执行

    py -3.12 scripts/cleanup_audit.py --dry-run      # 预演（不写库）
    py -3.12 scripts/cleanup_audit.py                # 按默认保留 12 个月清理
    py -3.12 scripts/cleanup_audit.py --months 6     # 保留 6 个月
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Any, Final

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from pms.common.logging import get_logger

logger = get_logger(__name__)

# 参与保留期清理的审计表
AUDIT_TABLES: Final[tuple[str, ...]] = ("t_sys_operate_log", "t_sys_login_log")

DEFAULT_KEEP_MONTHS: Final[int] = 12


def month_floor(day: date) -> date:
    """取所在月份首日。"""
    return day.replace(day=1)


def _days_in_month(year: int, month: int) -> int:
    """当月天数。"""
    if month == 12:
        return 31
    return (date(year, month + 1, 1) - date(year, month, 1)).days


def add_months(day: date, months: int) -> date:
    """按月加减（日溢出取月末）。"""
    total = (day.year * 12 + day.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    last_day = _days_in_month(year, month)
    return date(year, month, min(day.day, last_day))


def cutoff_month(today: date, keep_months: int) -> date:
    """保留最近 `keep_months` 个月（含当月）时的清理分界月份。"""
    keep = max(1, keep_months)
    return add_months(month_floor(today), -(keep - 1))


async def purge_audit(
    session: AsyncSession,
    *,
    keep_months: int = DEFAULT_KEEP_MONTHS,
    dry_run: bool = False,
    tables: tuple[str, ...] = AUDIT_TABLES,
    today: date | None = None,
) -> dict[str, Any]:
    """删除超出保留期的审计日志，返回 `{"dryRun", "cutoff", "keepMonths", "tables", "total"}`。"""
    base_day = today or date.today()
    cutoff = cutoff_month(base_day, keep_months)
    cutoff_at = datetime.combine(cutoff, time.min)
    report: dict[str, Any] = {
        "dryRun": dry_run,
        "cutoff": cutoff.isoformat(),
        "keepMonths": keep_months,
        "tables": {},
        "total": 0,
    }
    for table in tables:
        count = int(
            (
                await session.execute(
                    text(f"SELECT COUNT(1) FROM {table} WHERE create_time < :cutoff"),  # noqa: S608
                    {"cutoff": cutoff_at},
                )
            ).scalar()
            or 0
        )
        if count == 0:
            continue
        if dry_run:
            purged = count
        else:
            result = await session.execute(
                text(f"DELETE FROM {table} WHERE create_time < :cutoff"),  # noqa: S608
                {"cutoff": cutoff_at},
            )
            purged = int(result.rowcount or 0)
            logger.info(
                "清理过期审计 %s：删除 %s 行（保留 %s 起）",
                table,
                purged,
                cutoff.isoformat(),
            )
        report["tables"][table] = purged
        report["total"] += purged
    if not dry_run and report["total"]:
        await session.commit()
    return report
