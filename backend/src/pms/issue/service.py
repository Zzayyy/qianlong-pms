"""问题跟踪服务：Bug 与生产问题的登记、指派、状态流转与查询。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Final

from sqlalchemy import ColumnElement, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from pms.common.exceptions import BizRuleError, DataForbiddenError, NotFoundError
from pms.common.logging import get_logger
from pms.core.context import AuthContext
from pms.issue.models import IssIssue, IssLog
from pms.issue.state import (
    ISSUE_RESOLUTIONS,
    ISSUE_STATUSES,
    ISSUE_TYPES,
    REJECT_SOURCES,
    IssueRejectSource,
    IssueResolution,
    IssueStatus,
)
from pms.notice import mail as mail_service
from pms.notice import service as notice_service
from pms.project.models import PrjProject

logger = get_logger(__name__)

#: 编号前缀：Bug 用 BUG，生产问题用 PRD
_NO_PREFIX: Final[dict[str, str]] = {"BUG": "BUG", "PROD": "PRD"}

_ISSUE_TYPE_TEXT: Final[dict[str, str]] = {"BUG": "Bug", "PROD": "生产问题"}
_STATUS_TEXT: Final[dict[str, str]] = {
    "OPEN": "待处理",
    "CLOSED": "已关闭",
}
_SEVERITY_TEXT: Final[dict[str, str]] = {
    "LOW": "低",
    "MEDIUM": "中",
    "HIGH": "高",
    "URGENT": "紧急",
}
_PRIORITY_TEXT: Final[dict[str, str]] = {"LOW": "低", "MEDIUM": "中", "HIGH": "高"}
#: 驳回来源中文：用于历史记录与通知文案
_REJECT_TEXT: Final[dict[str, str]] = {
    IssueRejectSource.TEST: "测试驳回",
    IssueRejectSource.BROKER: "券商驳回",
    IssueRejectSource.OPS: "运维驳回",
}
_LEVEL_RANK: Final[dict[str, int]] = {
    "LOW": 1,
    "MEDIUM": 2,
    "HIGH": 3,
    "URGENT": 4,
}

#: 项目终态：已关闭 / 已终止。此时问题归属应转到产品
_CLOSED_PROJECT_STATUSES: Final[frozenset[str]] = frozenset({"CLOSED", "TERMINATED"})

#: 问题列表可选排序：默认 / 严重度优先 / 逾期优先 / 预计完成近 / 最近更新
_ISSUE_SORT_MODES: Final[frozenset[str]] = frozenset(
    {"default", "severity", "overdue", "due", "updated"}
)


def _normalize_type(value: str | None) -> str:
    """归一化问题类型，未知类型按 Bug 兜底。"""
    text = (value or "").strip().upper()
    return text if text in ISSUE_TYPES else "BUG"


async def _next_no(session: AsyncSession, issue_type: str) -> str:
    """生成问题编号（按类型各自计数 +1，如 BUG-0001 / PRD-0001）。"""
    prefix = _NO_PREFIX.get(issue_type, "ISS")
    result = await session.execute(
        select(func.count(IssIssue.id)).where(
            IssIssue.deleted == 0,
            IssIssue.issue_type == issue_type,
        )
    )
    return f"{prefix}-{int(result.scalar_one() or 0) + 1:04d}"


async def _ensure_project(session: AsyncSession, project_id: int) -> None:
    """校验问题关联的项目存在。"""
    project = await session.get(PrjProject, project_id)
    if project is None or project.deleted:
        raise NotFoundError("项目不存在")


async def _ensure_product(session: AsyncSession, product_id: int) -> None:
    """校验问题关联的产品存在（产品档案来自 CRM，停用的历史产品仍可关联）。"""
    from pms.crm.models import CrmProduct

    product = await session.get(CrmProduct, product_id)
    if product is None or product.deleted:
        raise NotFoundError("产品不存在")


async def _ensure_owner_ref(
    session: AsyncSession, project_id: int, product_id: int
) -> None:
    """校验「项目 / 产品」归属：至少一个，项目未结束则项目必填。

    - 两者都没选：报错，避免问题无处归集；
    - 选了项目：校验存在，且项目已结束（已关闭/已终止）时必须同时关联产品，
      因为项目结项后项目维度不再有跟踪意义；
    - 只选产品（项目 0）：项目交付后的问题走这条路径。
    """
    if project_id <= 0 and product_id <= 0:
        raise BizRuleError("请选择关联项目或产品")
    if project_id > 0:
        project = await session.get(PrjProject, project_id)
        if project is None or project.deleted:
            raise NotFoundError("项目不存在")
        if str(project.status) in _CLOSED_PROJECT_STATUSES and product_id <= 0:
            raise BizRuleError("项目已结束，请同时关联产品")
    if product_id > 0:
        await _ensure_product(session, product_id)


def _date_text(value: object) -> str:
    """日期/时间列统一转文本；datetime 保留到秒，date 只保留日期。"""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return value.isoformat() if isinstance(value, date) else str(value)


def _to_datetime(value: object) -> datetime | None:
    """入参统一成 datetime；只传日期时补 00:00:00。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip().replace("T", " ")
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        try:
            return datetime.fromisoformat(text[:10])
        except ValueError as exc:
            raise BizRuleError("发现时间格式无效") from exc


