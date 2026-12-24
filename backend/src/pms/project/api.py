"""项目周期接口：立项、审批、状态流转、阶段/里程碑/任务/成员（设计稿 09 §2.3）。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from pms.common.exceptions import BizRuleError, ForbiddenError
from pms.common.response import ok, paged
from pms.core.context import AuthContext
from pms.core.deps import (
    Pagination,
    get_pagination,
    get_session,
    load_permissions,
    require_any_permission,
    require_permissions,
)
from pms.org.models import SysDept, SysUser
from pms.project import alerts as alert_service
from pms.project import service
from pms.project.models import PrjApprovalLog, PrjMember, PrjProject, PrjStage
from pms.project.progress import overdue_days, plan_stage_progress, plan_stage_status
from pms.project.visibility import (
    can_manage_project,
    can_manage_stage_tasks,
    can_view_project,
    ensure_project_manager,
    ensure_project_visible,
    ensure_stage_task_manager,
    is_assigned_project_manager,
    is_project_manager,
    project_visibility_filter,
)
from pms.system.config_service import ConfigService

router = APIRouter(prefix="/api/v1/projects", tags=["项目周期"])


async def _can_view(session: AsyncSession, context: AuthContext, project: PrjProject) -> bool:
    """项目可见性判定（设计稿 03 §4.1，参数可在后台调整）。"""
    return await can_view_project(session, context, project)


async def _project_relations(
    session: AsyncSession, context: AuthContext, projects: list[PrjProject]
) -> dict[int, str]:
    """当前用户与项目的归属关系（列表打标用，不改可见性）。

    PM=我负责 / MEMBER=我参与 / DEPT=同部门可见 / PUBLIC=公开可见；
    全量数据范围角色（PMO、公司领导）对非本人项目返回空串，不逐行标注。
    """
    if not projects:
        return {}
    project_ids = [int(item.id) for item in projects]
    rows = await session.execute(
        select(PrjMember.project_id).where(
            PrjMember.user_id == context.user_id,
            PrjMember.project_id.in_(project_ids),
            PrjMember.deleted == 0,
        )
    )
    member_ids = {int(row[0]) for row in rows.all()}
    relations: dict[int, str] = {}
    for item in projects:
        pid = int(item.id)
        if int(item.pm_id or 0) == context.user_id:
            relations[pid] = "PM"
        elif pid in member_ids:
            relations[pid] = "MEMBER"
        elif context.is_all_scope:
            relations[pid] = ""
        elif context.can_see_dept(int(item.dept_id or 0)) or item.secret_level != "PUBLIC":
            relations[pid] = "DEPT"
        else:
            relations[pid] = "PUBLIC"
    return relations


def require_project_permission(code: str):
    """项目级编辑权限：全局权限点（且为项目管理者）或本项目负责人身份二选一。"""

    async def _guard(
        project_id: int,
        session: Annotated[AsyncSession, Depends(get_session)],
        context: Annotated[AuthContext, Depends(load_permissions)],
    ) -> AuthContext:
        project = await service.get_project(session, project_id)
        if await can_manage_project(session, context, project, code):
            return context
        raise ForbiddenError(f"缺少权限：{code}")

    return _guard


async def _user_names(session: AsyncSession, user_ids: set[int]) -> dict[int, str]:
    """批量取用户姓名（项目出参里的人名，避免前端依赖人员列表权限）。"""
    ids = {item for item in user_ids if item}
    if not ids:
        return {}
    rows = await session.execute(
        select(SysUser.id, SysUser.real_name).where(SysUser.id.in_(ids), SysUser.deleted == 0)
    )
    return {row[0]: row[1] for row in rows.all()}


async def _current_stage_map(
    session: AsyncSession, project_ids: set[int]
) -> dict[int, dict[str, object]]:
    """批量取各项目「当前阶段」。

    「当前阶段」按「谁真的在做」挑，而不是只看排在第一位的阶段：
    进行中的阶段优先；都没有的话取已排期的（未排期阶段多半还没开工）；
    同档再按阶段顺序取第一个。全部阶段完成时返回「全部完成」，
    没有阶段的项目不下发该字段。
    """
    if not project_ids:
        return {}
    rows = await session.execute(
        select(
            PrjStage.project_id,
            PrjProject.status,
            PrjStage.stage_name,
            PrjStage.status,
            PrjStage.owner_id,
            PrjStage.plan_start,
            PrjStage.plan_end,
            PrjStage.actual_end,
        )
        .join(PrjProject, PrjProject.id == PrjStage.project_id)
        .where(PrjStage.project_id.in_(project_ids), PrjStage.deleted == 0)
        .order_by(PrjStage.project_id, PrjStage.seq, PrjStage.id)
    )
    stages: dict[int, dict[str, object]] = {}
    totals: dict[int, int] = {}
    # 每个项目先收齐未完成阶段，再按「谁真的在做」挑一个，不能只看排在第一位的
    pending: dict[int, list[tuple[int, dict[str, object]]]] = {}
    for (
        project_id,
        project_status,
        stage_name,
        status,
        owner_id,
        plan_start,
        plan_end,
        actual_end,
    ) in rows.all():
        code = str(status or "")
        if code == "CANCELLED":
            continue
        key = int(project_id)
        totals[key] = totals.get(key, 0) + 1
        if code == "DONE":
            continue
        effective = plan_stage_status(
            status=code,
            plan_start=plan_start,
            project_status=str(project_status or ""),
        )
        # 优先级：进行中 > 已排期 > 未排期；同档按阶段顺序取第一个
        if effective == "IN_PROGRESS" or code == "IN_PROGRESS":
            rank = 0
        elif plan_start or plan_end:
            rank = 1
        else:
            rank = 2
        pending.setdefault(key, []).append(
            (
                rank,
                {
                    "currentStage": str(stage_name or ""),
                    "currentStageStatus": effective,
                    "currentStageProgress": round(
                        plan_stage_progress(
                            status=code,
                            plan_start=plan_start,
                            plan_end=plan_end,
                            actual_end=actual_end,
                        ),
                        1,
                    ),
                    "currentStageOwnerId": int(owner_id or 0),
                    "currentStageStart": str(plan_start or ""),
                    "currentStageEnd": str(plan_end or ""),
                    # 当前阶段是否已经超期，列表上直接提示天数
                    "currentStageOverdueDays": overdue_days(
                        status=code,
                        plan_end=plan_end,
                        project_status=str(project_status or ""),
                    ),
                },
            )
        )
    for key, items in pending.items():
        # 稳定排序：rank 小的优先，同 rank 保持阶段顺序（上面已按 seq 取回）
        items.sort(key=lambda item: item[0])
        stages[key] = items[0][1]
    for key, total in totals.items():
        if key not in stages and total > 0:
            stages[key] = {
                "currentStage": "全部完成",
                "currentStageStatus": "DONE",
                "currentStageProgress": 100.0,
                "currentStageOwnerId": 0,
                "currentStageStart": "",
                "currentStageEnd": "",
                "currentStageOverdueDays": 0,
            }
    return stages


def _can_view_amount(context: AuthContext) -> bool:
    """合同额属敏感字段：仅项目维护者（`project:edit`）与审批人（`project:approve`）可见。

    开发 / 测试 / 运维 / 销售等仅有 `project:view` 的普通人员看不到金额，
    后端直接不下发该字段，避免只靠前端隐藏。
    """
    return context.has_permission("project:edit") or context.has_permission("project:approve")


def _project_out(
    project: PrjProject,
    pm_name: str = "",
    show_amount: bool = True,
    progress: float | None = None,
) -> dict[str, object]:
    """项目出参（`pmName` 随行下发，仅 `project:view` 的角色也能看到负责人姓名）。

    `progress` 传入时用即时计算的计划进度（读接口不依赖库里的旧值）。
    """
    return {
        "id": project.id,
        "projectCode": project.project_code,
        "projectName": project.project_name,
        "summary": project.summary or "",
        "status": project.status,
        "health": project.health,
        "progress": float(project.progress if progress is None else progress),
        "deptId": project.dept_id,
        "pmId": project.pm_id,
        "pmName": pm_name or "",
        "customerId": project.customer_id,
        "opportunityId": project.opportunity_id,
        # 无权限时置空，前端据此不展示合同额
        "contractAmount": float(project.contract_amount) if show_amount else None,
        # 项目级预计工时（小时），0 表示还没填
        "planHours": float(project.plan_hours or 0),
        "planStart": project.plan_start,
        "planEnd": project.plan_end,
        # 补审批状态：0 不涉及，1 待补审批，2 补审批被驳回（项目仍在执行）
        "retroApproval": int(project.retro_approval or 0),
        "retroDue": project.retro_due,
        "terminateReason": project.terminate_reason,
        # 暂停原因：仅在已暂停状态有效，恢复后清空
        "suspendReason": project.suspend_reason,
        "suspendNote": project.suspend_note,
        "notifyEnabled": project.notify_enabled is None or int(project.notify_enabled) == 1,
    }


class ProjectStageIn(BaseModel):
    """立项时一并创建的阶段（默认四段式：设计/开发/测试/交付）。"""

    stageName: str = Field(min_length=1, max_length=128)
    ownerId: int = 0
    weight: float = 0
    seq: int = 1
    planStart: str | None = None
    planEnd: str | None = None
    # 阶段参与人（负责人之外的多人分工），会自动补进项目组
    memberIds: list[int] = Field(default_factory=list)


class ProjectIn(BaseModel):
    """立项入参。"""

    projectName: str = Field(min_length=1, max_length=50)
    deptId: int = 0
    pmId: int
    projectType: str = "DEV"
    secretLevel: str = "INTERNAL"
    customerId: int | None = None
    opportunityId: int | None = None
    #: 简要说明（一句话讲清项目做什么，限 200 字）
    summary: str = Field(default="", max_length=200)
    contractAmount: float = 0
    #: 项目级预计工时（小时），立项时可填，详情卡片按「预计 / 实际」展示；可后补
    planHours: float = Field(default=0, ge=0)
    planStart: str | None = None
    planEnd: str | None = None
    remark: str = ""
    #: 关联的原始需求（CRM `t_crm_requirement`），可选、可多条
    requirementIds: list[int] = Field(default_factory=list)
    #: 关联的产品档案（CRM `t_crm_product`），可选、可多条
    productIds: list[int] = Field(default_factory=list)
    members: list[MemberIn] = Field(default_factory=list)
    stages: list[ProjectStageIn] = Field(default_factory=list)
    directorIds: list[int] = Field(default_factory=list)
    # 创建方式：NONE=直接立项（不审批）、RETRO=先开工后补审批、PRE=先审批后开工
    # 不传则回落到 needApproval（兼容旧前端）/ 系统参数
    approvalMode: str | None = Field(default=None, pattern="^(NONE|RETRO|PRE)$")
    # None=沿用系统参数；显式传入时按项目决定
    needApproval: bool | None = None
    # 立项通过后立即进入 IN_PROGRESS（仅 NONE 模式生效；RETRO 模式必然立即开工）
    startNow: bool = False


class ProjectBasicIn(BaseModel):
    """项目基础信息维护入参（立项后仍可调整的字段，只传需要改的项）。

    `planStart` / `planEnd` 传 `null` 表示清空计划日期（改回「未排期」）。
    `reason` 可留空：字段确有变化时按变化内容自动生成留痕原因。
    """

    projectName: str | None = Field(default=None, min_length=1, max_length=50)
    #: 简要说明（一句话讲清项目做什么，限 200 字）
    summary: str | None = Field(default=None, max_length=200)
    #: 关联客户；传 0 表示解除关联
    customerId: int | None = Field(default=None, ge=0)
    #: 关联原始需求；不传表示不修改，传空列表表示清空
    requirementIds: list[int] | None = None
    #: 关联产品；不传表示不修改，传空列表表示清空
    productIds: list[int] | None = None
    deptId: int | None = Field(default=None, ge=0)
    contractAmount: float | None = Field(default=None, ge=0)
    # 项目级预计工时（小时）：填了就用它，详情卡片按「预计 / 实际」展示
    planHours: float | None = Field(default=None, ge=0)
    planStart: str | None = None
    planEnd: str | None = None
    # 项目级「自动通知」开关：false 关闭该项目所有业务邮件
    notifyEnabled: bool | None = None
    reason: str = Field(default="", max_length=500)


class ProjectSetupMemberIn(BaseModel):
    """审批前完善立项信息：成员与组内角色。"""

    userId: int
    roleInProjects: list[str] = Field(default_factory=list)


class ProjectSetupStageIn(BaseModel):
    """审批前完善立项信息：阶段（带 id 表示更新，未带表示新增）。"""

    id: int | None = None
    stageName: str = Field(min_length=1, max_length=128)
    ownerId: int = 0
    weight: float = 0
    seq: int | None = None
    planStart: str | None = None
    planEnd: str | None = None

    @field_validator("planStart", "planEnd", mode="before")
    @classmethod
    def _normalize_dates(cls, value: object) -> object:
        return _blank_date_to_none(value)


class ProjectSetupIn(BaseModel):
    """审批前一次性完善立项信息（PMO 在审批中弹窗保存）。"""

    projectName: str = Field(min_length=1, max_length=50)
    summary: str = Field(default="", max_length=200)
    customerId: int | None = Field(default=None, ge=0)
    requirementIds: list[int] = Field(default_factory=list)
    productIds: list[int] = Field(default_factory=list)
    deptId: int = Field(default=0, ge=0)
    contractAmount: float = Field(default=0, ge=0)
    planHours: float = Field(default=0, ge=0)
    planStart: str | None = None
    planEnd: str | None = None
    pmId: int
    directorIds: list[int] = Field(default_factory=list)
    members: list[ProjectSetupMemberIn] = Field(default_factory=list)
    stages: list[ProjectSetupStageIn] = Field(default_factory=list)

    @field_validator("planStart", "planEnd", mode="before")
    @classmethod
    def _normalize_dates(cls, value: object) -> object:
        return _blank_date_to_none(value)


class StatusIn(BaseModel):
    """状态流转入参。"""

    target: str = Field(min_length=2, max_length=32)
    reason: str = Field(default="", max_length=500)
    #: 暂停原因（必填，取 SUSPEND_REASONS 编码）与备注（可选）
    suspendReason: str = Field(default="", max_length=32)
    suspendNote: str = Field(default="", max_length=200)


class StageIn(BaseModel):
    """阶段入参。"""

    stageName: str = Field(min_length=1, max_length=128)
    ownerId: int = 0
    weight: float = 0
    seq: int = 1
    planStart: str | None = None
    planEnd: str | None = None
    # 阶段参与人（负责人之外的多人分工）；传空数组表示清空，仅新增时生效
    memberIds: list[int] | None = None
    # 变更原因（可留空，后端按「新增/编辑阶段「名称」」自动生成）
    reason: str = Field(default="", max_length=500)

    @field_validator("planStart", "planEnd", mode="before")
    @classmethod
    def _normalize_dates(cls, value: object) -> object:
        """空串 → None（未排期）。"""
        return _blank_date_to_none(value)


class StageStatusIn(BaseModel):
    """阶段状态入参（NOT_STARTED / IN_PROGRESS / DONE）。"""

    target: str = Field(min_length=3, max_length=16)
    reason: str = Field(default="", max_length=500)


def _blank_date_to_none(value: object) -> object:
    """空串统一按「未排期」处理。

    MySQL 的 DATE 列不接受空串（`Incorrect date value: ''`），前端日期选择器
    清空后常以 `""` 提交，这里统一归一为空值，避免落到 500。
    """
    if isinstance(value, str) and not value.strip():
        return None
    return value


class TaskIn(BaseModel):
    """任务入参。"""

    taskName: str = Field(min_length=1, max_length=200)
    stageId: int = 0
    ownerId: int = 0
    parentId: int = 0
    weight: float = 0
    planHours: float = 0
    planStart: str | None = None
    planEnd: str | None = None
    priority: str = "MEDIUM"
    #: 任务类型：REQ / DEV / TEST / DOC / OPS，空值=未分类
    taskType: str = ""

    @field_validator("planStart", "planEnd", mode="before")
    @classmethod
    def _normalize_dates(cls, value: object) -> object:
        """空串 → None（未排期）。"""
        return _blank_date_to_none(value)


class ProgressIn(BaseModel):
    """任务进度入参。"""

    progress: float = Field(ge=0, le=100)


class MilestoneIn(BaseModel):
    """里程碑入参。"""

    milestoneName: str = Field(min_length=1, max_length=128)
    planDate: str
    ownerId: int = 0
    # 变更原因（新增/编辑里程碑必填，写入变更记录）
    reason: str = Field(default="", max_length=500)


class MilestoneUpdateIn(MilestoneIn):
    """里程碑编辑入参（字段同新增）。"""


class MilestoneStatusIn(BaseModel):
    """里程碑状态入参。"""

    target: str = Field(min_length=3, max_length=16)
    reason: str = Field(default="", max_length=500)


class DirectorsIn(BaseModel):
    """项目总监设置入参（整体覆盖）。"""

    userIds: list[int] = Field(default_factory=list)


class MemberIn(BaseModel):
    """成员入参（组内角色支持多选，旧字段 `roleInProject` 仍然兼容）。"""

    userId: int
    deptId: int = 0
    roleInProject: str = "MEMBER"
    #: 一人多角色（如 DEV + TEST）；传了就以它为准
    roleInProjects: list[str] | None = None
    allocation: float = 100


class PmIn(BaseModel):
    """变更负责人入参。"""

    pmId: int
    reason: str = Field(default="", max_length=500)


@router.post("", summary="创建项目")
async def create_project(
    body: ProjectIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:create"))],
) -> object:
    """创建项目（手工立项；商机转化走 `/crm/opportunities/{id}/convert`）。

    三种创建方式（按角色权限开放）：
    - `NONE`：直接立项并立即进入进行中，需 `project:create:direct`（PMO / 管理员）；
    - `RETRO`：先开工后补审批，创建即进入进行中，需 `project:create:retro`
      （PMO / 部门领导 / 管理员）；
    - `PRE`：先审批后开工，创建即提交审批（无草稿态），审批通过后自动进入进行中，
      需 `project:create`（项目经理/产品、普通业务角色、PMO、部门领导、管理员）；
      驳回进入「已驳回」终态，需继续请重新立项。
    """
    mode = body.approvalMode
    if mode is None:
        need_approval = body.needApproval
        if need_approval is None:
            need_approval = True
        mode = "PRE" if need_approval else "NONE"
    if mode == "NONE" and not context.has_permission("project:create:direct"):
        raise ForbiddenError("当前角色不可直接立项，请选择先审批后开工")
    if mode == "RETRO" and not context.has_permission("project:create:retro"):
        raise ForbiddenError("当前角色不可先开工后补审批立项")
    retro = mode == "RETRO"
    project = await service.create_project(
        session,
        context,
        project_name=body.projectName,
        dept_id=body.deptId,
        pm_id=body.pmId,
        project_type=body.projectType,
        secret_level=body.secretLevel,
        customer_id=body.customerId,
        opportunity_id=body.opportunityId,
        summary=body.summary,
        contract_amount=body.contractAmount,
        plan_hours=body.planHours,
        plan_start=body.planStart,
        plan_end=body.planEnd,
        remark=body.remark,
        requirement_ids=body.requirementIds,
        product_ids=body.productIds,
        members=[item.model_dump() for item in body.members],
        stages=[item.model_dump() for item in body.stages],
        director_ids=body.directorIds,
        auto_approve=mode != "PRE",
        # 直接立项 / 先开工后补审批创建即进入进行中；PRE 审批通过后自动进入进行中
        start_now=mode in {"NONE", "RETRO"} or bool(body.startNow),
        retro=retro,
    )
    await session.commit()
    return ok({"id": project.id, "projectCode": project.project_code, "status": project.status})


@router.get("", summary="项目列表")
async def list_projects(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:view"))],
    pagination: Annotated[Pagination, Depends(get_pagination)],
    keyword: Annotated[str, Query()] = "",
    status: Annotated[str, Query()] = "",
    deptId: Annotated[int | None, Query()] = None,
    pmId: Annotated[int | None, Query()] = None,
    health: Annotated[str, Query()] = "",
    scope: Annotated[str, Query(pattern="^(all|pm|member)$")] = "all",
    sort: Annotated[str, Query(pattern="^(default|updated|deadline|created)$")] = "default",
) -> object:
    """分页查询项目，**逐条按四维权限过滤**（维度 ③）。

    `status` 支持逗号分组；`deptId` / `pmId` / `health` 为可选的精确筛选。
    `scope` 提供「我的项目」视角：`all` 全部可见（默认）、`pm` 我负责、
    `member` 我参与（负责人 + 项目组成员）；可见性仍受四维权限约束。
    `sort` 选择列表排序：`default` 风险优先、`updated` 最近更新、
    `deadline` 计划结束日最近、`created` 创建时间最新；终态项目始终沉底。
    """
    current_user = context.user_id
    effective_pm = pmId or (current_user if scope == "pm" else 0)
    member_id = current_user if scope == "member" else 0
    # 健康度/进度存的是库里的缓存值：先批量校准活跃项目，避免列表显示旧值
    from pms.report import service as report_service

    if await report_service.refresh_active_projects_health(session):
        await session.commit()
    # 可见性下推到 SQL：先分页再逐条过滤会把后面的可见项目挤掉、总数也跟着缩水
    visibility = await project_visibility_filter(session, context)
    total = await service.count_projects(
        session,
        keyword,
        status,
        dept_id=deptId or 0,
        pm_id=effective_pm or 0,
        health=health,
        member_id=member_id,
        visibility=visibility,
    )
    items = await service.list_projects(
        session,
        pagination.offset,
        pagination.limit,
        keyword,
        status,
        dept_id=deptId or 0,
        pm_id=effective_pm or 0,
        health=health,
        member_id=member_id,
        visibility=visibility,
        sort=sort,
    )
    visible_items = [item for item in items if await _can_view(session, context, item)]
    relations = await _project_relations(session, context, visible_items)
    names = await _user_names(session, {item.pm_id for item in visible_items})
    show_amount = _can_view_amount(context)
    # 进度按计划时间即时计算（不依赖库里的旧值），当前页一次批量算完
    progress_map = await service.preview_progress_map(
        session, {item.id for item in visible_items}
    )
    # 「当前阶段」按当前页批量取，避免逐项目查询
    stage_map = await _current_stage_map(session, {item.id for item in visible_items})
    # 当前阶段负责人的姓名与项目经理一起批量补齐，前端不依赖人员列表权限
    owner_ids = {int(row.get("currentStageOwnerId") or 0) for row in stage_map.values()}
    unnamed = owner_ids - set(names)
    if unnamed:
        names.update(await _user_names(session, unnamed))
    for data in stage_map.values():
        data["currentStageOwner"] = names.get(int(data.get("currentStageOwnerId") or 0), "")
    return paged(
        [
            {
                **_project_out(
                    item,
                    names.get(item.pm_id, ""),
                    show_amount=show_amount or item.pm_id == context.user_id,
                    progress=progress_map.get(item.id),
                ),
                **stage_map.get(
                    item.id,
                    {"currentStage": "", "currentStageStatus": "", "currentStageProgress": None},
                ),
                "relation": relations.get(int(item.id), ""),
            }
            for item in visible_items
        ],
        total,
        pagination.page_num,
        pagination.page_size,
    )


@router.get("/options", summary="新建项目表单选项")
async def project_options(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:view"))],
) -> object:
    """新建项目所需的轻量配置：审批开关、补审批期限与默认部门（总公司）。"""
    config = ConfigService(session)
    default_dept = await session.execute(
        select(SysDept.id).where(SysDept.dept_code == "ROOT", SysDept.deleted == 0)
    )
    return ok(
        {
            "approvalEnabled": await config.get_bool("approval.project.enabled"),
            "retroDays": await config.get_int("project.retro.days"),
            # 阶段完成前是否强制交付文档：前端提前拦截，避免填完原因才被拒
            "stageDocRequired": await config.get_bool("project.stage.docRequired"),
            "defaultDeptId": default_dept.scalar_one_or_none() or 0,
        }
    )


def _time_text(value: object) -> str:
    """审批列表时间统一到分钟文本。"""
    return value.strftime("%Y-%m-%d %H:%M") if hasattr(value, "strftime") else ""


@router.get("/approvals", summary="项目审批列表")
async def project_approvals(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:approve"))],
    pagination: Annotated[Pagination, Depends(get_pagination)],
    keyword: Annotated[str, Query(max_length=128)] = "",
    approvalStatus: Annotated[
        str, Query(pattern="^(PENDING|APPROVED|REJECTED)?$")
    ] = "",
    mineApproved: Annotated[bool, Query()] = False,
) -> object:
    """立项审批记录列表（每个项目取最新一条审批记录），按可见性过滤。

    `approvalStatus`：PENDING=待审批（最新为提交）/ APPROVED=已通过 / REJECTED=已驳回。
    有 `project:approve` 的审批人看可见范围内全部；其他人只看自己可见项目。
    """
    latest = (
        select(
            PrjApprovalLog.project_id.label("project_id"),
            func.max(PrjApprovalLog.id).label("log_id"),
        )
        .where(PrjApprovalLog.deleted == 0)
        .group_by(PrjApprovalLog.project_id)
        .subquery()
    )
    base = (
        select(PrjProject, PrjApprovalLog)
        .join(latest, latest.c.project_id == PrjProject.id)
        .join(PrjApprovalLog, PrjApprovalLog.id == latest.c.log_id)
        .where(PrjProject.deleted == 0)
    )
    visibility = await project_visibility_filter(session, context)
    if visibility is not None:
        base = base.where(visibility)
    text = (keyword or "").strip()
    if text:
        like = f"%{text}%"
        base = base.where(
            or_(PrjProject.project_name.like(like), PrjProject.project_code.like(like))
        )
    status_key = (approvalStatus or "").strip().upper()
    action_map = {"PENDING": "SUBMIT", "APPROVED": "APPROVE", "REJECTED": "REJECT"}
    if status_key in action_map:
        base = base.where(PrjApprovalLog.action == action_map[status_key])
    if mineApproved:
        handled = select(PrjApprovalLog.project_id).where(
            PrjApprovalLog.action.in_(("APPROVE", "REJECT")),
            PrjApprovalLog.operator_id == context.user_id,
            PrjApprovalLog.deleted == 0,
        )
        base = base.where(PrjProject.id.in_(handled))

    total = int(
        (
            await session.execute(select(func.count()).select_from(base.subquery()))
        ).scalar_one()
        or 0
    )
    result = await session.execute(
        base.order_by(PrjApprovalLog.id.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    )
    records = list(result.all())

    project_ids = [int(project.id) for project, _ in records]
    logs_by_project: dict[int, list[PrjApprovalLog]] = {}
    if project_ids:
        rows = (
            await session.execute(
                select(PrjApprovalLog)
                .where(
                    PrjApprovalLog.project_id.in_(project_ids),
                    PrjApprovalLog.deleted == 0,
                )
                .order_by(PrjApprovalLog.id.asc())
            )
        ).scalars().all()
        for log in rows:
            logs_by_project.setdefault(int(log.project_id), []).append(log)

    user_ids: set[int] = set()
    for project, latest_log in records:
        user_ids.add(int(latest_log.operator_id or 0))
        user_ids.add(int(project.submit_by or 0))
        for log in logs_by_project.get(int(project.id), []):
            user_ids.add(int(log.operator_id or 0))
    names = await _user_names(session, {uid for uid in user_ids if uid})

    status_to_label = {"SUBMIT": "PENDING", "APPROVE": "APPROVED", "REJECT": "REJECTED"}
    items: list[dict[str, object]] = []
    for project, latest_log in records:
        project_logs = logs_by_project.get(int(project.id), [])
        submit_log: PrjApprovalLog | None = None
        for log in project_logs:
            if int(log.id) > int(latest_log.id):
                break
            if log.action == "SUBMIT":
                submit_log = log
        submitter_id = int(
            (submit_log.operator_id if submit_log else 0) or project.submit_by or 0
        )
        approver_id = int(latest_log.operator_id or 0) if latest_log.action != "SUBMIT" else 0
        pending = latest_log.action == "SUBMIT"
        can_approve = (
            bool(pending)
            and context.has_permission("project:approve")
            and int(project.submit_by or 0) != context.user_id
        )
        items.append(
            {
                "projectId": project.id,
                "projectCode": project.project_code,
                "projectName": project.project_name,
                "projectStatus": project.status,
                "approvalStatus": status_to_label.get(latest_log.action, "PENDING"),
                "action": latest_log.action,
                "submitterId": submitter_id,
                "submitterName": names.get(submitter_id, "") or "—",
                "submitTime": _time_text(submit_log.create_time if submit_log else project.create_time),
                "approverId": approver_id,
                "approverName": names.get(approver_id, "") if approver_id else "",
                "approveTime": _time_text(latest_log.create_time) if not pending else "",
                "reason": (latest_log.reason or "").strip(),
                "canApprove": can_approve,
            }
        )
    return paged(items, total, pagination.page_num, pagination.page_size)


@router.get("/{project_id}", summary="项目详情")
async def project_detail(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:view"))],
) -> object:
    """项目详情；不可见时返回 40302（数据越权）。

    出参附加 `canManage`：当前用户是否本项目的项目经理 / PMO，
    前端据此禁用节点、成员、总监等管理动作，避免点了才报 40301。
    """
    from pms.common.exceptions import DataForbiddenError

    project = await service.get_project(session, project_id)
    if not await _can_view(session, context, project):
        raise DataForbiddenError("无该项目访问权限")
    names = await _user_names(session, {project.pm_id})
    assigned_pm = await is_assigned_project_manager(session, context, project)
    can_view_amount = _can_view_amount(context) or assigned_pm
    # 阶段进度按计划时间计算，读详情时顺手刷新一次，避免库里的旧值（0%）一直挂着
    progress = await service.recalc_progress(session, project_id)
    data = _project_out(
        project, names.get(project.pm_id, ""), show_amount=can_view_amount, progress=progress
    )
    # 前端据此决定是否展示合同额列/指标（与后端下发口径一致）
    data["canViewAmount"] = can_view_amount
    data["canManage"] = await is_project_manager(session, context, project)
    data["canEdit"] = await can_manage_project(session, context, project, "project:edit")
    data["canEditStage"] = await can_manage_project(
        session, context, project, "project:stage:edit"
    )
    # 立项时关联的原始需求（可选、可多条），详情里回显；briefs 供前端直接显示名称
    requirement_ids = await service.requirement_ids_of(session, project_id)
    data["requirementIds"] = requirement_ids
    data["requirements"] = await service.requirement_briefs(session, requirement_ids)
    product_ids = await service.product_ids_of(session, project_id)
    data["productIds"] = product_ids
    data["products"] = await service.product_briefs(session, product_ids)
    # 客户名称直接下发，避免前端依赖 CRM 客户列表（分页截断 / 无权限时显示裸 ID）
    customer_name = ""
    customer_code = ""
    if project.customer_id:
        from pms.crm.models import CrmCustomer

        customer = await session.get(CrmCustomer, project.customer_id)
        if customer is not None and not customer.deleted:
            customer_name = str(customer.customer_name or "")
            customer_code = str(customer.customer_code or "")
    data["customerName"] = customer_name
    data["customerCode"] = customer_code
    # 立项审批记录（提交 / 通过 / 驳回全量留痕），项目详情展示审批人与驳回原因
    approval_rows = (
        await session.execute(
            select(PrjApprovalLog)
            .where(
                PrjApprovalLog.project_id == project_id,
                PrjApprovalLog.deleted == 0,
            )
            .order_by(PrjApprovalLog.id.desc())
        )
    ).scalars().all()
    approval_names = await _user_names(
        session, {int(row.operator_id or 0) for row in approval_rows}
    )
    data["approvalLogs"] = [
        {
            "id": row.id,
            "action": row.action,
            "operatorId": row.operator_id,
            "operatorName": approval_names.get(int(row.operator_id or 0), ""),
            "reason": row.reason or "",
            "fromStatus": row.from_status or "",
            "toStatus": row.to_status or "",
            "createTime": row.create_time.strftime("%Y-%m-%d %H:%M:%S")
            if row.create_time
            else "",
        }
        for row in approval_rows
    ]
    # 项目周报只对项目经理与领导层开放，前端据此决定是否显示「周报」页签
    from pms.weekly import service as weekly_service

    can_view_weekly = await weekly_service.can_view_project_weekly(session, context, project)
    data["canViewWeekly"] = can_view_weekly
    # 周报生成 / 编辑 / 确认：实际项目经理、PMO 或管理员；公司领导只读
    data["canManageWeekly"] = await weekly_service.can_manage_project_weekly(
        session, context, project
    )
    # 团队日志：项目经理 / 领导层，或项目成员且开启「项目组互看」（与团队日志接口口径一致）
    data["canViewTeamLogs"] = can_view_weekly or (
        await service.is_member(session, project_id, context.user_id)
        and await ConfigService(session).get_bool("worklog.project.visible")
    )

    # 工时口径：实际工时取已生效日志明细汇总（任务工时是它的下钻视图），
    # assignedHours 为已归到任务的工时，两者之差即「未分配任务工时」
    from pms.worklog import service as worklog_service

    tasks = await service.list_tasks(session, project_id)
    # 预计工时：项目级手填值优先；没填（0）时回落到任务「计划工时」合计，
    # 这样从任务排期推进的项目不用重复录入
    task_plan_hours = round(float(sum(float(task.plan_hours) for task in tasks)), 2)
    data["planHours"] = round(float(project.plan_hours or 0), 2) or task_plan_hours
    data["actualHours"] = round(
        await worklog_service.project_actual_hours(session, project_id), 2
    )
    data["assignedHours"] = round(
        float(sum(float(task.actual_hours) for task in tasks)), 2
    )

    # 读取详情时顺带校准健康度：单项目计算开销小，避免列表长期停留在默认 GREEN
    from pms.report import service as report_service

    health_detail = await report_service.project_health_snapshot(session, project_id)
    data["health"] = health_detail["health"]
    data["healthDetail"] = health_detail
    # 详情读取会写回计划进度与健康度，统一提交
    await session.commit()
    return ok(data)


@router.put("/{project_id}", summary="编辑项目基础信息")
async def update_project(
    project_id: int,
    body: ProjectBasicIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:edit"))],
) -> object:
    """维护立项后仍需调整的基础信息：名称、简要说明、关联客户、所属部门、合同金额、计划周期、自动通知开关。

    计划日期未出现在请求体里表示「不修改」，显式传 null 表示清空。
    其它字段（编码、状态、项目经理、总监）仍走各自的专用接口。
    """
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    provided = body.model_fields_set
    updated = await service.update_project_basic(
        session,
        project_id,
        project_name=body.projectName,
        summary=body.summary,
        customer_id=body.customerId,
        requirement_ids=body.requirementIds,
        product_ids=body.productIds,
        dept_id=body.deptId,
        contract_amount=body.contractAmount,
        plan_hours=body.planHours,
        plan_start=body.planStart if "planStart" in provided else service.UNSET,
        plan_end=body.planEnd if "planEnd" in provided else service.UNSET,
        notify_enabled=body.notifyEnabled,
        operator_id=context.user_id,
        reason=body.reason,
    )
    await session.commit()
    names = await _user_names(session, {updated.pm_id})
    return ok(_project_out(updated, names.get(updated.pm_id, "")))


@router.put("/{project_id}/setup", summary="完善立项信息")
async def setup_project(
    project_id: int,
    body: ProjectSetupIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:edit"))],
) -> object:
    """审批中由 PMO 一次性完善基础信息、项目经理、成员与阶段排期。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    updated = await service.setup_project(
        session,
        project_id,
        project_name=body.projectName,
        summary=body.summary,
        customer_id=body.customerId,
        requirement_ids=body.requirementIds,
        product_ids=body.productIds,
        dept_id=body.deptId,
        contract_amount=body.contractAmount,
        plan_hours=body.planHours,
        plan_start=body.planStart,
        plan_end=body.planEnd,
        pm_id=body.pmId,
        director_ids=body.directorIds,
        members=[item.model_dump() for item in body.members],
        stages=[item.model_dump() for item in body.stages],
        operator_id=context.user_id,
    )
    await session.commit()
    return ok({"id": updated.id, "status": updated.status})


