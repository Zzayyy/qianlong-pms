"""审计日志保留期清理测试（真实库）。

用例自行造旧数据 → 预演/清理 → 校验主表过期行已删除、超长保留期时不删 → 清理测试数据。
"""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from sqlalchemy import text

from pms.audit.retention import purge_audit
from pms.core.database import get_session_factory

pytestmark = pytest.mark.integration

_OLD_MONTH = date(2024, 3, 1)


async def _insert_old_rows() -> str:
    """在两张审计表各插入 2 行 2024-03 的旧数据，返回标记。"""
    mark = f"clean_{uuid.uuid4().hex[:8]}"
    factory = get_session_factory()
    async with factory() as session:
        for _ in range(2):
            await session.execute(
                text(
                    "INSERT INTO t_sys_operate_log (id, module, operation, method, url, params, "
                    "result, ip, user_id, cost_ms, trace_id, create_by, create_time, update_time, "
                    "deleted, tenant_id) VALUES (:id, 'test', :op, 'POST', '/api/v1/test', '{}', "
                    "'SUCCESS', '127.0.0.1', 0, 1, :trace, 0, :ct, :ct, 0, 1)"
                ),
                {
                    "id": int(uuid.uuid4().int % (10**17)),
                    "op": f"POST {mark}",
                    "trace": mark,
                    "ct": _OLD_MONTH,
                },
            )
            await session.execute(
                text(
                    "INSERT INTO t_sys_login_log (id, username, ip, user_agent, status, message, "
                    "trace_id, create_by, create_time, update_time, deleted, tenant_id) "
                    "VALUES (:id, :name, '127.0.0.1', 'pytest', 'SUCCESS', 'old', :trace, 0, :ct, "
                    ":ct, 0, 1)"
                ),
                {
                    "id": int(uuid.uuid4().int % (10**17)),
                    "name": mark,
                    "trace": mark,
                    "ct": _OLD_MONTH,
                },
            )
        await session.commit()
    return mark


async def _cleanup_mark(mark: str) -> None:
    """删除测试标记对应的审计行。"""
    factory = get_session_factory()
    async with factory() as session:
        await session.execute(
            text("DELETE FROM t_sys_operate_log WHERE trace_id = :m"), {"m": mark}
        )
        await session.execute(
            text("DELETE FROM t_sys_login_log WHERE trace_id = :m"), {"m": mark}
        )
        await session.commit()


async def test_purge_dry_run_and_deletes_expired_rows() -> None:
    """预演只统计不删除；执行后过期行从两张主表删除。"""
    mark = await _insert_old_rows()
    factory = get_session_factory()
    try:
        async with factory() as session:
            preview = await purge_audit(session, keep_months=1, dry_run=True)
            assert preview["dryRun"] is True
            assert preview["total"] >= 4
            assert "t_sys_operate_log" in preview["tables"]
            remain_before = (
                await session.execute(
                    text("SELECT COUNT(1) FROM t_sys_operate_log WHERE trace_id = :m"),
                    {"m": mark},
                )
            ).scalar()

            report = await purge_audit(session, keep_months=1)
            assert report["dryRun"] is False
            assert report["tables"]["t_sys_operate_log"] >= 2
            assert report["tables"]["t_sys_login_log"] >= 2

            remain_operate = (
                await session.execute(
                    text(
                        "SELECT COUNT(1) FROM t_sys_operate_log WHERE trace_id = :m "
                        "AND create_time < '2024-04-01'"
                    ),
                    {"m": mark},
                )
            ).scalar()
            remain_login = (
                await session.execute(
                    text(
                        "SELECT COUNT(1) FROM t_sys_login_log WHERE trace_id = :m "
                        "AND create_time < '2024-04-01'"
                    ),
                    {"m": mark},
                )
            ).scalar()
        assert int(remain_before or 0) == 2
        assert int(remain_operate or 0) == 0
        assert int(remain_login or 0) == 0
    finally:
        await _cleanup_mark(mark)


async def test_purge_keeps_data_within_retention() -> None:
    """当保留期覆盖数据时不删除任何行（`total == 0`）。"""
    mark = await _insert_old_rows()
    try:
        factory = get_session_factory()
        async with factory() as session:
            report = await purge_audit(session, keep_months=120)
            assert report["total"] == 0
            assert report["tables"] == {}
            remain = (
                await session.execute(
                    text("SELECT COUNT(1) FROM t_sys_operate_log WHERE trace_id = :m"),
                    {"m": mark},
                )
            ).scalar()
        assert int(remain or 0) == 2
    finally:
        await _cleanup_mark(mark)