def _to_date(value: object) -> date | None:
    """入参统一成日期；空串返回 None（清空预计完成时间）。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError as exc:
        raise BizRuleError("预计处理完成时间格式无效") from exc


async def _display_name(session: AsyncSession, user_id: int) -> str:
    """取人员显示名（历史记录里「指派给谁」用）。"""
    if not user_id:
        return "未指派"
    from pms.org.models import SysUser

    user = await session.get(SysUser, user_id)
    if user is None:
        return f"用户{user_id}"
    return str(user.real_name or user.username or user_id)


def _add_log(
    session: AsyncSession,
    issue_id: int,
    operator_id: int,
    action: str,
    field: str = "",
    old_value: object = "",
    new_value: object = "",
    content: object = "",
) -> IssLog:
    """写一条操作历史（字段级留痕，便于详情页「历史记录」展示）。"""
    log = IssLog(
        issue_id=issue_id,
        action=action,
        field=field,
        old_value=str(old_value)[:500],
        new_value=str(new_value)[:500],
        content=str(content),
        operator_id=operator_id,
        create_by=operator_id,
    )
    session.add(log)
    return log


def reject_log_parts(log: IssLog) -> tuple[str, str]:
    """把一条 REJECT 日志还原为（驳回来源, 驳回原因）。

    新记录把来源写在 `old_value`、原因写在 `new_value`；
    旧记录的 `new_value` 是「测试驳回：原因」整段文案，这里做兼容解析。
    """
    source = str(log.old_value or "").strip().upper()
    reason = str(log.new_value or "")
    if source in _REJECT_TEXT:
        return source, reason
    for code, label in _REJECT_TEXT.items():
        for sep in ("：", ":"):
            prefix = f"{label}{sep}"
            if reason.startswith(prefix):
                return code, reason[len(prefix) :]
    return "", reason


async def _notify_assignment(
    session: AsyncSession, issue: IssIssue, owner_id: int, operator_id: int
) -> None:
    """问题被指派给某人时发站内通知；自己指派给自己不打扰。"""
    if not owner_id:
        return
    type_label = "生产问题" if issue.issue_type == "PROD" else "Bug"
    await notice_service.create_assignment_notice(
        session,
        receiver_id=int(owner_id),
        title=f"你被指派了 {type_label} {issue.issue_no}",
        content=issue.title,
        biz_type="ISSUE_PROD" if issue.issue_type == "PROD" else "ISSUE_BUG",
        biz_id=int(issue.id),
        operator_id=operator_id,
    )


def _issue_link(issue: IssIssue) -> str:
    """问题在系统内的详情路由。"""
    prefix = "prod-issues" if issue.issue_type == "PROD" else "bugs"
    return f"/{prefix}/{issue.id}"


async def _notify_issue_email(
    session: AsyncSession,
    event_code: str,
    issue: IssIssue,
    operator_id: int,
    user_ids: set[int],
    extra: dict[str, object] | None = None,
) -> None:
    """问题邮件通知（仅入队，失败不影响业务事务）。"""
    if not user_ids:
        return
    try:
        project = (
            await session.get(PrjProject, int(issue.project_id or 0))
            if issue.project_id
            else None
        )
        await mail_service.notify_event(
            session,
            event_code,
            biz_type="ISSUE",
            biz_id=int(issue.id),
            operator_id=operator_id,
            user_ids=user_ids,
            context={
                "issue": {
                    "no": issue.issue_no,
                    "title": issue.title,
                    "type": _ISSUE_TYPE_TEXT.get(issue.issue_type, issue.issue_type),
                    "severity": _SEVERITY_TEXT.get(issue.severity, issue.severity),
                    "priority": _PRIORITY_TEXT.get(issue.priority, issue.priority),
                    "projectName": project.project_name if project is not None else "",
                },
                "operator": {"name": await mail_service.user_name(session, operator_id)},
                "time": date.today().isoformat(),
                "link": _issue_link(issue),
                **(extra or {}),
            },
        )
    except Exception:  # 邮件失败不影响问题编辑
        logger.exception("问题邮件通知入队失败：%s %s", event_code, issue.id)


async def _notify_expect_change(
    session: AsyncSession,
    issue: IssIssue,
    operator_id: int,
    previous_text: str,
    new_text: str,
) -> None:
    """预计处理完成时间变化后通知提报人（站内 + 邮件）；自己改自己的不打扰。"""
    reporter_id = int(issue.reporter_id or 0)
    if not reporter_id or reporter_id == operator_id:
        return
    type_label = "生产问题" if issue.issue_type == "PROD" else "Bug"
    biz_type = "ISSUE_PROD" if issue.issue_type == "PROD" else "ISSUE_BUG"
    await notice_service.create_notice(
        session,
        receiver_id=reporter_id,
        title=f"{type_label} {issue.issue_no} 预计完成时间已更新",
        content=(
            f"{issue.title}：预计处理完成时间 "
            f"{previous_text or '未设置'} → {new_text or '未设置'}"
        ),
        notice_type="SYSTEM",
        biz_type=biz_type,
        biz_id=int(issue.id),
    )
    await _notify_issue_email(
        session,
        "ISSUE_DUE_CHANGED",
        issue,
        operator_id,
        {reporter_id},
        {
            "previousExpectFinishDate": previous_text or "未设置",
            "expectFinishDate": new_text or "未设置",
        },
    )


def _is_escalated(before: object, after: object) -> bool:
    """等级是否从较低值上调到高 / 紧急。"""
    before_rank = _LEVEL_RANK.get(str(before or "").upper(), 0)
    after_rank = _LEVEL_RANK.get(str(after or "").upper(), 0)
    return after_rank >= _LEVEL_RANK["HIGH"] and after_rank > before_rank


async def create_issue(
    session: AsyncSession,
    context: AuthContext,
    *,
    issue_type: str,
    project_id: int = 0,
    product_id: int = 0,
    product_version: str = "",
    title: str,
    description: str = "",
    severity: str = "MEDIUM",
    priority: str = "MEDIUM",
    owner_id: int = 0,
    found_date: str | None = None,
    remark: str = "",
    rejectable: bool = False,
) -> IssIssue:
    """登记一条问题（所有人可提，类型决定进 Bug 列表还是生产问题列表）。

    归属：项目未结束时挂项目（产品可选），项目已结束或没有项目时挂产品。
    `rejectable`：建单时勾选，只有可驳回的问题才允许验证方打回返工。
    """
    text = (title or "").strip()
    if not text:
        raise BizRuleError("请填写问题标题")
    await _ensure_owner_ref(session, project_id, product_id)
    kind = _normalize_type(issue_type)
    issue = IssIssue(
        issue_no=await _next_no(session, kind),
        issue_type=kind,
        project_id=max(project_id, 0),
        product_id=max(product_id, 0),
        product_version=(product_version or "").strip()[:64],
        title=text,
        description=description or "",
        severity=(severity or "MEDIUM").upper(),
        priority=(priority or "MEDIUM").upper(),
        status=IssueStatus.OPEN,
        owner_id=owner_id,
        reporter_id=context.user_id,
        found_date=_to_datetime(found_date) or datetime.now(),
        remark=remark or "",
        rejectable=1 if rejectable else 0,
        create_by=context.user_id,
    )
    session.add(issue)
    await session.flush()
    _add_log(
        session,
        issue.id,
        context.user_id,
        "CREATE",
        new_value=f"{issue.issue_no} {issue.title}",
    )
    await session.flush()
    await _notify_assignment(session, issue, owner_id, context.user_id)
    return issue


async def get_issue(session: AsyncSession, issue_id: int) -> IssIssue:
    """按 ID 取问题单。"""
    issue = await session.get(IssIssue, issue_id)
    if issue is None or issue.deleted:
        raise NotFoundError("问题不存在")
    return issue


def _ensure_can_edit(
    issue: IssIssue, context: AuthContext, can_manage: bool
) -> None:
    """可碰这条问题的范围：提报人 / 负责人 / 具备问题维护权限。"""
    if can_manage:
        return
    if context.user_id in {int(issue.reporter_id or 0), int(issue.owner_id or 0)}:
        return
    raise DataForbiddenError("仅提报人、负责人或问题管理员可修改")


def _is_reporter_or_manager(
    issue: IssIssue, context: AuthContext, can_manage: bool
) -> bool:
    """能改「提报内容」的角色：提报人 / 问题管理员（负责人不算）。"""
    return can_manage or context.user_id == int(issue.reporter_id or 0)


def _ensure_no_report_fields_changed(
    issue: IssIssue,
    *,
    title: str | None = None,
    description: str | None = None,
    project_id: int | None = None,
    product_id: int | None = None,
    product_version: str | None = None,
    severity: str | None = None,
    found_date: str | None = None,
    rejectable: bool | None = None,
) -> None:
    """负责人提交时校验：只允许改处理相关字段，提报内容有变化就拒绝。

    前端编辑页会把全部字段一起回传，所以这里逐个和当前值比较，
    值没变（只是随表单带回来）不算修改。
    """
    blocked: list[str] = []
    if title is not None and title.strip() != issue.title:
        blocked.append("标题")
    if description is not None and description != (issue.description or ""):
        blocked.append("描述")
    if project_id is not None and max(int(project_id), 0) != int(issue.project_id or 0):
        blocked.append("所属项目")
    if product_id is not None and max(int(product_id), 0) != int(issue.product_id or 0):
        blocked.append("关联产品")
    if product_version is not None and product_version.strip() != (issue.product_version or ""):
        blocked.append("版本信息")
    if severity is not None and severity.upper() != str(issue.severity or "").upper():
        blocked.append("严重程度")
    if found_date is not None and _date_text(found_date) != _date_text(issue.found_date):
        blocked.append("发现日期")
    if rejectable is not None and bool(rejectable) != bool(issue.rejectable):
        blocked.append("可驳回")
    if blocked:
        raise DataForbiddenError(f"仅提报人或问题管理员可修改{'、'.join(blocked)}")


async def update_issue(
    session: AsyncSession,
    issue_id: int,
    context: AuthContext,
    *,
    can_manage: bool = False,
    title: str | None = None,
    description: str | None = None,
    severity: str | None = None,
    priority: str | None = None,
    owner_id: int | None = None,
    found_date: str | None = None,
    expect_finish_date: str | None = None,
    remark: str | None = None,
    project_id: int | None = None,
    product_id: int | None = None,
    product_version: str | None = None,
    rejectable: bool | None = None,
) -> IssIssue:
    """编辑问题内容与指派（项目 / 产品归属可改，类型不可改）。

    权限分层：提报人 / 问题管理员可改全部字段；负责人只能改处理相关字段
    （负责人、优先级、预计处理完成时间、备注、状态），标题 / 描述 / 归属 /
    版本信息 / 严重程度 / 发现日期 / 可驳回属于提报内容，避免处理人把原始问题改得对不上号。
    预计处理完成时间只允许负责人或问题管理员修改（未指派时提报人可临时填），
    已关闭的问题需重开后才可调整。
    """
    issue = await get_issue(session, issue_id)
    _ensure_can_edit(issue, context, can_manage)
    previous_severity = str(issue.severity or "").upper()
    previous_priority = str(issue.priority or "").upper()
    if not _is_reporter_or_manager(issue, context, can_manage):
        _ensure_no_report_fields_changed(
            issue,
            title=title,
            description=description,
            project_id=project_id,
            product_id=product_id,
            product_version=product_version,
            severity=severity,
            found_date=found_date,
            rejectable=rejectable,
        )
    changes: list[tuple[str, object, object]] = []
    if title is not None:
        text = title.strip()
        if not text:
            raise BizRuleError("请填写问题标题")
        if text != issue.title:
            changes.append(("title", issue.title, text))
            issue.title = text
    # 归属两字段一起改：改完后仍要满足「至少一个，项目未结束则项目必填」
    old_project = int(issue.project_id or 0)
    old_product = int(issue.product_id or 0)
    next_project = old_project if project_id is None else max(int(project_id), 0)
    next_product = old_product if product_id is None else max(int(product_id), 0)
    if (next_project, next_product) != (old_project, old_product):
        await _ensure_owner_ref(session, next_project, next_product)
        if next_project != old_project:
            changes.append(("projectId", old_project, next_project))
            issue.project_id = next_project
        if next_product != old_product:
            changes.append(("productId", old_product, next_product))
            issue.product_id = next_product
    if product_version is not None:
        next_version = product_version.strip()[:64]
        if next_version != (issue.product_version or ""):
            changes.append(("productVersion", issue.product_version or "", next_version))
            issue.product_version = next_version
    if description is not None and description != issue.description:
        changes.append(("description", issue.description, description))
        issue.description = description
    if severity is not None and severity.upper() != issue.severity:
        changes.append(("severity", issue.severity, severity.upper()))
        issue.severity = severity.upper()
    if priority is not None and priority.upper() != issue.priority:
        changes.append(("priority", issue.priority, priority.upper()))
        issue.priority = priority.upper()
    previous_owner = int(issue.owner_id or 0)
    previous_owner_name = ""
    new_owner_name = ""
    if owner_id is not None and owner_id != previous_owner:
        previous_owner_name = await _display_name(session, previous_owner)
        new_owner_name = await _display_name(session, owner_id)
        changes.append(("ownerId", previous_owner_name, new_owner_name))
        issue.owner_id = owner_id
    if found_date is not None:
        parsed_found = _to_datetime(found_date)
        old_found = _date_text(issue.found_date)
        new_found = _date_text(parsed_found)
        if new_found != old_found:
            changes.append(("foundDate", old_found, new_found))
            issue.found_date = parsed_found
    expect_changed = False
    old_expect_text = ""
    new_expect_text = ""
    if expect_finish_date is not None:
        parsed_expect = _to_date(expect_finish_date)
        old_expect = issue.expect_finish_date
        if parsed_expect != old_expect:
            is_owner = context.user_id == previous_owner
            is_unassigned_reporter = (
                not previous_owner
                and context.user_id == int(issue.reporter_id or 0)
            )
            if not (can_manage or is_owner or is_unassigned_reporter):
                raise DataForbiddenError("仅负责人或问题管理员可修改预计处理完成时间")
            if issue.status == IssueStatus.CLOSED:
                raise BizRuleError("问题已关闭，重开后可修改预计处理完成时间")
            old_expect_text = _date_text(old_expect)
            new_expect_text = _date_text(parsed_expect)
            changes.append(("expectFinishDate", old_expect_text, new_expect_text))
            issue.expect_finish_date = parsed_expect
            expect_changed = True
    if remark is not None and remark != issue.remark:
        changes.append(("remark", issue.remark, remark))
        issue.remark = remark
    if rejectable is not None and bool(rejectable) != bool(issue.rejectable):
        changes.append(
            ("rejectable", "是" if issue.rejectable else "否", "是" if rejectable else "否")
        )
        issue.rejectable = 1 if rejectable else 0
    if changes:
        for field, old_value, new_value in changes:
            _add_log(
                session,
                issue.id,
                context.user_id,
                "UPDATE",
                field,
                old_value,
                new_value,
            )
        issue.update_by = context.user_id
    await session.flush()
    if owner_id is not None and owner_id != previous_owner:
        await _notify_assignment(session, issue, owner_id, context.user_id)
        await _notify_issue_email(
            session,
            "ISSUE_ASSIGNED",
            issue,
            context.user_id,
            {int(owner_id)},
            {
                "owner": {"name": new_owner_name},
                "previousOwner": previous_owner_name,
            },
        )
    if expect_changed:
        await _notify_expect_change(
            session, issue, context.user_id, old_expect_text, new_expect_text
        )
    if _is_escalated(previous_severity, issue.severity) or _is_escalated(
        previous_priority, issue.priority
    ):
        recipients = {int(issue.owner_id or 0)}
        project = (
            await session.get(PrjProject, int(issue.project_id or 0))
            if issue.project_id
            else None
        )
        if project is not None and project.pm_id:
            recipients.add(int(project.pm_id))
        await _notify_issue_email(
            session,
            "ISSUE_ESCALATED",
            issue,
            context.user_id,
            recipients,
            {
                "previousSeverity": _SEVERITY_TEXT.get(previous_severity, previous_severity),
                "previousPriority": _PRIORITY_TEXT.get(previous_priority, previous_priority),
            },
        )
    return issue


async def change_status(
    session: AsyncSession,
    issue_id: int,
    context: AuthContext,
    status: str,
    *,
    resolution: str = "",
    can_manage: bool = False,
) -> IssIssue:
    """流转状态：待处理 / 已关闭。

    关闭必须选择关闭结论；只有「已解决」写入解决人与解决日期，
    「不予处理 / 重复 / 无法复现 / 遗留」只关闭、不计入解决。
    """
    value = (status or "").strip().upper()
    if value not in ISSUE_STATUSES:
        raise BizRuleError("问题状态无效")
    resolution_value = (resolution or "").strip().upper()
    if resolution_value and resolution_value not in ISSUE_RESOLUTIONS:
        raise BizRuleError("关闭结论无效")
    issue = await get_issue(session, issue_id)
    _ensure_can_edit(issue, context, can_manage)
    old_status = issue.status
    old_resolution = str(issue.resolution or "")
    if value == IssueStatus.CLOSED and old_status != IssueStatus.CLOSED and not resolution_value:
        raise BizRuleError("关闭问题必须选择关闭结论")
    issue.status = value
    if value == IssueStatus.CLOSED:
        # 只在「本次真正关闭」时写关闭时间；重复关闭不刷新，避免归因被覆盖。
        if old_status != IssueStatus.CLOSED:
            issue.close_date = datetime.now().replace(microsecond=0)
        if resolution_value:
            issue.resolution = resolution_value
        elif old_status != IssueStatus.CLOSED:
            # 兼容未传结论的旧调用；新界面一律显式选择
            issue.resolution = IssueResolution.FIXED
        if issue.resolution == IssueResolution.FIXED:
            if not issue.resolved_by:
                issue.resolved_by = int(issue.owner_id or context.user_id or 0)
            if not issue.resolved_at:
                issue.resolved_at = issue.close_date
        else:
            issue.resolved_by = 0
            issue.resolved_at = None
    else:
        issue.close_date = None
        issue.resolution = ""
        issue.resolved_by = 0
        issue.resolved_at = None
    if value != old_status:
        # 手动流转即视为已重新接手：清掉返工标记，累计次数保留
        issue.reject_source = ""
        issue.reject_reason = ""
        issue.reject_by = 0
        issue.reject_at = None
    issue.update_by = context.user_id
    if value != old_status:
        _add_log(session, issue.id, context.user_id, "STATUS", "status", old_status, value)
    if str(issue.resolution or "") != old_resolution:
        _add_log(
            session,
            issue.id,
            context.user_id,
            "STATUS",
            "resolution",
            old_resolution,
            issue.resolution,
        )
    await session.flush()
    if value != old_status and (
        value == IssueStatus.CLOSED or old_status == IssueStatus.CLOSED
    ):
        await _notify_issue_email(
            session,
            "ISSUE_STATUS_CHANGED",
            issue,
            context.user_id,
            {int(issue.owner_id or 0), int(issue.reporter_id or 0)},
            {
                "status": _STATUS_TEXT.get(value, value),
                "previousStatus": _STATUS_TEXT.get(old_status, old_status),
            },
        )
    return issue


async def _notify_reject(
    session: AsyncSession,
    issue: IssIssue,
    operator_id: int,
    source_label: str,
    reason: str,
) -> None:
    """驳回后提醒负责人返工：站内 + 邮件各一条，失败不影响主流程。"""
    owner_id = int(issue.owner_id or 0)
    if not owner_id:
        return
    type_label = "生产问题" if issue.issue_type == "PROD" else "Bug"
    await notice_service.create_notice(
        session,
        receiver_id=owner_id,
        title=f"你的{type_label} {issue.issue_no} 被{source_label}",
        content=f"{reason}（请自测通过后再重新提交）",
        notice_type="ASSIGN",
        biz_type="ISSUE_PROD" if issue.issue_type == "PROD" else "ISSUE_BUG",
        biz_id=int(issue.id),
    )
    await _notify_issue_email(
        session,
        "ISSUE_REJECTED",
        issue,
        operator_id,
        {owner_id},
        {"reject": {"source": source_label, "reason": reason}},
    )


async def reject_issue(
    session: AsyncSession,
    issue_id: int,
    context: AuthContext,
    *,
    source: str,
    reason: str,
    can_manage: bool = False,
) -> IssIssue:
    """驳回负责人本次交付：状态退回「待处理」，等其自测后重新提交。

    驳回不是关闭结论，只在问题上加一条返工标记（来源 / 原因 / 次数），
    负责人重新关闭或手动流转时清空标记，历史留在操作日志里。

    权限：负责人不能驳回自己处理的问题，驳回必须来自提报人或问题管理员，
    否则变成自己交付、自己验收，来源与返工统计都会失真。
    """
    issue = await get_issue(session, issue_id)
    _ensure_can_edit(issue, context, can_manage)
    if not can_manage and context.user_id == int(issue.owner_id or 0):
        raise DataForbiddenError("负责人不能驳回自己处理的问题，请由提报人或问题管理员驳回")
    if issue.status != IssueStatus.CLOSED:
        raise BizRuleError("只有已关闭的问题可以驳回")
    if not issue.rejectable:
        raise BizRuleError("该问题未标记为可驳回，不能驳回")
    value = (source or "").strip().upper()
    allowed = REJECT_SOURCES.get(str(issue.issue_type or ""), ())
    if value not in allowed:
        raise BizRuleError("驳回来源无效")
    text = (reason or "").strip()
    if not text:
        raise BizRuleError("请填写驳回原因")
    old_status = issue.status
    old_resolution = str(issue.resolution or "")
    issue.status = IssueStatus.OPEN
    issue.close_date = None
    issue.resolution = ""
    issue.resolved_by = 0
    issue.resolved_at = None
    issue.reject_source = value
    issue.reject_reason = text[:500]
    issue.reject_by = context.user_id
    issue.reject_at = datetime.now().replace(microsecond=0)
    issue.reject_count = int(issue.reject_count or 0) + 1
    issue.update_by = context.user_id
    _add_log(
        session, issue.id, context.user_id, "STATUS", "status", old_status, issue.status
    )
    if old_resolution:
        _add_log(
            session, issue.id, context.user_id, "STATUS", "resolution", old_resolution, ""
        )
    _add_log(
        session,
        issue.id,
        context.user_id,
        "REJECT",
        "reject",
        value,
        issue.reject_reason,
    )
    await session.flush()
    await _notify_reject(
        session, issue, context.user_id, _REJECT_TEXT.get(value, value), issue.reject_reason
    )
    return issue


def _reporter_window_open(issue: IssIssue) -> bool:
    """提报人可撤回窗口：问题仍在待处理，且没有关闭/驳回记录。"""
    return issue.status == IssueStatus.OPEN and int(issue.reject_count or 0) == 0


async def _issues_with_other_logs(
    session: AsyncSession, issue_ids: list[int], user_id: int
) -> set[int]:
    """返回已有「非提报人本人操作」记录的 issue_id 集合（建单日志不算）。"""
    if not issue_ids:
        return set()
    result = await session.execute(
        select(IssLog.issue_id)
        .where(
            IssLog.issue_id.in_(issue_ids),
            IssLog.deleted == 0,
            IssLog.action != "CREATE",
            or_(IssLog.operator_id != user_id, IssLog.action == "STATUS"),
        )
        .distinct()
    )
    return {int(item) for item in result.scalars().all()}


def _reporter_can_withdraw(issue: IssIssue, user_id: int, blocked: set[int]) -> bool:
    """提报人仅在提交窗口内、且没有他人处理记录时可删除。"""
    if int(issue.reporter_id or 0) != user_id:
        return False
    if not _reporter_window_open(issue):
        return False
    return int(issue.id) not in blocked


async def can_delete_flags(
    session: AsyncSession,
    issues: list[IssIssue],
    context: AuthContext,
    *,
    can_manage: bool,
) -> dict[int, bool]:
    """批量计算每行是否可删除：问题管理员全部可删，提报人仅限提交窗口内。"""
    if can_manage:
        return {int(issue.id): True for issue in issues}
    reporter_ids = [
        int(issue.id) for issue in issues if int(issue.reporter_id or 0) == context.user_id
    ]
    blocked = await _issues_with_other_logs(session, reporter_ids, context.user_id)
    return {
        int(issue.id): _reporter_can_withdraw(issue, context.user_id, blocked)
        for issue in issues
    }


async def add_comment(
    session: AsyncSession,
    issue_id: int,
    operator_id: int,
    content: str,
) -> IssLog:
    """发表评论：只追加一条 COMMENT 历史记录，不修改问题描述、状态等字段。"""
    issue = await get_issue(session, issue_id)
    text = (content or "").strip()
    if not text:
        raise BizRuleError("评论内容不能为空")
    log = _add_log(session, issue.id, operator_id, "COMMENT", content=text[:2000])
    await session.flush()
    return log


async def delete_issue(
    session: AsyncSession,
    issue_id: int,
    context: AuthContext,
    *,
    can_manage: bool = False,
) -> None:
    """软删除问题：问题管理员可删任意；提报人仅提交窗口内可删；负责人不能删除。"""
    issue = await get_issue(session, issue_id)
    if not can_manage:
        if context.user_id != int(issue.reporter_id or 0):
            raise DataForbiddenError("仅提报人或问题管理员可删除")
        if not _reporter_window_open(issue):
            raise BizRuleError("问题已进入处理阶段，仅问题管理员可删除")
        blocked = await _issues_with_other_logs(session, [int(issue.id)], context.user_id)
        if not _reporter_can_withdraw(issue, context.user_id, blocked):
            raise BizRuleError("问题已进入处理阶段，仅问题管理员可删除")
    issue.deleted = 1
    issue.update_by = context.user_id
    _add_log(session, issue.id, context.user_id, "DELETE", new_value=issue.issue_no)
    await session.flush()


def _filters(
    *,
    issue_type: str = "",
    project_id: int = 0,
    product_id: int = 0,
    status: str = "",
    resolution: str = "",
    severity: str = "",
    keyword: str = "",
    owner_id: int = 0,
    reporter_id: int = 0,
    resolved_by: int = 0,
    rejected: bool = False,
    reject_source: str = "",
    overdue: bool = False,
    expect_unset: bool = False,
) -> list[ColumnElement[bool]]:
    """构造查询条件（列表与计数共用）。"""
    conditions: list[ColumnElement[bool]] = [IssIssue.deleted == 0]
    if issue_type:
        conditions.append(IssIssue.issue_type == issue_type.upper())
    if project_id:
        conditions.append(IssIssue.project_id == project_id)
    if product_id:
        conditions.append(IssIssue.product_id == product_id)
    if status:
        conditions.append(IssIssue.status == status.upper())
    if resolution:
        conditions.append(IssIssue.resolution == resolution.upper())
    if severity:
        conditions.append(IssIssue.severity == severity.upper())
    if owner_id:
        conditions.append(IssIssue.owner_id == owner_id)
    if reporter_id:
        conditions.append(IssIssue.reporter_id == reporter_id)
    if resolved_by:
        conditions.append(IssIssue.resolved_by == resolved_by)
    if rejected:
        conditions.append(IssIssue.reject_source != "")
    if reject_source:
        conditions.append(IssIssue.reject_source == reject_source.upper())
    # 预计完成筛选只针对未关闭问题：逾期=已填且早于今天，未设置=仍未填写
    if overdue:
        conditions.append(IssIssue.status != IssueStatus.CLOSED)
        conditions.append(IssIssue.expect_finish_date.is_not(None))
        conditions.append(IssIssue.expect_finish_date < date.today())
    if expect_unset:
        conditions.append(IssIssue.status != IssueStatus.CLOSED)
        conditions.append(IssIssue.expect_finish_date.is_(None))
    text = (keyword or "").strip()
    if text:
        like = f"%{text}%"
        conditions.append(
            or_(
                IssIssue.title.like(like),
                IssIssue.description.like(like),
                IssIssue.issue_no.like(like),
                IssIssue.product_version.like(like),
            )
        )
    return conditions


async def list_issues(
    session: AsyncSession,
    *,
    issue_type: str = "",
    project_id: int = 0,
    product_id: int = 0,
    status: str = "",
    resolution: str = "",
    severity: str = "",
    keyword: str = "",
    owner_id: int = 0,
    reporter_id: int = 0,
    resolved_by: int = 0,
    rejected: bool = False,
    reject_source: str = "",
    overdue: bool = False,
    expect_unset: bool = False,
    sort: str = "default",
    offset: int = 0,
    limit: int = 10,
) -> list[IssIssue]:
    """分页查询问题列表。

    默认排序：未关闭优先（已关闭沉底），其次按创建倒序；`sort` 控制档内顺序——
    `severity` 严重度优先（紧急 → 高 → 中 → 低，同级按创建倒序）、
    `overdue` 逾期优先（已逾期按日期最早在前 → 未逾期按近到远 → 未设置）、
    `due` 预计完成时间升序（未设置沉底）、`updated` 最近更新。
    """
    sort_mode = sort if sort in _ISSUE_SORT_MODES else "default"
    conditions = _filters(
        issue_type=issue_type,
        project_id=project_id,
        product_id=product_id,
        status=status,
        resolution=resolution,
        severity=severity,
        keyword=keyword,
        owner_id=owner_id,
        reporter_id=reporter_id,
        resolved_by=resolved_by,
        rejected=rejected,
        reject_source=reject_source,
        overdue=overdue,
        expect_unset=expect_unset,
    )
    # 默认排序「未关闭在前 + id 倒序」拆成两段各自按 id 倒序取数：
    # 否则要对几万条历史问题整表 filesort，拆分后直接走索引倒序扫描，翻页很快
    if sort_mode == "default":
        open_where = [*conditions, IssIssue.status != IssueStatus.CLOSED]
        open_total = int(
            (
                await session.execute(
                    select(func.count(IssIssue.id)).where(*open_where)
                )
            ).scalar_one()
            or 0
        )
        items: list[IssIssue] = []
        if offset < open_total:
            open_rows = await session.execute(
                select(IssIssue)
                .where(*open_where)
                .order_by(IssIssue.id.desc())
                .offset(offset)
                .limit(limit)
            )
            items.extend(open_rows.scalars().all())
        remain = limit - len(items)
        if remain > 0:
            closed_rows = await session.execute(
                select(IssIssue)
                .where(*conditions, IssIssue.status == IssueStatus.CLOSED)
                .order_by(IssIssue.id.desc())
                .offset(max(0, offset - open_total))
                .limit(remain)
            )
            items.extend(closed_rows.scalars().all())
        return items

    closed_rank = case((IssIssue.status == IssueStatus.CLOSED, 1), else_=0)
    unset_rank = case((IssIssue.expect_finish_date.is_(None), 1), else_=0)
    if sort_mode == "overdue":
        bucket = case(
            (IssIssue.expect_finish_date.is_(None), 2),
            (IssIssue.expect_finish_date < date.today(), 0),
            else_=1,
        )
        order: list[object] = [
            closed_rank,
            bucket,
            unset_rank,
            IssIssue.expect_finish_date.asc(),
            IssIssue.id.desc(),
        ]
    elif sort_mode == "due":
        order = [
            closed_rank,
            unset_rank,
            IssIssue.expect_finish_date.asc(),
            IssIssue.id.desc(),
        ]
    elif sort_mode == "severity":
        # 与工作台「问题进行中」卡片同口径：紧急 → 高 → 中 → 低，同级按创建时间倒序
        order = [
            closed_rank,
            case(
                (IssIssue.severity == "URGENT", 0),
                (IssIssue.severity == "HIGH", 1),
                (IssIssue.severity == "MEDIUM", 2),
                else_=3,
            ),
            IssIssue.create_time.desc(),
            IssIssue.id.desc(),
        ]
    else:
        order = [closed_rank, IssIssue.update_time.desc(), IssIssue.id.desc()]
    stmt = (
        select(IssIssue)
        .where(*conditions)
        .order_by(*order)
        .offset(offset)
        .limit(limit)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def count_issues(
    session: AsyncSession,
    *,
    issue_type: str = "",
    project_id: int = 0,
    product_id: int = 0,
    status: str = "",
    resolution: str = "",
    severity: str = "",
    keyword: str = "",
    owner_id: int = 0,
    reporter_id: int = 0,
    resolved_by: int = 0,
    rejected: bool = False,
    reject_source: str = "",
    overdue: bool = False,
    expect_unset: bool = False,
) -> int:
    """问题条数（与列表条件一致）。"""
    result = await session.execute(
        select(func.count(IssIssue.id)).where(
            *_filters(
                issue_type=issue_type,
                project_id=project_id,
                product_id=product_id,
                status=status,
                resolution=resolution,
                severity=severity,
                keyword=keyword,
                owner_id=owner_id,
                reporter_id=reporter_id,
                resolved_by=resolved_by,
                rejected=rejected,
                reject_source=reject_source,
                overdue=overdue,
                expect_unset=expect_unset,
            )
        )
    )
    return int(result.scalar_one() or 0)


async def open_count(session: AsyncSession, issue_type: str = "") -> int:
    """未关闭问题数（菜单角标用）。"""
    conditions: list[ColumnElement[bool]] = [
        IssIssue.deleted == 0,
        IssIssue.status != IssueStatus.CLOSED,
    ]
    if issue_type:
        conditions.append(IssIssue.issue_type == issue_type.upper())
    result = await session.execute(select(func.count(IssIssue.id)).where(*conditions))
    return int(result.scalar_one() or 0)


async def list_logs(session: AsyncSession, issue_id: int) -> list[IssLog]:
    """问题操作历史（新的在前）。"""
    result = await session.execute(
        select(IssLog)
        .where(IssLog.issue_id == issue_id, IssLog.deleted == 0)
        .order_by(IssLog.id.desc())
    )
    return list(result.scalars().all())