@router.post("/{project_id}/submit", summary="提交补审批")
async def submit(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:create"))],
) -> object:
    """提交补审批（仅先开工后补审批项目）：`IN_PROGRESS → APPROVING`。"""
    project = await service.submit_for_approval(session, project_id, context.user_id)
    await session.commit()
    return ok({"id": project.id, "status": project.status})


@router.post("/{project_id}/approve", summary="立项审批通过")
async def approve(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:approve"))],
) -> object:
    """审批通过：冻结初始基线并自动进入进行中（补审批则回到进行中）。"""
    project = await service.approve_project(session, project_id, context.user_id)
    await session.commit()
    return ok({"id": project.id, "status": project.status})


class RejectIn(BaseModel):
    """驳回入参。"""

    reason: str = ""


@router.post("/{project_id}/reject", summary="立项驳回")
async def reject(
    project_id: int,
    body: RejectIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:approve"))],
) -> object:
    """立项驳回：普通立项进入「已驳回」终态；补审批项目保持进行中并记录原因。"""
    project = await service.reject_project(session, project_id, context.user_id, body.reason)
    await session.commit()
    return ok({"id": project.id, "status": project.status})


@router.put("/{project_id}/status", summary="项目状态流转")
async def change_status(
    project_id: int,
    body: StatusIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:edit"))],
) -> object:
    """启动 / 挂起 / 完成 / 关闭 / 终止（状态机拦截非法流转）。

    「验收」已合并进完成流程：交付完成可直接关闭归档；ACCEPTED 仅为历史状态。
    `reason` 可留空：留空时按「项目状态：进行中 → 已完成」自动生成留痕原因；
    终止仍建议填写，会额外写入 `t_prj_project.terminate_reason` 供追溯。
    """
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    project = await service.change_status(
        session,
        project_id,
        body.target,
        context.user_id,
        reason=body.reason,
        suspend_reason=body.suspendReason,
        suspend_note=body.suspendNote,
    )
    await session.commit()
    return ok({"id": project.id, "status": project.status})


