"""统计看板服务：指标计算、日聚合、公司/部门/项目/个人四类看板（设计稿 08）。"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from typing import Any, Final

from sqlalchemy import and_, case, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import aliased

from pms.core.context import AuthContext
from pms.change.models import ChgRequest
from pms.crm.models import CrmProduct
from pms.issue.models import IssIssue, IssLog
from pms.issue.service import reject_log_parts
from pms.issue.state import ISSUE_REJECT_SOURCES, ISSUE_TYPES
from pms.org.models import SysDept, SysUser
from pms.project import service as project_service
from pms.project.models import PrjMember, PrjProject, PrjRisk, PrjStage, PrjTask
from pms.project.progress import HealthThresholds, evaluate_health
from pms.project.state import ProjectStatus
from pms.report.metrics import (
    ProjectMetric,
    cost_index,
    delay_days,
    personal_load,
    schedule_index,
    summarize,
    top_delayed,
)
from pms.report.models import StProjectDaily, StWorklogDaily
from pms.system.config_service import ConfigService
from pms.worklog import service as worklog_service
from pms.worklog.models import WlItem, WlWorklog
from pms.worklog.rules import WorklogStatus, workdays_between

_CONFIRMED: Final[str] = "CONFIRMED"

#: 会议类日志（含兼容历史数据的三类会议）——不绑项目、工时只落在主表 `total_hours`
_MEETING_LOG_TYPES: Final[tuple[str, ...]] = (
    "MEETING",
    "MEETING_COMPANY",
    "MEETING_DEPT",
    "MEETING_EXTERNAL",
    "MEETING_PROJECT",
)

#: 工作台「我参与的项目」只展示还在推进的状态，草稿/已交付/终止不占版面
_ACTIVE_PROJECT_RANK: Final[dict[str, int]] = {
    "IN_PROGRESS": 0,
    "SUSPENDED": 1,
    "APPROVED": 2,
    "APPROVING": 3,
}

#: 只有进行中的项目才判定健康度；已交付/关闭的项目不再因为延期与日志率被标红
_HEALTH_ACTIVE: Final[frozenset[str]] = frozenset(
    {"APPROVING", "APPROVED", "IN_PROGRESS", "SUSPENDED"}
)
_HEALTH_TERMINAL: Final[frozenset[str]] = frozenset(
    {"COMPLETED", "ACCEPTED", "REJECTED", "CLOSED", "TERMINATED"}
)

#: 只有已启动项目才检查阶段超期（与 project/progress.py 的阶段状态推进口径一致）
_STAGE_OVERDUE_PROJECT_STATUSES: Final[frozenset[str]] = frozenset(
    {"APPROVED", "IN_PROGRESS", "SUSPENDED"}
)


async def my_todo(session: AsyncSession, context: AuthContext) -> list[dict[str, object]]:
    """工作台「我的待办」：只列菜单里看不到的个人视角事项。

    每项字段：`key` 唯一标识、`label` 标题、`desc` 说明、`count` 数量、
    `path` 点击跳转、`tone` 语义色（primary / warning / danger）。
    数量为 0 的项不返回，前端据此隐藏。
    """
    from pms.change.models import ChgApproval, ChgRequest
    from pms.change.state import ApprovalStatus, ChangeStatus
    from pms.project.state import ProjectStatus, TaskStatus
    from pms.worklog.models import WlReminder
    from pms.worklog.rules import WorklogStatus

    me = context.user_id
    today = date.today()
    items: list[dict[str, object]] = []

    # ① 我负责且未完成的任务：个人推进视角（项目列表里看不到「我的任务」聚合）
    task_count = int(
        (
            await session.execute(
                select(func.count(PrjTask.id)).where(
                    PrjTask.deleted == 0,
                    PrjTask.owner_id == me,
                    PrjTask.status != TaskStatus.DONE,
                )
            )
        ).scalar_one()
    )
    if task_count:
        items.append(
            {
                "key": "my-task",
                "label": "我的任务",
                "desc": "我负责且未完成，进入项目推进进度",
                "count": task_count,
                "path": "/projects",
                "tone": "primary",
            }
        )

    # ② 我负责的进行中项目
    leading = int(
        (
            await session.execute(
                select(func.count(PrjProject.id)).where(
                    PrjProject.deleted == 0,
                    PrjProject.pm_id == me,
                    PrjProject.status.in_(
                        [ProjectStatus.IN_PROGRESS, ProjectStatus.SUSPENDED]
                    ),
                )
            )
        ).scalar_one()
    )
    if leading:
        items.append(
            {
                "key": "my-project",
                "label": "我负责的项目",
                "desc": "进行中 / 已挂起的项目",
                "count": leading,
                "path": "/projects?scope=pm",
                "tone": "primary",
            }
        )

    # ③ 今日日志未填（每天只有 1 条提醒，避免天天挂着变成噪音）
    if context.has_permission("worklog:create"):
        logged = int(
            (
                await session.execute(
                    select(func.count(WlWorklog.id)).where(
                        WlWorklog.deleted == 0,
                        WlWorklog.user_id == me,
                        WlWorklog.log_date == today,
                    )
                )
            ).scalar_one()
        )
        if logged == 0:
            items.append(
                {
                    "key": "log-today",
                    "label": "今日日志未填",
                    "desc": f"{today.isoformat()} 还没有填报记录",
                    "count": 1,
                    "path": "/worklogs",
                    "tone": "warning",
                }
            )

    # ④ 未处理催办
    reminder_count = int(
        (
            await session.execute(
                select(func.count(WlReminder.id)).where(
                    WlReminder.deleted == 0,
                    WlReminder.user_id == me,
                    WlReminder.status == "OPEN",
                )
            )
        ).scalar_one()
    )
    if reminder_count:
        items.append(
            {
                "key": "log-reminder",
                "label": "日志催办",
                "desc": "待补填的日志催办未处理",
                "count": reminder_count,
                "path": "/worklogs?reminders=1",
                "tone": "warning",
            }
        )

    # ⑤ 待确认周报：本周 / 上周自动生成的周报、周总结，等本人核对确认。
    #    只看两周：更早的待确认属于历史积压，放周报页查，不往工作台倒。
    if context.has_permission("weekly:view"):
        from pms.weekly.models import WkWeekly
        from pms.weekly.rules import WeeklyStatus, week_bounds

        weekly_start, _weekly_end = week_bounds(today)
        weekly_since = weekly_start - timedelta(days=7)
        weekly_pending = int(
            (
                await session.execute(
                    select(func.count(WkWeekly.id)).where(
                        WkWeekly.deleted == 0,
                        WkWeekly.user_id == me,
                        WkWeekly.week_start >= weekly_since,
                        WkWeekly.status == WeeklyStatus.GENERATED,
                    )
                )
            ).scalar_one()
        )
        if weekly_pending:
            items.append(
                {
                    "key": "weekly-confirm",
                    "label": "周报待确认",
                    "desc": "本周 / 上周的周报、周总结已生成，核对后确认",
                    "count": weekly_pending,
                    "path": "/weeklies",
                    "tone": "warning",
                }
            )

    # ⑥ 待我确认的日志：我任项目负责人的项目下，别人提交的待确认日志
    if context.has_permission("worklog:confirm"):
        pm_projects = select(PrjProject.id).where(
            PrjProject.deleted == 0, PrjProject.pm_id == me
        )
        log_ids = select(WlItem.worklog_id).where(
            WlItem.deleted == 0, WlItem.project_id.in_(pm_projects)
        )
        pending_logs = int(
            (
                await session.execute(
                    select(func.count(WlWorklog.id)).where(
                        WlWorklog.deleted == 0,
                        WlWorklog.status == WorklogStatus.SUBMITTED,
                        WlWorklog.user_id != me,
                        WlWorklog.id.in_(log_ids),
                    )
                )
            ).scalar_one()
        )
        if pending_logs:
            items.append(
                {
                    "key": "log-confirm",
                    "label": "待我确认日志",
                    "desc": "项目成员已提交，等待确认",
                    "count": pending_logs,
                    "path": "/worklogs?tab=pending",
                    "tone": "danger",
                }
            )

    # ⑦ 待我审批的变更：审批入口未启用时不提示；只算仍在审批中的请求 + 当前待审节点
    if context.has_permission("change:approve"):
        config = ConfigService(session)
        if await config.get_bool("change.approval.enabled"):
            pending = (
                await session.execute(
                    select(ChgApproval.request_id, ChgApproval.seq, ChgApproval.approver_id)
                    .join(ChgRequest, ChgRequest.id == ChgApproval.request_id)
                    .where(
                        ChgApproval.deleted == 0,
                        ChgApproval.status == ApprovalStatus.PENDING,
                        ChgRequest.deleted == 0,
                        ChgRequest.status.in_(
                            [ChangeStatus.SUBMITTED, ChangeStatus.ASSESSED]
                        ),
                    )
                )
            ).all()
            current_seq: dict[int, int] = {}
            for request_id, seq, _approver in pending:
                key = int(request_id)
                current_seq[key] = min(current_seq.get(key, seq), seq)
            mine = {
                int(request_id)
                for request_id, seq, approver in pending
                if approver == me and current_seq[int(request_id)] == seq
            }
            if mine:
                items.append(
                    {
                        "key": "change-approve",
                        "label": "待我审批变更",
                        "desc": "当前节点轮到我处理",
                        "count": len(mine),
                        "path": "/changes",
                        "tone": "danger",
                    }
                )

    # ⑧ 待我审批的立项：排除本人提交的项目（本人提交需由公司领导或其他 PMO 审批）
    if context.has_permission("project:approve"):
        project_conditions = [
            PrjProject.deleted == 0,
            PrjProject.status == ProjectStatus.APPROVING,
            PrjProject.submit_by != me,
        ]
        if context.visible_dept_ids is not None:
            project_conditions.append(
                PrjProject.dept_id.in_(sorted(context.visible_dept_ids))
            )
        pending_projects = int(
            (
                await session.execute(
                    select(func.count(PrjProject.id)).where(*project_conditions)
                )
            ).scalar_one()
        )
        if pending_projects:
            items.append(
                {
                    "key": "project-approve",
                    "label": "待我审批立项",
                    "desc": "项目立项审批中，等待你审批",
                    "count": pending_projects,
                    "path": "/approvals?approvalStatus=PENDING",
                    "tone": "warning",
                }
            )

    return items


async def _gather_in_sessions(
    session: AsyncSession,
    *fns: Callable[[AsyncSession], Awaitable[Any]],
) -> list[Any]:
    """并发执行相互独立的只读查询块, 每个分支使用独立子会话.

    同一 `AsyncSession` 不支持并发执行 SQL; 若调用方会话绑在外部连接上
    (非 AsyncEngine), 则退化为串行执行以保持原事务一致性.
    """
    bind = session.bind
    if not isinstance(bind, AsyncEngine):
        results: list[Any] = []
        for fn in fns:
            results.append(await fn(session))
        return results

    factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
        bind=bind, expire_on_commit=False, autoflush=False
    )

    async def run_one(fn: Callable[[AsyncSession], Awaitable[Any]]) -> Any:
        async with factory() as child:
            return await fn(child)

    return list(await asyncio.gather(*(run_one(fn) for fn in fns)))


async def workbench(session: AsyncSession, context: AuthContext) -> dict[str, object]:
    """工作台首页聚合; EXEC 角色并发附带公司领导看板 (兼容旧调用方)."""
    if "EXEC" in context.roles:
        results = await _gather_in_sessions(
            session,
            lambda s: _personal_workbench(s, context),
            exec_workbench,
        )
        result: dict[str, object] = results[0]
        result["execBoard"] = results[1]
        return result
    return await _personal_workbench(session, context)


async def _personal_workbench(
    session: AsyncSession, context: AuthContext
) -> dict[str, object]:
    """个人工作台聚合：统计、我参与的项目、我负责的问题、催办与相关动态。

    口径固定在「与我相关」：项目取成员 / 负责人 / 总监关系，问题取负责人，
    动态取我参与项目下我负责、我提报或我操作的事件。聚合本身不做全公司汇总，
    全公司动态走 `/reports/activities?scope=company` 按权限单独提供。
    """
    from pms.issue.models import IssIssue
    from pms.issue.state import IssueStatus
    from pms.project.models import PrjDirector, PrjMember
    from pms.system.models import SysNotice
    from pms.worklog.models import WlReminder

    me = context.user_id
    today = date.today()
    week_start = today - timedelta(days=today.weekday())
    month_start = today.replace(day=1)

    # 未读指派通知：工作台项目/问题行显示「新」，点开条目后前端按 noticeId 标记已读
    assignment_notices: dict[tuple[str, int], str] = {}
    notice_rows = await session.execute(
        select(SysNotice.biz_type, SysNotice.biz_id, SysNotice.id).where(
            SysNotice.receiver_id == me,
            SysNotice.deleted == 0,
            SysNotice.read_status == 0,
            SysNotice.notice_type == "ASSIGN",
        )
    )
    for biz_type, biz_id, notice_id in notice_rows.all():
        # 问题通知细分为 ISSUE_BUG / ISSUE_PROD 便于点击跳转，工作台统一按 ISSUE 聚合
        key_type = "ISSUE" if str(biz_type).startswith("ISSUE") else str(biz_type)
        assignment_notices[(key_type, int(biz_id))] = str(notice_id)

    # ① 我参与的项目：项目负责人、在职成员、项目总监
    member_project_ids = select(PrjMember.project_id).where(
        PrjMember.user_id == me,
        PrjMember.deleted == 0,
        PrjMember.status == "ACTIVE",
    )
    director_project_ids = select(PrjDirector.project_id).where(
        PrjDirector.user_id == me, PrjDirector.deleted == 0
    )
    projects = list(
        (
            await session.execute(
                select(PrjProject)
                .where(
                    PrjProject.deleted == 0,
                    or_(
                        PrjProject.pm_id == me,
                        PrjProject.id.in_(member_project_ids),
                        PrjProject.id.in_(director_project_ids),
                    ),
                )
                .order_by(PrjProject.update_time.desc(), PrjProject.id.desc())
            )
        )
        .scalars()
        .all()
    )
    project_ids = [int(project.id) for project in projects]

    # 我的组内角色（一人多角色按逗号拆分），项目行上展示
    member_roles: dict[int, list[str]] = {}
    if project_ids:
        role_rows = await session.execute(
            select(PrjMember.project_id, PrjMember.role_in_project).where(
                PrjMember.user_id == me,
                PrjMember.deleted == 0,
                PrjMember.status == "ACTIVE",
            )
        )
        for project_id, role_text in role_rows.all():
            member_roles.setdefault(int(project_id), []).extend(
                project_service.split_member_roles(role_text)
            )
    director_ids = set(
        int(item)
        for item in (
            await session.execute(
                select(PrjDirector.project_id).where(
                    PrjDirector.user_id == me, PrjDirector.deleted == 0
                )
            )
        )
        .scalars()
        .all()
    )

    active_projects = [
        project for project in projects if str(project.status) in _ACTIVE_PROJECT_RANK
    ]
    active_projects.sort(
        key=lambda project: (
            _ACTIVE_PROJECT_RANK[str(project.status)],
            project.plan_end or date.max,
            -int(project.id),
        )
    )
    shown_projects = active_projects[:6]

    pm_names: dict[int, str] = {}
    pm_ids = {int(project.pm_id) for project in shown_projects if project.pm_id}
    if pm_ids:
        pm_rows = await session.execute(
            select(SysUser.id, SysUser.real_name, SysUser.username).where(
                SysUser.id.in_(pm_ids)
            )
        )
        pm_names = {
            int(user_id): str(real_name or username)
            for user_id, real_name, username in pm_rows.all()
        }

    def role_text(project: PrjProject) -> str:
        """我的项目角色：负责人优先，其次是组内角色 + 项目总监。"""
        if int(project.pm_id or 0) == me:
            return "项目经理"
        text = project_service.member_role_text(
            ",".join(member_roles.get(int(project.id), []))
        )
        if int(project.id) in director_ids and "总监" not in text:
            text = f"{text} / 项目总监" if text else "项目总监"
        return text or "成员"

    # 项目行上的「待处理 Bug / 生产问题」角标：只统计未关闭，按类型分组一次取回
    shown_project_ids = [int(project.id) for project in shown_projects]
    project_issue_counts: dict[int, dict[str, int]] = {
        project_id: {"BUG": 0, "PROD": 0} for project_id in shown_project_ids
    }
    if shown_project_ids:
        project_issue_rows = await session.execute(
            select(IssIssue.project_id, IssIssue.issue_type, func.count(IssIssue.id))
            .where(
                IssIssue.deleted == 0,
                IssIssue.project_id.in_(shown_project_ids),
                IssIssue.status != IssueStatus.CLOSED,
            )
            .group_by(IssIssue.project_id, IssIssue.issue_type)
        )
        for project_id, issue_type, count in project_issue_rows.all():
            bucket = project_issue_counts.get(int(project_id))
            if bucket is not None:
                bucket[str(issue_type or "BUG")] = int(count or 0)

    def overdue_days(project: PrjProject) -> int:
        """计划结束日已过且项目仍在推进时返回延期天数，供前端标红。"""
        if not project.plan_end or str(project.status) not in _ACTIVE_PROJECT_RANK:
            return 0
        return max((today - project.plan_end).days, 0)

    # ② 我负责的问题：按类型统计未关闭 / 已关闭，列表只取未关闭的前 5 条
    issue_counts: dict[str, dict[str, int]] = {
        "BUG": {"open": 0, "closed": 0},
        "PROD": {"open": 0, "closed": 0},
    }
    count_rows = await session.execute(
        select(IssIssue.issue_type, IssIssue.status, func.count(IssIssue.id))
        .where(IssIssue.deleted == 0, IssIssue.owner_id == me)
        .group_by(IssIssue.issue_type, IssIssue.status)
    )
    for issue_type, status, count in count_rows.all():
        bucket = issue_counts.setdefault(str(issue_type or "BUG"), {"open": 0, "closed": 0})
        if str(status) == IssueStatus.CLOSED:
            bucket["closed"] += int(count or 0)
        else:
            bucket["open"] += int(count or 0)

    async def my_issues(issue_type: str) -> list[IssIssue]:
        """我负责且未关闭的问题：紧急/高优先，其次按最近更新。"""
        rows = await session.execute(
            select(IssIssue)
            .where(
                IssIssue.deleted == 0,
                IssIssue.owner_id == me,
                IssIssue.issue_type == issue_type,
                IssIssue.status != IssueStatus.CLOSED,
            )
            .order_by(
                case(
                    (IssIssue.severity == "URGENT", 0),
                    (IssIssue.severity == "HIGH", 1),
                    (IssIssue.severity == "MEDIUM", 2),
                    else_=3,
                ),
                IssIssue.update_time.desc(),
                IssIssue.id.desc(),
            )
            .limit(5)
        )
        return list(rows.scalars().all())

    bug_rows = await my_issues("BUG")
    prod_rows = await my_issues("PROD")
    issue_project_ids = {
        int(issue.project_id) for issue in [*bug_rows, *prod_rows] if issue.project_id
    }
    issue_project_names: dict[int, str] = {}
    if issue_project_ids:
        name_rows = await session.execute(
            select(PrjProject.id, PrjProject.project_name).where(
                PrjProject.id.in_(issue_project_ids)
            )
        )
        issue_project_names = {
            int(project_id): str(name) for project_id, name in name_rows.all()
        }

    def issue_item(issue: IssIssue) -> dict[str, object]:
        due = issue.expect_finish_date
        if isinstance(due, datetime):
            due = due.date()
        overdue_days = (
            max((today - due).days, 0)
            if due is not None and str(issue.status) != IssueStatus.CLOSED
            else 0
        )
        return {
            "id": str(issue.id),
            "issueNo": issue.issue_no,
            "title": issue.title,
            "status": issue.status,
            "severity": issue.severity,
            "priority": issue.priority,
            "projectName": issue_project_names.get(int(issue.project_id or 0), ""),
            "expectFinishDate": due.isoformat() if due is not None else "",
            "overdueDays": overdue_days,
            "updateTime": (
                issue.update_time.strftime("%Y-%m-%d %H:%M")
                if isinstance(issue.update_time, datetime)
                else ""
            ),
            "noticeId": assignment_notices.get(("ISSUE", int(issue.id)), ""),
        }

    # ③ 本月 / 本周日志与会议：量不大，拉回日期与类型后在内存里分桶
    log_rows = await session.execute(
        select(WlWorklog.log_type, WlWorklog.log_date).where(
            WlWorklog.deleted == 0,
            WlWorklog.user_id == me,
            WlWorklog.log_date >= month_start,
            WlWorklog.log_date <= today,
        )
    )
    month_logs = 0
    week_logs = 0
    month_meetings = 0
    week_meetings = 0
    for log_type, log_date in log_rows.all():
        month_logs += 1
        in_week = bool(log_date) and log_date >= week_start
        if in_week:
            week_logs += 1
        if str(log_type or "").upper() in _MEETING_LOG_TYPES:
            month_meetings += 1
            if in_week:
                week_meetings += 1

    # ④ 日志催办：只取本人待处理，明细最多 5 条，数量单独给出
    reminder_rows = list(
        (
            await session.execute(
                select(WlReminder)
                .where(
                    WlReminder.deleted == 0,
                    WlReminder.user_id == me,
                    WlReminder.status == "OPEN",
                )
                .order_by(WlReminder.log_date.desc(), WlReminder.id.desc())
            )
        )
        .scalars()
        .all()
    )
    reminders = [
        {
            "id": str(row.id),
            "logDate": row.log_date.isoformat() if row.log_date else "",
            "content": row.content,
            "remindType": row.remind_type,
            "createTime": (
                row.create_time.strftime("%Y-%m-%d %H:%M")
                if isinstance(row.create_time, datetime)
                else ""
            ),
        }
        for row in reminder_rows[:5]
    ]

    # ⑤ 最新动态：默认只看与我相关的问题操作；全公司视角由独立接口按权限提供
    activities = await _issue_activities(session, context)

    result: dict[str, object] = {
        "stats": {
            "projectActive": len(active_projects),
            "projectRunning": sum(
                1 for project in active_projects if str(project.status) == ProjectStatus.IN_PROGRESS
            ),
            "bugOpen": issue_counts["BUG"]["open"],
            "bugClosed": issue_counts["BUG"]["closed"],
            "prodOpen": issue_counts["PROD"]["open"],
            "prodClosed": issue_counts["PROD"]["closed"],
            "monthWorklogs": month_logs,
            "weekWorklogs": week_logs,
            "monthMeetings": month_meetings,
            "weekMeetings": week_meetings,
        },
        "projects": [
            {
                "id": str(project.id),
                "code": project.project_code,
                "name": project.project_name,
                "status": project.status,
                "health": project.health,
                "progress": float(project.progress or 0),
                "planEnd": project.plan_end.isoformat() if project.plan_end else "",
                "myRole": role_text(project),
                "pmName": pm_names.get(int(project.pm_id or 0), ""),
                "bugOpen": project_issue_counts[int(project.id)]["BUG"],
                "prodOpen": project_issue_counts[int(project.id)]["PROD"],
                "overdueDays": overdue_days(project),
                "noticeId": assignment_notices.get(("PROJECT", int(project.id)), ""),
            }
            for project in shown_projects
        ],
        "bugs": [issue_item(issue) for issue in bug_rows],
        "prodIssues": [issue_item(issue) for issue in prod_rows],
        "reminders": reminders,
        "reminderTotal": len(reminder_rows),
        "activities": activities,
    }
    return result


def _exec_date(value: object) -> date | None:
    """把日期列值统一转成 date（兼容 date / datetime / 字符串）。"""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


async def exec_workbench(session: AsyncSession) -> dict[str, object]:
    """公司领导 (EXEC) 专属工作台聚合: 全公司交付、问题、阶段排期与近 7 天工时.

    只读统计全公司口径，不受「我参与的项目 / 我负责的问题」限制；
    项目下钻明细直接随聚合返回未结项项目全量（量级小），由前端按月份/逾期筛选。
    独立查询块用独立子会话并发执行 (同一 AsyncSession 不支持并发 SQL).
    """
    from pms.issue.state import IssueStatus
    from pms.project.progress import plan_stage_status

    today = date.today()
    month_start = today.replace(day=1)
    next_month_start = (month_start + timedelta(days=32)).replace(day=1)
    after_next_month_start = (next_month_start + timedelta(days=32)).replace(day=1)
    month_start_s = month_start.isoformat()
    next_month_start_s = next_month_start.isoformat()
    after_next_month_start_s = after_next_month_start.isoformat()
    today_s = today.isoformat()

    week_start = today - timedelta(days=today.weekday())
    week_start_dt = datetime(week_start.year, week_start.month, week_start.day)
    log_start = today - timedelta(days=6)
    issue_status_closed = str(IssueStatus.CLOSED)
    open_project_statuses = (
        str(ProjectStatus.IN_PROGRESS),
        str(ProjectStatus.SUSPENDED),
        str(ProjectStatus.APPROVED),
    )

    def brief_issue(issue: IssIssue, project_names: dict[int, str]) -> dict[str, object]:
        due = _exec_date(issue.expect_finish_date)
        return {
            "id": str(issue.id),
            "issueType": str(issue.issue_type or "BUG"),
            "issueNo": str(issue.issue_no or ""),
            "title": str(issue.title or ""),
            "status": str(issue.status or "OPEN"),
            "severity": str(issue.severity or "MEDIUM"),
            "priority": str(issue.priority or "MEDIUM"),
            "projectName": project_names.get(int(issue.project_id or 0), ""),
            "overdueDays": (today - due).days if due and due < today else 0,
            "updateTime": (
                issue.update_time.strftime("%Y-%m-%d %H:%M")
                if isinstance(issue.update_time, datetime)
                else ""
            ),
        }

    async def load_projects(s: AsyncSession) -> list[PrjProject]:
        rows = (
            await s.execute(
                select(PrjProject).where(
                    PrjProject.deleted == 0,
                    PrjProject.status.in_(open_project_statuses),
                )
            )
        ).scalars().all()
        return list(rows)

    async def load_stages(s: AsyncSession) -> dict[str, object]:
        stage_rows = (
            await s.execute(
                select(PrjStage, PrjProject.id, PrjProject.project_name, PrjProject.status)
                .join(PrjProject, PrjProject.id == PrjStage.project_id)
                .where(
                    PrjStage.deleted == 0,
                    PrjStage.status != "CANCELLED",
                    PrjProject.deleted == 0,
                    PrjProject.status == str(ProjectStatus.IN_PROGRESS),
                    PrjStage.plan_start.isnot(None),
                    PrjStage.plan_end.isnot(None),
                )
                .order_by(PrjStage.plan_start.asc(), PrjStage.id.asc())
            )
        ).all()
        owner_ids = {int(stage.owner_id) for stage, _, _, _ in stage_rows if stage.owner_id}
        owner_names: dict[int, str] = {}
        if owner_ids:
            owner_rows = await s.execute(
                select(SysUser.id, SysUser.real_name).where(SysUser.id.in_(owner_ids))
            )
            owner_names = {int(uid): str(name or "") for uid, name in owner_rows.all()}

        stages_payload: list[dict[str, object]] = []
        for stage, project_id, project_name, project_status in stage_rows:
            plan_s = _exec_date(stage.plan_start)
            plan_e = _exec_date(stage.plan_end)
            if not plan_s or not plan_e:
                continue
            display_status = plan_stage_status(
                status=str(stage.status or ""),
                plan_start=stage.plan_start,
                project_status=str(project_status or ""),
            )
            stages_payload.append(
                {
                    "stageId": str(stage.id),
                    "projectId": str(project_id),
                    "projectName": str(project_name or ""),
                    "stageName": str(stage.stage_name or ""),
                    "ownerId": str(stage.owner_id or 0),
                    "ownerName": owner_names.get(int(stage.owner_id or 0), ""),
                    "planStart": plan_s.isoformat(),
                    "planEnd": plan_e.isoformat(),
                    "actualStart": (
                        actual_s.isoformat()
                        if (actual_s := _exec_date(stage.actual_start))
                        else ""
                    ),
                    "status": str(display_status),
                    "progress": round(project_service.stage_plan_progress(stage, today), 1),
                }
            )
        return {"stages": stages_payload}

    async def load_issue_overview(s: AsyncSession) -> dict[str, object]:
        # 单次覆盖索引扫描 + 条件聚合替代原先 open/closed、本周新增、本周关闭 3 次分组扫描
        issue_summary_rows = await s.execute(
            select(
                IssIssue.issue_type,
                func.sum(case((IssIssue.status != issue_status_closed, 1), else_=0)),
                func.sum(case((IssIssue.status == issue_status_closed, 1), else_=0)),
                func.sum(case((IssIssue.create_time >= week_start_dt, 1), else_=0)),
                func.sum(
                    case(
                        (
                            and_(
                                IssIssue.status == issue_status_closed,
                                IssIssue.close_date >= week_start_dt,
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
            )
            .where(IssIssue.deleted == 0)
            .group_by(IssIssue.issue_type)
        )
        open_issue_counts: dict[str, int] = {}
        closed_issue_counts: dict[str, int] = {}
        week_new_counts: dict[str, int] = {}
        week_closed_counts: dict[str, int] = {}
        for issue_type, open_cnt, closed_cnt, new_cnt, wclosed_cnt in issue_summary_rows.all():
            key = str(issue_type or "BUG")
            open_issue_counts[key] = open_issue_counts.get(key, 0) + int(open_cnt or 0)
            closed_issue_counts[key] = closed_issue_counts.get(key, 0) + int(closed_cnt or 0)
            week_key = str(issue_type)
            week_new_counts[week_key] = week_new_counts.get(week_key, 0) + int(new_cnt or 0)
            week_closed_counts[week_key] = (
                week_closed_counts.get(week_key, 0) + int(wclosed_cnt or 0)
            )

        top_issue_rows: list[IssIssue] = []
        for issue_type in ("BUG", "PROD"):
            rows = (
                await s.execute(
                    select(IssIssue)
                    .where(
                        IssIssue.deleted == 0,
                        IssIssue.issue_type == issue_type,
                        IssIssue.status != issue_status_closed,
                    )
                    .order_by(
                        case(
                            (IssIssue.severity == "URGENT", 0),
                            (IssIssue.severity == "HIGH", 1),
                            (IssIssue.severity == "MEDIUM", 2),
                            else_=3,
                        ),
                        IssIssue.create_time.desc(),
                        IssIssue.id.desc(),
                    )
                    .limit(8)
                )
            ).scalars().all()
            top_issue_rows.extend(rows)

        issue_project_ids = {
            int(issue.project_id) for issue in top_issue_rows if issue.project_id
        }
        issue_project_names: dict[int, str] = {}
        if issue_project_ids:
            name_rows = await s.execute(
                select(PrjProject.id, PrjProject.project_name).where(
                    PrjProject.id.in_(issue_project_ids)
                )
            )
            issue_project_names = {int(pid): str(name or "") for pid, name in name_rows.all()}

        return {
            "openIssueCounts": open_issue_counts,
            "closedIssueCounts": closed_issue_counts,
            "weekNewCounts": week_new_counts,
            "weekClosedCounts": week_closed_counts,
            "topBugs": [
                brief_issue(i, issue_project_names)
                for i in top_issue_rows
                if str(i.issue_type) == "BUG"
            ],
            "topProdIssues": [
                brief_issue(i, issue_project_names)
                for i in top_issue_rows
                if str(i.issue_type) == "PROD"
            ],
        }

    async def load_worklog_summary(s: AsyncSession) -> dict[str, object]:
        # 近 7 天日志工时: 按日志归属日期 log_date 统计非草稿; 附带最新提交时间提示同步状态
        log_where = (
            WlWorklog.deleted == 0,
            WlWorklog.status != WorklogStatus.DRAFT,
            WlWorklog.log_date >= log_start,
            WlWorklog.log_date <= today,
        )
        summary_row = (
            await s.execute(
                select(
                    func.count(WlWorklog.id),
                    func.count(func.distinct(WlWorklog.user_id)),
                    func.coalesce(func.sum(WlWorklog.total_hours), 0),
                ).where(*log_where)
            )
        ).one()
        last_submit = (
            await s.execute(
                select(func.max(WlWorklog.submit_at)).where(WlWorklog.deleted == 0)
            )
        ).scalar_one_or_none()
        top_log_rows = (
            await s.execute(
                select(
                    WlWorklog.project_id,
                    PrjProject.project_name,
                    func.coalesce(func.sum(WlWorklog.total_hours), 0),
                )
                .join(PrjProject, PrjProject.id == WlWorklog.project_id)
                .where(*log_where, WlWorklog.project_id > 0, PrjProject.deleted == 0)
                .group_by(WlWorklog.project_id, PrjProject.project_name)
                .order_by(func.sum(WlWorklog.total_hours).desc())
                .limit(5)
            )
        ).all()
        return {
            "worklog": {
                "count": int(summary_row[0] or 0),
                "users": int(summary_row[1] or 0),
                "hours": float(summary_row[2] or 0),
                "lastSubmitAt": (
                    last_submit.strftime("%Y-%m-%d %H:%M")
                    if isinstance(last_submit, datetime)
                    else ""
                ),
                "topProjects": [
                    {
                        "projectId": str(pid),
                        "projectName": str(pname or "未命名项目"),
                        "hours": round(float(hours or 0), 1),
                    }
                    for pid, pname, hours in top_log_rows
                ],
            }
        }

    # 第一阶段: 互不依赖的项目基础列表 / 阶段排期 / 问题概览 / 工时概览 4 路并发
    phase1 = await _gather_in_sessions(
        session,
        load_projects,
        load_stages,
        load_issue_overview,
        load_worklog_summary,
    )
    project_rows: list[PrjProject] = phase1[0]
    stage_part: dict[str, Any] = phase1[1]
    issue_part: dict[str, Any] = phase1[2]
    worklog_part: dict[str, Any] = phase1[3]
    project_ids = [int(p.id) for p in project_rows]
    pm_ids = {int(p.pm_id) for p in project_rows if p.pm_id}

    # 第二阶段: 依赖 project_ids 的名称 / 未关闭问题数 / 计划进度 / 累计工时 4 路并发
    async def load_pm_names(s: AsyncSession) -> dict[int, str]:
        if not pm_ids:
            return {}
        rows = await s.execute(
            select(SysUser.id, SysUser.real_name).where(SysUser.id.in_(pm_ids))
        )
        return {int(uid): str(name or "") for uid, name in rows.all()}

    async def load_project_issues(s: AsyncSession) -> dict[str, dict[int, int]]:
        proj_issue_rows = await s.execute(
            select(IssIssue.project_id, IssIssue.issue_type, func.count(IssIssue.id))
            .where(
                IssIssue.deleted == 0,
                IssIssue.project_id.in_(project_ids or [0]),
                IssIssue.status != issue_status_closed,
            )
            .group_by(IssIssue.project_id, IssIssue.issue_type)
        )
        bug_counts: dict[int, int] = {}
        prod_counts: dict[int, int] = {}
        for pid, itype, cnt in proj_issue_rows.all():
            if str(itype) == "PROD":
                prod_counts[int(pid)] = int(cnt or 0)
            else:
                bug_counts[int(pid)] = int(cnt or 0)
        return {"bug": bug_counts, "prod": prod_counts}

    async def load_progress(s: AsyncSession) -> dict[int, float]:
        # 项目进度与详情/列表页同口径: 按阶段日历计划进度加权实时计算 (不读库里的历史旧值)
        return await project_service.preview_progress_map(s, set(project_ids))

    async def load_actual_hours(s: AsyncSession) -> dict[int, float]:
        # 项目累计实际工时: 与项目详情页同口径 (已生效日志明细汇总)
        return await worklog_service.project_actual_hours_map(s, project_ids)

    phase2 = await _gather_in_sessions(
        session,
        load_pm_names,
        load_project_issues,
        load_progress,
        load_actual_hours,
    )
    pm_names: dict[int, str] = phase2[0]
    proj_issue_part: dict[str, dict[int, int]] = phase2[1]
    project_progress_map: dict[int, float] = phase2[2]
    actual_hours_map: dict[int, float] = phase2[3]
    proj_bug_counts = proj_issue_part["bug"]
    proj_prod_counts = proj_issue_part["prod"]

    projects_payload: list[dict[str, object]] = []
    for project in project_rows:
        plan_end = _exec_date(project.plan_end)
        plan_start = _exec_date(project.plan_start)
        plan_end_s = plan_end.isoformat() if plan_end else ""
        pid = int(project.id)
        projects_payload.append(
            {
                "id": str(pid),
                "code": str(project.project_code or ""),
                "name": str(project.project_name or ""),
                "status": str(project.status or ""),
                "health": str(project.health or "GREEN"),
                "progress": float(project_progress_map.get(pid, 0.0)),
                "planStart": plan_start.isoformat() if plan_start else "",
                "planEnd": plan_end_s,
                "pmName": pm_names.get(int(project.pm_id or 0), ""),
                "overdueDays": (today - plan_end).days if plan_end and plan_end < today else 0,
                "bugOpen": proj_bug_counts.get(pid, 0),
                "prodOpen": proj_prod_counts.get(pid, 0),
                "actualHours": round(float(actual_hours_map.get(pid, 0.0)), 1),
            }
        )

    month_items = [
        p for p in projects_payload if month_start_s <= str(p["planEnd"]) < next_month_start_s
    ]
    next_month_items = [
        p
        for p in projects_payload
        if next_month_start_s <= str(p["planEnd"]) < after_next_month_start_s
    ]
    open_issue_counts: dict[str, int] = issue_part["openIssueCounts"]
    closed_issue_counts: dict[str, int] = issue_part["closedIssueCounts"]
    week_new_counts: dict[str, int] = issue_part["weekNewCounts"]
    week_closed_counts: dict[str, int] = issue_part["weekClosedCounts"]
    top_bugs: list[dict[str, object]] = issue_part["topBugs"]
    top_prods: list[dict[str, object]] = issue_part["topProdIssues"]
    stages_payload: list[dict[str, object]] = stage_part["stages"]
    worklog_payload: dict[str, Any] = worklog_part["worklog"]

    return {
        "stats": {
            "projectRunning": sum(
                1
                for p in projects_payload
                if p["status"] == str(ProjectStatus.IN_PROGRESS)
            ),
            "monthDelivery": len(month_items),
            "monthOverdue": sum(1 for p in month_items if str(p["planEnd"]) < today_s),
            "nextMonthDelivery": len(next_month_items),
            "overdueTotal": sum(
                1
                for p in projects_payload
                if str(p["planEnd"]) and str(p["planEnd"]) < today_s
            ),
            "bugOpen": open_issue_counts.get("BUG", 0),
            "bugClosedTotal": closed_issue_counts.get("BUG", 0),
            "bugWeekNew": week_new_counts.get("BUG", 0),
            "bugWeekClosed": week_closed_counts.get("BUG", 0),
            "prodOpen": open_issue_counts.get("PROD", 0),
            "prodClosedTotal": closed_issue_counts.get("PROD", 0),
            "prodWeekNew": week_new_counts.get("PROD", 0),
            "prodWeekClosed": week_closed_counts.get("PROD", 0),
        },
        "projects": projects_payload,
        "topBugs": top_bugs,
        "topProdIssues": top_prods,
        "stages": stages_payload,
        "worklog": worklog_payload,
    }


async def issue_activities(
    session: AsyncSession,
    context: AuthContext,
    *,
    company: bool = False,
    limit: int = 12,
) -> list[dict[str, object]]:
    """最新动态：`company=True` 看全公司问题事件。

    问题单本身已对全部登录用户可见（`issue:view`），动态只做事件聚合，
    不再额外限制公司范围；接口层仍统一要求 `report:view`。
    """
    return await _issue_activities(session, context, company=company, limit=limit)


async def _issue_activities(
    session: AsyncSession,
    context: AuthContext,
    *,
    company: bool = False,
    limit: int = 12,
) -> list[dict[str, object]]:
    """问题操作动态：建单 / 解决 / 重开 / 指派，字段级编辑不进入列表。

    `company=False` 只看与我相关的事件（我参与的项目 + 我负责 / 提报 / 操作），
    这也是工作台默认口径；`company=True` 只在通过权限校验后使用。
    """
    from pms.issue.models import IssIssue, IssLog
    from pms.issue.state import IssueStatus
    from pms.project.models import PrjDirector, PrjMember

    me = context.user_id
    conditions: list[object] = [
        IssLog.deleted == 0,
        IssIssue.deleted == 0,
        or_(
            IssLog.action.in_(["CREATE", "DELETE", "REJECT"]),
            and_(IssLog.action == "STATUS", IssLog.field == "status"),
            and_(IssLog.action == "UPDATE", IssLog.field == "ownerId"),
        ),
    ]

    if not company:
        member_projects = select(PrjMember.project_id).where(
            PrjMember.user_id == me,
            PrjMember.deleted == 0,
            PrjMember.status == "ACTIVE",
        )
        director_projects = select(PrjDirector.project_id).where(
            PrjDirector.user_id == me, PrjDirector.deleted == 0
        )
        pm_projects = select(PrjProject.id).where(
            PrjProject.pm_id == me, PrjProject.deleted == 0
        )
        conditions.append(
            or_(
                IssLog.operator_id == me,
                IssIssue.owner_id == me,
                IssIssue.reporter_id == me,
                IssIssue.project_id.in_(member_projects),
                IssIssue.project_id.in_(director_projects),
                IssIssue.project_id.in_(pm_projects),
            )
        )

    feed_rows = (
        await session.execute(
            select(
                IssLog.id,
                IssLog.operator_id,
                IssLog.action,
                IssLog.field,
                IssLog.new_value,
                IssLog.create_time,
                IssIssue.id,
                IssIssue.issue_type,
                IssIssue.issue_no,
                IssIssue.title,
            )
            .join(IssIssue, IssIssue.id == IssLog.issue_id)
            # 日志量大时优化器会先全扫问题表再排序，强制按操作时间倒序索引扫描，
            # 凑够 limit 条即停，避免全表 filesort
            .with_hint(IssLog, "FORCE INDEX (ix_t_iss_issue_log_time)", "mysql")
            .where(*conditions)
            .order_by(IssLog.create_time.desc(), IssLog.id.desc())
            .limit(limit)
        )
    ).all()

    operator_names: dict[int, str] = {}
    operator_ids = {int(row[1]) for row in feed_rows if row[1]}
    if operator_ids:
        user_rows = await session.execute(
            select(SysUser.id, SysUser.real_name, SysUser.username).where(
                SysUser.id.in_(operator_ids)
            )
        )
        operator_names = {
            int(user_id): str(real_name or username)
            for user_id, real_name, username in user_rows.all()
        }

    def action_meta(action: str, field: str, new_value: str) -> tuple[str, str]:
        """操作日志 → 人话 + 语义色（前端只负责渲染，不再判断业务动作）。"""
        if action == "CREATE":
            return "创建了", "primary"
        if action == "DELETE":
            return "删除了", "danger"
        if action == "STATUS":
            if new_value == IssueStatus.CLOSED:
                return "解决了", "success"
            return "重新打开了", "danger"
        if action == "REJECT":
            return "驳回了", "danger"
        if action == "UPDATE" and field == "ownerId":
            return "指派了", "purple"
        return "更新了", "info"

    activities: list[dict[str, object]] = []
    for (
        log_id,
        operator_id,
        action,
        field,
        new_value,
        create_time,
        issue_id,
        issue_type,
        issue_no,
        title,
    ) in feed_rows:
        verb, tone = action_meta(str(action or ""), str(field or ""), str(new_value or ""))
        activities.append(
            {
                "id": str(log_id),
                "operatorName": operator_names.get(int(operator_id or 0), "有人"),
                "action": verb,
                "tone": tone,
                "issueType": issue_type,
                "typeLabel": "生产问题" if str(issue_type) == "PROD" else "Bug",
                "issueId": str(issue_id),
                "issueNo": issue_no,
                "title": title,
                "time": (
                    create_time.strftime("%Y-%m-%d %H:%M")
                    if isinstance(create_time, datetime)
                    else ""
                ),
            }
        )
    return activities


async def _health_thresholds(config: ConfigService) -> HealthThresholds:
    """读取健康度阈值参数（08 §2.4，全部后台可调）。"""
    return HealthThresholds(
        spi_red=await config.get_float("health.spi.red"),
        spi_yellow=await config.get_float("health.spi.yellow"),
        cpi_yellow=await config.get_float("health.cpi.yellow"),
        delay_red_days=await config.get_int("health.delay.redDays"),
        delay_yellow_days=await config.get_int("health.delay.yellowDays"),
        risk_high_open=await config.get_bool("health.risk.high.open"),
        log_fill_rate_red=await config.get_float("health.logFillRate.red"),
        log_fill_rate_yellow=await config.get_float("health.logFillRate.yellow"),
        open_issue_yellow=await config.get_int("health.openIssue.yellow"),
        # 各维度开关：关闭后该指标不参与健康度判定
        spi_enabled=await config.get_bool("health.spi.enabled"),
        cpi_enabled=await config.get_bool("health.cpi.enabled"),
        delay_enabled=await config.get_bool("health.delay.enabled"),
        log_fill_rate_enabled=await config.get_bool("health.logFillRate.enabled"),
        open_issue_enabled=await config.get_bool("health.openIssue.enabled"),
    )


async def _stage_overdue_projects(
    session: AsyncSession, project_ids: set[int] | list[int]
) -> set[int]:
    """存在未完成且已过计划结束日的阶段的项目 ID 集合（批量查询）。"""
    ids = {int(project_id) for project_id in project_ids if project_id}
    if not ids:
        return set()
    rows = await session.execute(
        select(PrjStage.project_id)
        .where(
            PrjStage.project_id.in_(ids),
            PrjStage.deleted == 0,
            PrjStage.status.notin_(["DONE", "CANCELLED"]),
            PrjStage.plan_end.is_not(None),
            PrjStage.plan_end < date.today(),
        )
        .distinct()
    )
    return {int(project_id) for (project_id,) in rows.all()}


def _build_metric(
    project: PrjProject,
    *,
    planned_hours: float,
    actual_hours: float,
    risk_open: int,
    issue_open: int,
    change_count: int,
    log_fill_rate: float,
    thresholds: HealthThresholds,
    stage_overdue: bool = False,
) -> ProjectMetric:
    """按已聚合好的分项计算项目指标（不落库，单项目与批量看板共用同一口径）。"""
    progress = float(project.progress)
    start_date = project.plan_start
    if start_date is not None and not isinstance(start_date, date):
        start_date = date.fromisoformat(str(start_date))
    spi = schedule_index(planned_hours, progress, project.plan_start, project.plan_end)
    cpi = cost_index(planned_hours, actual_hours, progress)
    terminal = str(project.status) in _HEALTH_TERMINAL
    # 已交付/关闭/终止的项目不再计延期，健康度固定为健康（与项目列表口径一致）
    delayed = 0 if terminal else delay_days(project.plan_end)
    # 未到计划开始日：还没有考核基准，暂按健康处理（否则新立项项目因无日志直接被判红）
    if terminal or (start_date is not None and date.today() < start_date):
        health = "GREEN"
    else:
        health = evaluate_health(
            spi_value=spi,
            cpi_value=cpi,
            delay_days=delayed,
            high_risk_open=risk_open > 0,
            log_fill_rate=log_fill_rate,
            open_issue_count=issue_open,
            thresholds=thresholds,
        )
    # 任一未完成阶段已过计划结束日：健康度至少判黄（已判红则保持红）
    if (
        not terminal
        and stage_overdue
        and thresholds.delay_enabled
        and str(project.status) in _STAGE_OVERDUE_PROJECT_STATUSES
        and health == "GREEN"
    ):
        health = "YELLOW"
    return ProjectMetric(
        project_id=project.id,
        project_name=project.project_name,
        dept_id=project.dept_id,
        status=project.status,
        health=str(health),
        progress=progress,
        spi=spi,
        cpi=cpi,
        delay_days=delayed,
        planned_hours=planned_hours,
        actual_hours=actual_hours,
        risk_open=risk_open,
        issue_open=issue_open,
        change_count=change_count,
        log_fill_rate=log_fill_rate,
        stage_overdue=stage_overdue,
    )


async def project_metric(
    session: AsyncSession, project: PrjProject, actual_hours: float | None = None
) -> ProjectMetric:
    """计算单个项目指标（进度、SPI/CPI、健康度、风险、变更、填写率）。

    实际工时口径：**已生效日志明细汇总**（`worklog_service.project_actual_hours`），
    任务实际工时只是它的下钻视图，因此没建任务的项目同样有实际工时。
    批量场景（看板、日聚合）走 `_metrics_of`，一次批量查询后再调用 `_build_metric`。
    """
    tasks = await project_service.list_tasks(session, project.id)
    planned = float(sum(float(task.plan_hours) for task in tasks))
    actual = (
        float(actual_hours)
        if actual_hours is not None
        else await worklog_service.project_actual_hours(session, project.id)
    )
    start_date = project.plan_start
    if start_date is not None and not isinstance(start_date, date):
        start_date = date.fromisoformat(str(start_date))

    # 注意：结果必须立即取值，后续 await 会关闭上一个 Result
    risk_open = int(
        (
            await session.execute(
                select(func.count(PrjRisk.id)).where(
                    PrjRisk.project_id == project.id,
                    PrjRisk.risk_type == "RISK",
                    PrjRisk.status == "OPEN",
                    PrjRisk.deleted == 0,
                )
            )
        ).scalar_one()
    )
    issue_open = int(
        (
            await session.execute(
                select(func.count(PrjRisk.id)).where(
                    PrjRisk.project_id == project.id,
                    PrjRisk.risk_type == "ISSUE",
                    PrjRisk.status == "OPEN",
                    PrjRisk.deleted == 0,
                )
            )
        ).scalar_one()
    )
    change_count = int(
        (
            await session.execute(
                select(func.count(ChgRequest.id)).where(
                    ChgRequest.project_id == project.id, ChgRequest.deleted == 0
                )
            )
        ).scalar_one()
    )
    fill_rate = await _project_fill_rate(session, project.id, start_date)
    thresholds = await _health_thresholds(ConfigService(session))
    stage_overdue = int(project.id) in await _stage_overdue_projects(
        session, [int(project.id)]
    )
    return _build_metric(
        project,
        planned_hours=planned,
        actual_hours=actual,
        risk_open=risk_open,
        issue_open=issue_open,
        change_count=change_count,
        log_fill_rate=fill_rate,
        thresholds=thresholds,
        stage_overdue=stage_overdue,
    )


async def _project_fill_rate(
    session: AsyncSession, project_id: int, started_on: date | None = None
) -> float:
    """项目日志填写率（成员 × 工作日）。

    观测窗口取「近 30 天」与「项目计划开始日」的较晚者：
    否则新立项的项目会因为立项前的空档被算成低填写率而直接判红。
    """
    members = await project_service.list_members(session, project_id)
    if not members:
        return 100.0
    date_to = date.today()
    date_from = date_to - timedelta(days=30)
    if started_on is not None and started_on > date_from:
        date_from = started_on
    if date_from > date_to:
        return 100.0
    date_to_text = date_to.isoformat()
    date_from_text = date_from.isoformat()
    submitted = 0
    for member in members:
        stats = await worklog_service.stats(
            session,
            user_id=member.user_id,
            date_from=date_from_text,
            date_to=date_to_text,
        )
        submitted += int(stats["submittedDays"])
    required = workdays_between(date_from, date_to) * len(members)
    if required <= 0:
        return 100.0
    return round(submitted / required * 100, 2)


def _health_dimensions(
    metric: ProjectMetric, thresholds: HealthThresholds, project: PrjProject
) -> list[dict[str, object]]:
    """按维度拆解健康度：只返回已启用的维度，无法计算的维度标记为 N/A。

    前端据此展示「哪一项把健康度拉红/拉黄」，阈值文案与配置保持一致。
    """
    items: list[dict[str, object]] = []
    if thresholds.spi_enabled:
        available = metric.planned_hours > 0
        if not available:
            level = "N/A"
            display = "未维护计划工时"
        else:
            level = (
                "RED"
                if metric.spi < thresholds.spi_red
                else "YELLOW"
                if metric.spi < thresholds.spi_yellow
                else "GREEN"
            )
            display = f"{metric.spi:.2f}"
        items.append(
            {
                "key": "spi",
                "label": "进度绩效 SPI",
                "value": round(metric.spi, 4) if available else None,
                "display": display,
                "level": level,
                "hint": (
                    f"低于 {thresholds.spi_red:.2f} 判红；"
                    f"低于 {thresholds.spi_yellow:.2f} 判黄"
                ),
            }
        )
    if thresholds.cpi_enabled:
        available = metric.actual_hours > 0
        if not available:
            level = "N/A"
            display = "暂无实际工时"
        else:
            level = "RED" if metric.cpi < thresholds.cpi_yellow else "GREEN"
            display = f"{metric.cpi:.2f}"
        items.append(
            {
                "key": "cpi",
                "label": "成本绩效 CPI",
                "value": round(metric.cpi, 4) if available else None,
                "display": display,
                "level": level,
                "hint": f"低于 {thresholds.cpi_yellow:.2f} 判红",
            }
        )
    if thresholds.delay_enabled:
        available = project.plan_end is not None
        if not available:
            level = "N/A"
            display = "未排期"
        else:
            level = (
                "RED"
                if metric.delay_days > thresholds.delay_red_days
                else "YELLOW"
                if metric.delay_days > thresholds.delay_yellow_days
                else "GREEN"
            )
            display = f"{metric.delay_days} 天"
        items.append(
            {
                "key": "delay",
                "label": "项目延期",
                "value": metric.delay_days if available else None,
                "display": display,
                "level": level,
                "hint": (
                    f"超过 {thresholds.delay_yellow_days} 天判黄；"
                    f"超过 {thresholds.delay_red_days} 天判红"
                ),
            }
        )
        if metric.stage_overdue:
            items.append(
                {
                    "key": "stageDelay",
                    "label": "阶段超期",
                    "value": 1,
                    "display": "有未完成阶段已超期",
                    "level": "YELLOW",
                    "hint": "任一未完成阶段超过计划结束日，健康度至少判黄",
                }
            )
    if thresholds.risk_high_open:
        items.append(
            {
                "key": "risk",
                "label": "未关闭高风险",
                "value": metric.risk_open,
                "display": f"{metric.risk_open} 项",
                "level": "RED" if metric.risk_open > 0 else "GREEN",
                "hint": "存在未关闭的高等级风险即判红",
            }
        )
    if thresholds.log_fill_rate_enabled:
        start = project.plan_start
        if start is not None and not isinstance(start, date):
            start = date.fromisoformat(str(start))
        started = start is not None and date.today() >= start
        if not started:
            level = "N/A"
            display = "未到计划开始日"
        else:
            level = (
                "RED"
                if metric.log_fill_rate < thresholds.log_fill_rate_red
                else "YELLOW"
                if metric.log_fill_rate < thresholds.log_fill_rate_yellow
                else "GREEN"
            )
            display = f"{metric.log_fill_rate:.0f}%"
        items.append(
            {
                "key": "fillRate",
                "label": "日志填写率",
                "value": round(metric.log_fill_rate, 2) if started else None,
                "display": display,
                "level": level,
                "hint": (
                    f"低于 {thresholds.log_fill_rate_red:.0f}% 判红；"
                    f"低于 {thresholds.log_fill_rate_yellow:.0f}% 判黄"
                ),
            }
        )
    if thresholds.open_issue_enabled:
        items.append(
            {
                "key": "issue",
                "label": "未关闭问题",
                "value": metric.issue_open,
                "display": f"{metric.issue_open} 项",
                "level": "YELLOW" if metric.issue_open > thresholds.open_issue_yellow else "GREEN",
                "hint": f"超过 {thresholds.open_issue_yellow} 项判黄",
            }
        )
    return items


async def project_health_snapshot(
    session: AsyncSession, project_id: int
) -> dict[str, object]:
    """项目详情用的健康度快照：整体结论 + 各维度判定，只计算一次。"""
    project = await project_service.get_project(session, project_id)
    if str(project.status) in _HEALTH_TERMINAL:
        if str(project.health) != "GREEN":
            project.health = "GREEN"
            await session.flush()
        return {
            "health": "GREEN",
            "dimensions": [],
            "disabled": [],
            "note": "项目已结束，健康度固定为健康",
        }
    metric = await project_metric(session, project)
    if str(project.health) != metric.health:
        project.health = metric.health
        await session.flush()
    thresholds = await _health_thresholds(ConfigService(session))
    disabled: list[dict[str, str]] = []
    if not thresholds.spi_enabled:
        disabled.append({"key": "spi", "label": "进度绩效 SPI"})
    if not thresholds.cpi_enabled:
        disabled.append({"key": "cpi", "label": "成本绩效 CPI"})
    if not thresholds.delay_enabled:
        disabled.append({"key": "delay", "label": "项目延期"})
    if not thresholds.risk_high_open:
        disabled.append({"key": "risk", "label": "未关闭高风险"})
    if not thresholds.log_fill_rate_enabled:
        disabled.append({"key": "fillRate", "label": "日志填写率"})
    if not thresholds.open_issue_enabled:
        disabled.append({"key": "issue", "label": "未关闭问题"})
    before_start = False
    start = project.plan_start
    if start is not None and not isinstance(start, date):
        start = date.fromisoformat(str(start))
    if start is not None:
        before_start = date.today() < start
    return {
        "health": metric.health,
        "dimensions": _health_dimensions(metric, thresholds, project),
        "disabled": disabled,
        "note": "尚未到计划开始日，暂按健康处理" if before_start else "",
    }


async def refresh_project_health(session: AsyncSession, project_id: int) -> str:
    """重算并回写项目健康度（详情打开、日聚合共用）。

    说明：健康度原先只在看板里实时计算，`t_prj_project.health` 一直是默认 GREEN，
    项目列表因此永远显示「健康」。这里显式回写，让列表与看板口径一致。
    """
    project = await project_service.get_project(session, project_id)
    if str(project.status) in _HEALTH_TERMINAL:
        if str(project.health) != "GREEN":
            project.health = "GREEN"
            await session.flush()
        return "GREEN"
    metric = await project_metric(session, project)
    if str(project.health) != metric.health:
        project.health = metric.health
        await session.flush()
    return metric.health


async def refresh_active_projects_health(session: AsyncSession) -> int:
    """批量重算并回写活跃项目的进度与健康度（项目列表读取前调用）。

    列表原先直接读库里的 `health` 缓存，只有打开详情 / 风险变更 / 每日聚合才回写，
    会出现「列表全是健康、点进去变风险」。这里在列表查询前统一校准：
    先按阶段计划时间批量算进度（与详情 `recalc_progress` 同口径，避免库里进度
    还是迁移旧值导致 SPI 误判），再批量算指标并回写健康度，返回变更项目数。
    """
    project_ids = set(
        (
            await session.execute(
                select(PrjProject.id).where(
                    PrjProject.deleted == 0,
                    PrjProject.status.in_(_HEALTH_ACTIVE),
                )
            )
        )
        .scalars()
        .all()
    )
    if not project_ids:
        return 0
    progress_map = await project_service.preview_progress_map(session, project_ids)
    active_projects = list(
        (
            await session.execute(select(PrjProject).where(PrjProject.id.in_(project_ids)))
        )
        .scalars()
        .all()
    )
    changed = 0
    for project in active_projects:
        old_progress = float(project.progress or 0)
        progress = round(float(progress_map.get(int(project.id), old_progress)), 2)
        if abs(old_progress - progress) > 0.005:
            project.progress = progress
            changed += 1
    if changed:
        await session.flush()
    metrics = await _metrics_of(session, None, active_only=True)
    by_id = {int(project.id): project for project in active_projects}
    for metric in metrics:
        project = by_id.get(metric.project_id)
        if project is not None and str(project.health) != metric.health:
            project.health = metric.health
            changed += 1
    if changed:
        await session.flush()
    return changed


async def project_dashboard(session: AsyncSession, project_id: int) -> dict[str, object]:
    """项目看板：指标 + 阶段进度 + 里程碑 + 风险 Top。"""
    project = await project_service.get_project(session, project_id)
    metric = await project_metric(session, project)
    stages = await project_service.list_stages(session, project_id)
    milestones = await project_service.list_milestones(session, project_id)
    return {
        "metric": _metric_out(metric),
        "stages": [
            {
                "id": stage.id,
                "stageName": stage.stage_name,
                "progress": float(stage.progress),
                "weight": float(stage.weight),
                "planStart": stage.plan_start,
                "planEnd": stage.plan_end,
                "actualStart": stage.actual_start,
                "actualEnd": stage.actual_end,
            }
            for stage in stages
        ],
        "milestones": [
            {
                "id": item.id,
                "name": item.milestone_name,
                "planDate": item.plan_date,
                "actualDate": item.actual_date,
                "status": item.status,
                "delayDays": item.delay_days,
            }
            for item in milestones
        ],
    }


async def _meeting_stats(
    session: AsyncSession, dept_ids: list[int], days: int = 30
) -> dict[str, object]:
    """部门近 N 天会议日志统计（条数、工时、参与人数、工时占比与最近记录）。

    口径：只统计已生效（`CONFIRMED`）的日志——会议日志提交即确认，
    草稿不计；会议工时取主表 `total_hours`（会议日志没有明细子表）。
    """
    span = max(int(days), 1)
    date_to = date.today()
    date_from = date_to - timedelta(days=span - 1)
    scope = (
        WlWorklog.deleted == 0,
        WlWorklog.status == _CONFIRMED,
        WlWorklog.log_date >= date_from.isoformat(),
        WlWorklog.log_date <= date_to.isoformat(),
        WlWorklog.dept_id.in_(dept_ids or [0]),
    )
    meeting_scope = (*scope, WlWorklog.log_type.in_(_MEETING_LOG_TYPES))
    log_count, hours, user_count = (
        await session.execute(
            select(
                func.count(WlWorklog.id),
                func.coalesce(func.sum(WlWorklog.total_hours), 0),
                func.count(func.distinct(WlWorklog.user_id)),
            ).where(*meeting_scope)
        )
    ).one()
    all_hours = float(
        (
            await session.execute(
                select(func.coalesce(func.sum(WlWorklog.total_hours), 0)).where(*scope)
            )
        ).scalar_one()
        or 0
    )
    recent = (
        await session.execute(
            select(
                WlWorklog.log_date,
                WlWorklog.total_hours,
                WlWorklog.content,
                SysUser.real_name,
            )
            .outerjoin(SysUser, SysUser.id == WlWorklog.user_id)
            .where(*meeting_scope)
            .order_by(WlWorklog.log_date.desc(), WlWorklog.id.desc())
            .limit(5)
        )
    ).all()
    meeting_hours = round(float(hours or 0), 2)
    return {
        "days": span,
        "logCount": int(log_count or 0),
        "hours": meeting_hours,
        "userCount": int(user_count or 0),
        "avgHours": round(meeting_hours / int(log_count), 2) if log_count else 0.0,
        # 会议工时占同期全部日志工时的比例（0~100）
        "hourRatio": round(meeting_hours / all_hours * 100, 2) if all_hours > 0 else 0.0,
        "recent": [
            {
                "logDate": str(log_date or ""),
                "userName": str(real_name or ""),
                "hours": round(float(item_hours or 0), 2),
                "content": " ".join(str(content or "").split())[:60],
            }
            for log_date, item_hours, content, real_name in recent
        ],
    }


async def dept_dashboard(session: AsyncSession, dept_ids: list[int]) -> dict[str, object]:
    """部门看板：本部门项目汇总 + 延期 Top5 + 会议日志统计。"""
    metrics = await _metrics_of(session, dept_ids)
    return {
        "summary": summarize(metrics),
        "topDelayed": [_metric_out(item) for item in top_delayed(metrics, 5)],
        "projects": [_metric_out(item) for item in metrics],
        "meeting": await _meeting_stats(session, dept_ids),
    }


async def dept_reject_records(
    session: AsyncSession,
    dept_ids: list[int],
    *,
    source: str = "",
    issue_type: str = "",
    keyword: str = "",
    offset: int = 0,
    limit: int = 10,
) -> tuple[list[dict[str, object]], int]:
    """部门驳回记录：跨问题的驳回流水，供部门经理及以上查看。

    部门归口：项目所属部门优先；没有项目的生产问题退回负责人部门，
    再退回提报人部门（产品档案没有部门字段）。按当前归属统计，
    项目改挂部门后旧记录会跟着变化。
    """
    owner_user = aliased(SysUser)
    reporter_user = aliased(SysUser)
    dept_expr = case(
        (PrjProject.dept_id > 0, PrjProject.dept_id),
        (owner_user.dept_id > 0, owner_user.dept_id),
        else_=func.coalesce(reporter_user.dept_id, 0),
    )
    source_expr = case(
        (IssLog.old_value.in_(ISSUE_REJECT_SOURCES), IssLog.old_value),
        (IssLog.new_value.like("测试驳回%"), "TEST"),
        (IssLog.new_value.like("券商驳回%"), "BROKER"),
        (IssLog.new_value.like("运维驳回%"), "OPS"),
        else_="",
    )
    conditions = [
        IssLog.deleted == 0,
        IssLog.action == "REJECT",
        IssIssue.deleted == 0,
        dept_expr.in_(dept_ids or [0]),
    ]
    source_value = (source or "").strip().upper()
    if source_value:
        conditions.append(source_expr == source_value)
    kind = (issue_type or "").strip().upper()
    if kind in ISSUE_TYPES:
        conditions.append(IssIssue.issue_type == kind)
    text = (keyword or "").strip()
    if text:
        conditions.append(
            or_(
                IssIssue.issue_no.like(f"%{text}%"),
                IssIssue.title.like(f"%{text}%"),
            )
        )

    join_issue = IssIssue.id == IssLog.issue_id
    total = int(
        (
            await session.execute(
                select(func.count(IssLog.id))
                .select_from(IssLog)
                .join(IssIssue, join_issue)
                .outerjoin(
                    PrjProject,
                    and_(
                        PrjProject.id == IssIssue.project_id,
                        PrjProject.deleted == 0,
                    ),
                )
                .outerjoin(owner_user, owner_user.id == IssIssue.owner_id)
                .outerjoin(reporter_user, reporter_user.id == IssIssue.reporter_id)
                .where(*conditions)
            )
        ).scalar_one()
        or 0
    )
    if not total:
        return [], 0

    rows = (
        await session.execute(
            select(
                IssLog,
                IssIssue,
                PrjProject.project_name,
                CrmProduct.product_name,
                dept_expr.label("dept_id"),
            )
            .select_from(IssLog)
            .join(IssIssue, join_issue)
            .outerjoin(
                PrjProject,
                and_(
                    PrjProject.id == IssIssue.project_id,
                    PrjProject.deleted == 0,
                ),
            )
            .outerjoin(owner_user, owner_user.id == IssIssue.owner_id)
            .outerjoin(reporter_user, reporter_user.id == IssIssue.reporter_id)
            .outerjoin(
                CrmProduct,
                and_(
                    CrmProduct.id == IssIssue.product_id,
                    CrmProduct.deleted == 0,
                ),
            )
            .where(*conditions)
            .order_by(IssLog.id.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()

    user_ids: set[int] = set()
    dept_ids_in_rows: set[int] = set()
    for log, issue, _project_name, _product_name, dept_id in rows:
        user_ids.add(int(log.operator_id or 0))
        user_ids.add(int(issue.owner_id or 0))
        user_ids.add(int(issue.reporter_id or 0))
        dept_ids_in_rows.add(int(dept_id or 0))
    names = await _user_names(session, user_ids)
    dept_names = await _dept_names(session, sorted(dept_ids_in_rows))

    items: list[dict[str, object]] = []
    for log, issue, project_name, product_name, dept_id in rows:
        reject_source, reason = reject_log_parts(log)
        items.append(
            {
                "id": log.id,
                "issueId": issue.id,
                "issueNo": issue.issue_no,
                "issueType": issue.issue_type,
                "title": issue.title,
                "source": reject_source,
                "reason": reason,
                "rejectAt": log.create_time,
                "operatorName": names.get(int(log.operator_id or 0), ""),
                "ownerName": names.get(int(issue.owner_id or 0), ""),
                "reporterName": names.get(int(issue.reporter_id or 0), ""),
                "projectId": int(issue.project_id or 0),
                "projectName": str(project_name or ""),
                "productName": str(product_name or ""),
                "deptId": int(dept_id or 0),
                "deptName": dept_names.get(int(dept_id or 0), ""),
            }
        )
    return items, total


async def _trend_points(
    session: AsyncSession, dept_ids: list[int] | None, days: int = 30
) -> dict[str, object]:
    """近 N 天趋势：读日聚合快照（平均进度 / SPI / 红黄数量 / 实际工时）。

    `dept_ids` 为 None 时统计全公司，供公司看板复用；否则按部门过滤。
    依赖 `t_st_project_daily`，若定时任务未执行会返回空列表。
    """
    span = max(int(days), 1)
    date_from = (date.today() - timedelta(days=span - 1)).isoformat()
    stmt = select(
        StProjectDaily.stat_date,
        func.count(StProjectDaily.id),
        func.avg(StProjectDaily.progress),
        func.avg(StProjectDaily.spi),
        func.sum(case((StProjectDaily.health == "RED", 1), else_=0)),
        func.sum(case((StProjectDaily.health == "YELLOW", 1), else_=0)),
        func.avg(StProjectDaily.delay_days),
        func.sum(StProjectDaily.actual_hours),
    ).where(StProjectDaily.deleted == 0, StProjectDaily.stat_date >= date_from)
    if dept_ids is not None:
        stmt = stmt.where(StProjectDaily.dept_id.in_(dept_ids or [0]))
    stmt = stmt.group_by(StProjectDaily.stat_date).order_by(StProjectDaily.stat_date)
    rows = (await session.execute(stmt)).all()
    return {
        "days": span,
        "points": [
            {
                "date": stat_date,
                "projectCount": int(count or 0),
                "avgProgress": round(float(progress or 0), 2),
                "avgSpi": round(float(spi_value or 0), 4),
                "redCount": int(red or 0),
                "yellowCount": int(yellow or 0),
                "avgDelayDays": round(float(delay or 0), 2),
                "actualHours": round(float(hours or 0), 2),
            }
            for stat_date, count, progress, spi_value, red, yellow, delay, hours in rows
        ],
    }


async def dept_trend(
    session: AsyncSession, dept_ids: list[int], days: int = 30
) -> dict[str, object]:
    """部门近 N 天趋势：读日聚合快照（平均进度 / SPI / 红黄数量 / 实际工时）。"""
    return await _trend_points(session, dept_ids, days)


async def dept_member_load(
    session: AsyncSession, dept_ids: list[int], days: int = 30
) -> dict[str, object]:
    """部门成员负载：近 N 天已确认工时、参与项目数、日志天数与填写率。

    以「部门在职人员」为主表左连工时汇总，没填日志的人也会出现在列表里（工时为 0）。
    """
    span = max(int(days), 1)
    date_to = date.today()
    date_from = date_to - timedelta(days=span - 1)
    workdays = max(workdays_between(date_from, date_to), 1)
    sub = (
        select(
            WlWorklog.user_id.label("uid"),
            func.sum(WlItem.hours).label("hours"),
            func.count(func.distinct(WlItem.project_id)).label("projects"),
            func.count(func.distinct(WlWorklog.log_date)).label("log_days"),
        )
        .join(WlItem, WlItem.worklog_id == WlWorklog.id)
        .where(
            WlWorklog.deleted == 0,
            WlItem.deleted == 0,
            WlWorklog.status == _CONFIRMED,
            WlWorklog.log_date >= date_from.isoformat(),
            WlWorklog.log_date <= date_to.isoformat(),
        )
        .group_by(WlWorklog.user_id)
        .subquery()
    )
    stmt = (
        select(
            SysUser.id,
            SysUser.real_name,
            SysUser.dept_id,
            func.coalesce(sub.c.hours, 0),
            func.coalesce(sub.c.projects, 0),
            func.coalesce(sub.c.log_days, 0),
        )
        .outerjoin(sub, sub.c.uid == SysUser.id)
        .where(
            SysUser.deleted == 0,
            SysUser.status == "ENABLED",
            SysUser.dept_id.in_(dept_ids or [0]),
        )
        .order_by(func.coalesce(sub.c.hours, 0).desc(), SysUser.id)
    )
    rows = (await session.execute(stmt)).all()
    return {
        "days": span,
        "workdays": workdays,
        "members": [
            {
                "userId": int(user_id),
                "realName": real_name,
                "deptId": int(dept_id or 0),
                "hours": round(float(hours or 0), 2),
                "projects": int(projects or 0),
                "logDays": int(log_days or 0),
                "fillRate": round(min(int(log_days or 0) / workdays * 100, 100), 1),
            }
            for user_id, real_name, dept_id, hours, projects, log_days in rows
        ],
    }


async def _user_names(session: AsyncSession, user_ids: set[int]) -> dict[int, str]:
    """批量读取人员显示名（真实姓名优先）。"""
    ids = {int(item) for item in user_ids if item}
    if not ids:
        return {}
    rows = (
        await session.execute(
            select(SysUser.id, SysUser.real_name, SysUser.username).where(
                SysUser.id.in_(ids)
            )
        )
    ).all()
    return {
        int(user_id): str(real_name or username)
        for user_id, real_name, username in rows
    }


async def _dept_names(session: AsyncSession, dept_ids: list[int]) -> dict[int, str]:
    """批量读取部门名称（部门被删除时由调用方兜底）。"""
    if not dept_ids:
        return {}
    rows = (
        await session.execute(
            select(SysDept.id, SysDept.dept_name).where(SysDept.id.in_(dept_ids))
        )
    ).all()
    return {int(dept_id): str(dept_name) for dept_id, dept_name in rows}


def _dept_stat_out(
    dept_id: int, dept_name: str, items: list[ProjectMetric]
) -> dict[str, object]:
    """部门维度对比行：项目数、健康分布、进度/工时与风险。"""
    stats = summarize(items)
    by_health = stats["byHealth"]
    red_count = int(by_health.get("RED", 0)) if isinstance(by_health, dict) else 0
    yellow_count = int(by_health.get("YELLOW", 0)) if isinstance(by_health, dict) else 0
    return {
        "deptId": dept_id,
        "deptName": dept_name,
        "projectCount": stats["projectCount"],
        "inProgressCount": stats["inProgressCount"],
        "delayedCount": stats["delayedCount"],
        "riskOpen": stats["riskOpen"],
        "issueOpen": stats["issueOpen"],
        "changeCount": stats["changeCount"],
        "avgProgress": stats["avgProgress"],
        "avgSpi": stats["avgSpi"],
        "avgCpi": stats["avgCpi"],
        "plannedHours": stats["plannedHours"],
        "actualHours": stats["actualHours"],
        "avgLogFillRate": stats["avgLogFillRate"],
        "redCount": red_count,
        "yellowCount": yellow_count,
    }


async def company_dashboard(session: AsyncSession, days: int = 30) -> dict[str, object]:
    """公司看板：全量项目汇总 + 部门对比 + 近 N 天趋势 + 延期/风险 Top。

    `days` 只影响趋势区间（读日聚合快照），KPI 与表格始终为当前实时指标。
    """
    metrics = await _metrics_of(session, None)
    groups: dict[int, list[ProjectMetric]] = {}
    by_dept: dict[int, int] = {}
    for item in metrics:
        groups.setdefault(item.dept_id, []).append(item)
        by_dept[item.dept_id] = by_dept.get(item.dept_id, 0) + 1

    dept_names = await _dept_names(session, list(groups))
    dept_stats = [
        _dept_stat_out(dept_id, dept_names.get(dept_id, "未分配部门"), items)
        for dept_id, items in groups.items()
    ]
    # 项目多、投入工时高的部门排前面，便于横向对比
    dept_stats.sort(
        key=lambda row: (int(row["projectCount"]), float(row["actualHours"])), reverse=True
    )

    delayed = sorted(
        (item for item in metrics if item.delay_days > 0),
        key=lambda item: (item.delay_days, item.progress),
        reverse=True,
    )[:10]
    risk = sorted(
        (item for item in metrics if item.risk_open > 0),
        key=lambda item: (item.risk_open, item.delay_days),
        reverse=True,
    )[:6]
    return {
        "summary": summarize(metrics),
        "byDept": by_dept,
        "deptStats": dept_stats,
        "trend": await _trend_points(session, None, days),
        "topDelayed": [_metric_out(item, dept_names.get(item.dept_id)) for item in delayed],
        "topRisk": [_metric_out(item, dept_names.get(item.dept_id)) for item in risk],
    }


async def personal_summary(
    session: AsyncSession, user_id: int, date_from: str, date_to: str
) -> dict[str, object]:
    """个人看板：工时、项目分布、填写率与及时率。"""
    stats = await worklog_service.stats(
        session, user_id=user_id, date_from=date_from, date_to=date_to
    )
    stmt = (
        select(WlItem.project_id, func.sum(WlItem.hours))
        .join(WlWorklog, WlWorklog.id == WlItem.worklog_id)
        .where(
            WlWorklog.user_id == user_id,
            WlWorklog.status == _CONFIRMED,
            WlWorklog.log_date >= date_from,
            WlWorklog.log_date <= date_to,
            WlItem.deleted == 0,
            WlWorklog.deleted == 0,
        )
        .group_by(WlItem.project_id)
    )
    result = await session.execute(stmt)
    rows = result.all()
    names: dict[int, str] = {}
    for project_id, _hours in rows:
        project = await session.get(PrjProject, project_id)
        names[project_id] = project.project_name if project else "非项目"
    return {
        "stats": stats,
        "byProject": personal_load(
            [(int(pid), names.get(int(pid), "非项目"), float(hours)) for pid, hours in rows]
        ),
    }


async def aggregate_daily(session: AsyncSession, stat_date: str | None = None) -> dict[str, int]:
    """日聚合：写 `t_st_project_daily` 与 `t_st_worklog_daily`（按天幂等覆盖）。"""
    day = stat_date or date.today().isoformat()
    await session.execute(
        delete(StProjectDaily).where(StProjectDaily.stat_date == day)
    )
    projects = await project_service.list_projects(session, 0, 1000)
    hours_map = await worklog_service.project_actual_hours_map(
        session, {project.id for project in projects}
    )
    count_projects = 0
    for project in projects:
        metric = await project_metric(session, project, hours_map.get(project.id, 0.0))
        # 顺带回写项目健康度，列表页才有非默认值（终态项目保持健康）
        if str(project.status) in _HEALTH_ACTIVE and str(project.health) != metric.health:
            project.health = metric.health
        session.add(
            StProjectDaily(
                project_id=metric.project_id,
                dept_id=metric.dept_id,
                stat_date=day,
                progress=metric.progress,
                spi=metric.spi,
                cpi=metric.cpi,
                health=metric.health,
                planned_hours=metric.planned_hours,
                actual_hours=metric.actual_hours,
                delay_days=metric.delay_days,
            )
        )
        count_projects += 1

    await session.execute(
        delete(StWorklogDaily).where(StWorklogDaily.stat_date == day)
    )
    stmt = (
        select(
            WlWorklog.user_id,
            WlWorklog.dept_id,
            WlItem.project_id,
            func.sum(WlItem.hours),
            WlWorklog.is_late,
            WlWorklog.status,
        )
        .join(WlItem, WlItem.worklog_id == WlWorklog.id)
        .where(
            WlWorklog.log_date == day,
            WlWorklog.status == _CONFIRMED,
            WlWorklog.deleted == 0,
            WlItem.deleted == 0,
        )
        .group_by(
            WlWorklog.user_id,
            WlWorklog.dept_id,
            WlItem.project_id,
            WlWorklog.is_late,
            WlWorklog.status,
        )
    )
    rows = (await session.execute(stmt)).all()
    for user_id, dept_id, project_id, hours, is_late, status in rows:
        session.add(
            StWorklogDaily(
                user_id=int(user_id),
                dept_id=int(dept_id),
                project_id=int(project_id),
                stat_date=day,
                hours=float(hours),
                is_late=int(is_late),
                log_status=str(status),
            )
        )
    await session.flush()
    return {"projects": count_projects, "worklogs": len(rows)}


#: 看板指标进程内短缓存：全量指标要汇总 27 万条工时明细（约 0.9s），
#: 看板属于只读概览，30 秒内复用同一批结果避免来回切页重复全量计算
_METRICS_CACHE_TTL: Final[float] = 30.0
_metrics_cache: dict[tuple[tuple[int, ...] | None, bool], tuple[float, list[ProjectMetric]]] = {}


async def _metrics_of(
    session: AsyncSession,
    dept_ids: list[int] | None,
    *,
    active_only: bool = False,
) -> list[ProjectMetric]:
    """按部门（或全部）批量计算项目指标集合。

    原先逐个调用 `project_metric` 会为每个项目串行查任务 / 风险 / 变更 / 成员 / 日志，
    项目上千时变成几千次 SQL；这里改为先按项目批量聚合各分项，再统一组装指标。
    看板视角的结果做 30 秒进程内短缓存；主动刷新健康度（`active_only`）不走缓存。
    """
    cache_key = (
        tuple(sorted(int(item) for item in dept_ids)) if dept_ids else None,
        bool(active_only),
    )
    now = time.monotonic()
    if not active_only:
        cached = _metrics_cache.get(cache_key)
        if cached is not None and cached[0] > now:
            return list(cached[1])

    stmt = select(PrjProject).where(
        PrjProject.deleted == 0, PrjProject.status != "REJECTED"
    )
    if active_only:
        stmt = stmt.where(PrjProject.status.in_(_HEALTH_ACTIVE))
    if dept_ids:
        stmt = stmt.where(PrjProject.dept_id.in_(dept_ids))
    result = await session.execute(stmt.order_by(PrjProject.id.desc()))
    projects = list(result.scalars().all())
    if not projects:
        return []
    project_ids = {int(project.id) for project in projects}

    def grouped_int(rows) -> dict[int, int]:
        return {int(key): int(value or 0) for key, value in rows}

    planned_hours_map = {
        int(project_id): float(total or 0)
        for project_id, total in (
            await session.execute(
                select(PrjTask.project_id, func.coalesce(func.sum(PrjTask.plan_hours), 0))
                .where(PrjTask.project_id.in_(project_ids), PrjTask.deleted == 0)
                .group_by(PrjTask.project_id)
            )
        ).all()
    }
    actual_hours_map = await worklog_service.project_actual_hours_map(session, project_ids)
    risk_open_map = grouped_int(
        (
            await session.execute(
                select(PrjRisk.project_id, func.count(PrjRisk.id))
                .where(
                    PrjRisk.project_id.in_(project_ids),
                    PrjRisk.risk_type == "RISK",
                    PrjRisk.status == "OPEN",
                    PrjRisk.deleted == 0,
                )
                .group_by(PrjRisk.project_id)
            )
        ).all()
    )
    issue_open_map = grouped_int(
        (
            await session.execute(
                select(PrjRisk.project_id, func.count(PrjRisk.id))
                .where(
                    PrjRisk.project_id.in_(project_ids),
                    PrjRisk.risk_type == "ISSUE",
                    PrjRisk.status == "OPEN",
                    PrjRisk.deleted == 0,
                )
                .group_by(PrjRisk.project_id)
            )
        ).all()
    )
    change_count_map = grouped_int(
        (
            await session.execute(
                select(ChgRequest.project_id, func.count(ChgRequest.id))
                .where(ChgRequest.project_id.in_(project_ids), ChgRequest.deleted == 0)
                .group_by(ChgRequest.project_id)
            )
        ).all()
    )

    # 成员与近 30 天填日志情况：批量取一次，再按项目计划开始日裁剪窗口
    members_by_project: dict[int, list[int]] = {}
    for project_id, user_id in (
        await session.execute(
            select(PrjMember.project_id, PrjMember.user_id).where(
                PrjMember.project_id.in_(project_ids), PrjMember.deleted == 0
            )
        )
    ).all():
        members_by_project.setdefault(int(project_id), []).append(int(user_id or 0))
    member_user_ids = {uid for uids in members_by_project.values() for uid in uids if uid}
    today = date.today()
    base_from = today - timedelta(days=30)
    submitted_dates: dict[int, set[date]] = {}
    if member_user_ids:
        log_rows = await session.execute(
            select(WlWorklog.user_id, WlWorklog.log_date)
            .where(
                WlWorklog.deleted == 0,
                WlWorklog.user_id.in_(member_user_ids),
                WlWorklog.log_date >= base_from.isoformat(),
                WlWorklog.log_date <= today.isoformat(),
                WlWorklog.status.in_(
                    [
                        WorklogStatus.SUBMITTED,
                        WorklogStatus.CONFIRMED,
                        WorklogStatus.PENDING_APPROVE,
                    ]
                ),
            )
            .distinct()
        )
        for user_id, log_date in log_rows.all():
            if log_date is None:
                continue
            if not isinstance(log_date, date):
                log_date = date.fromisoformat(str(log_date))
            submitted_dates.setdefault(int(user_id), set()).add(log_date)

    def fill_rate_of(project: PrjProject) -> float:
        members = members_by_project.get(int(project.id), [])
        if not members:
            return 100.0
        started_on = project.plan_start
        if started_on is not None and not isinstance(started_on, date):
            started_on = date.fromisoformat(str(started_on))
        date_from = base_from
        if started_on is not None and started_on > date_from:
            date_from = started_on
        if date_from > today:
            return 100.0
        required = workdays_between(date_from, today) * len(members)
        if required <= 0:
            return 100.0
        submitted = sum(
            1
            for user_id in members
            for log_date in submitted_dates.get(user_id, ())
            if log_date >= date_from
        )
        return round(submitted / required * 100, 2)

    thresholds = await _health_thresholds(ConfigService(session))
    overdue_stage_projects = await _stage_overdue_projects(session, project_ids)
    metrics = [
        _build_metric(
            project,
            planned_hours=planned_hours_map.get(int(project.id), 0.0),
            actual_hours=actual_hours_map.get(int(project.id), 0.0),
            risk_open=risk_open_map.get(int(project.id), 0),
            issue_open=issue_open_map.get(int(project.id), 0),
            change_count=change_count_map.get(int(project.id), 0),
            log_fill_rate=fill_rate_of(project),
            thresholds=thresholds,
            stage_overdue=int(project.id) in overdue_stage_projects,
        )
        for project in projects
    ]
    if not active_only:
        _metrics_cache[cache_key] = (time.monotonic() + _METRICS_CACHE_TTL, metrics)
    return metrics


def _metric_out(metric: ProjectMetric, dept_name: str | None = None) -> dict[str, object]:
    """指标出参；公司看板额外带上部门名称，便于表格直接展示。"""
    data: dict[str, object] = {
        "projectId": metric.project_id,
        "projectName": metric.project_name,
        "deptId": metric.dept_id,
        "status": metric.status,
        "health": metric.health,
        "progress": round(metric.progress, 2),
        "spi": round(metric.spi, 4),
        "cpi": round(metric.cpi, 4),
        "delayDays": metric.delay_days,
        "plannedHours": round(metric.planned_hours, 2),
        "actualHours": round(metric.actual_hours, 2),
        "riskOpen": metric.risk_open,
        "issueOpen": metric.issue_open,
        "changeCount": metric.change_count,
        "logFillRate": metric.log_fill_rate,
    }
    if dept_name:
        data["deptName"] = dept_name
    return data
