"""人员工作画像服务（P0）。

只回答「这个人近期做了什么」：参与项目、负责任务、负责的 Bug / 生产问题、
已确认工时与日志情况。数据全部来自现有业务表，不做评分、不写新表。

可见性口径：
- 本人始终可见；
- 全公司范围 / 公司领导 / PMO / 部门领导，且目标人员部门在数据范围内；
- 直属上级（层级由 `org.manager.depth` 控制）。
其余情况一律按数据越权处理。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import cast

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from pms.common.exceptions import DataForbiddenError, NotFoundError, ParamError
from pms.core.context import AuthContext
from pms.issue.models import IssIssue
from pms.issue.state import IssueStatus, IssueType
from pms.org.models import SysDept, SysPost, SysRole, SysUser, SysUserRole
from pms.project import service as project_service
from pms.project.models import PrjMember, PrjProject, PrjTask
from pms.project.state import ProjectStatus, TaskStatus
from pms.system.config_service import ConfigService
from pms.worklog import service as worklog_service
from pms.worklog.models import WlItem, WlWorklog
from pms.worklog.rules import WorklogStatus, workdays_between

#: 单次查询区间上限（含首尾），避免大范围扫表。
_MAX_RANGE_DAYS = 366
#: 列表类数据在画像里只给最近 N 条，完整列表走原列表页。
_RECENT_LIMIT = 20
#: 画像内日志摘要展示条数（完整列表跳工作日志页按人筛选）。
_WORKLOG_PREVIEW_LIMIT = 20
#: 他人日志仅返回已生效状态（与团队日志口径一致）；本人可看草稿/驳回。
_EFFECTIVE_WORKLOG_STATUSES = "SUBMITTED,PENDING_APPROVE,CONFIRMED"


def _as_date(value: object) -> date | None:
    """把数据库日期 / 字符串统一成 `date`，空值返回 None。"""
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
    except ValueError:
        return None


def _date_text(value: object) -> str:
    """日期对外输出为 `YYYY-MM-DD`，空值返回空串。"""
    parsed = _as_date(value)
    return parsed.isoformat() if parsed else ""


def _resolve_range(date_from: str, date_to: str) -> tuple[date, date]:
    """解析统计区间，缺省为最近 30 天；非法或过大时拒绝。"""
    today = date.today()
    end = _as_date(date_to) or today
    start = _as_date(date_from) or (end - timedelta(days=29))
    if start > end:
        raise ParamError("开始日期不能晚于结束日期")
    if (end - start).days + 1 > _MAX_RANGE_DAYS:
        raise ParamError(f"统计区间不能超过 {_MAX_RANGE_DAYS} 天")
    return start, end


async def _expand_subtree(session: AsyncSession, dept_ids: list[int]) -> list[int]:
    """把部门 ID 展开为「本部门 + 全部下级部门」。"""
    rows = (
        await session.execute(
            select(SysDept.id, SysDept.parent_id).where(SysDept.deleted == 0)
        )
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
    session: AsyncSession, context: AuthContext, raw_ids: str, include_sub: bool
) -> list[int]:
    """解析并校验部门范围；默认本部门，`includeSub` 时展开整棵子树。"""
    ids = [int(item) for item in raw_ids.split(",") if item.strip().isdigit()]
    if not ids:
        ids = [context.dept_id]
    if any(not context.can_see_dept(dept_id) for dept_id in ids):
        raise DataForbiddenError("无该部门人员看板访问权限")
    if include_sub:
        ids = [
            dept_id
            for dept_id in await _expand_subtree(session, ids)
            if context.can_see_dept(dept_id)
        ]
    return ids


async def _is_subordinate(
    session: AsyncSession, context: AuthContext, target_id: int
) -> bool:
    """目标人员是否在当前用户的直属下级链内（层级由参数控制）。"""
    depth = await ConfigService(session).get_int("org.manager.depth")
    current = await session.get(SysUser, target_id)
    hops = 0
    while current is not None and hops < max(depth, 0):
        if current.manager_id == context.user_id:
            return True
        if not current.manager_id:
            break
        current = await session.get(SysUser, current.manager_id)
        hops += 1
    return False


async def _ensure_can_view(
    session: AsyncSession, context: AuthContext, user: SysUser
) -> None:
    """画像可见性：本人 / 管理范围内 / 直属下级，其余拒绝。"""
    if int(user.id) == context.user_id:
        return
    if (
        context.is_all_scope
        or context.is_privileged
        or context.is_dept_head
    ) and context.can_see_dept(int(user.dept_id or 0)):
        return
    if await _is_subordinate(session, context, int(user.id)):
        return
    raise DataForbiddenError("无该人员画像访问权限")


async def _user_card(session: AsyncSession, user: SysUser) -> dict[str, object]:
    """人员基础信息（不含手机号、邮箱、成本单价等敏感字段）。"""
    dept = await session.get(SysDept, user.dept_id) if user.dept_id else None
    post = await session.get(SysPost, user.post_id) if user.post_id else None
    manager = await session.get(SysUser, user.manager_id) if user.manager_id else None
    return {
        "id": int(user.id),
        "username": user.username,
        "realName": user.real_name,
        "deptId": int(user.dept_id or 0),
        "deptName": dept.dept_name if dept else "",
        "postName": post.post_name if post else "",
        "employeeNo": user.employee_no,
        "status": user.status,
        "managerName": (manager.real_name or manager.username) if manager else "",
    }


async def _hour_rows(
    session: AsyncSession, user_id: int, start: date, end: date
) -> list[tuple[int, int, float]]:
    """区间内已确认日志的工时，按「项目 × 问题」拆分。"""
    stmt = (
        select(WlItem.project_id, WlItem.issue_id, func.sum(WlItem.hours))
        .join(WlWorklog, WlWorklog.id == WlItem.worklog_id)
        .where(
            WlWorklog.deleted == 0,
            WlItem.deleted == 0,
            WlWorklog.user_id == user_id,
            WlWorklog.status == WorklogStatus.CONFIRMED,
            WlWorklog.log_date >= start.isoformat(),
            WlWorklog.log_date <= end.isoformat(),
        )
        .group_by(WlItem.project_id, WlItem.issue_id)
    )
    rows = (await session.execute(stmt)).all()
    return [
        (int(project_id or 0), int(issue_id or 0), float(hours or 0))
        for project_id, issue_id, hours in rows
    ]


async def _project_block(
    session: AsyncSession,
    user_id: int,
    start: date,
    end: date,
    hours_by_project: dict[int, float],
    total_hours: float,
    include_history: bool = False,
) -> list[dict[str, object]]:
    """参与项目：默认只取区间内仍在组的成员关系；开启 include_history 后连已移出的履历一起带上。"""
    stmt = (
        select(PrjMember, PrjProject)
        .join(PrjProject, PrjProject.id == PrjMember.project_id)
        .where(
            PrjProject.deleted == 0,
            PrjMember.user_id == user_id,
        )
    )
    if include_history:
        # 移出成员是软删（deleted=1），一并带上才能看到完整参与履历
        stmt = stmt.where(PrjMember.deleted.in_((0, 1)))
    else:
        stmt = stmt.where(
            PrjMember.deleted == 0,
            PrjMember.status == "ACTIVE",
            (PrjMember.join_date.is_(None)) | (PrjMember.join_date <= end),
            (PrjMember.leave_date.is_(None)) | (PrjMember.leave_date >= start),
        )
    rows = (await session.execute(stmt)).all()

    # 同一项目可能「移出后再加入」：优先取在组的那条，否则取最近一次（id 最大）
    chosen: dict[int, tuple[PrjMember, PrjProject]] = {}
    for member, project in rows:
        project_id = int(project.id)
        prev = chosen.get(project_id)
        if prev is None:
            chosen[project_id] = (member, project)
            continue
        prev_member = prev[0]
        prev_active = int(prev_member.deleted or 0) == 0
        cur_active = int(member.deleted or 0) == 0
        if (cur_active and not prev_active) or (
            cur_active == prev_active and int(member.id) > int(prev_member.id)
        ):
            chosen[project_id] = (member, project)

    items: list[dict[str, object]] = []
    for member, project in chosen.values():
        roles = project_service.split_member_roles(member.role_in_project)
        hours = round(hours_by_project.get(int(project.id), 0.0), 2)
        leave_date = _as_date(member.leave_date)
        is_history = (
            int(member.deleted or 0) != 0
            or str(member.status or "") != "ACTIVE"
            or (leave_date is not None and leave_date < start)
        )
        items.append(
            {
                "projectId": int(project.id),
                "projectName": project.project_name,
                "projectCode": project.project_code,
                "role": roles,
                "roleText": project_service.member_role_text(member.role_in_project),
                "allocation": round(float(member.allocation or 0), 2),
                "joinDate": _date_text(member.join_date),
                "leaveDate": _date_text(member.leave_date),
                "status": project.status,
                "health": project.health,
                "progress": round(float(project.progress or 0), 2),
                "isPm": project.pm_id == user_id or "PM" in roles,
                "isHistory": is_history,
                "hours": hours,
                "ratio": round(hours / total_hours * 100, 2) if total_hours else 0.0,
            }
        )
    items.sort(
        key=lambda item: (
            1 if item["isHistory"] else 0,
            0 if item["status"] in (ProjectStatus.IN_PROGRESS, ProjectStatus.APPROVED) else 1,
            -float(cast(float, item["hours"])),
            str(item["projectName"]),
        )
    )
    return items


def _issue_item(
    issue: IssIssue, name_map: dict[int, str], hours_map: dict[int, float]
) -> dict[str, object]:
    """单条问题对外输出。"""
    return {
        "id": int(issue.id),
        "issueNo": issue.issue_no,
        "title": issue.title,
        "projectId": int(issue.project_id or 0),
        "projectName": name_map.get(int(issue.project_id or 0), ""),
        "severity": issue.severity,
        "priority": issue.priority,
        "status": issue.status,
        "foundDate": _date_text(issue.found_date),
        "closeDate": _date_text(issue.close_date),
        "resolvedAt": _date_text(issue.resolved_at),
        "hours": round(hours_map.get(int(issue.id), 0.0), 2),
    }


_ISSUE_COLUMNS = (
    IssIssue.id,
    IssIssue.issue_no,
    IssIssue.title,
    IssIssue.issue_type,
    IssIssue.project_id,
    IssIssue.severity,
    IssIssue.priority,
    IssIssue.status,
    IssIssue.found_date,
    IssIssue.close_date,
    IssIssue.resolved_at,
    IssIssue.create_time,
)


async def _recent_issues(
    session: AsyncSession, user_id: int, issue_type: str, *, resolved: bool
) -> list[object]:
    """画像列表只取最近 N 条问题（只查展示所需列），完整列表在问题页。"""
    stmt = select(*_ISSUE_COLUMNS).where(
        IssIssue.deleted == 0,
        IssIssue.issue_type == issue_type,
        IssIssue.resolved_by == user_id if resolved else IssIssue.owner_id == user_id,
    )
    if resolved:
        stmt = stmt.order_by(IssIssue.resolved_at.desc(), IssIssue.id.desc())
    else:
        stmt = stmt.order_by(IssIssue.status == IssueStatus.CLOSED, IssIssue.id.desc())
    return list((await session.execute(stmt.limit(_RECENT_LIMIT))).all())


async def _issue_stats(
    session: AsyncSession, user_id: int, start: date, end: date
) -> tuple[dict[str, tuple[int, int, int]], dict[str, tuple[int, int]]]:
    """负责 / 解决问题的数量统计全部下推 SQL，避免大负责人把上万条问题整行拉回内存。"""
    end_exclusive = end + timedelta(days=1)
    owned_rows = (
        await session.execute(
            select(
                IssIssue.issue_type,
                func.count(IssIssue.id),
                func.sum(case((IssIssue.status != IssueStatus.CLOSED, 1), else_=0)),
                func.sum(
                    case(
                        (
                            and_(
                                IssIssue.status == IssueStatus.CLOSED,
                                IssIssue.close_date.is_not(None),
                                IssIssue.close_date >= start,
                                IssIssue.close_date < end_exclusive,
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
            )
            .where(IssIssue.deleted == 0, IssIssue.owner_id == user_id)
            .group_by(IssIssue.issue_type)
        )
    ).all()
    owned_stats = {
        str(issue_type): (int(total or 0), int(opened or 0), int(closed or 0))
        for issue_type, total, opened, closed in owned_rows
    }
    resolved_rows = (
        await session.execute(
            select(
                IssIssue.issue_type,
                func.count(IssIssue.id),
                func.sum(
                    case(
                        (
                            and_(
                                IssIssue.resolved_at.is_not(None),
                                IssIssue.resolved_at >= start,
                                IssIssue.resolved_at < end_exclusive,
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
            )
            .where(IssIssue.deleted == 0, IssIssue.resolved_by == user_id)
            .group_by(IssIssue.issue_type)
        )
    ).all()
    resolved_stats = {
        str(issue_type): (int(total or 0), int(in_range or 0))
        for issue_type, total, in_range in resolved_rows
    }
    return owned_stats, resolved_stats


async def _issue_hours(
    session: AsyncSession, user_id: int, hours_by_issue: dict[int, float]
) -> tuple[dict[str, float], dict[str, float]]:
    """把日志明细里的问题工时归到「负责人 / 解决人」两侧，避免为了工时拉全量问题。"""
    owned_hours: dict[str, float] = {}
    resolved_hours: dict[str, float] = {}
    if not hours_by_issue:
        return owned_hours, resolved_hours
    rows = (
        await session.execute(
            select(
                IssIssue.id,
                IssIssue.issue_type,
                IssIssue.owner_id,
                IssIssue.resolved_by,
            ).where(IssIssue.deleted == 0, IssIssue.id.in_(list(hours_by_issue)))
        )
    ).all()
    for issue_id, issue_type, owner_id, resolved_by in rows:
        kind = str(issue_type or IssueType.BUG)
        hours = float(hours_by_issue.get(int(issue_id), 0.0))
        if int(owner_id or 0) == user_id:
            owned_hours[kind] = owned_hours.get(kind, 0.0) + hours
        if int(resolved_by or 0) == user_id:
            resolved_hours[kind] = resolved_hours.get(kind, 0.0) + hours
    return owned_hours, resolved_hours


def _issue_block(
    issue_type: str,
    owned_stats: dict[str, tuple[int, int, int]],
    resolved_stats: dict[str, tuple[int, int]],
    owned_hours: dict[str, float],
    resolved_hours: dict[str, float],
    owned_items: list[object],
    resolved_items: list[object],
    name_map: dict[int, str],
    hours_map: dict[int, float],
) -> dict[str, object]:
    """按类型汇总：负责 / 未关闭 / 区间关闭 / 解决，并给最近 N 条。"""
    owned, opened, closed = owned_stats.get(issue_type, (0, 0, 0))
    resolved, resolved_in_range = resolved_stats.get(issue_type, (0, 0))
    return {
        "owned": owned,
        "open": opened,
        "closed": closed,
        "resolved": resolved,
        "resolvedInRange": resolved_in_range,
        "hours": round(owned_hours.get(issue_type, 0.0), 2),
        "resolvedHours": round(resolved_hours.get(issue_type, 0.0), 2),
        "items": [_issue_item(issue, name_map, hours_map) for issue in owned_items],
        "resolvedItems": [
            _issue_item(issue, name_map, hours_map) for issue in resolved_items
        ],
    }


async def _task_block(
    session: AsyncSession, user_id: int, today: date
) -> dict[str, object]:
    """负责任务：按状态计数，另算已过计划结束日仍未完成的条数。"""
    rows = (
        await session.execute(
            select(PrjTask.status, func.count(PrjTask.id))
            .where(PrjTask.deleted == 0, PrjTask.owner_id == user_id)
            .group_by(PrjTask.status)
        )
    ).all()
    counts = {str(status): int(count or 0) for status, count in rows}
    total = sum(counts.values())
    done = counts.get(TaskStatus.DONE, 0)
    cancelled = counts.get(TaskStatus.CANCELLED, 0)
    overdue = int(
        (
            await session.execute(
                select(func.count(PrjTask.id)).where(
                    PrjTask.deleted == 0,
                    PrjTask.owner_id == user_id,
                    PrjTask.status.in_(
                        [TaskStatus.NOT_STARTED, TaskStatus.IN_PROGRESS]
                    ),
                    PrjTask.plan_end.is_not(None),
                    PrjTask.plan_end < today,
                )
            )
        ).scalar_one()
        or 0
    )
    return {
        "total": total,
        "done": done,
        "inProgress": counts.get(TaskStatus.IN_PROGRESS, 0),
        "notStarted": counts.get(TaskStatus.NOT_STARTED, 0),
        "cancelled": cancelled,
        "overdue": overdue,
        "doneRate": round(done / (total - cancelled) * 100, 1)
        if total - cancelled > 0
        else 0.0,
    }


async def _log_quality(
    session: AsyncSession, user_id: int, start: date, end: date
) -> dict[str, object]:
    """日志填写率、及时率，以及已确认日志占已提交日志的比例。"""
    stats = await worklog_service.stats(
        session,
        user_id=user_id,
        date_from=start.isoformat(),
        date_to=end.isoformat(),
    )
    confirmed_days = int(
        (
            await session.execute(
                select(func.count(func.distinct(WlWorklog.log_date))).where(
                    WlWorklog.deleted == 0,
                    WlWorklog.user_id == user_id,
                    WlWorklog.status == WorklogStatus.CONFIRMED,
                    WlWorklog.log_date >= start.isoformat(),
                    WlWorklog.log_date <= end.isoformat(),
                )
            )
        ).scalar_one()
        or 0
    )
    submitted_days = int(stats.get("submittedDays", 0) or 0)
    return {
        "requiredDays": int(stats.get("requiredDays", 0) or 0),
        "submittedDays": submitted_days,
        "confirmedDays": confirmed_days,
        "fillRate": round(float(stats.get("fillRate", 0) or 0), 1),
        "onTimeRate": round(float(stats.get("onTimeRate", 0) or 0), 1),
        "confirmedRatio": round(confirmed_days / submitted_days * 100, 1)
        if submitted_days
        else 0.0,
    }


async def _worklog_block(
    session: AsyncSession,
    context: AuthContext,
    user_id: int,
    start: date,
    end: date,
) -> dict[str, object] | None:
    """画像内的日志下钻：按日志可见性过滤后返回条数与最近 N 条。

    - 无 `worklog:view` 权限时不返回该块；
    - 本人可看区间内全部状态日志；查看他人仅取已生效状态，再逐条走 `can_view`，
      遵守个人日志、会议日志与项目组角色隔离等既有规则。
    """
    if not context.has_permission("worklog:view"):
        return None
    is_self = int(user_id) == int(context.user_id)
    candidates = await worklog_service.list_worklogs(
        session,
        user_ids=[user_id],
        date_from=start.isoformat(),
        date_to=end.isoformat(),
        status="" if is_self else _EFFECTIVE_WORKLOG_STATUSES,
        limit=0,
    )
    if is_self:
        visible = candidates
    else:
        cache = await worklog_service.build_visibility_cache(session, context, candidates)
        visible = [
            row
            for row in candidates
            if await worklog_service.can_view(session, context, row, cache=cache)
        ]
    total = len(visible)
    rows = visible[:_WORKLOG_PREVIEW_LIMIT]
    item_map = await worklog_service.worklog_item_projects(session, [int(row.id) for row in rows])
    project_ids: set[int] = set()
    for row in rows:
        if row.project_id:
            project_ids.add(int(row.project_id))
        for entry in item_map.get(int(row.id), []):
            if entry["projectId"]:
                project_ids.add(int(entry["projectId"]))
    names = await worklog_service.project_names(session, project_ids)
    items: list[dict[str, object]] = []
    for row in rows:
        row_project_ids: list[int] = []
        if row.project_id:
            row_project_ids.append(int(row.project_id))
        for entry in item_map.get(int(row.id), []):
            project_id = int(entry["projectId"])
            if project_id and project_id not in row_project_ids:
                row_project_ids.append(project_id)
        items.append(
            {
                "id": int(row.id),
                "logDate": _date_text(row.log_date),
                "logType": row.log_type,
                "content": row.content or "",
                "totalHours": float(row.total_hours or 0),
                "status": row.status,
                "projectNames": [
                    names[project_id] for project_id in row_project_ids if names.get(project_id)
                ],
            }
        )
    return {"total": total, "items": items, "effectiveOnly": not is_self}


def _month_start_offset(day: date, months_back: int) -> date:
    """返回 `day` 所在月份往前 N 个月的月初。"""
    year = day.year
    month = day.month - months_back
    while month <= 0:
        month += 12
        year -= 1
    return date(year, month, 1)


def _month_end(day: date) -> date:
    """返回 `day` 所在月份的最后一天。"""
    next_month = (
        date(day.year + 1, 1, 1)
        if day.month == 12
        else date(day.year, day.month + 1, 1)
    )
    return next_month - timedelta(days=1)


async def _issue_trend(
    session: AsyncSession, user_id: int, start: date, end: date
) -> list[dict[str, object]]:
    """按自然月汇总新增、解决与期末未完成；缺失月份补 0。

    口径说明：
    - 新增：当期创建（缺少创建时间时回落到发现日期）且当前负责人是本人；
    - 解决：当期由本人解决（`resolved_by` / `resolved_at`）；
    - 未完成：期末仍未关闭且当前负责人是本人的问题（按当前状态与关闭日期近似）。
    全部用聚合 SQL 计算，不再把名下全部问题加载进内存逐条遍历。
    """
    buckets: dict[str, dict[str, int]] = {}
    month_ends: dict[str, date] = {}
    cursor = date(start.year, start.month, 1)
    while cursor <= end:
        key = cursor.strftime("%Y-%m")
        buckets[key] = {
            "bugNew": 0,
            "prodNew": 0,
            "bugResolved": 0,
            "prodResolved": 0,
            "bugOpenEnd": 0,
            "prodOpenEnd": 0,
        }
        month_ends[key] = _month_end(cursor) + timedelta(days=1)
        cursor = (
            date(cursor.year + 1, 1, 1)
            if cursor.month == 12
            else date(cursor.year, cursor.month + 1, 1)
        )

    created_expr = func.coalesce(IssIssue.create_time, IssIssue.found_date)
    month_expr = func.date_format(created_expr, "%Y-%m")
    new_rows = (
        await session.execute(
            select(month_expr, IssIssue.issue_type, func.count(IssIssue.id))
            .where(
                IssIssue.deleted == 0,
                IssIssue.owner_id == user_id,
                created_expr >= start,
                created_expr < end + timedelta(days=1),
            )
            .group_by(month_expr, IssIssue.issue_type)
        )
    ).all()
    for month, issue_type, count in new_rows:
        bucket = buckets.get(str(month or ""))
        if bucket is None:
            continue
        bucket["prodNew" if issue_type == IssueType.PROD else "bugNew"] += int(count or 0)

    resolved_month_expr = func.date_format(IssIssue.resolved_at, "%Y-%m")
    resolved_rows = (
        await session.execute(
            select(resolved_month_expr, IssIssue.issue_type, func.count(IssIssue.id))
            .where(
                IssIssue.deleted == 0,
                IssIssue.resolved_by == user_id,
                IssIssue.resolved_at.is_not(None),
                IssIssue.resolved_at >= start,
                IssIssue.resolved_at < end + timedelta(days=1),
            )
            .group_by(resolved_month_expr, IssIssue.issue_type)
        )
    ).all()
    for month, issue_type, count in resolved_rows:
        bucket = buckets.get(str(month or ""))
        if bucket is None:
            continue
        bucket[
            "prodResolved" if issue_type == IssueType.PROD else "bugResolved"
        ] += int(count or 0)

    open_columns = []
    for key, month_end_next in month_ends.items():
        open_cond = and_(
            created_expr < month_end_next,
            or_(IssIssue.close_date.is_(None), IssIssue.close_date >= month_end_next),
        )
        for issue_type, suffix in ((IssueType.BUG, "bug"), (IssueType.PROD, "prod")):
            open_columns.append(
                func.coalesce(
                    func.sum(
                        case(
                            (and_(open_cond, IssIssue.issue_type == issue_type), 1),
                            else_=0,
                        )
                    ),
                    0,
                ).label(f"{key}_{suffix}")
            )
    if open_columns:
        row = (
            await session.execute(
                select(*open_columns).where(
                    IssIssue.deleted == 0, IssIssue.owner_id == user_id
                )
            )
        ).one()
        mapping = row._mapping
        for key in buckets:
            buckets[key]["bugOpenEnd"] = int(mapping[f"{key}_bug"] or 0)
            buckets[key]["prodOpenEnd"] = int(mapping[f"{key}_prod"] or 0)

    return [
        {
            "month": key,
            "bugNew": values["bugNew"],
            "prodNew": values["prodNew"],
            "bugResolved": values["bugResolved"],
            "prodResolved": values["prodResolved"],
            "bugOpenEnd": values["bugOpenEnd"],
            "prodOpenEnd": values["prodOpenEnd"],
        }
        for key, values in sorted(buckets.items())
    ]


async def dept_options(
    session: AsyncSession, context: AuthContext
) -> list[dict[str, object]]:
    """人员看板可选的部门（按当前用户数据范围过滤）。"""
    rows = (
        await session.execute(
            select(SysDept)
            .where(SysDept.deleted == 0)
            .order_by(SysDept.level, SysDept.sort, SysDept.id)
        )
    ).scalars().all()
    return [
        {
            "id": int(dept.id),
            "parentId": int(dept.parent_id or 0),
            "deptName": dept.dept_name,
        }
        for dept in rows
        if context.can_see_dept(int(dept.id))
    ]


async def role_options(session: AsyncSession) -> list[dict[str, object]]:
    """人员看板可选角色（启用中的系统角色）。"""
    rows = (
        await session.execute(
            select(SysRole.id, SysRole.role_code, SysRole.role_name)
            .where(SysRole.deleted == 0, SysRole.status == "ENABLED")
            .order_by(SysRole.sort, SysRole.id)
        )
    ).all()
    return [
        {"id": int(role_id), "roleCode": str(role_code), "roleName": str(role_name)}
        for role_id, role_code, role_name in rows
    ]


async def member_list(
    session: AsyncSession,
    context: AuthContext,
    *,
    dept_ids: str = "",
    include_sub: bool = False,
    include_disabled: bool = False,
    date_from: str = "",
    date_to: str = "",
    keyword: str = "",
    role_id: int = 0,
    sort_by: str = "hours",
    sort_order: str = "desc",
    page_num: int = 1,
    page_size: int = 20,
) -> dict[str, object]:
    """人员看板列表：可见部门内每人区间内的项目 / 问题 / 任务 / 工时。

    先按部门取人，再用 4 条聚合查询补指标，最后在内存排序分页，避免按人 N+1。
    数据量按「单次可见部门内员工数」控制，通常数百人以内。
    默认只取启用账号；`include_disabled=True` 时把停用账号一并带上（行内带
    `status` 字段，汇总里的日志填写率仍只按启用账号计算，避免被历史账号拉低）。
    """
    start, end = _resolve_range(date_from, date_to)
    dept_id_list = await _resolve_dept_ids(session, context, dept_ids, include_sub)
    workdays = max(workdays_between(start, end), 1)
    page = max(int(page_num), 1)
    size = min(max(int(page_size), 1), 100)

    stmt = select(SysUser).where(
        SysUser.deleted == 0,
        SysUser.dept_id.in_(dept_id_list or [0]),
    )
    if not include_disabled:
        stmt = stmt.where(SysUser.status == "ENABLED")
    text = (keyword or "").strip()
    if text:
        like = f"%{text}%"
        stmt = stmt.where(
            or_(
                SysUser.real_name.like(like),
                SysUser.username.like(like),
                SysUser.employee_no.like(like),
            )
        )
    users = list((await session.execute(stmt)).scalars().all())
    if role_id:
        role_user_ids = set(
            (
                await session.execute(
                    select(SysUserRole.user_id)
                    .join(SysRole, SysRole.id == SysUserRole.role_id)
                    .where(
                        SysUserRole.role_id == int(role_id),
                        SysUserRole.deleted == 0,
                        SysRole.deleted == 0,
                    )
                )
            )
            .scalars()
            .all()
        )
        users = [user for user in users if int(user.id) in role_user_ids]
    if not users:
        return {
            "list": [],
            "total": 0,
            "pageNum": page,
            "pageSize": size,
            "summary": {
                "memberCount": 0,
                "hours": 0.0,
                "openIssues": 0,
                "resolvedInRange": 0,
                "avgFillRate": 0.0,
            },
            "range": {"dateFrom": start.isoformat(), "dateTo": end.isoformat()},
        }

    user_ids = [int(user.id) for user in users]

    dept_names = {
        int(dept_id): str(dept_name)
        for dept_id, dept_name in (
            await session.execute(
                select(SysDept.id, SysDept.dept_name).where(
                    SysDept.id.in_({int(user.dept_id or 0) for user in users})
                )
            )
        ).all()
    }
    post_ids = {int(user.post_id) for user in users if user.post_id}
    post_names: dict[int, str] = {}
    if post_ids:
        post_names = {
            int(post_id): str(post_name)
            for post_id, post_name in (
                await session.execute(
                    select(SysPost.id, SysPost.post_name).where(SysPost.id.in_(post_ids))
                )
            ).all()
        }

    role_rows = (
        await session.execute(
            select(SysUserRole.user_id, SysRole.id, SysRole.role_name)
            .join(SysRole, SysRole.id == SysUserRole.role_id)
            .where(
                SysUserRole.user_id.in_(user_ids),
                SysUserRole.deleted == 0,
                SysRole.deleted == 0,
                SysRole.status == "ENABLED",
            )
            .order_by(SysRole.sort, SysRole.id)
        )
    ).all()
    role_map: dict[int, list[dict[str, object]]] = {}
    for role_user_id, role_pk, role_name in role_rows:
        role_map.setdefault(int(role_user_id), []).append(
            {"id": int(role_pk), "roleName": str(role_name)}
        )

    hour_map: dict[int, tuple[float, int]] = {}
    for user_id, hours, log_days in (
        await session.execute(
            select(
                WlWorklog.user_id,
                func.sum(WlItem.hours),
                func.count(func.distinct(WlWorklog.log_date)),
            )
            .join(WlItem, WlItem.worklog_id == WlWorklog.id)
            .where(
                WlWorklog.deleted == 0,
                WlItem.deleted == 0,
                WlWorklog.user_id.in_(user_ids),
                WlWorklog.status == WorklogStatus.CONFIRMED,
                WlWorklog.log_date >= start.isoformat(),
                WlWorklog.log_date <= end.isoformat(),
            )
            .group_by(WlWorklog.user_id)
        )
    ).all():
        hour_map[int(user_id)] = (float(hours or 0), int(log_days or 0))

    issue_map: dict[tuple[int, str], tuple[int, int, int]] = {}
    for owner_id, issue_type, owned, opened, closed in (
        await session.execute(
            select(
                IssIssue.owner_id,
                IssIssue.issue_type,
                func.count(IssIssue.id),
                func.sum(
                    case((IssIssue.status != IssueStatus.CLOSED, 1), else_=0)
                ),
                func.sum(
                    case(
                        (
                            and_(
                                IssIssue.status == IssueStatus.CLOSED,
                                IssIssue.close_date.is_not(None),
                                IssIssue.close_date >= start,
                                IssIssue.close_date < end + timedelta(days=1),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
            )
            .where(
                IssIssue.deleted == 0,
                IssIssue.owner_id.in_(user_ids),
            )
            .group_by(IssIssue.owner_id, IssIssue.issue_type)
        )
    ).all():
        issue_map[(int(owner_id), str(issue_type))] = (
            int(owned or 0),
            int(opened or 0),
            int(closed or 0),
        )

    resolved_map: dict[tuple[int, str], tuple[int, int]] = {}
    for resolved_by, issue_type, resolved_total, resolved_in_range in (
        await session.execute(
            select(
                IssIssue.resolved_by,
                IssIssue.issue_type,
                func.count(IssIssue.id),
                func.sum(
                    case(
                        (
                            and_(
                                IssIssue.resolved_at.is_not(None),
                                IssIssue.resolved_at >= start,
                                IssIssue.resolved_at < end + timedelta(days=1),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
            )
            .where(
                IssIssue.deleted == 0,
                IssIssue.resolved_by.in_(user_ids),
            )
            .group_by(IssIssue.resolved_by, IssIssue.issue_type)
        )
    ).all():
        resolved_map[(int(resolved_by), str(issue_type))] = (
            int(resolved_total or 0),
            int(resolved_in_range or 0),
        )

    task_map: dict[int, tuple[int, int, int]] = {}
    for owner_id, total, done, overdue in (
        await session.execute(
            select(
                PrjTask.owner_id,
                func.count(PrjTask.id),
                func.sum(case((PrjTask.status == TaskStatus.DONE, 1), else_=0)),
                func.sum(
                    case(
                        (
                            and_(
                                PrjTask.status.in_(
                                    [TaskStatus.NOT_STARTED, TaskStatus.IN_PROGRESS]
                                ),
                                PrjTask.plan_end.is_not(None),
                                PrjTask.plan_end < date.today(),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
            )
            .where(
                PrjTask.deleted == 0,
                PrjTask.owner_id.in_(user_ids),
            )
            .group_by(PrjTask.owner_id)
        )
    ).all():
        task_map[int(owner_id)] = (int(total or 0), int(done or 0), int(overdue or 0))

    project_map: dict[int, int] = {}
    for user_id, project_count in (
        await session.execute(
            select(
                PrjMember.user_id,
                func.count(func.distinct(PrjMember.project_id)),
            )
            .join(PrjProject, PrjProject.id == PrjMember.project_id)
            .where(
                PrjMember.deleted == 0,
                PrjProject.deleted == 0,
                PrjMember.user_id.in_(user_ids),
                PrjMember.status == "ACTIVE",
                (PrjMember.join_date.is_(None)) | (PrjMember.join_date <= end),
                (PrjMember.leave_date.is_(None)) | (PrjMember.leave_date >= start),
            )
            .group_by(PrjMember.user_id)
        )
    ).all():
        project_map[int(user_id)] = int(project_count or 0)

    rows: list[dict[str, object]] = []
    for user in users:
        uid = int(user.id)
        hours, log_days = hour_map.get(uid, (0.0, 0))
        bug = issue_map.get((uid, IssueType.BUG), (0, 0, 0))
        prod = issue_map.get((uid, IssueType.PROD), (0, 0, 0))
        bug_resolved = resolved_map.get((uid, IssueType.BUG), (0, 0))
        prod_resolved = resolved_map.get((uid, IssueType.PROD), (0, 0))
        task_total, task_done, task_overdue = task_map.get(uid, (0, 0, 0))
        rows.append(
            {
                "userId": uid,
                "realName": user.real_name or user.username,
                "username": user.username,
                "deptId": int(user.dept_id or 0),
                "deptName": dept_names.get(int(user.dept_id or 0), ""),
                "postName": post_names.get(int(user.post_id or 0), ""),
                "status": user.status,
                "roles": role_map.get(uid, []),
                "projectCount": project_map.get(uid, 0),
                "taskTotal": task_total,
                "taskDone": task_done,
                "taskOverdue": task_overdue,
                "bugOwned": bug[0],
                "bugOpen": bug[1],
                "bugClosed": bug[2],
                "bugResolved": bug_resolved[0],
                "bugResolvedInRange": bug_resolved[1],
                "prodOwned": prod[0],
                "prodOpen": prod[1],
                "prodClosed": prod[2],
                "prodResolved": prod_resolved[0],
                "prodResolvedInRange": prod_resolved[1],
                "hours": round(hours, 2),
                "logDays": log_days,
                "fillRate": round(min(log_days / workdays * 100, 100), 1),
            }
        )

    sort_fields = {
        "hours": lambda r: float(cast(float, r["hours"])),
        "projectCount": lambda r: int(cast(int, r["projectCount"])),
        "bugOwned": lambda r: int(cast(int, r["bugOwned"])),
        "bugOpen": lambda r: int(cast(int, r["bugOpen"])),
        "prodOwned": lambda r: int(cast(int, r["prodOwned"])),
        "prodOpen": lambda r: int(cast(int, r["prodOpen"])),
        "fillRate": lambda r: float(cast(float, r["fillRate"])),
    }
    getter = sort_fields.get((sort_by or "").strip(), sort_fields["hours"])
    ascending = (sort_order or "").strip().lower() == "asc"
    rows.sort(key=lambda row: str(row["realName"]))
    rows.sort(key=getter, reverse=not ascending)
    total = len(rows)
    total_hours = round(
        sum(float(cast(float, row["hours"])) for row in rows), 2
    )
    open_issues = sum(
        int(cast(int, row["bugOpen"])) + int(cast(int, row["prodOpen"]))
        for row in rows
    )
    resolved_in_range = sum(
        int(cast(int, row["bugResolvedInRange"]))
        + int(cast(int, row["prodResolvedInRange"]))
        for row in rows
    )
    # 停用账号不考核填写率：汇总均值只按启用账号算，行内仍展示各自实际填写率
    enabled_rows = [row for row in rows if str(row.get("status") or "") != "DISABLED"]
    avg_fill = (
        round(
            sum(float(cast(float, row["fillRate"])) for row in enabled_rows)
            / len(enabled_rows),
            1,
        )
        if enabled_rows
        else 0.0
    )
    offset = (page - 1) * size
    return {
        "list": rows[offset : offset + size],
        "total": total,
        "pageNum": page,
        "pageSize": size,
        "summary": {
            "memberCount": total,
            "hours": total_hours,
            "openIssues": open_issues,
            "resolvedInRange": resolved_in_range,
            "avgFillRate": avg_fill,
        },
        "range": {"dateFrom": start.isoformat(), "dateTo": end.isoformat()},
    }


async def profile(
    session: AsyncSession,
    context: AuthContext,
    user_id: int,
    date_from: str = "",
    date_to: str = "",
    trend_months: int = 6,
    include_history: bool = False,
) -> dict[str, object]:
    """人员工作画像主入口。"""
    user = await session.get(SysUser, user_id)
    if user is None or int(user.deleted or 0) != 0:
        raise NotFoundError("人员不存在")
    await _ensure_can_view(session, context, user)

    start, end = _resolve_range(date_from, date_to)
    today = date.today()
    trend_start = _month_start_offset(end, max(int(trend_months), 1) - 1)

    hour_rows = await _hour_rows(session, user_id, start, end)
    hours_by_project: dict[int, float] = {}
    hours_by_issue: dict[int, float] = {}
    total_hours = 0.0
    for project_id, issue_id, hours in hour_rows:
        total_hours += hours
        if project_id:
            hours_by_project[project_id] = hours_by_project.get(project_id, 0.0) + hours
        if issue_id:
            hours_by_issue[issue_id] = hours_by_issue.get(issue_id, 0.0) + hours

    projects = await _project_block(
        session,
        user_id,
        start,
        end,
        hours_by_project,
        total_hours,
        include_history=include_history,
    )

    # 问题统计全部下推 SQL 聚合，只取展示用最近几条，避免大负责人加载上万条整行
    owned_stats, resolved_stats = await _issue_stats(session, user_id, start, end)
    owned_hours, resolved_hours = await _issue_hours(session, user_id, hours_by_issue)
    bug_items = await _recent_issues(session, user_id, IssueType.BUG, resolved=False)
    prod_items = await _recent_issues(session, user_id, IssueType.PROD, resolved=False)
    bug_resolved_items = await _recent_issues(
        session, user_id, IssueType.BUG, resolved=True
    )
    prod_resolved_items = await _recent_issues(
        session, user_id, IssueType.PROD, resolved=True
    )
    project_ids = {
        int(issue.project_id or 0)
        for issue in [
            *bug_items,
            *prod_items,
            *bug_resolved_items,
            *prod_resolved_items,
        ]
        if issue.project_id
    }
    name_map: dict[int, str] = {}
    if project_ids:
        name_rows = (
            await session.execute(
                select(PrjProject.id, PrjProject.project_name).where(
                    PrjProject.id.in_(project_ids)
                )
            )
        ).all()
        name_map = {int(pid): str(name) for pid, name in name_rows}

    bug_block = _issue_block(
        IssueType.BUG,
        owned_stats,
        resolved_stats,
        owned_hours,
        resolved_hours,
        bug_items,
        bug_resolved_items,
        name_map,
        hours_by_issue,
    )
    prod_block = _issue_block(
        IssueType.PROD,
        owned_stats,
        resolved_stats,
        owned_hours,
        resolved_hours,
        prod_items,
        prod_resolved_items,
        name_map,
        hours_by_issue,
    )
    trend = await _issue_trend(session, user_id, trend_start, end)

    tasks = await _task_block(session, user_id, today)
    quality = await _log_quality(session, user_id, start, end)
    worklogs = await _worklog_block(session, context, user_id, start, end)

    confirmed_projects = sum(1 for item in projects if item["status"] == ProjectStatus.IN_PROGRESS)
    return {
        "user": await _user_card(session, user),
        "range": {
            "dateFrom": start.isoformat(),
            "dateTo": end.isoformat(),
            "days": (end - start).days + 1,
            "workdays": workdays_between(start, end),
        },
        "summary": {
            "projectCount": len(projects),
            "inProgressProjects": confirmed_projects,
            "taskTotal": tasks["total"],
            "taskDone": tasks["done"],
            "taskOverdue": tasks["overdue"],
            "bugOwned": bug_block["owned"],
            "bugOpen": bug_block["open"],
            "bugClosed": bug_block["closed"],
            "bugResolved": bug_block["resolved"],
            "bugResolvedInRange": bug_block["resolvedInRange"],
            "prodOwned": prod_block["owned"],
            "prodOpen": prod_block["open"],
            "prodClosed": prod_block["closed"],
            "prodResolved": prod_block["resolved"],
            "prodResolvedInRange": prod_block["resolvedInRange"],
            "hours": round(total_hours, 2),
            "issueHours": round(sum(hours_by_issue.values()), 2),
            "fillRate": quality["fillRate"],
            "onTimeRate": quality["onTimeRate"],
        },
        "projects": projects,
        "bugs": bug_block,
        "prodIssues": prod_block,
        "tasks": tasks,
        "logQuality": quality,
        "worklogs": worklogs,
        "trend": trend,
        "trendRange": {
            "dateFrom": trend_start.isoformat(),
            "dateTo": end.isoformat(),
            "months": max(int(trend_months), 1),
        },
    }