@router.get("/{project_id}/stages", summary="阶段列表")
async def stages(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:view"))],
) -> object:
    """阶段列表（含负责人、参与人、权重与进度）。

    出参附加 `canEditTasks`：当前用户能否维护该阶段下的任务
    （项目经理/PMO 全项目，其余角色仅自己负责的阶段），供前端控制入口。
    """
    project = await service.get_project(session, project_id)
    manager = await is_project_manager(session, context, project)
    task_perm = context.has_permission("project:task:manage")
    items = await service.list_stages(session, project_id)
    member_map = await service.list_stage_members(session, [item.id for item in items])
    user_ids = {item.owner_id for item in items} | {
        uid for ids in member_map.values() for uid in ids
    }
    names = await _user_names(session, user_ids)
    owner_ids = {item.owner_id for item in items if item.owner_id}
    disabled_owner_ids: set[int] = set()
    if owner_ids:
        rows = await session.execute(
            select(SysUser.id).where(
                SysUser.id.in_(owner_ids), SysUser.status != "ENABLED"
            )
        )
        disabled_owner_ids = {int(row[0]) for row in rows.all()}
    return ok(
        [
            {
                "id": item.id,
                "stageName": item.stage_name,
                "ownerId": item.owner_id,
                "ownerName": names.get(item.owner_id, ""),
                "ownerDisabled": item.owner_id in disabled_owner_ids,
                "memberIds": member_map.get(item.id, []),
                "memberNames": [names.get(uid, "") for uid in member_map.get(item.id, [])],
                "seq": item.seq,
                "weight": float(item.weight),
                "progress": round(service.stage_plan_progress(item), 1),
                "planStart": item.plan_start,
                "planEnd": item.plan_end,
                "actualStart": item.actual_start,
                "actualEnd": item.actual_end,
                "status": plan_stage_status(
                    status=item.status,
                    plan_start=item.plan_start,
                    project_status=project.status,
                ),
                # 超期天数：未完成且已过计划结束日时 > 0，前端标红提示
                "overdueDays": overdue_days(
                    status=item.status,
                    plan_end=item.plan_end,
                    project_status=project.status,
                ),
                "canEditTasks": manager
                or (task_perm and int(item.owner_id or 0) == context.user_id),
            }
            for item in items
        ]
    )


