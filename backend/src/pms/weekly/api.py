"""周报接口：项目周报 / 个人周总结的 AI 生成、编辑、确认。

权限口径：
- 页面入口用 `weekly:view`（与工作日志的 `worklog:view` 分开，可单独控制菜单可见性）；
- 周报汇总页面用 `weekly:summary:view`（ADMIN / EXEC / PMO / DEPT_HEAD）；
  其中项目周报汇总再要求 `weekly:project:view`（ADMIN / EXEC / PMO），
  个人周总结汇总与催办只要求 `weekly:summary:view`（部门领导限本部门）；
- 项目周报的生成 / 编辑 / 确认走项目级校验（项目经理、PMO、系统管理员）；
- 个人周总结只允许本人操作；`weekly:personal:read`（ADMIN / EXEC / PMO）
  允许管理层查阅正文，非本人查阅会写操作审计。
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from pms.common.exceptions import ParamError
from pms.common.response import ok, paged
from pms.core.context import AuthContext
from pms.core.deps import Pagination, get_pagination, get_session, require_permissions
from pms.weekly import service
from pms.weekly.rules import WeeklySource

router = APIRouter(prefix="/api/v1/weeklies", tags=["周报总结"])


class GenerateIn(BaseModel):
    """生成周报入参。"""

    scope: str = "PROJECT"
    projectId: int = 0
    weekStart: str = ""


class WeeklyUpdateIn(BaseModel):
    """编辑周报正文。"""

    title: str = ""
    content: str = Field(min_length=1, max_length=20000)


class PersonalRemindIn(BaseModel):
    """个人周总结催办入参（按部门范围）。"""

    weekStart: str = ""
    deptId: int = 0
    includeSub: bool = False


def _week_start(text: str) -> date | None:
    """解析周起始日期（任意一天均可，服务层会归一到周一）。"""
    value = (text or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ParamError("日期格式应为 YYYY-MM-DD") from exc


@router.get("/options", summary="周报初始化数据")
async def options(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("weekly:view"))],
) -> object:
    """默认周区间、可生成周报的项目、自动任务开关与 AI 配置状态。

    注：必须定义在 `/{report_id}` 之前，否则会被路径参数路由抢先匹配。
    """
    return ok(await service.list_options(session, context))


@router.get("/preview", summary="生成周报的依据日志")
async def preview(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("weekly:view"))],
    projectId: Annotated[int, Query(gt=0)],
    weekStart: Annotated[str, Query()] = "",
) -> object:
    """生成前的依据日志（只读）：统计口径与生成一致，不含草稿/驳回。

    注：必须定义在 `/{report_id}` 之前，否则会被路径参数路由抢先匹配。
    """
    return ok(
        await service.preview_snapshot(
            session,
            context,
            project_id=projectId,
            week_start=_week_start(weekStart),
        )
    )


@router.get("", summary="周报列表")
async def list_weeklies(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("weekly:view"))],
    pagination: Annotated[Pagination, Depends(get_pagination)],
    scope: Annotated[str, Query(pattern="^(PROJECT|PERSONAL)$")] = "PROJECT",
    weekStart: Annotated[str, Query()] = "",
    projectId: Annotated[int | None, Query()] = None,
    status: Annotated[str, Query()] = "",
    keyword: Annotated[str, Query()] = "",
) -> object:
    """周报列表：项目周报按项目可见性过滤，个人周总结只返回本人。"""
    items, total = await service.list_reports(
        session,
        context,
        scope=scope,
        week_start=weekStart,
        project_id=projectId or 0,
        status=status,
        keyword=keyword,
        offset=pagination.offset,
        limit=pagination.page_size,
    )
    return paged(items, total, pagination.page_num, pagination.page_size)


@router.get("/project-board", summary="项目周报清单（含未生成）")
async def project_board(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("weekly:view"))],
    pagination: Annotated[Pagination, Depends(get_pagination)],
    weekStart: Annotated[str, Query()] = "",
    projectId: Annotated[int, Query(ge=0)] = 0,
    status: Annotated[str, Query()] = "",
) -> object:
    """项目周报台账：应报项目 + 当周状态。

    没有周报的项目也会列出（`MISSING`）；本周尚未到自动生成时间时
    `autoPending=true`，前端显示「待周五自动生成」。
    """
    items, total = await service.project_weekly_board(
        session,
        context,
        week_start=_week_start(weekStart),
        project_id=projectId,
        status=status,
        offset=pagination.offset,
        limit=pagination.page_size,
    )
    return paged(items, total, pagination.page_num, pagination.page_size)


@router.get("/my-week", summary="我的周总结状态")
async def my_week(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("weekly:view"))],
    weekStart: Annotated[str, Query()] = "",
) -> object:
    """本人所选周的个人周总结状态（始终返回一行，含自动生成时间与是否有日志）。"""
    return ok(
        await service.my_personal_week(
            session, context, week_start=_week_start(weekStart)
        )
    )


@router.get("/summary", summary="项目周报汇总")
async def project_summary(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[
        AuthContext, Depends(require_permissions("weekly:project:view"))
    ],
    weekStart: Annotated[str, Query()] = "",
    deptId: Annotated[int, Query(ge=0)] = 0,
    includeSub: Annotated[bool, Query()] = False,
    projectId: Annotated[int, Query(ge=0)] = 0,
    status: Annotated[str, Query()] = "",
) -> object:
    """按周、部门、项目汇总项目周报的生成与确认情况。

    `status` 支持 GENERATED（待确认）/ CONFIRMED（已确认）/ MISSING（未生成）；
    顶部汇总与部门明细均按筛选条件计算。
    """
    return ok(
        await service.project_weekly_summary(
            session,
            context,
            week_start=_week_start(weekStart),
            dept_id=deptId,
            include_sub=includeSub,
            project_id=projectId,
            status=status,
        )
    )


@router.get("/personal-summary", summary="个人周总结汇总")
async def personal_summary(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[
        AuthContext, Depends(require_permissions("weekly:summary:view"))
    ],
    weekStart: Annotated[str, Query()] = "",
    deptId: Annotated[int, Query(ge=0)] = 0,
    includeSub: Annotated[bool, Query()] = False,
    status: Annotated[str, Query()] = "",
    keyword: Annotated[str, Query()] = "",
) -> object:
    """按周、部门统计个人周总结的提交与确认情况。

    应报口径为数据范围内在职员工（默认排除系统管理员），只返回状态、不含正文；
    `status` 支持 GENERATED（待确认）/ CONFIRMED（已确认）/ MISSING（未生成）。
    """
    return ok(
        await service.personal_weekly_summary(
            session,
            context,
            week_start=_week_start(weekStart),
            dept_id=deptId,
            include_sub=includeSub,
            status=status,
            keyword=keyword,
        )
    )


@router.post("/personal-summary/remind", summary="催办个人周总结")
async def remind_personal(
    body: PersonalRemindIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[
        AuthContext, Depends(require_permissions("weekly:summary:view"))
    ],
) -> object:
    """提醒范围内「未生成 / 待确认」的个人周总结本人（站内通知）。"""
    result = await service.remind_personal_weeklies(
        session,
        context,
        week_start=_week_start(body.weekStart),
        dept_id=body.deptId,
        include_sub=body.includeSub,
    )
    # 站内通知与业务在同一会话，接口必须显式提交，否则请求结束会回滚
    await session.commit()
    return ok(result)


@router.post("/generate", summary="生成周报")
async def generate(
    body: GenerateIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("weekly:view"))],
) -> object:
    """按范围生成（或重新生成）周报：项目周报需项目经理，个人周总结限本人。"""
    project = await service.ensure_can_generate(
        session, context, scope=body.scope, project_id=body.projectId
    )
    owner_id = (project.pm_id or context.user_id) if project else context.user_id
    report = await service.generate(
        session,
        scope=body.scope,
        project_id=body.projectId,
        user_id=owner_id,
        operator_id=context.user_id,
        week_start=_week_start(body.weekStart),
        source=WeeklySource.MANUAL,
    )
    await session.commit()
    return ok(await service.get_report(session, context, report.id))


@router.get("/{report_id}", summary="周报详情")
async def detail(
    report_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("weekly:view"))],
) -> object:
    """返回周报正文与统计快照。"""
    return ok(await service.get_report(session, context, report_id))


@router.put("/{report_id}", summary="编辑周报")
async def update(
    report_id: int,
    body: WeeklyUpdateIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("weekly:view"))],
) -> object:
    """确认前修改正文（项目经理 / 本人）。"""
    data = await service.update_content(
        session, context, report_id, title=body.title, content=body.content
    )
    await session.commit()
    return ok(data)


@router.post("/{report_id}/confirm", summary="确认周报")
async def confirm(
    report_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("weekly:view"))],
) -> object:
    """确认后归档，不再随日志自动变化。"""
    data = await service.confirm_report(session, context, report_id)
    await session.commit()
    return ok(data)
