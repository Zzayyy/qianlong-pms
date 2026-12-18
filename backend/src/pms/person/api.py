"""人员工作画像接口（P0）。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from pms.common.response import ok
from pms.core.context import AuthContext
from pms.core.database import get_session
from pms.core.deps import require_any_permission, require_permissions
from pms.person import service

router = APIRouter(prefix="/api/v1/reports/person", tags=["人员看板"])


@router.get("/depts", summary="人员看板可选部门")
async def depts(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("report:person:view"))],
) -> object:
    """当前用户数据范围内可查看的部门（人员看板筛选器数据源）。"""
    return ok(await service.dept_options(session, context))


@router.get("/roles", summary="人员看板可选角色")
async def roles(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("report:person:view"))],
) -> object:
    """人员看板筛选器可选角色（启用中的系统角色）。"""
    return ok(await service.role_options(session))


@router.get("/members", summary="人员看板列表")
async def members(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("report:person:view"))],
    deptIds: Annotated[str, Query()] = "",
    includeSub: Annotated[bool, Query()] = False,
    includeDisabled: Annotated[bool, Query()] = False,
    dateFrom: Annotated[str, Query()] = "",
    dateTo: Annotated[str, Query()] = "",
    keyword: Annotated[str, Query()] = "",
    roleId: Annotated[int, Query(ge=0)] = 0,
    sortBy: Annotated[str, Query()] = "hours",
    sortOrder: Annotated[str, Query()] = "desc",
    pageNum: Annotated[int, Query(ge=1)] = 1,
    pageSize: Annotated[int, Query(ge=1, le=100)] = 20,
) -> object:
    """可见部门内的人员列表：项目数、问题数、任务数、工时与填写率。"""
    return ok(
        await service.member_list(
            session,
            context,
            dept_ids=deptIds,
            include_sub=includeSub,
            include_disabled=includeDisabled,
            date_from=dateFrom,
            date_to=dateTo,
            keyword=keyword,
            role_id=roleId,
            sort_by=sortBy,
            sort_order=sortOrder,
            page_num=pageNum,
            page_size=pageSize,
        )
    )


@router.get("/{user_id}", summary="人员工作画像")
async def profile(
    user_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[
        AuthContext,
        Depends(require_any_permission("report:view", "report:person:view")),
    ],
    dateFrom: Annotated[str, Query()] = "",
    dateTo: Annotated[str, Query()] = "",
    trendMonths: Annotated[int, Query(ge=6, le=12)] = 6,
    includeHistory: Annotated[bool, Query()] = False,
) -> object:
    """某人区间内的项目、任务、Bug、生产问题、工时与日志情况。

    默认最近 30 天；`trendMonths` 控制趋势图月数（6 或 12）。
    `includeHistory` 为 true 时项目块带上已移出的参与履历（工时仍只算区间内）。
    仅本人、管理范围内人员与直属上级可查看。
    """
    return ok(
        await service.profile(
            session,
            context,
            user_id,
            date_from=dateFrom,
            date_to=dateTo,
            trend_months=trendMonths,
            include_history=includeHistory,
        )
    )