@router.post("/{project_id}/stages", summary="新增阶段")
async def create_stage(
    project_id: int,
    body: StageIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:stage:edit"))],
) -> object:
    """新增阶段（项目经理或 PMO）。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    stage = await service.create_stage(
        session,
        project_id,
        body.stageName,
        weight=body.weight,
        seq=body.seq,
        owner_id=body.ownerId,
        plan_start=body.planStart,
        plan_end=body.planEnd,
        operator_id=context.user_id,
        reason=body.reason,
        member_ids=body.memberIds or [],
    )
    # 新增阶段会改变阶段权重，立即按计划时间重算项目进度
    await service.recalc_progress(session, project_id)
    await session.commit()
    return ok({"id": stage.id})


@router.put("/{project_id}/stages/{stage_id}", summary="编辑阶段")
async def update_stage(
    project_id: int,
    stage_id: int,
    body: StageIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:stage:edit"))],
) -> object:
    """编辑阶段名称/权重/顺序/负责人/计划起止/参与人。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    stage = await service.update_stage(
        session,
        project_id,
        stage_id,
        stage_name=body.stageName,
        weight=body.weight,
        seq=body.seq,
        owner_id=body.ownerId,
        plan_start=body.planStart,
        plan_end=body.planEnd,
        operator_id=context.user_id,
        reason=body.reason,
        member_ids=body.memberIds,
    )
    await session.commit()
    return ok({"id": stage.id, "status": stage.status})


