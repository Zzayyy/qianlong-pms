"""统计看板接口：公司 / 部门 / 项目 / 个人（设计稿 08）。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from pms.common.exceptions import DataForbiddenError
from pms.common.response import ok, paged
from pms.core.context import AuthContext
from pms.core.deps import Pagination, get_pagination, get_session, require_permissions
from pms.org.models import SysDept
from pms.report import service

router = APIRouter(prefix="/api/v1/reports", tags=["统计看板"])


class AggregateIn(BaseModel):
    """日聚合入参。"""

    statDate: str = ""


@router.get("/company", summary="公司看板")
async def company(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[
        AuthContext, Depends(require_permissions("report:company:view"))
    ],
    days: Annotated[int, Query(ge=7, le=180)] = 30,
) -> object:
    """全公司项目汇总、部门对比、近 N 天趋势与延期/风险 Top。"""
    return ok(await service.company_dashboard(session, days))


@router.get("/depts", summary="看板可选部门")
async def depts(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("report:dept:view"))],
) -> object:
    """返回当前用户数据范围内可查看的部门（部门看板筛选器数据源）。"""
    result = await session.execute(
        select(SysDept)
        .where(SysDept.deleted == 0)
        .order_by(SysDept.level, SysDept.sort, SysDept.id)
    )
    rows = [
        {
            "id": dept.id,
            "parentId": dept.parent_id,
            "deptName": dept.dept_name,
        }
        for dept in result.scalars().all()
        if context.can_see_dept(dept.id)
    ]
    return ok(rows)


@router.get("/my-todo", summary="我的待办")
async def my_todo(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("report:view"))],
) -> object:
    """工作台「我的待办」：我的任务 / 我负责的项目 / 待确认日志 / 待审批变更等。

    只返回与当前用户直接相关的计数，供首页卡片跳转，替代原来的纯导航快捷入口。
    """
    return ok(await service.my_todo(session, context))


async def _expand_subtree(session: AsyncSession, dept_ids: list[int]) -> list[int]:
    """把部门 ID 展开为「本部门 + 全部下级部门」，供 `includeSub` 使用。"""
    rows = (
        await session.execute(select(SysDept.id, SysDept.parent_id).where(SysDept.deleted == 0))
    ).all()
    children: dict[int, list[int]] = {}
    for dept_id, parent_id in rows:
        children.setdefault(int(parent_id or 0), []).append(int(dept_id))
    result: set[int] = set(dept_ids)
    stack = list(dept_ids)
    while stack:
        current = stack.pop()
        for child in children.get(current, []):
            if child not in result:
                result.add(child)
                stack.append(child)
    return sorted(result)


async def _resolve_dept_ids(
    session: AsyncSession, context: AuthContext, dept_ids: str, include_sub: bool
) -> list[int]:
    """解析并校验部门范围：默认本部门，`includeSub` 时展开整棵子树。"""
    ids = [int(item) for item in dept_ids.split(",") if item.strip().isdigit()]
    if not ids:
        ids = [context.dept_id]
    if any(not context.can_see_dept(dept_id) for dept_id in ids):
        raise DataForbiddenError("无该部门看板访问权限")
    if include_sub:
        ids = [
            dept_id
            for dept_id in await _expand_subtree(session, ids)
            if context.can_see_dept(dept_id)
        ]
    return ids


@router.get("/dept", summary="部门看板")
async def dept(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("report:dept:view"))],
    deptIds: Annotated[str, Query()] = "",
    includeSub: Annotated[bool, Query()] = False,
) -> object:
    """按部门看板；不传 `deptIds` 时默认当前用户所属部门。

    `includeSub=true` 时连同下级部门一起统计（部门领导常看整棵子树）。
    仅允许查看数据范围内的部门，越权查询返回 40302。
    """
    ids = await _resolve_dept_ids(session, context, deptIds, includeSub)
    return ok(await service.dept_dashboard(session, ids))


@router.get("/dept/trend", summary="部门趋势")
async def dept_trend(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("report:dept:view"))],
    deptIds: Annotated[str, Query()] = "",
    includeSub: Annotated[bool, Query()] = False,
    days: Annotated[int, Query(ge=7, le=180)] = 30,
) -> object:
    """部门近 N 天趋势（读日聚合快照：平均进度 / SPI / 红黄数量 / 实际工时）。"""
    ids = await _resolve_dept_ids(session, context, deptIds, includeSub)
    return ok(await service.dept_trend(session, ids, days))


@router.get("/dept/members", summary="部门成员负载")
async def dept_members(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("report:dept:view"))],
    deptIds: Annotated[str, Query()] = "",
    includeSub: Annotated[bool, Query()] = False,
    days: Annotated[int, Query(ge=7, le=180)] = 30,
) -> object:
    """部门成员近 N 天负载：已确认工时、参与项目数、日志天数与填写率。"""
    ids = await _resolve_dept_ids(session, context, deptIds, includeSub)
    return ok(await service.dept_member_load(session, ids, days))


@router.get("/dept/rejects", summary="部门驳回记录")
async def dept_rejects(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("report:dept:view"))],
    pagination: Annotated[Pagination, Depends(get_pagination)],
    deptIds: Annotated[str, Query()] = "",
    includeSub: Annotated[bool, Query()] = False,
    source: Annotated[str, Query()] = "",
    issueType: Annotated[str, Query()] = "",
    keyword: Annotated[str, Query()] = "",
) -> object:
    """部门范围内的驳回流水，供部门经理及以上查看。

    部门归口：项目所属部门优先，其次负责人部门、提报人部门；
    来源按新日志的 `old_value` 读取，旧日志从文案里兼容识别。
    """
    ids = await _resolve_dept_ids(session, context, deptIds, includeSub)
    items, total = await service.dept_reject_records(
        session,
        ids,
        source=source,
        issue_type=issueType,
        keyword=keyword,
        offset=pagination.offset,
        limit=pagination.limit,
    )
    return paged(items, total, pagination.page_num, pagination.page_size)


@router.get("/project/{project_id}", summary="项目看板")
async def project(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("report:view"))],
) -> object:
    """项目看板：指标 + 阶段 + 里程碑。"""
    return ok(await service.project_dashboard(session, project_id))


@router.get("/workbench", summary="工作台")
async def workbench(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("report:view"))],
) -> object:
    """工作台首页：我的项目、我负责的问题、本月日志/会议、催办与相关动态。"""
    return ok(await service.workbench(session, context))


@router.get("/exec-workbench", summary="公司工作台")
async def exec_workbench(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("report:view"))],
) -> object:
    """公司工作台聚合 (全公司口径): 凭 report:company:view 访问 (EXEC 默认, ADMIN/PMO 可切换)."""
    if not context.has_permission("report:company:view"):
        raise DataForbiddenError("无公司工作台查看权限 (需要公司看板权限)")
    return ok(await service.exec_workbench(session))


@router.get("/activities", summary="最新动态")
async def activities(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("report:view"))],
    scope: Annotated[str, Query(pattern="^(mine|company)$")] = "mine",
    limit: Annotated[int, Query(ge=1, le=30)] = 12,
) -> object:
    """问题操作动态：`mine` 与我相关（默认），`company` 全公司（登录即可看）。"""
    return ok(
        await service.issue_activities(
            session, context, company=(scope == "company"), limit=limit
        )
    )


@router.get("/personal", summary="个人看板")
async def personal(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("report:view"))],
    dateFrom: Annotated[str, Query()],
    dateTo: Annotated[str, Query()],
    userId: Annotated[int | None, Query()] = None,
) -> object:
    """个人工时、项目分布、填写率与及时率。"""
    return ok(
        await service.personal_summary(
            session, user_id=userId or context.user_id, date_from=dateFrom, date_to=dateTo
        )
    )


@router.post("/aggregate", summary="日预聚合")
async def aggregate(
    body: AggregateIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("report:export"))],
) -> object:
    """按天生成项目与工时快照（定时任务可调用服务层）。"""
    return ok(await service.aggregate_daily(session, body.statDate or None))
