"""审计日志保留期清理纯函数测试：月份边界、保留期分界。"""

from __future__ import annotations

from datetime import date

from pms.audit.retention import add_months, cutoff_month, month_floor


def test_month_floor_and_add() -> None:
    """月份取整与按月加减（含月末溢出）。"""
    assert month_floor(date(2026, 10, 30)) == date(2026, 10, 1)
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2026, 3, 15), -3) == date(2025, 12, 15)
    assert add_months(date(2026, 12, 1), 1) == date(2027, 1, 1)


def test_cutoff_month() -> None:
    """保留 N 个月（含当月）后的清理分界月份。"""
    today = date(2026, 10, 30)
    assert cutoff_month(today, 12) == date(2025, 11, 1)
    assert cutoff_month(today, 1) == date(2026, 10, 1)
    assert cutoff_month(today, 3) == date(2026, 8, 1)
    assert cutoff_month(today, 0) == date(2026, 10, 1)  # 至少保留当月