@router.delete("/{project_id}/stages/{stage_id}", summary="删除阶段")
async def delete_stage(
    project_id: int,
    stage_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:stage:edit"))],
    reason: Annotated[str, Query(max_length=500)] = "",
) -> object:
    """删除阶段；阶段下仍有任务时拒绝；`reason` 留空时自动生成（写入变更记录）。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    await service.delete_stage(
        session, project_id, stage_id, context.user_id, reason=reason
    )
    await session.commit()
    return ok(message="阶段已删除")


@router.put("/{project_id}/stages/{stage_id}/status", summary="推进阶段状态")
async def change_stage_status(
    project_id: int,
    stage_id: int,
    body: StageStatusIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:stage:edit"))],
) -> object:
    """阶段状态流转；完成前校验该节点交付文档（参数 `project.stage.docRequired`）。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    stage = await service.change_stage_status(
        session, project_id, stage_id, body.target, context.user_id, reason=body.reason
    )
    await session.commit()
    return ok({"id": stage.id, "status": stage.status})


@router.get("/{project_id}/tasks", summary="任务列表")
async def tasks(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:view"))],
) -> object:
    """WBS 任务列表（甘特数据源）。

    出参附加 `canEdit`：当前用户能否编辑/删除该任务（项目管理者或所属阶段交付负责人）。
    """
    project = await service.get_project(session, project_id)
    manager = await is_project_manager(session, context, project)
    task_perm = context.has_permission("project:task:manage")
    my_stage_ids = {
        item.id
        for item in await service.list_stages(session, project_id)
        if int(item.owner_id or 0) == context.user_id
    }
    items = await service.list_tasks(session, project_id)
    names = await _user_names(session, {item.owner_id for item in items})
    return ok(
        [
            {
                "id": item.id,
                "taskCode": item.task_code,
                "taskName": item.task_name,
                "stageId": item.stage_id,
                "parentId": item.parent_id,
                "ownerId": item.owner_id,
                "ownerName": names.get(item.owner_id, ""),
                "weight": float(item.weight),
                "progress": float(item.progress),
                "planHours": float(item.plan_hours),
                "actualHours": float(item.actual_hours),
                "planStart": item.plan_start,
                "planEnd": item.plan_end,
                "status": item.status,
                "priority": item.priority,
                "taskType": item.task_type,
                "canEdit": manager or (task_perm and item.stage_id in my_stage_ids),
            }
            for item in items
        ]
    )


@router.post("/{project_id}/tasks", summary="新增任务")
async def create_task(
    project_id: int,
    body: TaskIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[
        AuthContext,
        Depends(require_any_permission("project:task:manage", "project:edit")),
    ],
) -> object:
    """新增 WBS 任务。

    项目经理 / PMO 可给任意阶段建任务；阶段交付负责人（`project:task:manage`）
    只能在自己负责的阶段下建，未分配阶段仍只允许项目管理者建。
    """
    project = await service.get_project(session, project_id)
    await ensure_project_visible(session, context, project)
    await ensure_stage_task_manager(session, context, project, body.stageId)
    task = await service.create_task(
        session,
        project_id,
        body.taskName,
        stage_id=body.stageId,
        owner_id=body.ownerId,
        parent_id=body.parentId,
        weight=body.weight,
        plan_hours=body.planHours,
        plan_start=body.planStart,
        plan_end=body.planEnd,
        priority=body.priority,
        task_type=body.taskType,
    )
    await session.commit()
    return ok({"id": task.id})


