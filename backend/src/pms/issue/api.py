"""问题跟踪接口：Bug 列表与生产问题列表共用一套接口。"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from pms.common.exceptions import DataForbiddenError, NotFoundError
from pms.common.logging import get_logger
from pms.common.response import ok, paged
from pms.core.context import AuthContext
from pms.core.deps import Pagination, get_pagination, get_session, require_permissions
from pms.file import service as file_service
from pms.issue import service
from pms.issue.models import IssIssue
from pms.issue.state import (
    ISSUE_RESOLUTIONS,
    ISSUE_STATUSES,
    ISSUE_TYPES,
    PRIORITIES,
    SEVERITIES,
)
from pms.notice import mail as mail_service
from pms.org.models import SysUser
from pms.project import service as project_service
from pms.project.models import PrjProject

router = APIRouter(prefix="/api/v1/issues", tags=["问题跟踪"])

logger = get_logger(__name__)

#: 严重程度 / 优先级中文，用于邮件正文
_SEVERITY_TEXT = {"LOW": "低", "MEDIUM": "中", "HIGH": "高", "URGENT": "紧急"}
_PRIORITY_TEXT = {"LOW": "低", "MEDIUM": "中", "HIGH": "高"}


class IssueIn(BaseModel):
    """新建问题入参。

    `projectId` / `productId` 至少一个：项目未结束时挂项目（产品可选），
    项目已结束或没有项目时挂产品。
    """

    issueType: str = "BUG"
    projectId: int = 0
    productId: int = 0
    productVersion: str = Field(default="", max_length=64)
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    severity: str = "MEDIUM"
    priority: str = "MEDIUM"
    ownerId: int = 0
    foundDate: str | None = None
    remark: str = ""
    #: 是否可驳回：勾选后验证方可打回返工；默认不勾选
    rejectable: bool = False
    #: 登记后是否邮件通知负责人（未指派负责人时无效）
    notifyOwner: bool = True


class IssueUpdateIn(BaseModel):
    """编辑问题入参（字段为空表示不修改）。"""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    severity: str | None = None
    priority: str | None = None
    ownerId: int | None = None
    foundDate: str | None = None
    expectFinishDate: str | None = None
    remark: str | None = None
    projectId: int | None = None
    productId: int | None = None
    productVersion: str | None = Field(default=None, max_length=64)
    rejectable: bool | None = None


class StatusIn(BaseModel):
    """状态流转入参：关闭时必须带 `resolution`（关闭结论）。"""

    status: str
    resolution: str = ""


class RejectIn(BaseModel):
    """驳回入参：`source` 必须是该问题类型允许的驳回来源。"""

    source: str
    reason: str = Field(min_length=1, max_length=500)


class IssueCommentIn(BaseModel):
    """发表评论入参：纯文本、保留换行；不会修改问题描述。"""

    content: str = Field(min_length=1, max_length=2000)


async def _project_names(
    session: AsyncSession, project_ids: set[int]
) -> dict[int, str]:
    """批量取项目名称。"""
    ids = {int(item) for item in project_ids if item}
    if not ids:
        return {}
    result = await session.execute(
        select(PrjProject.id, PrjProject.project_name).where(PrjProject.id.in_(ids))
    )
    return {int(project_id): str(name) for project_id, name in result.all()}


async def _product_names(
    session: AsyncSession, product_ids: set[int]
) -> dict[int, str]:
    """批量取产品名称（生产问题按产品归集时展示）。"""
    from pms.crm.models import CrmProduct

    ids = {int(item) for item in product_ids if item}
    if not ids:
        return {}
    result = await session.execute(
        select(CrmProduct.id, CrmProduct.product_name).where(CrmProduct.id.in_(ids))
    )
    return {int(product_id): str(name) for product_id, name in result.all()}


async def _user_names(session: AsyncSession, user_ids: set[int]) -> dict[int, str]:
    """批量取人员显示名（真实姓名优先）。"""
    ids = {int(item) for item in user_ids if item}
    if not ids:
        return {}
    result = await session.execute(
        select(SysUser.id, SysUser.username, SysUser.real_name).where(
            SysUser.id.in_(ids)
        )
    )
    return {
        int(user_id): str(real_name or username)
        for user_id, username, real_name in result.all()
    }


async def _notify_owner(
    session: AsyncSession, issue: IssIssue, operator_id: int
) -> int:
    """登记问题后邮件通知负责人（仅入队，失败不影响主流程）。

    未指派负责人时不发信；SMTP 未配置或模板停用时 `notify_event` 返回 0。
    """
    owner_id = int(issue.owner_id or 0)
    if not owner_id:
        return 0
    try:
        projects = await _project_names(session, {int(issue.project_id or 0)})
        products = await _product_names(session, {int(issue.product_id or 0)})
        is_prod = issue.issue_type == "PROD"
        return await mail_service.notify_event(
            session,
            "ISSUE_REPORTED",
            biz_type="ISSUE",
            biz_id=issue.id,
            operator_id=operator_id,
            user_ids={owner_id},
            context={
                "issue": {
                    "no": issue.issue_no,
                    "title": issue.title,
                    "type": "生产问题" if is_prod else "Bug",
                    "severity": _SEVERITY_TEXT.get(issue.severity, issue.severity),
                    "priority": _PRIORITY_TEXT.get(issue.priority, issue.priority),
                    "projectName": projects.get(int(issue.project_id or 0), ""),
                    "productName": products.get(int(issue.product_id or 0), ""),
                    "foundDate": str(issue.found_date or ""),
                },
                "operator": {"name": await mail_service.user_name(session, operator_id)},
                "time": date.today().isoformat(),
                "link": (
                    f"/prod-issues/{issue.id}" if is_prod else f"/bugs/{issue.id}"
                ),
            },
        )
    except Exception:  # 邮件失败不影响问题登记
        logger.exception("问题邮件通知入队失败：%s", issue.id)
        return 0


def _out(
    issue: IssIssue,
    project_name: str,
    owner_name: str,
    reporter_name: str,
    product_name: str = "",
    reject_by_name: str = "",
    can_delete: bool = False,
) -> dict[str, object]:
    """问题出参。"""
    return {
        "id": issue.id,
        "issueNo": issue.issue_no,
        "issueType": issue.issue_type,
        "projectId": issue.project_id,
        "projectName": project_name,
        "productId": issue.product_id,
        "productName": product_name,
        "productVersion": issue.product_version or "",
        "title": issue.title,
        "description": issue.description,
        "severity": issue.severity,
        "priority": issue.priority,
        "status": issue.status,
        "resolution": issue.resolution,
        "ownerId": issue.owner_id,
        "ownerName": owner_name,
        "reporterId": issue.reporter_id,
        "reporterName": reporter_name,
        "foundDate": service._date_text(issue.found_date),
        "expectFinishDate": service._date_text(issue.expect_finish_date),
        "closeDate": service._date_text(issue.close_date),
        "resolvedBy": issue.resolved_by,
        "resolvedAt": service._date_text(issue.resolved_at),
        #: 驳回：来源 / 原因 / 人 / 时间 / 累计次数；退回待处理时有效
        "rejectSource": issue.reject_source,
        "rejectReason": issue.reject_reason,
        "rejectBy": issue.reject_by,
        "rejectByName": reject_by_name,
        "rejectAt": service._date_text(issue.reject_at),
        "rejectCount": int(issue.reject_count or 0),
        #: 是否可驳回：只有勾选的问题才允许验证方驳回
        "rejectable": bool(issue.rejectable),
        "remark": issue.remark,
        #: 累计工时：工作日志确认后按 issue_id 汇总回写
        "actualHours": float(issue.actual_hours or 0),
        #: 当前用户能否删除：问题管理员任意可删；提报人仅提交窗口内可删
        "canDelete": can_delete,
        "createTime": issue.create_time,
    }


@router.get("", summary="问题列表")
async def list_issues(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("issue:view"))],
    pagination: Annotated[Pagination, Depends(get_pagination)],
    issueType: Annotated[str, Query()] = "",
    projectId: Annotated[int, Query()] = 0,
    productId: Annotated[int, Query()] = 0,
    status: Annotated[str, Query()] = "",
    resolution: Annotated[str, Query()] = "",
    severity: Annotated[str, Query()] = "",
    keyword: Annotated[str, Query()] = "",
    ownerId: Annotated[int, Query()] = 0,
    reporterId: Annotated[int, Query()] = 0,
    resolvedById: Annotated[int, Query()] = 0,
    rejected: Annotated[bool, Query()] = False,
    rejectSource: Annotated[str, Query()] = "",
    overdue: Annotated[bool, Query()] = False,
    expectUnset: Annotated[bool, Query()] = False,
    sort: Annotated[
        str, Query(pattern="^(default|overdue|due|updated)$")
    ] = "default",
) -> object:
    """分页查询问题；`issueType` 区分 Bug（BUG）与生产问题（PROD）。

    `rejected=true` 只看被驳回待返工的（状态仍在待处理，带驳回来源）；
    `rejectSource` 再按驳回方收窄（TEST / BROKER / OPS）。
    `overdue=true` 只看未关闭且已过预计完成日的问题；
    `expectUnset=true` 只看未关闭且未填写预计完成时间的问题。
    `sort` 选择列表排序：`default` 默认（未关闭优先、最新创建）、
    `overdue` 逾期优先、`due` 预计完成时间升序、`updated` 最近更新。
    """
    filters = {
        "issue_type": issueType,
        "project_id": projectId,
        "product_id": productId,
        "status": status,
        "resolution": resolution,
        "severity": severity,
        "keyword": keyword,
        "owner_id": ownerId,
        "reporter_id": reporterId,
        "resolved_by": resolvedById,
        "rejected": rejected,
        "reject_source": rejectSource,
        "overdue": overdue,
        "expect_unset": expectUnset,
    }
    rows = await service.list_issues(
        session,
        **filters,
        sort=sort,
        offset=(pagination.page_num - 1) * pagination.page_size,
        limit=pagination.page_size,
    )
    total = await service.count_issues(session, **filters)
    projects = await _project_names(session, {row.project_id for row in rows})
    products = await _product_names(session, {row.product_id for row in rows})
    names = await _user_names(
        session,
        {row.owner_id for row in rows}
        | {row.reporter_id for row in rows}
        | {row.reject_by for row in rows},
    )
    delete_flags = await service.can_delete_flags(
        session,
        rows,
        context,
        can_manage=context.has_permission("issue:manage"),
    )
    return paged(
        [
            _out(
                row,
                projects.get(int(row.project_id), ""),
                names.get(int(row.owner_id), ""),
                names.get(int(row.reporter_id), ""),
                products.get(int(row.product_id), ""),
                names.get(int(row.reject_by), ""),
                can_delete=delete_flags.get(int(row.id), False),
            )
            for row in rows
        ],
        total,
        pagination.page_num,
        pagination.page_size,
    )


@router.get("/options", summary="问题页面选项")
async def issue_options(
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("issue:view"))],
) -> object:
    """新建/筛选用的项目、人员与枚举选项。"""
    rows = (
        await session.execute(
            select(
                PrjProject.id,
                PrjProject.project_code,
                PrjProject.project_name,
                PrjProject.status,
            )
            .where(PrjProject.deleted == 0)
            .order_by(PrjProject.id.desc())
            .limit(500)
        )
    ).all()
    users = (
        await session.execute(
            select(SysUser.id, SysUser.username, SysUser.real_name)
            .where(SysUser.deleted == 0, SysUser.status == "ENABLED")
            .order_by(SysUser.id)
            .limit(500)
        )
    ).all()
    from pms.crm.models import CrmProduct

    # 产品在这里直接下发，生产问题页无需 CRM 的产品权限也能选（只读名称）
    products = (
        await session.execute(
            select(CrmProduct.id, CrmProduct.product_code, CrmProduct.product_name)
            .where(CrmProduct.deleted == 0)
            .order_by(CrmProduct.status, CrmProduct.product_name)
            .limit(500)
        )
    ).all()
    return ok(
        {
            "projects": [
                {
                    "id": int(project_id),
                    "projectCode": str(code or ""),
                    "projectName": str(name or ""),
                    # 前端据此提示「项目已结束，请关联产品」
                    "status": str(status or ""),
                }
                for project_id, code, name, status in rows
            ],
            "products": [
                {
                    "id": int(product_id),
                    "productCode": str(code or ""),
                    "productName": str(name or ""),
                }
                for product_id, code, name in products
            ],
            "users": [
                {
                    "id": int(user_id),
                    "name": str(real_name or username),
                }
                for user_id, username, real_name in users
            ],
            "types": list(ISSUE_TYPES),
            "statuses": list(ISSUE_STATUSES),
            "resolutions": list(ISSUE_RESOLUTIONS),
            "severities": list(SEVERITIES),
            "priorities": list(PRIORITIES),
            "canManage": context.has_permission("issue:manage"),
        }
    )


@router.post("", summary="登记问题")
async def create_issue(
    body: IssueIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("issue:view"))],
) -> object:
    """登记一条问题：有查看权限即可提交（所有人可提）。

    `notifyOwner` 为真且已指派负责人时，额外给负责人生成一封邮件（与登记同事务入队）。
    """
    issue = await service.create_issue(
        session,
        context,
        issue_type=body.issueType,
        project_id=body.projectId,
        product_id=body.productId,
        product_version=body.productVersion,
        title=body.title,
        description=body.description,
        severity=body.severity,
        priority=body.priority,
        owner_id=body.ownerId,
        found_date=body.foundDate,
        remark=body.remark,
        rejectable=body.rejectable,
    )
    mail_count = await _notify_owner(session, issue, context.user_id) if body.notifyOwner else 0
    await session.commit()
    return ok({"id": issue.id, "issueNo": issue.issue_no, "mailCount": mail_count})


@router.get("/{issue_id}", summary="问题详情")
async def issue_detail(
    issue_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("issue:view"))],
) -> object:
    """问题详情：基础信息 + 历史记录 + 附件。"""
    issue = await service.get_issue(session, issue_id)
    projects = await _project_names(session, {issue.project_id})
    products = await _product_names(session, {issue.product_id})
    names = await _user_names(
        session, {issue.owner_id, issue.reporter_id, issue.reject_by}
    )
    logs = await service.list_logs(session, issue_id)
    log_names = await _user_names(session, {log.operator_id for log in logs})
    attachments = await file_service.list_attachments(
        session, issue.project_id, biz_type="ISSUE", biz_id=issue.id
    )
    delete_flags = await service.can_delete_flags(
        session,
        [issue],
        context,
        can_manage=context.has_permission("issue:manage"),
    )
    data = _out(
        issue,
        projects.get(int(issue.project_id), ""),
        names.get(int(issue.owner_id), ""),
        names.get(int(issue.reporter_id), ""),
        products.get(int(issue.product_id), ""),
        names.get(int(issue.reject_by), ""),
        can_delete=delete_flags.get(int(issue.id), False),
    )
    data["logs"] = [
        {
            "id": log.id,
            "action": log.action,
            "field": log.field,
            "oldValue": log.old_value,
            "newValue": log.new_value,
            "content": log.content or "",
            "operatorId": log.operator_id,
            "operatorName": log_names.get(int(log.operator_id), ""),
            "createTime": log.create_time,
        }
        for log in logs
    ]
    #: 驳回记录：从操作日志里单独抽出来，避免和状态/字段变更混在一起
    reject_logs: list[dict[str, object]] = []
    for log in logs:
        if log.action != "REJECT":
            continue
        source, reason = service.reject_log_parts(log)
        reject_logs.append(
            {
                "id": log.id,
                "source": source,
                "reason": reason,
                "operatorId": log.operator_id,
                "operatorName": log_names.get(int(log.operator_id), ""),
                "createTime": log.create_time,
            }
        )
    data["rejectLogs"] = reject_logs
    data["attachments"] = attachments
    # 前端据此隐藏上传入口 / 评论输入区：附件允许项目成员，评论仅提报人、负责人与管理员
    data["canUpload"] = await _can_upload(session, context, issue)
    data["canComment"] = _can_comment(context, issue)
    return ok(data)


async def _can_upload(
    session: AsyncSession, context: AuthContext, issue: IssIssue
) -> bool:
    """附件上传口径：与问题相关的项目成员 / 提报人 / 负责人 / 问题管理员。"""
    if context.has_permission("issue:manage"):
        return True
    if context.user_id in {int(issue.reporter_id or 0), int(issue.owner_id or 0)}:
        return True
    return await project_service.is_member(
        session, int(issue.project_id or 0), context.user_id
    )


def _can_comment(context: AuthContext, issue: IssIssue) -> bool:
    """评论口径：提报人 / 负责人 / 问题管理员（issue:manage）/ 公司领导（EXEC）。

    与附件上传不同，普通项目成员不能评论；问题管理员权限已覆盖
    ADMIN / PMO / 部门领导 / 项目经理 / 运维等可维护问题的角色。
    """
    if context.has_permission("issue:manage") or context.is_privileged:
        return True
    return context.user_id in {int(issue.reporter_id or 0), int(issue.owner_id or 0)}


@router.post("/{issue_id}/attachments", summary="上传问题附件")
async def upload_attachment(
    issue_id: int,
    file: Annotated[UploadFile, File(description="附件或截图")],
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("issue:view"))],
) -> object:
    """上传图片/附件：文件挂在问题项目下，`biz_type=ISSUE`。

    权限：项目成员、提报人、负责人或问题管理员，避免全公司任何人往任意问题传文件。
    """
    issue = await service.get_issue(session, issue_id)
    if not await _can_upload(session, context, issue):
        raise DataForbiddenError("仅项目成员、提报人、负责人或问题管理员可上传附件")
    data = await file_service.create_attachment(
        session,
        context,
        upload=file,
        project_id=issue.project_id,
        biz_type="ISSUE",
        biz_id=issue.id,
    )
    await session.commit()
    return ok(data)


@router.get("/{issue_id}/attachments", summary="问题附件列表")
async def list_attachments(
    issue_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("issue:view"))],
) -> object:
    """问题附件列表（含上传人与上传时间）。"""
    issue = await service.get_issue(session, issue_id)
    return ok(
        await file_service.list_attachments(
            session, issue.project_id, biz_type="ISSUE", biz_id=issue.id
        )
    )


@router.get("/{issue_id}/attachments/{file_id}/download", summary="下载问题附件")
async def download_attachment(
    issue_id: int,
    file_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("issue:view"))],
) -> FileResponse:
    """下载附件/图片。

    权限与问题本身一致（有 `issue:view` 即可），**不校验项目可见性**：
    问题提报人可能不是项目成员，按项目口径会把提报人自己的截图挡掉。
    """
    issue = await service.get_issue(session, issue_id)
    attachment = await file_service.get_attachment(session, file_id)
    if (
        attachment is None
        or attachment.biz_type != "ISSUE"
        or int(attachment.biz_id) != issue.id
    ):
        raise NotFoundError("附件不存在")
    file, path = await file_service.file_location(session, file_id)
    return FileResponse(path, filename=file.origin_name, media_type=file.mime)


@router.delete("/{issue_id}/attachments/{file_id}", summary="删除问题附件")
async def delete_attachment(
    issue_id: int,
    file_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("issue:view"))],
) -> object:
    """软删除附件：上传人、提报人、负责人或问题管理员。"""
    issue = await service.get_issue(session, issue_id)
    attachment = await file_service.get_attachment(session, file_id)
    if (
        attachment is None
        or attachment.biz_type != "ISSUE"
        or int(attachment.biz_id) != issue.id
    ):
        raise NotFoundError("附件不存在")
    file = await file_service.get_file(session, file_id)
    allowed = (
        int(file.create_by or 0) == context.user_id
        or context.has_permission("issue:manage")
        or context.user_id in {int(issue.reporter_id or 0), int(issue.owner_id or 0)}
    )
    if not allowed:
        raise DataForbiddenError("仅上传人、提报人、负责人或问题管理员可删除附件")
    file.deleted = 1
    file.update_by = context.user_id
    attachment.deleted = 1
    attachment.update_by = context.user_id
    await session.flush()
    await session.commit()
    return ok({"id": file_id})


@router.put("/{issue_id}", summary="编辑问题")
async def update_issue(
    issue_id: int,
    body: IssueUpdateIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("issue:view"))],
) -> object:
    """编辑问题（提报人 / 负责人 / 问题管理员）。"""
    # 入参是 camelCase、服务层参数是 snake_case，必须显式映射，不能直接 **model_dump()
    data = body.model_dump()
    issue = await service.update_issue(
        session,
        issue_id,
        context,
        can_manage=context.has_permission("issue:manage"),
        title=data["title"],
        description=data["description"],
        severity=data["severity"],
        priority=data["priority"],
        owner_id=data["ownerId"],
        found_date=data["foundDate"],
        expect_finish_date=data["expectFinishDate"],
        remark=data["remark"],
        project_id=data["projectId"],
        product_id=data["productId"],
        product_version=data["productVersion"],
        rejectable=data["rejectable"],
    )
    await session.commit()
    return ok({"id": issue.id})


@router.post("/{issue_id}/status", summary="流转问题状态")
async def change_status(
    issue_id: int,
    body: StatusIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("issue:view"))],
) -> object:
    """待处理 / 已关闭 互切；关闭必须带结论，重开清空结论与解决归因。"""
    issue = await service.change_status(
        session,
        issue_id,
        context,
        body.status,
        resolution=body.resolution,
        can_manage=context.has_permission("issue:manage"),
    )
    await session.commit()
    return ok(
        {
            "id": issue.id,
            "status": issue.status,
            "resolution": issue.resolution,
            "closeDate": service._date_text(issue.close_date),
            "resolvedBy": issue.resolved_by,
            "resolvedAt": service._date_text(issue.resolved_at),
        }
    )


@router.post("/{issue_id}/reject", summary="驳回问题")
async def reject_issue(
    issue_id: int,
    body: RejectIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("issue:view"))],
) -> object:
    """驳回负责人本次交付：问题退回待处理，由负责人自测后重新提交。

    Bug 只能由测试驳回；生产问题区分券商驳回 / 运维驳回。
    负责人不能驳回自己处理的问题，驳回须由提报人或问题管理员发起。
    """
    issue = await service.reject_issue(
        session,
        issue_id,
        context,
        source=body.source,
        reason=body.reason,
        can_manage=context.has_permission("issue:manage"),
    )
    await session.commit()
    return ok(
        {
            "id": issue.id,
            "status": issue.status,
            "rejectSource": issue.reject_source,
            "rejectReason": issue.reject_reason,
            "rejectCount": int(issue.reject_count or 0),
        }
    )


@router.post("/{issue_id}/comments", summary="发表评论")
async def create_comment(
    issue_id: int,
    body: IssueCommentIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("issue:view"))],
) -> object:
    """发表评论：写入操作历史（action=COMMENT），不修改问题描述与状态。

    仅提报人、负责人、问题管理员与公司领导可评论。
    """
    issue = await service.get_issue(session, issue_id)
    if not _can_comment(context, issue):
        raise DataForbiddenError("仅提报人、负责人、问题管理员或公司领导可评论")
    log = await service.add_comment(session, issue_id, context.user_id, body.content)
    await session.commit()
    return ok({"id": log.id, "issueId": issue.id})


@router.delete("/{issue_id}", summary="删除问题")
async def delete_issue(
    issue_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    context: Annotated[AuthContext, Depends(require_permissions("issue:view"))],
) -> object:
    """软删除问题（问题管理员任意可删；提报人仅提交窗口内可删；负责人不能删）。"""
    await service.delete_issue(
        session,
        issue_id,
        context,
        can_manage=context.has_permission("issue:manage"),
    )
    await session.commit()
    return ok({"id": issue_id})
