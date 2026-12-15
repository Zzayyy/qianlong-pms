"""命令行入口：审计日志保留期清理。

    py -3.12 scripts/cleanup_audit.py --dry-run      # 预演（只统计不删除）
    py -3.12 scripts/cleanup_audit.py                # 按默认保留 12 个月清理
    py -3.12 scripts/cleanup_audit.py --months 6     # 保留 6 个月
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pms.audit.retention import (  # noqa: E402
    AUDIT_TABLES,
    DEFAULT_KEEP_MONTHS,
    purge_audit,
)
from pms.core.database import dispose_engine, get_session_factory  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    """构造参数解析器。"""
    parser = argparse.ArgumentParser(description="PMS 审计日志保留期清理")
    parser.add_argument(
        "--months", type=int, default=DEFAULT_KEEP_MONTHS, help="保留最近 N 个月（含当月）"
    )
    parser.add_argument("--dry-run", action="store_true", help="预演：只统计不删除")
    return parser


async def run(months: int, dry_run: bool) -> int:
    """执行清理并返回退出码。"""
    factory = get_session_factory()
    try:
        async with factory() as session:
            report = await purge_audit(
                session,
                keep_months=months,
                dry_run=dry_run,
            )
    finally:
        await dispose_engine()
    mode = "预演" if dry_run else "已清理"
    print(f"保留月数：{report['keepMonths']}　分界日期：{report['cutoff']}　模式：{mode}")
    if not report["tables"]:
        print("无需清理的数据")
        return 0
    for table, count in report["tables"].items():
        print(f"  {table}：{count} 行")
    print(f"合计 {report['total']} 行；涉及主表：{', '.join(AUDIT_TABLES)}")
    return 0


def main() -> int:
    """命令行主流程。"""
    args = build_parser().parse_args()
    return asyncio.run(run(args.months, args.dry_run))


if __name__ == "__main__":
    raise SystemExit(main())