@router.put("/{project_id}/tasks/{task_id}", summary="编辑任务")
async def update_task(
    project_id: int,
    task_id: int,
    body: TaskIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[
        AuthContext,
        Depends(require_any_permission("project:task:manage", "project:edit")),
    ],
) -> object:
    """编辑任务名称/阶段/负责人/权重/工时/计划起止/优先级。

    交付负责人只能改自己阶段下的任务；换阶段时目标阶段也必须在自己权限内。
    """
    project = await service.get_project(session, project_id)
    await ensure_project_visible(session, context, project)
    current = await service.get_task(session, project_id, task_id)
    await ensure_stage_task_manager(session, context, project, current.stage_id)
    if body.stageId and body.stageId != current.stage_id:
        await ensure_stage_task_manager(session, context, project, body.stageId)
    task = await service.update_task(
        session,
        project_id,
        task_id,
        task_name=body.taskName,
        stage_id=body.stageId,
        owner_id=body.ownerId,
        weight=body.weight,
        plan_hours=body.planHours,
        plan_start=body.planStart,
        plan_end=body.planEnd,
        priority=body.priority,
        # 空串表示不修改类型（编辑表单未传时不清空）
        task_type=body.taskType or None,
        operator_id=context.user_id,
    )
    await session.commit()
    return ok({"id": task.id})


@router.delete("/{project_id}/tasks/{task_id}", summary="删除任务")
async def delete_task(
    project_id: int,
    task_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[
        AuthContext,
        Depends(require_any_permission("project:task:manage", "project:edit")),
    ],
) -> object:
    """删除任务（软删）并重算项目进度；交付负责人仅限自己负责的阶段。"""
    project = await service.get_project(session, project_id)
    await ensure_project_visible(session, context, project)
    current = await service.get_task(session, project_id, task_id)
    await ensure_stage_task_manager(session, context, project, current.stage_id)
    await service.delete_task(session, project_id, task_id, context.user_id)
    await session.commit()
    return ok(message="任务已删除")


@router.put("/{project_id}/tasks/{task_id}/progress", summary="更新任务进度")
async def update_task_progress(
    project_id: int,
    task_id: int,
    body: ProgressIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[
        AuthContext,
        Depends(
            require_any_permission(
                "project:task:progress", "project:task:manage", "project:edit"
            )
        ),
    ],
) -> object:
    """更新任务进度并级联重算项目进度。

    执行人凭 `project:task:progress` 上报本人负责任务的进度；
    项目管理者与阶段交付负责人可改该范围内任意任务（服务层再次校验负责人身份）。
    """
    project = await service.get_project(session, project_id)
    await ensure_project_visible(session, context, project)
    current = await service.get_task(session, project_id, task_id)
    privileged = await can_manage_stage_tasks(
        session, context, project, current.stage_id
    )
    task = await service.update_task_progress(
        session,
        task_id,
        body.progress,
        context.user_id,
        privileged=privileged,
    )
    await session.commit()
    return ok({"id": task.id, "progress": float(task.progress)})


@router.get("/{project_id}/progress", summary="重算项目进度")
async def recalc(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:view"))],
) -> object:
    """按任务/阶段权重重算项目进度。"""
    value = await service.recalc_progress(session, project_id)
    await session.commit()
    return ok({"projectId": project_id, "progress": value})


@router.get("/{project_id}/issues", summary="项目问题统计")
async def project_issues(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("issue:view"))],
) -> object:
    """项目下的 Bug / 生产问题统计与列表（项目详情「问题」页签）。

    工时占比口径：问题工时 / 项目实际工时。问题工时依赖日志明细关联问题
    （`WlItem.issue_id`，下一步接入），当前按 0 返回，接上后自动生效。
    """
    from pms.issue import service as issue_service
    from pms.worklog import service as worklog_service

    project = await service.get_project(session, project_id)
    await ensure_project_visible(session, context, project)
    rows = await issue_service.list_issues(
        session, project_id=project_id, offset=0, limit=1000
    )
    names = await _user_names(session, {row.owner_id for row in rows})
    bug_total = sum(1 for row in rows if row.issue_type == "BUG")
    prod_total = len(rows) - bug_total
    bug_open = sum(
        1 for row in rows if row.issue_type == "BUG" and row.status != "CLOSED"
    )
    prod_open = sum(
        1 for row in rows if row.issue_type == "PROD" and row.status != "CLOSED"
    )
    by_severity: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for row in rows:
        by_severity[row.severity] = by_severity.get(row.severity, 0) + 1
        by_status[row.status] = by_status.get(row.status, 0) + 1

    project_hours = await worklog_service.project_actual_hours(session, project_id)
    issue_hours = 0.0
    return ok(
        {
            "bugTotal": bug_total,
            "prodTotal": prod_total,
            "openTotal": bug_open + prod_open,
            "bugOpen": bug_open,
            "prodOpen": prod_open,
            "projectHours": round(project_hours, 2),
            "issueHours": round(issue_hours, 2),
            "hoursRatio": (
                round(issue_hours / project_hours * 100, 1) if project_hours > 0 else 0.0
            ),
            "bySeverity": by_severity,
            "byStatus": by_status,
            "list": [
                {
                    "id": row.id,
                    "issueNo": row.issue_no,
                    "issueType": row.issue_type,
                    "title": row.title,
                    "status": row.status,
                    "resolution": row.resolution,
                    "rejectSource": row.reject_source,
                    "rejectReason": row.reject_reason,
                    "severity": row.severity,
                    "ownerName": names.get(int(row.owner_id), ""),
                    "foundDate": row.found_date,
                    "closeDate": row.close_date,
                }
                for row in rows
            ],
        }
    )


@router.get("/{project_id}/milestones", summary="里程碑列表")
async def milestones(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:view"))],
) -> object:
    """里程碑列表（含负责人姓名）。"""
    items = await service.list_milestones(session, project_id)
    names = await _user_names(session, {item.owner_id for item in items})
    return ok(
        [
            {
                "id": item.id,
                "milestoneName": item.milestone_name,
                "planDate": item.plan_date,
                "actualDate": item.actual_date,
                "status": item.status,
                "delayDays": item.delay_days,
                "ownerId": item.owner_id,
                "ownerName": names.get(item.owner_id, ""),
            }
            for item in items
        ]
    )


@router.post("/{project_id}/milestones", summary="新增里程碑")
async def create_milestone(
    project_id: int,
    body: MilestoneIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:stage:edit"))],
) -> object:
    """新增里程碑（项目经理或 PMO）。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    milestone = await service.create_milestone(
        session,
        project_id,
        body.milestoneName,
        body.planDate,
        owner_id=body.ownerId,
        operator_id=context.user_id,
        reason=body.reason,
    )
    await session.commit()
    return ok({"id": milestone.id})


@router.put("/{project_id}/milestones/{milestone_id}", summary="编辑里程碑")
async def update_milestone(
    project_id: int,
    milestone_id: int,
    body: MilestoneUpdateIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:stage:edit"))],
) -> object:
    """编辑里程碑名称/计划日期/负责人。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    milestone = await service.update_milestone(
        session,
        project_id,
        milestone_id,
        milestone_name=body.milestoneName,
        plan_date=body.planDate,
        owner_id=body.ownerId,
        operator_id=context.user_id,
        reason=body.reason,
    )
    await session.commit()
    return ok({"id": milestone.id, "status": milestone.status})


@router.delete("/{project_id}/milestones/{milestone_id}", summary="删除里程碑")
async def delete_milestone(
    project_id: int,
    milestone_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:stage:edit"))],
    reason: Annotated[str, Query(max_length=500)] = "",
) -> object:
    """删除里程碑（软删）；`reason` 必填（写入变更记录）。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    await service.delete_milestone(
        session, project_id, milestone_id, context.user_id, reason=reason
    )
    await session.commit()
    return ok(message="里程碑已删除")


@router.put("/{project_id}/milestones/{milestone_id}/status", summary="里程碑状态")
async def change_milestone_status(
    project_id: int,
    milestone_id: int,
    body: MilestoneStatusIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:stage:edit"))],
) -> object:
    """登记里程碑达成/延期/取消。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    milestone = await service.change_milestone_status(
        session, project_id, milestone_id, body.target, context.user_id, reason=body.reason
    )
    await session.commit()
    return ok({"id": milestone.id, "status": milestone.status})


@router.get("/{project_id}/members", summary="项目成员")
async def members(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:view"))],
) -> object:
    """项目成员列表（含姓名与账号，便于前端直接展示）。"""
    from pms.org.models import SysUser

    items = await service.list_members(session, project_id)
    names: dict[int, tuple[str, str, str]] = {}
    user_ids = [item.user_id for item in items if item.user_id]
    if user_ids:
        rows = await session.execute(
            select(
                SysUser.id, SysUser.real_name, SysUser.username, SysUser.status
            ).where(SysUser.id.in_(user_ids))
        )
        names = {row[0]: (row[1], row[2], row[3]) for row in rows.all()}
    return ok(
        [
            {
                "id": item.id,
                "userId": item.user_id,
                "deptId": item.dept_id,
                "roleInProject": item.role_in_project,
                # 一人多角色：数组形式，前端按多个标签展示
                "roleInProjects": service.split_member_roles(item.role_in_project),
                "allocation": float(item.allocation),
                "joinDate": item.join_date,
                # 账号可能已被删除（历史数据），不要把雪花 ID 当姓名展示
                "realName": names.get(item.user_id, ("", "", ""))[0] or "账号已删除",
                "username": names.get(item.user_id, ("", "", ""))[1],
                "userMissing": item.user_id not in names,
                # 迁移保留的停用账号：前端标注「已停用」，避免误以为是当前在职人员
                "userDisabled": names.get(item.user_id, ("", "", ""))[2] == "DISABLED",
            }
            for item in items
        ]
    )


