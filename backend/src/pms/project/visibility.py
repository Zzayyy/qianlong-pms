"""项目可见性与项目内管理权判定（设计稿 03 §4.1；供项目与文档模块共用）。"""

from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from pms.common.exceptions import DataForbiddenError, ForbiddenError
from pms.core.context import AuthContext
from pms.project import service
from pms.project.models import PrjMember, PrjProject, PrjStage
from pms.system.config_service import ConfigService


async def can_view_project(
    session: AsyncSession, context: AuthContext, project: PrjProject
) -> bool:
    """项目可见性判定（参数 `project.dept.visible` / `project.public.visible` 可调）。"""
    from pms.org.scope import project_visible

    config = ConfigService(session)
    dept_visible = await config.get_bool("project.dept.visible")
    public_visible = await config.get_bool("project.public.visible")
    return project_visible(
        secret_level=project.secret_level,
        is_member=await service.is_member(session, project.id, context.user_id),
        is_pm=project.pm_id == context.user_id,
        # 部门领导的数据范围是「本部门及下级」，不受普通成员互看开关影响
        is_dept_visible=dept_visible or context.is_dept_head,
        is_owner_dept_visible=context.can_see_dept(project.dept_id),
        is_all_scope=context.is_all_scope,
        public_visible=public_visible,
    )


async def ensure_project_visible(
    session: AsyncSession, context: AuthContext, project: PrjProject
) -> None:
    """不可见时抛数据越权（40302）。"""
    if not await can_view_project(session, context, project):
        raise DataForbiddenError("无该项目访问权限")


async def project_visibility_filter(
    session: AsyncSession, context: AuthContext
) -> object | None:
    """与 `can_view_project` 同口径的列表查询条件（分页前先在库里过滤）。

    列表接口若先按库分页、再逐条丢不可见项目，会把后面的可见项目挤掉，
    分页总数也随之缩水，翻页永远翻不到，故可见性必须下推到 SQL。
    返回 `None` 表示全部可见，不需要附加条件。
    """
    if context.is_all_scope:
        return None
    config = ConfigService(session)
    dept_visible = await config.get_bool("project.dept.visible")
    public_visible = await config.get_bool("project.public.visible")
    member_projects = select(PrjMember.project_id).where(
        PrjMember.user_id == context.user_id,
        PrjMember.deleted == 0,
    )
    clauses: list[object] = [
        PrjProject.pm_id == context.user_id,
        PrjProject.id.in_(member_projects),
    ]
    if (dept_visible or context.is_dept_head) and context.visible_dept_ids:
        clauses.append(PrjProject.dept_id.in_(context.visible_dept_ids))
    if public_visible:
        clauses.append(PrjProject.secret_level == "PUBLIC")
    return or_(*clauses)


async def is_assigned_project_manager(
    session: AsyncSession, context: AuthContext, project: PrjProject
) -> bool:
    """是否本项目实际负责人（pm_id 或组内 PM 角色），不含特权角色兜底。"""
    if project.pm_id == context.user_id:
        return True
    stmt = select(PrjMember.role_in_project).where(
        PrjMember.project_id == project.id,
        PrjMember.user_id == context.user_id,
        PrjMember.deleted == 0,
    )
    # 组内角色支持一人多角色（逗号分隔），这里按「包含 PM」判断
    for value in (await session.execute(stmt)).scalars().all():
        if "PM" in service.split_member_roles(value):
            return True
    return False


async def is_project_manager(
    session: AsyncSession, context: AuthContext, project: PrjProject
) -> bool:
    """是否项目经理（负责人或组内 PM 角色）。

    兜底口径：PMO / 公司领导（`is_privileged`）与系统管理员可管理任意项目，
    避免最高权限角色被项目级校验拦住、导致数据无法运维。
    """
    if context.is_privileged or context.has_any_role("ADMIN"):
        return True
    return await is_assigned_project_manager(session, context, project)


async def can_manage_project(
    session: AsyncSession,
    context: AuthContext,
    project: PrjProject,
    permission: str = "project:edit",
) -> bool:
    """项目级管理权限：具备全局权限点且是项目管理者，或本人被指派为本项目负责人。

    兼容口径：项目经理是项目内身份，即使账号只有测试/开发等普通角色（没有
    `project:edit` / `project:stage:edit`），也应对自己负责的项目有管理权。
    """
    if context.has_permission(permission):
        return await is_project_manager(session, context, project)
    return await is_assigned_project_manager(session, context, project)


async def ensure_project_manager(
    session: AsyncSession, context: AuthContext, project: PrjProject
) -> None:
    """非项目经理时抛 40301（节点/总监/文档管理用）。"""
    if not await is_project_manager(session, context, project):
        raise ForbiddenError("仅项目经理、PMO 或系统管理员可执行该操作")


async def is_stage_owner(
    session: AsyncSession, context: AuthContext, project_id: int, stage_id: int
) -> bool:
    """当前用户是否该阶段负责人（阶段归属，任务维护权限的收口依据）。"""
    if not stage_id:
        return False
    owner_id = (
        await session.execute(
            select(PrjStage.owner_id).where(
                PrjStage.id == stage_id,
                PrjStage.project_id == project_id,
                PrjStage.deleted == 0,
            )
        )
    ).scalar_one_or_none()
    return owner_id is not None and int(owner_id or 0) == context.user_id


async def can_manage_stage_tasks(
    session: AsyncSession, context: AuthContext, project: PrjProject, stage_id: int
) -> bool:
    """能否维护某阶段下的任务。

    口径：项目经理 / 组内 PM / PMO / 管理员管全项目；
    其余角色需具备 `project:task:manage` 且是该阶段负责人（交付负责人），
    未分配阶段（`stage_id=0`）的任务仍只允许项目管理者维护。
    """
    if await is_project_manager(session, context, project):
        return True
    if not context.has_permission("project:task:manage"):
        return False
    return await is_stage_owner(session, context, project.id, stage_id)


async def ensure_stage_task_manager(
    session: AsyncSession, context: AuthContext, project: PrjProject, stage_id: int
) -> None:
    """无任务维护权时抛 40301。"""
    if not await can_manage_stage_tasks(session, context, project, stage_id):
        raise ForbiddenError("仅项目经理、PMO 或该阶段交付负责人可维护任务")


async def is_project_participant(
    session: AsyncSession, context: AuthContext, project: PrjProject
) -> bool:
    """是否项目参与者（成员/负责人/特权角色/系统管理员），用于文档上传。"""
    if context.is_privileged or context.has_any_role("ADMIN"):
        return True
    if project.pm_id == context.user_id:
        return True
    return await service.is_member(session, project.id, context.user_id)


async def ensure_project_participant(
    session: AsyncSession, context: AuthContext, project: PrjProject
) -> None:
    """非项目参与者时抛 40301（文档上传用）。"""
    if not await is_project_participant(session, context, project):
        raise ForbiddenError("仅项目成员可上传该项目文档")