@router.post("/{project_id}/members", summary="添加成员")
async def add_member(
    project_id: int,
    body: MemberIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:edit"))],
) -> object:
    """添加项目成员（重复加入报冲突）；仅项目经理/PMO 可操作。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    member = await service.add_member(
        session,
        project_id,
        body.userId,
        body.deptId,
        role_in_project=service.join_member_roles(
            body.roleInProjects if body.roleInProjects is not None else body.roleInProject
        )
        or "MEMBER",
        allocation=body.allocation,
        operator_id=context.user_id,
    )
    await session.commit()
    return ok({"id": member.id})


class MemberRoleIn(BaseModel):
    """成员组内角色入参（多选，兼容旧版单值字段 `roleInProject`）。"""

    roleInProject: str | None = Field(default=None, max_length=64)
    roleInProjects: list[str] | None = None
    reason: str = Field(default="", max_length=500)

    def resolved_roles(self) -> list[str]:
        """优先取多选数组，其次回落旧的单值字段。"""
        if self.roleInProjects is not None:
            return [str(item) for item in self.roleInProjects]
        return [self.roleInProject] if self.roleInProject else []


@router.put("/{project_id}/members/{member_id}", summary="修改成员组内角色")
async def update_member(
    project_id: int,
    member_id: int,
    body: MemberRoleIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:edit"))],
) -> object:
    """调整成员组内角色（项目经理需走「变更项目经理」）。

    `reason` 可不传：角色微调频率高，后端会自动生成「开发 → 测试」形式的留痕原因。
    仅项目经理/PMO 可操作。
    """
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    member = await service.update_member_role(
        session,
        project_id,
        member_id,
        body.resolved_roles(),
        context.user_id,
        reason=body.reason,
    )
    await session.commit()
    return ok(
        {
            "id": member.id,
            "roleInProject": member.role_in_project,
            "roleInProjects": service.split_member_roles(member.role_in_project),
        }
    )


@router.put("/{project_id}/pm", summary="变更项目负责人")
async def change_pm(
    project_id: int,
    body: PmIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(load_permissions)],
) -> object:
    """变更负责人（含「认领为自己的项目」）。

    权限口径：`project:edit` 可改任意项目负责人；当前负责人可转交他人；
    负责人为空时项目成员也可认领（认领给自己）。
    """
    project = await service.get_project(session, project_id)
    can_edit = context.has_permission("project:edit")
    is_owner = project.pm_id == context.user_id
    is_member = await service.is_member(session, project_id, context.user_id)
    if not (can_edit or is_owner or (project.pm_id == 0 and is_member)):
        raise ForbiddenError("仅项目维护者、当前负责人或项目成员（认领）可变更负责人")
    if not (can_edit or is_owner) and body.pmId != context.user_id:
        raise ForbiddenError("成员仅可将项目认领给自己")
    updated = await service.change_project_pm(
        session, project_id, body.pmId, operator_id=context.user_id, reason=body.reason
    )
    await session.commit()
    return ok({"id": updated.id, "pmId": updated.pm_id})


@router.delete("/{project_id}/members/{member_id}", summary="移出成员")
async def delete_member(
    project_id: int,
    member_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:edit"))],
) -> object:
    """移出项目成员；项目负责人需先变更负责人。仅项目经理/PMO 可操作。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    await service.remove_member(session, project_id, member_id, context.user_id)
    await session.commit()
    return ok(message="成员已移出")


@router.get("/{project_id}/directors", summary="项目总监列表")
async def list_directors(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:view"))],
) -> object:
    """项目总监（可多人，变更审批会签）。"""
    project = await service.get_project(session, project_id)
    await ensure_project_visible(session, context, project)
    items = await service.list_directors(session, project_id)
    names: dict[int, tuple[str, str, str]] = {}
    user_ids = [item.user_id for item in items if item.user_id]
    if user_ids:
        rows = await session.execute(
            select(
                SysUser.id, SysUser.real_name, SysUser.username, SysUser.status
            ).where(SysUser.id.in_(user_ids))
        )
        names = {row[0]: (row[1], row[2], row[3]) for row in rows.all()}
    return ok(
        [
            {
                "userId": item.user_id,
                "realName": names.get(item.user_id, ("", "", ""))[0] or "账号已删除",
                "username": names.get(item.user_id, ("", "", ""))[1],
                "userDisabled": names.get(item.user_id, ("", "", ""))[2] == "DISABLED",
            }
            for item in items
        ]
    )


@router.put("/{project_id}/directors", summary="设置项目总监")
async def set_directors(
    project_id: int,
    body: DirectorsIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:edit"))],
) -> object:
    """整体设置项目总监（覆盖式）：可多人，审批时会签；被指派者自动入组。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    items = await service.set_directors(
        session, project_id, body.userIds, operator_id=context.user_id
    )
    await session.commit()
    return ok([{"userId": item.user_id} for item in items])


@router.get("/{project_id}/attachments", summary="项目文档列表")
async def list_attachments(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:view"))],
    bizType: Annotated[str, Query()] = "",
    bizId: Annotated[int, Query()] = 0,
) -> object:
    """项目/节点文档列表（按 `bizType` 过滤：PROJECT / STAGE / MILESTONE / TASK / ISSUE）。

    问题附件额外带上问题编号与类型，文档页签里才能区分「Bug 附件」和「生产问题附件」。
    """
    from pms.file import service as file_service

    project = await service.get_project(session, project_id)
    await ensure_project_visible(session, context, project)
    rows = await file_service.list_attachments(
        session, project_id, biz_type=bizType, biz_id=bizId
    )
    issue_ids = {
        int(row["bizId"])
        for row in rows
        if str(row.get("bizType") or "").upper() == "ISSUE" and int(row.get("bizId") or 0)
    }
    if issue_ids:
        from pms.issue.models import IssIssue

        pairs = await session.execute(
            select(IssIssue.id, IssIssue.issue_no, IssIssue.issue_type).where(
                IssIssue.id.in_(issue_ids), IssIssue.deleted == 0
            )
        )
        issues = {int(item[0]): (str(item[1] or ""), str(item[2] or "")) for item in pairs.all()}
        for row in rows:
            if str(row.get("bizType") or "").upper() != "ISSUE":
                continue
            issue_no, issue_type = issues.get(int(row.get("bizId") or 0), ("", ""))
            row["issueNo"] = issue_no
            row["issueType"] = issue_type
    return ok(rows)


# ------------------------------ 风险 / 问题 ------------------------------


class RiskIn(BaseModel):
    """风险或问题入参。"""

    riskType: str = "RISK"
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    level: str = "MEDIUM"
    probability: float = 0
    impact: str = ""
    strategy: str = ""
    ownerId: int = 0
    dueDate: str | None = None


class RiskUpdateIn(BaseModel):
    """编辑风险（全部可选）。"""

    riskType: str | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    level: str | None = None
    probability: float | None = None
    impact: str | None = None
    strategy: str | None = None
    ownerId: int | None = None
    dueDate: str | None = None


class RiskStatusIn(BaseModel):
    """风险状态流转（OPEN / CLOSED）。"""

    status: str


def _risk_out(risk: object, names: dict[int, str] | None = None) -> dict[str, object]:
    """风险出参。"""
    from pms.project.models import PrjRisk

    assert isinstance(risk, PrjRisk)
    owner = (names or {}).get(risk.owner_id, "")
    return {
        "id": risk.id,
        "riskType": risk.risk_type,
        "title": risk.title,
        "description": risk.description,
        "level": risk.level,
        "probability": float(risk.probability),
        "impact": risk.impact,
        "strategy": risk.strategy,
        "ownerId": risk.owner_id,
        "ownerName": owner,
        "dueDate": risk.due_date,
        "closeTime": risk.close_time,
        "status": risk.status,
        # 来源：MANUAL 人工 / WORKLOG 日志 / ALERT 预警转正（前端展示 + 筛选）
        "source": risk.source,
        "sourceKey": risk.source_key,
        "createTime": risk.create_time,
    }


async def _refresh_health(session: AsyncSession, project_id: int) -> None:
    """风险变化会影响健康度（高风险判红、未关闭问题计数），随手校准一次。"""
    from pms.report import service as report_service

    await report_service.refresh_project_health(session, project_id)


@router.get("/{project_id}/activities", summary="近期动态")
async def list_activities(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:view"))],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> object:
    """项目近期动态：最近的变更与风险 / 问题，按最后更新时间倒序。"""
    project = await service.get_project(session, project_id)
    await ensure_project_visible(session, context, project)
    return ok(
        await service.list_recent_activities(
            session,
            project_id,
            limit=limit,
            include_issues=context.has_permission("issue:view"),
        )
    )


@router.get("/{project_id}/risks", summary="风险与问题列表")
async def list_risks(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:view"))],
    riskType: Annotated[str, Query()] = "",
    status: Annotated[str, Query()] = "",
) -> object:
    """项目风险 / 问题列表（可按类型与状态过滤）。"""
    project = await service.get_project(session, project_id)
    await ensure_project_visible(session, context, project)
    risks = await service.list_risks(
        session, project_id, risk_type=riskType.upper(), status=status.upper()
    )
    owner_ids = {risk.owner_id for risk in risks if risk.owner_id}
    names: dict[int, str] = {}
    if owner_ids:
        rows = await session.execute(
            select(SysUser.id, SysUser.real_name).where(SysUser.id.in_(owner_ids))
        )
        names = {row[0]: row[1] for row in rows.all()}
    return ok([_risk_out(risk, names) for risk in risks])


@router.post("/{project_id}/risks", summary="登记风险/问题")
async def create_risk(
    project_id: int,
    body: RiskIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:edit"))],
) -> object:
    """登记风险或问题（项目经理 / PMO / 管理员）。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    risk = await service.create_risk(
        session,
        project_id,
        context.user_id,
        risk_type=body.riskType,
        title=body.title,
        description=body.description,
        level=body.level,
        probability=body.probability,
        impact=body.impact,
        strategy=body.strategy,
        owner_id=body.ownerId,
        due_date=body.dueDate,
    )
    await _refresh_health(session, project_id)
    await session.commit()
    return ok({"id": risk.id})


@router.put("/{project_id}/risks/{risk_id}", summary="编辑风险/问题")
async def update_risk(
    project_id: int,
    risk_id: int,
    body: RiskUpdateIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:edit"))],
) -> object:
    """编辑风险条目的标题/等级/概率/影响/应对/责任人/截止日。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    risk = await service.update_risk(
        session,
        project_id,
        risk_id,
        context.user_id,
        risk_type=body.riskType,
        title=body.title,
        description=body.description,
        level=body.level,
        probability=body.probability,
        impact=body.impact,
        strategy=body.strategy,
        owner_id=body.ownerId,
        due_date=body.dueDate,
    )
    await _refresh_health(session, project_id)
    await session.commit()
    return ok({"id": risk.id})


@router.put("/{project_id}/risks/{risk_id}/status", summary="风险状态")
async def change_risk_status(
    project_id: int,
    risk_id: int,
    body: RiskStatusIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:edit"))],
) -> object:
    """关闭或重新打开风险 / 问题。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    risk = await service.change_risk_status(
        session, project_id, risk_id, body.status, context.user_id
    )
    await _refresh_health(session, project_id)
    await session.commit()
    return ok({"id": risk.id, "status": risk.status})


@router.delete("/{project_id}/risks/{risk_id}", summary="删除风险/问题")
async def delete_risk(
    project_id: int,
    risk_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:edit"))],
) -> object:
    """删除风险条目（软删）。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    await service.delete_risk(session, project_id, risk_id, context.user_id)
    await _refresh_health(session, project_id)
    await session.commit()
    return ok(message="已删除")


# ------------------------------ 风险预警 ------------------------------


class AlertKeyIn(BaseModel):
    """预警转正 / 忽略的入参：只传 key，内容以服务端实时计算为准。"""

    key: str = Field(min_length=1, max_length=128)


class AlertIgnoreIn(AlertKeyIn):
    """忽略预警：默认 7 天内不再提示。"""

    days: int = 7


class AlertIgnoreAllIn(BaseModel):
    """一键忽略多条预警：传当前页面展示的预警 key 列表，默认忽略 7 天。"""

    keys: list[str] = Field(min_length=1)
    days: int = 7


def _alert_out(item: object) -> dict[str, object]:
    """预警出参（不落库，转正后才写风险台账）。"""
    assert isinstance(item, alert_service.Alert)
    return {
        "key": item.key,
        "source": item.source,
        "sourceLabel": alert_service.SOURCE_LABEL.get(item.source, item.source),
        "riskType": item.risk_type,
        "level": item.level,
        "title": item.title,
        "evidence": item.evidence,
        "ownerId": item.owner_id,
        "dueDate": item.due_date,
    }


@router.get("/{project_id}/alerts", summary="项目风险预警")
async def project_alerts(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:view"))],
) -> object:
    """待处理预警：进度延期、里程碑逾期、日志问题（只读，转正后才进风险台账）。"""
    project = await service.get_project(session, project_id)
    await ensure_project_visible(session, context, project)
    items = await alert_service.list_alerts(session, project_id)
    return ok({"list": [_alert_out(item) for item in items], "count": len(items)})


@router.post("/{project_id}/alerts/convert", summary="预警转为风险")
async def convert_alert(
    project_id: int,
    body: AlertKeyIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:edit"))],
) -> object:
    """把一条预警转成正式风险（幂等：同一个 key 只会落一条）。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    existing = await service.find_risk_by_source_key(session, project_id, body.key)
    if existing is not None:
        return ok({"id": existing.id})
    alert = await alert_service.find_alert(session, project_id, body.key)
    if alert is None:
        raise BizRuleError("该预警已处理或已不成立，请刷新后重试")
    risk = await service.create_risk(
        session,
        project_id,
        context.user_id,
        risk_type=alert.risk_type,
        title=alert.title,
        description=alert.evidence,
        level=alert.level,
        owner_id=alert.owner_id,
        due_date=alert.due_date,
        source="ALERT",
        source_key=alert.key,
    )
    await _refresh_health(session, project_id)
    await session.commit()
    return ok({"id": risk.id})


@router.post("/{project_id}/alerts/ignore", summary="忽略预警")
async def ignore_alert(
    project_id: int,
    body: AlertIgnoreIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_project_permission("project:edit"))],
) -> object:
    """忽略某个预警一段时间（默认 7 天），内部记录到 `t_prj_alert_mute`。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    until = await alert_service.mute_alert(
        session, project_id, body.key, body.days, context.user_id
    )
    await session.commit()
    return ok({"mutedUntil": until})


@router.post("/{project_id}/alerts/ignore-all", summary="一键忽略预警")
async def ignore_all_alerts(
    project_id: int,
    body: AlertIgnoreAllIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[
        AuthContext, Depends(require_project_permission("project:edit"))
    ],
) -> object:
    """忽略多条待处理预警一段时间（默认 7 天）；已不存在的 key 自动跳过。"""
    project = await service.get_project(session, project_id)
    await ensure_project_manager(session, context, project)
    keys = {str(key) for key in body.keys if str(key).strip()}
    current = await alert_service.list_alerts(session, project_id)
    targets = [item for item in current if item.key in keys]
    until = ""
    for item in targets:
        until = await alert_service.mute_alert(
            session, project_id, item.key, body.days, context.user_id
        )
    await session.commit()
    return ok({"count": len(targets), "mutedUntil": until})


# ------------------------------ 基线 ------------------------------

BASELINE_TYPE_LABEL: dict[str, str] = {
    "SCOPE": "范围基线",
    "SCHEDULE": "进度基线",
    "COST": "成本基线",
    "CHANGE": "变更基线",
}


def _baseline_out(baseline: object, names: dict[int, str] | None = None) -> dict[str, object]:
    """基线出参（列表不含内容，详情才带 content）。"""
    from pms.project.models import PrjBaseline

    assert isinstance(baseline, PrjBaseline)
    return {
        "id": baseline.id,
        "baselineType": baseline.baseline_type,
        "baselineTypeLabel": BASELINE_TYPE_LABEL.get(baseline.baseline_type, ""),
        "baselineName": baseline.baseline_name,
        "version": baseline.version,
        "frozenBy": baseline.frozen_by,
        "frozenByName": (names or {}).get(baseline.frozen_by, ""),
        "frozenTime": baseline.frozen_time,
        "changeId": baseline.change_id,
        "status": baseline.status,
    }


@router.get("/{project_id}/baselines", summary="基线列表")
async def list_baselines(
    project_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:view"))],
) -> object:
    """项目基线列表：立项基线 + 每次变更通过后冻结的基线。"""
    project = await service.get_project(session, project_id)
    await ensure_project_visible(session, context, project)
    baselines = await service.list_baselines(session, project_id)
    user_ids = {item.frozen_by for item in baselines if item.frozen_by}
    names: dict[int, str] = {}
    if user_ids:
        rows = await session.execute(
            select(SysUser.id, SysUser.real_name).where(SysUser.id.in_(user_ids))
        )
        names = {row[0]: row[1] for row in rows.all()}
    return ok([_baseline_out(item, names) for item in baselines])


@router.get("/{project_id}/baselines/{baseline_id}", summary="基线详情")
async def baseline_detail(
    project_id: int,
    baseline_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("project:view"))],
) -> object:
    """基线详情：含冻结时的阶段/任务/进度快照（JSON）。"""
    project = await service.get_project(session, project_id)
    await ensure_project_visible(session, context, project)
    baseline = await service.get_baseline(session, project_id, baseline_id)
    names: dict[int, str] = {}
    if baseline.frozen_by:
        rows = await session.execute(
            select(SysUser.real_name).where(SysUser.id == baseline.frozen_by)
        )
        names[baseline.frozen_by] = rows.scalar_one_or_none() or ""
    data = _baseline_out(baseline, names)
    data["content"] = baseline.content_json
    return ok(data)
