"""周报服务：取数 → 组装提示词 → 调 AI → 落库 → 编辑/确认。

设计要点：
- **数据来源唯一**：只读 `t_wl_worklog`（含明细项目归属），不重复统计口径；
- **确认前可编辑**：AI 生成后状态为 `GENERATED`，项目经理（或本人）可改正文再确认；
- **AI 失败可降级**：模型不可用时仍生成纯数据模板，保证周报流程不阻塞；
- **自动任务幂等**：同一周同一项目只保留一条记录，已确认的不被自动任务覆盖。
"""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from typing import Final

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from pms.ai import client as ai_client
from pms.ai.client import AiError
from pms.audit.service import record_operate
from pms.common.exceptions import (
    BizRuleError,
    DataForbiddenError,
    ForbiddenError,
    NotFoundError,
    ParamError,
)
from pms.common.logging import get_logger
from pms.core.config import get_settings
from pms.core.context import AuthContext
from pms.notice import service as notice_service
from pms.org.models import SysDept, SysRole, SysUser, SysUserRole
from pms.project.models import PrjMember, PrjProject
from pms.project.visibility import is_assigned_project_manager, is_project_manager
from pms.system.config_service import ConfigService
from pms.system.models import SysNotice
from pms.weekly import prompt_service
from pms.weekly.models import WkWeekly
from pms.weekly.rules import (
    WeeklyScope,
    WeeklySource,
    WeeklyStatus,
    next_report_no,
    week_bounds,
    week_label,
)
from pms.worklog import service as worklog_service
from pms.worklog.models import WlItem, WlWorklog
from pms.worklog.rules import WorklogStatus, round_hours

logger = get_logger(__name__)

#: 项目周报查看权限点（仅授予 ADMIN / EXEC / PMO 等全公司范围角色）
PROJECT_WEEKLY_VIEW_PERM: Final[str] = "weekly:project:view"

#: 周报汇总页面与个人周总结汇总 / 催办权限点（额外包含部门领导）
SUMMARY_VIEW_PERM: Final[str] = "weekly:summary:view"

#: 个人周总结正文查阅权限点（管理层；非本人查阅会写审计）
PERSONAL_WEEKLY_READ_PERM: Final[str] = "weekly:personal:read"

#: 项目周报写权限角色：实际项目经理之外的兜底角色（公司领导只读查看，不生成/编辑/确认周报）
_WEEKLY_MANAGE_ROLES: Final[frozenset[str]] = frozenset({"ADMIN", "PMO"})

#: 参与自动生成的活跃项目状态
_ACTIVE_STATUSES: Final[tuple[str, ...]] = (
    "APPROVED",
    "IN_PROGRESS",
    "SUSPENDED",
    "COMPLETED",
)

#: 单条日志正文截断长度（控制提示词体积）
_CONTENT_LIMIT: Final[int] = 400


def _date_text(value: object) -> str:
    """把日期类字段统一转成 `YYYY-MM-DD`（兼容 str / date）。"""
    if not value:
        return ""
    return value.isoformat() if isinstance(value, date) else str(value)


def _time_text(value: object) -> str:
    """把时间类字段统一转成 `YYYY-MM-DD HH:MM:SS`。"""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value) if value else ""


# ---------------------------------------------------------------- 取数


async def _week_logs(
    session: AsyncSession,
    *,
    start: date,
    end: date,
    project_id: int = 0,
    user_id: int = 0,
) -> list[WlWorklog]:
    """取一段周区间内的已生效日志（草稿、已驳回都不参与周报统计）。"""
    conditions = [
        WlWorklog.deleted == 0,
        WlWorklog.log_date >= start.isoformat(),
        WlWorklog.log_date <= end.isoformat(),
        WlWorklog.status.in_(
            [
                WorklogStatus.SUBMITTED,
                WorklogStatus.PENDING_APPROVE,
                WorklogStatus.CONFIRMED,
            ]
        ),
    ]
    if user_id:
        conditions.append(WlWorklog.user_id == user_id)
    if project_id:
        subq = select(WlItem.worklog_id).where(
            WlItem.project_id == project_id, WlItem.deleted == 0
        )
        conditions.append(
            or_(WlWorklog.project_id == project_id, WlWorklog.id.in_(subq))
        )
    result = await session.execute(
        select(WlWorklog)
        .where(*conditions)
        .order_by(WlWorklog.log_date, WlWorklog.id)
    )
    return list(result.scalars().all())


async def _build_snapshot(
    session: AsyncSession,
    *,
    scope: str,
    start: date,
    end: date,
    project: PrjProject | None = None,
    owner_id: int = 0,
    max_logs: int = 150,
) -> dict[str, object]:
    """组装送进 AI / 用于展示的统计快照。"""
    rows = await _week_logs(
        session,
        start=start,
        end=end,
        project_id=project.id if project else 0,
        user_id=0 if project else owner_id,
    )
    users = await worklog_service.user_names(session, {row.user_id for row in rows})
    tasks = await worklog_service.task_names(session, {row.task_id for row in rows})
    # 一条日志可覆盖多个项目：工时按明细归属，避免项目周报整条重复计入
    item_map = await worklog_service.worklog_item_projects(
        session, [int(row.id) for row in rows]
    )
    projects = await worklog_service.project_names(
        session,
        {row.project_id for row in rows}
        | {
            int(entry["projectId"])
            for entries in item_map.values()
            for entry in entries
        },
    )

    def scoped_hours(row: WlWorklog) -> float:
        """当前视角下这条日志贡献的工时：项目周报只取该项目的明细工时。"""
        entries = item_map.get(int(row.id), [])
        if project is None:
            return float(row.total_hours)
        if not entries:
            # 老日志没有明细时回落到主表，避免统计丢数
            return (
                float(row.total_hours)
                if int(row.project_id) == project.id
                else 0.0
            )
        return sum(
            float(entry["hours"])
            for entry in entries
            if int(entry["projectId"]) == project.id
        )

    member_hours: dict[int, float] = {}
    member_counts: dict[int, int] = {}
    member_names: dict[int, str] = {}
    project_hours: dict[str, float] = {}
    project_counts: dict[str, int] = {}
    day_hours: dict[str, float] = {}
    day_counts: dict[str, int] = {}
    late_count = 0
    risk_count = 0
    for row in rows:
        hours = scoped_hours(row)
        _, real_name = users.get(row.user_id, ("", ""))
        member_names[row.user_id] = real_name or users.get(
            row.user_id, ("", "")
        )[0] or f"用户{row.user_id}"
        member_hours[row.user_id] = member_hours.get(row.user_id, 0.0) + hours
        member_counts[row.user_id] = member_counts.get(row.user_id, 0) + 1

        meta = worklog_service.log_type_meta(row.log_type)
        entries = item_map.get(int(row.id), [])
        if meta.requires_project:
            if project is not None:
                label = project.project_name
            else:
                names = [
                    projects.get(int(entry["projectId"]), "") or "未命名项目"
                    for entry in entries
                ]
                label = "、".join(dict.fromkeys(names)) or (
                    projects.get(row.project_id, "") or "未命名项目"
                )
        else:
            label = meta.label
        # 个人周总结展示多项目时按明细拆分；项目周报只统计当前项目
        if project is None and meta.requires_project and entries:
            for entry in entries:
                name = projects.get(int(entry["projectId"]), "") or "未命名项目"
                project_hours[name] = project_hours.get(name, 0.0) + float(
                    entry["hours"]
                )
                project_counts[name] = project_counts.get(name, 0) + 1
        else:
            project_hours[label] = project_hours.get(label, 0.0) + hours
            project_counts[label] = project_counts.get(label, 0) + 1

        day_text = _date_text(row.log_date)
        day_hours[day_text] = day_hours.get(day_text, 0.0) + hours
        day_counts[day_text] = day_counts.get(day_text, 0) + 1

        if row.is_late:
            late_count += 1
        if row.risk_flag or (row.problem or "").strip():
            risk_count += 1

    members = [
        {
            "userId": user_id,
            "name": member_names[user_id],
            "hours": round_hours(hours),
            "logCount": member_counts[user_id],
        }
        for user_id, hours in sorted(member_hours.items(), key=lambda kv: kv[1], reverse=True)
    ]
    by_project = [
        {"name": name, "hours": round_hours(hours), "logCount": project_counts[name]}
        for name, hours in sorted(project_hours.items(), key=lambda kv: kv[1], reverse=True)
    ]
    by_day = [
        {"date": day_text, "hours": round_hours(day_hours[day_text]), "count": day_counts[day_text]}
        for day_text in sorted(day_hours)
    ]

    ordered = rows[-max_logs:] if max_logs > 0 and len(rows) > max_logs else rows

    def entry_project(row: WlWorklog) -> str:
        """日志涉及的项目名：项目视角固定当前项目，个人视角拼接多项目。"""
        meta = worklog_service.log_type_meta(row.log_type)
        if not meta.requires_project:
            return meta.label
        if project is not None:
            return project.project_name
        names = [
            projects.get(int(entry["projectId"]), "") or "未命名项目"
            for entry in item_map.get(int(row.id), [])
        ]
        return "、".join(dict.fromkeys(names)) or (
            projects.get(row.project_id, "") or "未命名项目"
        )

    def scoped_content(row: WlWorklog) -> str:
        """项目视角只取本项目那段内容（用 `@项目名` 分段时），避免串项目。"""
        entries = item_map.get(int(row.id), [])
        if project is None or not entries:
            return (row.content or "").strip()
        # 只要日志按项目拆过内容，就只认本项目那段；未标注的项目不带正文
        if any(str(entry.get("content") or "").strip() for entry in entries):
            for entry in entries:
                if int(entry["projectId"]) == project.id:
                    return str(entry.get("content") or "").strip()
            return ""
        return (row.content or "").strip()

    def related_projects(row: WlWorklog) -> list[str]:
        """该日志涉及的其他项目（项目视角下用于提示 AI 不要串项）。"""
        if project is None:
            return []
        names = [
            projects.get(int(entry["projectId"]), "") or "未命名项目"
            for entry in item_map.get(int(row.id), [])
            if int(entry["projectId"]) != project.id
        ]
        return list(dict.fromkeys(names))

    entries = [
        {
            "date": _date_text(row.log_date),
            "user": member_names.get(row.user_id, ""),
            "project": entry_project(row),
            "task": tasks.get(row.task_id, ""),
            "hours": scoped_hours(row),
            "content": scoped_content(row)[:_CONTENT_LIMIT],
            # 日志同时涉及的其他项目：提示词据此要求 AI 不得写入本报告
            "relatedProjects": related_projects(row),
            "problem": (row.problem or "").strip()[:_CONTENT_LIMIT],
            "plan": (row.plan or "").strip()[:_CONTENT_LIMIT],
        }
        for row in ordered
    ]

    snapshot: dict[str, object] = {
        "scope": scope,
        "weekLabel": week_label(start),
        "dateFrom": start.isoformat(),
        "dateTo": end.isoformat(),
        "totalHours": round_hours(sum(scoped_hours(row) for row in rows)),
        "logCount": len(rows),
        "memberCount": len(member_hours),
        "lateCount": late_count,
        "riskLogCount": risk_count,
        "members": members,
        "byProject": by_project,
        "byDay": by_day,
    }
    if project is not None:
        snapshot.update(
            {
                "projectId": project.id,
                "projectCode": project.project_code,
                "projectName": project.project_name,
                "projectStatus": project.status,
                "progress": float(project.progress or 0),
                "health": project.health,
                "planStart": _date_text(project.plan_start),
                "planEnd": _date_text(project.plan_end),
            }
        )
    else:
        owner = await session.get(SysUser, owner_id) if owner_id else None
        snapshot.update(
            {
                "userId": owner_id,
                "userName": (owner.real_name or owner.username) if owner else "",
            }
        )
    snapshot["entries"] = entries
    return snapshot


# ---------------------------------------------------------------- 提示词
# 提示词已改为「可配置模板」：统一走 `pms.weekly.prompt_service`，
# 按部门逐级匹配（部门 → 上级部门 → 全公司默认 → 代码内置）。


async def _dept_name(session: AsyncSession, dept_id: int) -> str:
    """取部门名称（模板变量 `{{deptName}}`）。"""
    if dept_id <= 0:
        return ""
    dept = await session.get(SysDept, dept_id)
    return dept.dept_name if dept is not None and not dept.deleted else ""


async def _dept_meta(session: AsyncSession, dept_ids: set[int]) -> dict[int, dict[str, object]]:
    """批量取部门名称与层级信息，供周报汇总展示和排序。"""
    ids = {int(item) for item in dept_ids if int(item or 0) > 0}
    if not ids:
        return {}
    rows = (
        await session.execute(
            select(
                SysDept.id,
                SysDept.dept_name,
                SysDept.level,
                SysDept.sort,
            ).where(SysDept.deleted == 0, SysDept.id.in_(ids))
        )
    ).all()
    return {
        int(dept_id): {
            "name": str(dept_name),
            "level": int(level or 0),
            "sort": int(sort or 0),
        }
        for dept_id, dept_name, level, sort in rows
    }


async def _is_any_project_pm(session: AsyncSession, user_id: int) -> bool:
    """当前用户是否任一项目的项目经理（负责人字段或组内 PM 角色）。"""
    if user_id <= 0:
        return False
    owned = await session.execute(
        select(PrjProject.id)
        .where(PrjProject.deleted == 0, PrjProject.pm_id == user_id)
        .limit(1)
    )
    if owned.first() is not None:
        return True
    rows = (
        await session.execute(
            select(PrjMember.project_id, PrjMember.role_in_project).where(
                PrjMember.user_id == user_id, PrjMember.deleted == 0
            )
        )
    ).all()
    return any(
        "PM" in {item.strip().upper() for item in str(value or "").split(",")}
        for _project_id, value in rows
    )


async def _participating_projects(
    session: AsyncSession,
    *,
    dept_ids: list[int],
    exclude_ids: set[int],
    project_id: int = 0,
) -> list[PrjProject]:
    """本部门成员参与、但项目归属部门不在本部门的项目（周报汇总只读参考）。

    参与关系取项目成员表；`SECRET` 项目仅对成员 / PM / 归属部门可见，
    这里整体排除，避免部门视图额外暴露密级项目。
    """
    member_project_ids = (
        select(PrjMember.project_id)
        .join(SysUser, SysUser.id == PrjMember.user_id)
        .where(
            PrjMember.deleted == 0,
            SysUser.deleted == 0,
            SysUser.dept_id.in_(dept_ids or [0]),
        )
    )
    conditions = [
        PrjProject.deleted == 0,
        PrjProject.id.in_(member_project_ids),
        PrjProject.secret_level != "SECRET",
    ]
    if project_id:
        conditions.append(PrjProject.id == project_id)
    rows = (
        (await session.execute(select(PrjProject).where(*conditions)))
        .scalars()
        .all()
    )
    return [item for item in rows if int(item.id) not in exclude_ids]


async def _dept_member_counts(
    session: AsyncSession, project_ids: set[int], dept_ids: list[int]
) -> dict[int, int]:
    """参与项目里本部门成员数（按人去重）。"""
    if not project_ids:
        return {}
    rows = (
        await session.execute(
            select(
                PrjMember.project_id,
                func.count(func.distinct(PrjMember.user_id)),
            )
            .join(SysUser, SysUser.id == PrjMember.user_id)
            .where(
                PrjMember.deleted == 0,
                SysUser.deleted == 0,
                PrjMember.project_id.in_(project_ids),
                SysUser.dept_id.in_(dept_ids or [0]),
            )
            .group_by(PrjMember.project_id)
        )
    ).all()
    return {int(project_id): int(count) for project_id, count in rows}


async def _personal_dept_ids(
    session: AsyncSession,
    context: AuthContext,
    *,
    dept_id: int = 0,
    include_sub: bool = False,
) -> list[int] | None:
    """个人周总结汇总的部门范围；`None` 表示全公司。"""
    if dept_id:
        if not context.can_see_dept(dept_id):
            raise DataForbiddenError("无该部门周报汇总权限")
        dept_ids = await _dept_subtree(session, [dept_id]) if include_sub else [dept_id]
        if not context.is_all_scope:
            allowed: set[int] | frozenset[int] = context.visible_dept_ids or set()
            dept_ids = [item for item in dept_ids if item in allowed]
        return dept_ids
    if context.is_all_scope:
        return None
    return sorted(context.visible_dept_ids or {context.dept_id})


async def _personal_roster(
    session: AsyncSession, dept_ids: list[int] | None
) -> list[SysUser]:
    """个人周总结应报人员：数据范围内在职员工，默认排除系统管理员。"""
    admin_ids = (
        select(SysUserRole.user_id)
        .join(SysRole, SysRole.id == SysUserRole.role_id)
        .where(
            SysRole.role_code == "ADMIN",
            SysRole.deleted == 0,
            SysUserRole.deleted == 0,
        )
    )
    conditions = [
        SysUser.deleted == 0,
        SysUser.status == "ENABLED",
        SysUser.id.not_in(admin_ids),
    ]
    if dept_ids is not None:
        conditions.append(SysUser.dept_id.in_(dept_ids or [0]))
    return list(
        (
            await session.execute(select(SysUser).where(*conditions).order_by(SysUser.id))
        )
        .scalars()
        .all()
    )


async def _week_reporter_ids(
    session: AsyncSession, start: date, end: date, user_ids: set[int]
) -> set[int]:
    """本周有已生效日志的人（草稿/驳回不计），用于只给有内容的人生成草稿与提醒。"""
    if not user_ids:
        return set()
    rows = (
        await session.execute(
            select(WlWorklog.user_id)
            .where(
                WlWorklog.deleted == 0,
                WlWorklog.log_date >= start.isoformat(),
                WlWorklog.log_date <= end.isoformat(),
                WlWorklog.status.in_(
                    [
                        WorklogStatus.SUBMITTED,
                        WorklogStatus.PENDING_APPROVE,
                        WorklogStatus.CONFIRMED,
                    ]
                ),
                WlWorklog.user_id.in_(user_ids),
            )
            .distinct()
        )
    ).scalars().all()
    return {int(item) for item in rows}


async def _personal_reports_of_week(
    session: AsyncSession, start: date, user_ids: set[int]
) -> dict[int, WkWeekly]:
    """当周个人周总结（一人一条）。"""
    if not user_ids:
        return {}
    rows = (
        (
            await session.execute(
                select(WkWeekly)
                .where(
                    WkWeekly.deleted == 0,
                    WkWeekly.scope == WeeklyScope.PERSONAL,
                    WkWeekly.week_start == start,
                    WkWeekly.user_id.in_(user_ids),
                )
                .order_by(WkWeekly.id.desc())
            )
        )
        .scalars()
        .all()
    )
    result: dict[int, WkWeekly] = {}
    for item in rows:
        result.setdefault(int(item.user_id or 0), item)
    return result


async def _dept_subtree(session: AsyncSession, dept_ids: list[int]) -> list[int]:
    """把部门 ID 展开为「本部门 + 全部下级部门」。"""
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


def _fallback_content(snapshot: dict[str, object], scope: str) -> str:
    """AI 不可用时的纯数据模板（保证流程可用，标记为待补充）。"""
    label = str(snapshot["weekLabel"])
    members = snapshot["members"] if isinstance(snapshot["members"], list) else []
    by_project = snapshot["byProject"] if isinstance(snapshot["byProject"], list) else []
    entries = snapshot["entries"] if isinstance(snapshot["entries"], list) else []
    lines: list[str] = []
    if scope == WeeklyScope.PROJECT:
        lines.append(f"# {snapshot.get('projectName', '项目')} 周报（{label}）")
        lines.append(
            f"\n> 本周共 {snapshot['logCount']} 条日志 / {snapshot['totalHours']} 小时 / "
            f"{snapshot['memberCount']} 人参与。以下为数据汇总，AI 生成暂不可用，请人工补充。"
        )
        lines.append("\n## 一、本周进展\n")
        for item in members:
            lines.append(
                f"- {item['name']}：{item['logCount']} 条日志，{item['hours']} 小时"
            )
        if not members:
            lines.append("- 暂无")
        lines.append("\n## 二、工时投入\n")
        for item in by_project:
            lines.append(f"- {item['name']}：{item['hours']} 小时（{item['logCount']} 条）")
        if not by_project:
            lines.append("- 暂无")
        lines.append("\n## 三、问题与风险\n")
        risky = [entry for entry in entries if entry["problem"]]
        for entry in risky[:10]:
            lines.append(f"- {entry['date']} {entry['user']}：{entry['problem']}")
        if not risky:
            lines.append("- 暂无")
        lines.append("\n## 四、下周计划\n")
        plans = [entry for entry in entries if entry["plan"]]
        for entry in plans[-10:]:
            lines.append(f"- {entry['date']} {entry['user']}：{entry['plan']}")
        if not plans:
            lines.append("- 暂无")
        lines.append("\n## 五、需要协调支持\n- 暂无")
    else:
        lines.append(f"# {snapshot.get('userName', '')} 周总结（{label}）")
        lines.append(
            f"\n> 本周共 {snapshot['logCount']} 条日志 / {snapshot['totalHours']} 小时。"
            "AI 生成暂不可用，以下为数据汇总，请人工补充。"
        )
        lines.append("\n## 一、本周工作概览\n")
        for item in by_project:
            lines.append(f"- {item['name']}：{item['hours']} 小时（{item['logCount']} 条）")
        if not by_project:
            lines.append("- 暂无")
        lines.append("\n## 二、主要产出\n")
        contents = [entry["content"] for entry in entries if entry["content"]]
        lines.extend([f"- {text}" for text in contents[-15:]] or ["- 暂无"])
        lines.append("\n## 三、问题与阻塞\n")
        problems = [entry["problem"] for entry in entries if entry["problem"]]
        lines.extend([f"- {text}" for text in problems[:10]] or ["- 暂无"])
        lines.append("\n## 四、下周计划\n")
        plans = [entry["plan"] for entry in entries if entry["plan"]]
        lines.extend([f"- {text}" for text in plans[-10:]] or ["- 暂无"])
        lines.append("\n## 五、复盘与改进\n- 暂无")
    return "\n".join(lines)


# ---------------------------------------------------------------- 生成


async def _find_report(
    session: AsyncSession,
    *,
    scope: str,
    project_id: int,
    user_id: int,
    start: date,
) -> WkWeekly | None:
    """按「范围 + 项目/人 + 周一」定位已有周报。"""
    result = await session.execute(
        select(WkWeekly).where(
            WkWeekly.deleted == 0,
            WkWeekly.scope == scope,
            WkWeekly.project_id == project_id,
            WkWeekly.user_id == user_id,
            WkWeekly.week_start == start.isoformat(),
        )
    )
    return result.scalars().first()


async def _next_serial(session: AsyncSession, *, scope: str, start: date) -> int:
    """同一周的编号流水。"""
    result = await session.execute(
        select(func.count(WkWeekly.id)).where(
            WkWeekly.deleted == 0,
            WkWeekly.scope == scope,
            WkWeekly.week_start == start.isoformat(),
        )
    )
    return int(result.scalar_one() or 0) + 1


async def _load_project(session: AsyncSession, project_id: int) -> PrjProject:
    """读取项目，不存在时抛 404。"""
    project = await session.get(PrjProject, project_id)
    if project is None or project.deleted:
        raise NotFoundError("项目不存在")
    return project


async def _pm_project_ids(session: AsyncSession, context: AuthContext) -> set[int]:
    """当前用户以组内 PM 角色参与的项目 ID（支持一人多角色）。"""
    from pms.project.service import split_member_roles

    rows = await session.execute(
        select(PrjMember.project_id, PrjMember.role_in_project).where(
            PrjMember.user_id == context.user_id,
            PrjMember.deleted == 0,
        )
    )
    return {
        int(project_id)
        for project_id, role_text in rows.all()
        if "PM" in split_member_roles(role_text)
    }


async def can_manage_project_weekly(
    session: AsyncSession, context: AuthContext, project: PrjProject
) -> bool:
    """项目周报写权限（生成 / 编辑 / 确认）：实际项目经理、PMO 或系统管理员。

    不再用通用 `is_project_manager` 兜底，避免公司领导（EXEC）被当成任意项目的
    项目经理而看到批量生成 / 生成入口；领导保留只读查看与汇总统计。
    """
    if context.has_any_role(*_WEEKLY_MANAGE_ROLES):
        return True
    return await is_assigned_project_manager(session, context, project)


async def ensure_can_generate(
    session: AsyncSession,
    context: AuthContext,
    *,
    scope: str,
    project_id: int = 0,
) -> PrjProject | None:
    """生成权限：项目周报需项目经理 / PMO / 管理员；个人周总结只能生成自己的。"""
    if scope == WeeklyScope.PROJECT:
        if not project_id:
            raise ParamError("项目周报需指定项目")
        project = await _load_project(session, project_id)
        if not await can_manage_project_weekly(session, context, project):
            raise ForbiddenError(
                "仅该项目的项目经理、PMO 或系统管理员可生成项目周报"
            )
        return project
    if scope != WeeklyScope.PERSONAL:
        raise ParamError("scope 只能是 PROJECT / PERSONAL")
    if not context.has_permission("worklog:create"):
        raise ForbiddenError("当前账号未开通日志填报，无需生成个人周总结")
    return None


async def preview_snapshot(
    session: AsyncSession,
    context: AuthContext,
    *,
    project_id: int,
    week_start: date | None = None,
    max_logs: int = 300,
) -> dict[str, object]:
    """生成前的依据日志预览：只读，不调 AI、不落库。

    与生成的取数口径完全一致（已生效日志 + 多项目按明细归属），
    便于项目经理点「生成」前先核对数据。
    """
    project = await _load_project(session, project_id)
    if not await can_view_project_weekly(session, context, project):
        raise ForbiddenError("无权查看该项目周报")
    start, end = week_bounds(week_start)
    snapshot = await _build_snapshot(
        session,
        scope=WeeklyScope.PROJECT,
        start=start,
        end=end,
        project=project,
        max_logs=max_logs,
    )
    return {
        "projectId": project.id,
        "projectCode": project.project_code,
        "projectName": project.project_name,
        "weekStart": start.isoformat(),
        "weekEnd": end.isoformat(),
        "weekLabel": snapshot["weekLabel"],
        "dateFrom": snapshot["dateFrom"],
        "dateTo": snapshot["dateTo"],
        "totalHours": snapshot["totalHours"],
        "logCount": snapshot["logCount"],
        "memberCount": snapshot["memberCount"],
        "riskLogCount": snapshot["riskLogCount"],
        "members": snapshot["members"],
        "byDay": snapshot["byDay"],
        "entries": snapshot["entries"],
    }


async def generate(
    session: AsyncSession,
    *,
    scope: str,
    user_id: int,
    operator_id: int = 0,
    project_id: int = 0,
    week_start: date | None = None,
    source: str = WeeklySource.MANUAL,
    notify: bool = True,
) -> WkWeekly:
    """生成（或重新生成）一条周报：取数 → 调 AI → 落库。

    `source=AUTO` 时不覆盖已确认周报，保证人工确认结果不被定时任务冲掉。
    """
    start, end = week_bounds(week_start)
    label = week_label(start)
    project: PrjProject | None = None
    if scope == WeeklyScope.PROJECT:
        if not project_id:
            raise ParamError("项目周报需指定项目")
        project = await _load_project(session, project_id)
        owner_id = project.pm_id or user_id
    else:
        owner_id = user_id
    if not owner_id:
        raise ParamError("周报缺少归属人")

    existing = await _find_report(
        session, scope=scope, project_id=project_id, user_id=owner_id, start=start
    )
    # 自动任务不覆盖人工成果：已确认或人工已生成的周报一律跳过，避免冲掉修订内容
    if (
        existing is not None
        and source == WeeklySource.AUTO
        and (existing.status == WeeklyStatus.CONFIRMED or existing.source == WeeklySource.MANUAL)
    ):
        logger.info("周报已人工生成/确认，自动任务跳过：%s %s", scope, label)
        return existing

    config = ConfigService(session)
    max_logs = await config.get_int("weekly.ai.maxLogs") or 150
    snapshot = await _build_snapshot(
        session,
        scope=scope,
        start=start,
        end=end,
        project=project,
        owner_id=owner_id,
        max_logs=max_logs,
    )

    # 提示词按「部门 → 上级部门 → 全公司默认 → 内置」匹配，部门可各自定制
    owner: SysUser | None = None
    if project is None:
        owner = await session.get(SysUser, owner_id) if owner_id else None
        target_dept_id = int(owner.dept_id or 0) if owner else 0
        title = f"{owner.real_name if owner else ''} 周总结（{label}）"
    else:
        target_dept_id = int(project.dept_id or 0)
        title = f"{project.project_name} 项目周报（{label}）"
    snapshot["deptName"] = await _dept_name(session, target_dept_id)
    template = await prompt_service.resolve(
        session, scope=scope, dept_id=target_dept_id
    )

    content = _fallback_content(snapshot, scope)
    ai_used = 0
    ai_message = ""
    model = ""
    if ai_client.is_configured():
        model = get_settings().deepseek_model or ""
        messages = prompt_service.build_messages(template, snapshot)
        try:
            content = await ai_client.chat(messages)
            ai_used = 1
        except AiError as exc:
            ai_message = str(exc)[:500]
            logger.warning("周报 AI 生成失败，已降级为数据模板：%s", ai_message)
    else:
        ai_message = "未配置 DEEPSEEK_API_KEY，已生成数据模板"

    if existing is None:
        serial = await _next_serial(session, scope=scope, start=start)
        report = WkWeekly(
            report_no=next_report_no(start, scope, serial),
            scope=scope,
            project_id=project_id,
            user_id=owner_id,
            week_start=start,
            week_end=end,
            week_label=label,
            create_by=operator_id or owner_id,
        )
        session.add(report)
    else:
        report = existing
        report.revision = int(report.revision or 1) + 1
        report.update_by = operator_id or owner_id

    report.dept_id = target_dept_id

    report.week_start = start
    report.week_end = end
    report.week_label = label
    report.title = title[:200]
    report.content = content
    report.stats_json = json.dumps(
        {
            **{key: value for key, value in snapshot.items() if key != "entries"},
            # 记录所用提示词，便于事后排查「部门模板是否生效」
            "promptId": template.prompt_id,
            "promptName": template.name,
        },
        ensure_ascii=False,
    )
    report.status = WeeklyStatus.GENERATED
    report.source = source
    report.ai_used = ai_used
    report.ai_model = model
    report.ai_message = ai_message
    report.confirm_by = 0
    report.confirm_time = None
    await session.flush()
    # `create_time` / `update_time` 依赖数据库默认值，INSERT 后不会自动回填；
    # 异步会话里惰性加载会抛 MissingGreenlet，这里显式刷新这两个字段。
    await session.refresh(report, attribute_names=["create_time", "update_time"])

    if notify and project is not None:
        target = project.pm_id or owner_id
        if target:
            await notice_service.create_notice(
                session,
                receiver_id=target,
                title="项目周报待确认",
                content=f"「{project.project_name}」{label} 周报已生成，请确认或编辑后确认。",
                notice_type="SYSTEM",
                biz_type="WEEKLY",
                biz_id=report.id,
            )
    logger.info(
        "周报生成：%s %s 状态=%s AI=%s 日志=%s 提示词=%s",
        scope,
        label,
        report.status,
        "成功" if ai_used else "降级",
        snapshot["logCount"],
        template.name,
    )
    return report


async def auto_generate_weeklies(
    session: AsyncSession, *, week_start: date | None = None
) -> dict[str, int]:
    """定时任务入口：为在建项目批量生成项目周报。"""
    start, _ = week_bounds(week_start)
    result = await session.execute(
        select(PrjProject).where(
            PrjProject.deleted == 0,
            PrjProject.status.in_(_ACTIVE_STATUSES),
            PrjProject.pm_id != 0,
        )
    )
    projects = list(result.scalars().all())
    generated = 0
    skipped = 0
    for project in projects:
        existing = await _find_report(
            session,
            scope=WeeklyScope.PROJECT,
            project_id=project.id,
            user_id=project.pm_id,
            start=start,
        )
        if existing is not None and (
            existing.status == WeeklyStatus.CONFIRMED
            or existing.source == WeeklySource.MANUAL
        ):
            skipped += 1
            continue
        await generate(
            session,
            scope=WeeklyScope.PROJECT,
            project_id=project.id,
            user_id=project.pm_id,
            operator_id=project.pm_id,
            week_start=start,
            source=WeeklySource.AUTO,
        )
        generated += 1
    logger.info("项目周报自动生成完成：生成 %s 个，跳过（已确认）%s 个", generated, skipped)
    return {"generated": generated, "skipped": skipped}


# ---------------------------------------------------------------- 查询与编辑


async def _project_names(
    session: AsyncSession, reports: list[WkWeekly]
) -> dict[int, str]:
    """周报涉及的项目名。"""
    return await worklog_service.project_names(
        session, {report.project_id for report in reports if report.project_id}
    )


async def _user_name_map(session: AsyncSession, user_ids: set[int]) -> dict[int, str]:
    """批量取用户姓名（真实姓名优先，回退登录名）。"""
    ids = {int(item) for item in user_ids if int(item or 0) > 0}
    if not ids:
        return {}
    result = await session.execute(
        select(SysUser.id, SysUser.real_name, SysUser.username).where(SysUser.id.in_(ids))
    )
    return {
        int(user_id): (real_name or username)
        for user_id, real_name, username in result.all()
    }


async def _user_names(
    session: AsyncSession, reports: list[WkWeekly]
) -> dict[int, str]:
    """周报归属人姓名。"""
    ids = {int(report.user_id) for report in reports if report.user_id}
    ids |= {int(report.confirm_by) for report in reports if report.confirm_by}
    return await _user_name_map(session, ids)


def _out(
    report: WkWeekly,
    *,
    project_name: str = "",
    user_name: str = "",
    confirm_name: str = "",
    with_content: bool = False,
) -> dict[str, object]:
    """周报出参。"""
    payload: dict[str, object] = {
        "id": report.id,
        "reportNo": report.report_no,
        "scope": report.scope,
        "projectId": report.project_id,
        "projectName": project_name,
        "userId": report.user_id,
        "userName": user_name,
        "weekStart": _date_text(report.week_start),
        "weekEnd": _date_text(report.week_end),
        "weekLabel": report.week_label,
        "title": report.title,
        "status": report.status,
        "source": report.source,
        "revision": report.revision,
        "aiUsed": report.ai_used,
        "aiModel": report.ai_model,
        "aiMessage": report.ai_message,
        "confirmBy": report.confirm_by,
        "confirmName": confirm_name,
        "confirmTime": _time_text(report.confirm_time),
        "createTime": _time_text(report.create_time),
    }
    if with_content:
        payload["content"] = report.content
        try:
            payload["stats"] = json.loads(report.stats_json or "{}")
        except ValueError:
            payload["stats"] = {}
    return payload


async def list_reports(
    session: AsyncSession,
    context: AuthContext,
    *,
    scope: str = WeeklyScope.PROJECT,
    week_start: str = "",
    project_id: int = 0,
    status: str = "",
    keyword: str = "",
    offset: int = 0,
    limit: int = 20,
) -> tuple[list[dict[str, object]], int]:
    """周报列表：项目周报按「项目经理 + 领导层」口径过滤，个人周总结只返回本人。"""
    conditions = [WkWeekly.deleted == 0, WkWeekly.scope == scope]
    if scope == WeeklyScope.PERSONAL:
        conditions.append(WkWeekly.user_id == context.user_id)
    if project_id:
        conditions.append(WkWeekly.project_id == project_id)
    if week_start:
        conditions.append(WkWeekly.week_start == week_start)
    if status:
        conditions.append(WkWeekly.status == status)
    text = (keyword or "").strip()
    if text:
        like = f"%{text}%"
        conditions.append(or_(WkWeekly.title.like(like), WkWeekly.content.like(like)))
    result = await session.execute(
        select(WkWeekly)
        .where(*conditions)
        .order_by(WkWeekly.week_start.desc(), WkWeekly.id.desc())
    )
    candidates = list(result.scalars().all())

    visible: list[WkWeekly] = []
    project_cache: dict[int, bool] = {}
    for report in candidates:
        if scope == WeeklyScope.PROJECT:
            if report.project_id not in project_cache:
                project = await session.get(PrjProject, report.project_id)
                project_cache[report.project_id] = bool(
                    project and not project.deleted
                    and await can_view_project_weekly(session, context, project)
                )
            if not project_cache[report.project_id]:
                continue
        visible.append(report)

    total = len(visible)
    page = visible[offset : offset + limit] if limit > 0 else visible
    names = await _project_names(session, page)
    users = await _user_names(session, page)
    return (
        [
            _out(
                report,
                project_name=names.get(report.project_id, ""),
                user_name=users.get(report.user_id, ""),
                confirm_name=users.get(report.confirm_by, ""),
            )
            for report in page
        ],
        total,
    )


def _as_date(value: object) -> date | None:
    """兼容数据库返回的 date / datetime / ISO 字符串。"""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            return None
    return None


def _project_in_week(project: PrjProject, start: date, end: date) -> bool:
    """项目是否在所选周处于执行期。

    优先使用实际起止日期；未填实际日期时，开始用计划开始日、结束仅对已完成
    项目回退到计划结束日。没有开始日期的历史项目不做排除，避免误伤脏数据。
    """
    project_start = _as_date(project.actual_start) or _as_date(project.plan_start)
    if project_start is None:
        project_start = _as_date(project.create_time)
    if project_start is not None and project_start > end:
        return False
    actual_end = _as_date(project.actual_end)
    if actual_end is not None:
        return actual_end >= start
    plan_end = _as_date(project.plan_end)
    if str(project.status) == "COMPLETED" and plan_end is not None:
        return plan_end >= start
    return True


async def project_weekly_summary(
    session: AsyncSession,
    context: AuthContext,
    *,
    week_start: date | None = None,
    dept_id: int = 0,
    include_sub: bool = False,
    project_id: int = 0,
    status: str = "",
) -> dict[str, object]:
    """项目周报管理汇总：已有当周周报的项目 + 执行期内的活跃项目，按部门分组。

    与周报列表不同，这里会包含**未生成周报的执行期项目**，用于管理层确认是否收齐；
    同时不会因为项目日期与周次不完全匹配而隐藏已经生成的周报。
    汇总统计与 `departments` 均按同一组筛选条件（含状态）计算。
    """
    if status and status not in {
        WeeklyStatus.GENERATED,
        WeeklyStatus.CONFIRMED,
        "MISSING",
    }:
        raise ParamError("status 只能是 GENERATED / CONFIRMED / MISSING")

    start, end = week_bounds(week_start)
    dept_ids: list[int] | None
    if dept_id:
        if not context.can_see_dept(dept_id):
            raise DataForbiddenError("无该部门周报汇总权限")
        dept_ids = await _dept_subtree(session, [dept_id]) if include_sub else [dept_id]
        if not context.is_all_scope:
            allowed: set[int] | frozenset[int] = context.visible_dept_ids or set()
            dept_ids = [item for item in dept_ids if item in allowed]
    elif context.is_all_scope:
        dept_ids = None
    else:
        dept_ids = sorted(context.visible_dept_ids or {context.dept_id})

    conditions = [PrjProject.deleted == 0]
    if dept_ids is not None:
        conditions.append(PrjProject.dept_id.in_(dept_ids or [0]))
    if project_id:
        conditions.append(PrjProject.id == project_id)
    projects = list(
        (
            await session.execute(
                select(PrjProject)
                .where(*conditions)
                .order_by(PrjProject.id.desc())
            )
        )
        .scalars()
        .all()
    )

    project_ids = [int(project.id) for project in projects]

    # 部门视图补充：本部门成员参与、但归属于其他部门的项目，只读参考，
    # 不计入应报项目与收齐率（周报责任仍在各项目 PM）。
    owned_ids = set(project_ids)
    participating: list[PrjProject] = []
    if dept_ids is not None:
        participating = await _participating_projects(
            session,
            dept_ids=dept_ids,
            exclude_ids=owned_ids,
            project_id=project_id,
        )
    project_ids += [int(project.id) for project in participating]
    reports: list[WkWeekly] = []
    if project_ids:
        reports = list(
            (
                await session.execute(
                    select(WkWeekly)
                    .where(
                        WkWeekly.deleted == 0,
                        WkWeekly.scope == WeeklyScope.PROJECT,
                        WkWeekly.week_start == start,
                        WkWeekly.project_id.in_(project_ids),
                    )
                    .order_by(WkWeekly.id.desc())
                )
            )
            .scalars()
            .all()
        )
    report_by_project: dict[int, WkWeekly] = {}
    for report_item in reports:
        report_by_project.setdefault(int(report_item.project_id or 0), report_item)

    # 已有当周周报必须保留（自动生成可能覆盖项目日期之外的周）；
    # 没有周报的项目，只把所选周处于执行期的活跃项目算作“未生成”。
    projects = [
        project
        for project in projects
        if int(project.id) in report_by_project
        or (
            str(project.status) in _ACTIVE_STATUSES
            and _project_in_week(project, start, end)
        )
    ]
    participating = [
        project
        for project in participating
        if int(project.id) in report_by_project
        or (
            str(project.status) in _ACTIVE_STATUSES
            and _project_in_week(project, start, end)
        )
    ]

    user_names = await _user_name_map(
        session,
        {int(project.pm_id or 0) for project in projects if project.pm_id}
        | {int(project.pm_id or 0) for project in participating if project.pm_id}
        | {int(report.confirm_by or 0) for report in reports if report.confirm_by},
    )
    dept_meta = await _dept_meta(
        session,
        {int(project.dept_id or 0) for project in projects}
        | {int(project.dept_id or 0) for project in participating},
    )
    member_counts = await _dept_member_counts(
        session,
        {int(project.id) for project in participating},
        dept_ids or [],
    )
    if context.has_any_role(*_WEEKLY_MANAGE_ROLES):
        weekly_manager_projects = {int(project.id) for project in projects}
    else:
        pm_project_ids = await _pm_project_ids(session, context)
        weekly_manager_projects = {
            int(project.id)
            for project in projects
            if int(project.pm_id or 0) == context.user_id
            or int(project.id) in pm_project_ids
        }

    rows: list[dict[str, object]] = []
    for project in projects:
        project_report = report_by_project.get(int(project.id))
        report_status = (
            str(project_report.status) if project_report is not None else "MISSING"
        )
        rows.append(
            {
                "projectId": str(project.id),
                "projectCode": project.project_code,
                "projectName": project.project_name,
                "deptId": str(project.dept_id or 0),
                "deptName": str(
                    (dept_meta.get(int(project.dept_id or 0)) or {}).get("name") or ""
                )
                or "未分配部门",
                "pmId": str(project.pm_id or 0),
                "pmName": user_names.get(int(project.pm_id or 0), ""),
                "canGenerate": int(project.id) in weekly_manager_projects,
                "reportId": str(project_report.id) if project_report is not None else "",
                "reportNo": project_report.report_no if project_report is not None else "",
                "reportTitle": project_report.title if project_report is not None else "",
                "reportStatus": report_status,
                "revision": int(project_report.revision)
                if project_report is not None
                else 0,
                "source": project_report.source if project_report is not None else "",
                "confirmName": user_names.get(int(project_report.confirm_by or 0), "")
                if project_report is not None
                else "",
                "confirmTime": _time_text(project_report.confirm_time)
                if project_report is not None
                else "",
                "weekStart": start.isoformat(),
                "weekEnd": end.isoformat(),
                "weekLabel": week_label(start),
            }
        )

    participation_rows: list[dict[str, object]] = []
    for project in participating:
        project_report = report_by_project.get(int(project.id))
        dept_key = int(project.dept_id or 0)
        participation_rows.append(
            {
                "projectId": str(project.id),
                "projectCode": project.project_code,
                "projectName": project.project_name,
                "deptId": str(dept_key),
                "deptName": str((dept_meta.get(dept_key) or {}).get("name") or "")
                or "未分配部门",
                "pmName": user_names.get(int(project.pm_id or 0), ""),
                "memberCount": int(member_counts.get(int(project.id), 0)),
                "reportStatus": (
                    str(project_report.status)
                    if project_report is not None
                    else "MISSING"
                ),
                "confirmName": user_names.get(int(project_report.confirm_by or 0), "")
                if project_report is not None
                else "",
                "confirmTime": _time_text(project_report.confirm_time)
                if project_report is not None
                else "",
            }
        )
    if status:
        participation_rows = [
            row for row in participation_rows if row["reportStatus"] == status
        ]
    participation_rows.sort(
        key=lambda row: (
            {"MISSING": 0, "GENERATED": 1, "CONFIRMED": 2}.get(
                str(row["reportStatus"]), 9
            ),
            str(row["projectName"]),
        )
    )

    all_project_count = len(rows)
    filtered = [row for row in rows if not status or row["reportStatus"] == status]
    total = len(filtered)
    confirmed_count = sum(
        1 for row in filtered if row["reportStatus"] == WeeklyStatus.CONFIRMED
    )
    pending_count = sum(
        1 for row in filtered if row["reportStatus"] == WeeklyStatus.GENERATED
    )
    missing_count = total - confirmed_count - pending_count
    generated_count = confirmed_count + pending_count
    summary = {
        "projectCount": total,
        "generatedCount": generated_count,
        "confirmedCount": confirmed_count,
        "pendingCount": pending_count,
        "missingCount": missing_count,
        "reportRate": round(generated_count / total * 100, 1) if total else 0,
        "confirmRate": round(confirmed_count / total * 100, 1) if total else 0,
    }

    group_rows: dict[str, list[dict[str, object]]] = {}
    for row in filtered:
        group_rows.setdefault(str(row["deptId"]), []).append(row)

    status_order = {"MISSING": 0, "GENERATED": 1, "CONFIRMED": 2}
    departments: list[dict[str, object]] = []
    for dept_key, items in group_rows.items():
        items.sort(
            key=lambda row: (
                status_order.get(str(row["reportStatus"]), 9),
                str(row["projectName"]),
            )
        )
        dept_confirmed = sum(
            1 for row in items if row["reportStatus"] == WeeklyStatus.CONFIRMED
        )
        dept_pending = sum(
            1 for row in items if row["reportStatus"] == WeeklyStatus.GENERATED
        )
        departments.append(
            {
                "deptId": dept_key,
                "deptName": items[0]["deptName"],
                "projectCount": len(items),
                "generatedCount": dept_confirmed + dept_pending,
                "confirmedCount": dept_confirmed,
                "pendingCount": dept_pending,
                "missingCount": len(items) - dept_confirmed - dept_pending,
                "projects": items,
            }
        )
    def _dept_sort_key(item: dict[str, object]) -> tuple[int, int, int]:
        meta = dept_meta.get(int(str(item["deptId"]))) or {}
        return (
            int(str(meta.get("level") or 999)),
            int(str(meta.get("sort") or 0)),
            int(str(item["deptId"])),
        )

    departments.sort(key=_dept_sort_key)

    return {
        "weekStart": start.isoformat(),
        "weekEnd": end.isoformat(),
        "weekLabel": week_label(start),
        "summary": summary,
        "departments": departments,
        "participation": participation_rows,
        "filteredCount": len(filtered),
        "allProjectCount": all_project_count,
    }


async def project_weekly_board(
    session: AsyncSession,
    context: AuthContext,
    *,
    week_start: date | None = None,
    project_id: int = 0,
    status: str = "",
    offset: int = 0,
    limit: int = 20,
) -> tuple[list[dict[str, object]], int]:
    """项目周报台账：应报项目 + 当周周报状态（含未生成）。

    与周报列表的区别：没生成周报的项目也会返回（`MISSING`），让项目经理能看清
    哪些项目还没生成；本周尚未到「周五 12:00 自动生成」时标记 `autoPending`。
    范围：管理层按数据范围，普通用户只看自己任项目经理的项目。
    """
    if status and status not in {
        WeeklyStatus.GENERATED,
        WeeklyStatus.CONFIRMED,
        "MISSING",
    }:
        raise ParamError("status 只能是 GENERATED / CONFIRMED / MISSING")

    privileged = (
        context.is_privileged
        or context.has_any_role("ADMIN")
        or context.has_permission(PROJECT_WEEKLY_VIEW_PERM)
    )
    if not privileged and not await _is_any_project_pm(session, context.user_id):
        raise ForbiddenError("无项目周报台账权限")

    start, end = week_bounds(week_start)
    conditions = [PrjProject.deleted == 0]
    if privileged:
        if not context.is_all_scope:
            conditions.append(
                PrjProject.dept_id.in_(
                    sorted(context.visible_dept_ids or {context.dept_id})
                )
            )
    else:
        pm_member = select(PrjMember.project_id).where(
            PrjMember.user_id == context.user_id,
            PrjMember.deleted == 0,
        )
        conditions.append(
            or_(PrjProject.pm_id == context.user_id, PrjProject.id.in_(pm_member))
        )
    if project_id:
        conditions.append(PrjProject.id == project_id)
    projects = list(
        (await session.execute(select(PrjProject).where(*conditions))).scalars().all()
    )

    project_ids = [int(project.id) for project in projects]
    report_of_project: dict[int, WkWeekly] = {}
    if project_ids:
        weeklies = list(
            (
                await session.execute(
                    select(WkWeekly)
                    .where(
                        WkWeekly.deleted == 0,
                        WkWeekly.scope == WeeklyScope.PROJECT,
                        WkWeekly.week_start == start,
                        WkWeekly.project_id.in_(project_ids),
                    )
                    .order_by(WkWeekly.id.desc())
                )
            )
            .scalars()
            .all()
        )
        for item in weeklies:
            report_of_project.setdefault(int(item.project_id or 0), item)

    confirm_names = await _user_name_map(
        session,
        {int(report.confirm_by or 0) for report in report_of_project.values()},
    )

    # 自动生成时间：所选周的周五 12:00；当前还没到就标记「待自动生成」
    auto_enabled = await ConfigService(session).get_bool("weekly.auto.enabled")
    friday_cutoff = datetime.combine(start + timedelta(days=4), time(12, 0))
    auto_pending = auto_enabled and datetime.now() < friday_cutoff

    if context.has_any_role(*_WEEKLY_MANAGE_ROLES):
        weekly_manager_projects = set(project_ids)
    else:
        pm_project_ids = await _pm_project_ids(session, context)
        weekly_manager_projects = {
            int(project.id)
            for project in projects
            if int(project.pm_id or 0) == context.user_id
            or int(project.id) in pm_project_ids
        }

    rows: list[dict[str, object]] = []
    for project in projects:
        report = report_of_project.get(int(project.id))
        if report is None and not (
            str(project.status) in _ACTIVE_STATUSES
            and _project_in_week(project, start, end)
        ):
            continue
        report_status = str(report.status) if report is not None else "MISSING"
        can_manage_weekly = int(project.id) in weekly_manager_projects
        rows.append(
            {
                "id": str(report.id) if report is not None else "",
                "projectId": str(project.id),
                "projectCode": project.project_code,
                "canGenerate": can_manage_weekly,
                "canManage": can_manage_weekly,
                "projectName": project.project_name,
                "weekStart": start.isoformat(),
                "weekLabel": week_label(start),
                "title": report.title if report is not None else "",
                "status": report_status,
                # 没有周报且尚未到自动生成时间：前端显示「待周五自动生成」
                "autoPending": report is None and auto_pending,
                "source": report.source if report is not None else "",
                "revision": int(report.revision or 0) if report is not None else 0,
                "aiUsed": int(report.ai_used or 0) if report is not None else 0,
                "confirmName": confirm_names.get(int(report.confirm_by or 0), "")
                if report is not None
                else "",
                "confirmTime": _time_text(report.confirm_time)
                if report is not None
                else "",
                "createTime": _time_text(report.create_time)
                if report is not None
                else "",
            }
        )

    if status:
        rows = [row for row in rows if row["status"] == status]
    rows.sort(
        key=lambda row: (
            {"MISSING": 0, "GENERATED": 1, "CONFIRMED": 2}.get(
                str(row["status"]), 9
            ),
            str(row["projectName"]),
        )
    )
    total = len(rows)
    page = rows[offset : offset + limit] if limit > 0 else rows
    return page, total


async def my_personal_week(
    session: AsyncSession, context: AuthContext, *, week_start: date | None = None
) -> dict[str, object]:
    """本人某一周的个人周总结状态（始终返回一行，没生成时 status=MISSING）。

    `autoPending` 表示「本周有日志、还没到周五 12:10 自动生成时间」；
    `hasLogs` 供前端区分「无日志未生成」和「还没到时间」。
    """
    start, end = week_bounds(week_start)
    report = await _find_report(
        session,
        scope=WeeklyScope.PERSONAL,
        project_id=0,
        user_id=context.user_id,
        start=start,
    )
    has_logs = bool(
        await _week_reporter_ids(session, start, end, {int(context.user_id)})
    )
    auto_enabled = await ConfigService(session).get_bool(
        "weekly.personal.auto.enabled"
    )
    cutoff = datetime.combine(start + timedelta(days=4), time(12, 10))
    auto_pending = (
        report is None
        and auto_enabled
        and has_logs
        and datetime.now() < cutoff
    )

    confirm_name = ""
    if report is not None and report.confirm_by:
        names = await _user_name_map(session, {int(report.confirm_by)})
        confirm_name = names.get(int(report.confirm_by), "")

    return {
        "id": str(report.id) if report is not None else "",
        "weekStart": start.isoformat(),
        "weekEnd": end.isoformat(),
        "weekLabel": week_label(start),
        "title": report.title if report is not None else "",
        "status": str(report.status) if report is not None else "MISSING",
        "source": report.source if report is not None else "",
        "revision": int(report.revision or 0) if report is not None else 0,
        "aiUsed": int(report.ai_used or 0) if report is not None else 0,
        "confirmName": confirm_name,
        "confirmTime": _time_text(report.confirm_time)
        if report is not None
        else "",
        "createTime": _time_text(report.create_time) if report is not None else "",
        "autoEnabled": auto_enabled,
        "autoPending": auto_pending,
        "hasLogs": has_logs,
        "isCurrentWeek": start == week_bounds()[0],
    }


async def personal_weekly_summary(
    session: AsyncSession,
    context: AuthContext,
    *,
    week_start: date | None = None,
    dept_id: int = 0,
    include_sub: bool = False,
    status: str = "",
    keyword: str = "",
) -> dict[str, object]:
    """个人周总结汇总：按部门统计「应报人数 / 已生成 / 已确认 / 未生成」。

    口径：
    - 应报 = 数据范围内在职员工（`ENABLED`），默认排除系统管理员；
    - 部门按人员当前 `dept_id` 归属，不使用周报里的部门快照；
    - 只返回提交与确认状态，不返回正文（个人周总结仅本人可读）。
    """
    if status and status not in {
        WeeklyStatus.GENERATED,
        WeeklyStatus.CONFIRMED,
        "MISSING",
    }:
        raise ParamError("status 只能是 GENERATED / CONFIRMED / MISSING")

    start, end = week_bounds(week_start)
    dept_ids = await _personal_dept_ids(
        session, context, dept_id=dept_id, include_sub=include_sub
    )
    roster = await _personal_roster(session, dept_ids)
    report_of_user = await _personal_reports_of_week(
        session, start, {int(user.id) for user in roster}
    )

    dept_meta = await _dept_meta(
        session, {int(user.dept_id or 0) for user in roster}
    )
    name_of = {int(user.id): user.real_name for user in roster}

    entries: list[dict[str, object]] = []
    for user in roster:
        report = report_of_user.get(int(user.id))
        dept_key = int(user.dept_id or 0)
        entries.append(
            {
                "userId": str(user.id),
                "userName": user.real_name,
                "deptId": str(dept_key),
                "deptName": str((dept_meta.get(dept_key) or {}).get("name") or "")
                or "未分配部门",
                "reportId": str(report.id) if report is not None else "",
                "reportStatus": (
                    str(report.status) if report is not None else "MISSING"
                ),
                "submitTime": _time_text(report.update_time or report.create_time)
                if report is not None
                else "",
                "confirmName": name_of.get(int(report.confirm_by or 0), "")
                if report is not None
                else "",
                "confirmTime": _time_text(report.confirm_time)
                if report is not None
                else "",
            }
        )

    all_headcount = len(entries)
    text = (keyword or "").strip().lower()
    if text:
        entries = [
            entry
            for entry in entries
            if text in str(entry["userName"]).lower()
            or text in str(entry["deptName"]).lower()
        ]
    if status:
        entries = [entry for entry in entries if entry["reportStatus"] == status]

    total = len(entries)
    confirmed_count = sum(
        1 for entry in entries if entry["reportStatus"] == WeeklyStatus.CONFIRMED
    )
    pending_count = sum(
        1 for entry in entries if entry["reportStatus"] == WeeklyStatus.GENERATED
    )
    missing_count = total - confirmed_count - pending_count
    generated_count = confirmed_count + pending_count
    summary = {
        "headcount": total,
        "generatedCount": generated_count,
        "confirmedCount": confirmed_count,
        "pendingCount": pending_count,
        "missingCount": missing_count,
        "reportRate": round(generated_count / total * 100, 1) if total else 0,
        "confirmRate": round(confirmed_count / total * 100, 1) if total else 0,
    }

    status_order = {"MISSING": 0, "GENERATED": 1, "CONFIRMED": 2}
    entries.sort(
        key=lambda entry: (
            status_order.get(str(entry["reportStatus"]), 9),
            str(entry["userName"]),
        )
    )
    group_rows: dict[str, list[dict[str, object]]] = {}
    for entry in entries:
        group_rows.setdefault(str(entry["deptId"]), []).append(entry)

    departments: list[dict[str, object]] = []
    for dept_key, members in group_rows.items():
        dept_confirmed = sum(
            1 for entry in members if entry["reportStatus"] == WeeklyStatus.CONFIRMED
        )
        dept_pending = sum(
            1 for entry in members if entry["reportStatus"] == WeeklyStatus.GENERATED
        )
        departments.append(
            {
                "deptId": dept_key,
                "deptName": members[0]["deptName"],
                "headcount": len(members),
                "generatedCount": dept_confirmed + dept_pending,
                "confirmedCount": dept_confirmed,
                "pendingCount": dept_pending,
                "missingCount": len(members) - dept_confirmed - dept_pending,
                "members": members,
            }
        )

    def _dept_sort_key(item: dict[str, object]) -> tuple[int, int, int]:
        meta = dept_meta.get(int(str(item["deptId"]))) or {}
        return (
            int(str(meta.get("level") or 999)),
            int(str(meta.get("sort") or 0)),
            int(str(item["deptId"])),
        )

    departments.sort(key=_dept_sort_key)

    return {
        "weekStart": start.isoformat(),
        "weekEnd": end.isoformat(),
        "weekLabel": week_label(start),
        "summary": summary,
        "departments": departments,
        "filteredCount": total,
        "allHeadcount": all_headcount,
    }


async def auto_generate_personal_weeklies(
    session: AsyncSession, *, week_start: date | None = None
) -> dict[str, int]:
    """定时任务：为本周有已生效日志的员工生成个人周总结草稿。

    只补缺：当周已有记录（无论状态 / 来源）一律跳过，避免覆盖员工手工改过的内容。
    """
    start, end = week_bounds(week_start)
    roster = await _personal_roster(session, None)
    user_ids = {int(user.id) for user in roster}
    reporters = await _week_reporter_ids(session, start, end, user_ids)
    existing = await _personal_reports_of_week(session, start, reporters)
    generated = 0
    skipped = 0
    for user in roster:
        owner_id = int(user.id)
        if owner_id not in reporters:
            continue
        if owner_id in existing:
            skipped += 1
            continue
        await generate(
            session,
            scope=WeeklyScope.PERSONAL,
            user_id=owner_id,
            operator_id=owner_id,
            week_start=start,
            source=WeeklySource.AUTO,
            notify=False,
        )
        generated += 1
    logger.info(
        "个人周总结自动生成：生成 %s 个，跳过（已有记录）%s 个", generated, skipped
    )
    return {"generated": generated, "skipped": skipped}


async def _remind_personal_drafts(
    session: AsyncSession,
    *,
    start: date,
    end: date,
    dept_ids: list[int] | None,
    skip_user_id: int = 0,
    only_active: bool = True,
) -> int:
    """给「已生成未确认 / 尚未生成」的人发站内提醒，返回提醒条数。

    `only_active=True`（自动任务）只催有日志或已有草稿的人，整周没日志的交给
    日志催办；手动催办传 False，按页面所示范围全覆盖。
    同一周内已有未读提醒的人会跳过，避免重复点按钮刷屏。
    """
    roster = await _personal_roster(session, dept_ids)
    user_ids = {int(user.id) for user in roster}
    reporters = await _week_reporter_ids(session, start, end, user_ids)
    reports = await _personal_reports_of_week(session, start, user_ids)
    noticed = set(
        (
            await session.execute(
                select(SysNotice.receiver_id).where(
                    SysNotice.deleted == 0,
                    SysNotice.receiver_id.in_(user_ids or {0}),
                    SysNotice.biz_type == "WEEKLY_PERSONAL_REMIND",
                    SysNotice.read_status == 0,
                    SysNotice.create_time >= datetime.now() - timedelta(hours=24),
                )
            )
        )
        .scalars()
        .all()
    )
    label = week_label(start)
    count = 0
    for user in roster:
        owner_id = int(user.id)
        if owner_id == skip_user_id:
            continue
        report = reports.get(owner_id)
        if only_active and owner_id not in reporters and report is None:
            continue
        if report is not None and str(report.status) == WeeklyStatus.CONFIRMED:
            continue
        if owner_id in noticed:
            continue
        if report is None:
            title = "个人周总结待生成"
            content = f"{label} 的个人周总结还未生成，请到「周报总结 - 我的周总结」生成并确认。"
        else:
            title = "个人周总结待确认"
            content = f"{label} 的个人周总结草稿已生成，请核对内容并确认。"
        await notice_service.create_notice(
            session,
            receiver_id=owner_id,
            title=title,
            content=content,
            notice_type="REMINDER",
            biz_type="WEEKLY_PERSONAL_REMIND",
            biz_id=int(report.id) if report is not None else 0,
        )
        count += 1
    return count


async def remind_personal_weeklies(
    session: AsyncSession,
    context: AuthContext,
    *,
    week_start: date | None = None,
    dept_id: int = 0,
    include_sub: bool = False,
) -> dict[str, object]:
    """手动催办：提醒范围内「未生成 / 待确认」的个人周总结本人。"""
    start, end = week_bounds(week_start)
    dept_ids = await _personal_dept_ids(
        session, context, dept_id=dept_id, include_sub=include_sub
    )
    count = await _remind_personal_drafts(
        session,
        start=start,
        end=end,
        dept_ids=dept_ids,
        skip_user_id=context.user_id,
        only_active=False,
    )
    await session.flush()
    return {"count": count, "weekLabel": week_label(start)}


async def remind_all_personal_drafts(
    session: AsyncSession, *, week_start: date | None = None
) -> int:
    """定时任务用：全公司范围催办「未生成 / 待确认」的个人周总结。"""
    start, end = week_bounds(week_start)
    return await _remind_personal_drafts(
        session, start=start, end=end, dept_ids=None
    )


async def list_options(session: AsyncSession, context: AuthContext) -> dict[str, object]:
    """页面初始化数据：默认周、可生成项目、自动任务开关。"""
    start, end = week_bounds()
    config = ConfigService(session)
    if context.is_privileged or context.has_any_role("ADMIN"):
        result = await session.execute(
            select(PrjProject)
            .where(PrjProject.deleted == 0, PrjProject.status.in_(_ACTIVE_STATUSES))
            .order_by(PrjProject.id.desc())
        )
    elif context.has_permission(PROJECT_WEEKLY_VIEW_PERM):
        # 非全公司范围但持有汇总权限（当前未授权给部门领导）：只列数据范围内项目
        scoped = select(PrjProject).where(
            PrjProject.deleted == 0, PrjProject.status.in_(_ACTIVE_STATUSES)
        )
        if not context.is_all_scope:
            scoped = scoped.where(
                PrjProject.dept_id.in_(sorted(context.visible_dept_ids or {context.dept_id}))
            )
        result = await session.execute(scoped.order_by(PrjProject.id.desc()))
    else:
        pm_member_projects = select(PrjMember.project_id).where(
            PrjMember.user_id == context.user_id,
            PrjMember.role_in_project == "PM",
            PrjMember.deleted == 0,
        )
        result = await session.execute(
            select(PrjProject)
            .where(
                PrjProject.deleted == 0,
                PrjProject.status.in_(_ACTIVE_STATUSES),
                or_(
                    PrjProject.pm_id == context.user_id,
                    PrjProject.id.in_(pm_member_projects),
                ),
            )
            .order_by(PrjProject.id.desc())
        )
    projects = list(result.scalars().all())
    # 每个项目单独标记能否生成 / 管理：实际项目经理、PMO 或管理员；公司领导只读不生成
    if context.has_any_role(*_WEEKLY_MANAGE_ROLES):
        generatable = {int(project.id) for project in projects}
    else:
        pm_project_ids = await _pm_project_ids(session, context)
        generatable = {
            int(project.id)
            for project in projects
            if int(project.pm_id or 0) == context.user_id
            or int(project.id) in pm_project_ids
        }

    can_view_project_weekly = context.is_privileged or context.has_permission(
        PROJECT_WEEKLY_VIEW_PERM
    )
    if not can_view_project_weekly:
        can_view_project_weekly = await _is_any_project_pm(session, context.user_id)
    return {
        "weekStart": start.isoformat(),
        "weekEnd": end.isoformat(),
        "weekLabel": week_label(start),
        "prevWeekStart": (start - timedelta(days=7)).isoformat(),
        "today": date.today().isoformat(),
        # 周报总结「项目周报」页签的可见性：与项目详情页 canViewWeekly 同口径，
        # 不能用功能权限 project:edit 代理，否则会漏掉没有该权限的项目经理。
        "canViewProjectWeekly": can_view_project_weekly,
        "projects": [
            {
                "id": project.id,
                "projectCode": project.project_code,
                "projectName": project.project_name,
                "status": project.status,
                # 前端据此置灰「生成周报」，避免点了才报 403
                "canGenerate": int(project.id) in generatable,
            }
            for project in projects
        ],
        "autoEnabled": await config.get_bool("weekly.auto.enabled"),
        "personalAutoEnabled": await config.get_bool(
            "weekly.personal.auto.enabled"
        ),
        "aiConfigured": ai_client.is_configured(),
    }


async def get_report(
    session: AsyncSession, context: AuthContext, report_id: int
) -> dict[str, object]:
    """周报详情（含正文与统计快照）。

    非本人查阅个人周总结时写操作审计，留痕「谁看过谁的周总结」。
    """
    report = await _get(session, report_id)
    if not await _can_view(session, context, report):
        raise ForbiddenError("无该周报访问权限")
    if report.scope == WeeklyScope.PERSONAL and int(report.user_id or 0) != context.user_id:
        await record_operate(
            user_id=context.user_id,
            module="weekly",
            operation="READ PERSONAL WEEKLY",
            method="GET",
            url=f"/api/v1/weeklies/{report_id}",
            params=json.dumps(
                {"reportId": str(report_id), "ownerId": str(report.user_id)},
                ensure_ascii=False,
            ),
            result="SUCCESS",
        )
    names = await _project_names(session, [report])
    users = await _user_names(session, [report])
    payload = _out(
        report,
        project_name=names.get(report.project_id, ""),
        user_name=users.get(report.user_id, ""),
        confirm_name=users.get(report.confirm_by, ""),
        with_content=True,
    )
    can_manage = await _can_manage(session, context, report)
    can_generate = can_manage
    if report.scope == WeeklyScope.PERSONAL:
        can_generate = can_manage and context.has_permission("worklog:create")
    payload["canManage"] = can_manage
    payload["canGenerate"] = can_generate
    return payload


async def update_content(
    session: AsyncSession,
    context: AuthContext,
    report_id: int,
    *,
    title: str = "",
    content: str = "",
) -> dict[str, object]:
    """编辑正文：确认前允许项目经理 / 本人修改。"""
    report = await _get(session, report_id)
    if not await _can_manage(session, context, report):
        raise ForbiddenError("无该周报编辑权限")
    if report.status == WeeklyStatus.CONFIRMED:
        raise BizRuleError("周报已确认，不能再编辑；如需修改请重新生成")
    text = (content or "").strip()
    if not text:
        raise ParamError("周报正文不能为空")
    report.content = text
    if title.strip():
        report.title = title.strip()[:200]
    report.update_by = context.user_id
    await session.flush()
    return await get_report(session, context, report_id)


async def confirm_report(
    session: AsyncSession, context: AuthContext, report_id: int
) -> dict[str, object]:
    """确认周报：确认后归档，不再随日志变化。"""
    report = await _get(session, report_id)
    if not await _can_manage(session, context, report):
        raise ForbiddenError("无该周报确认权限")
    if report.status == WeeklyStatus.CONFIRMED:
        raise BizRuleError("周报已确认，请勿重复操作")
    if not (report.content or "").strip():
        raise BizRuleError("周报正文为空，无法确认")
    report.status = WeeklyStatus.CONFIRMED
    report.confirm_by = context.user_id
    report.confirm_time = datetime.now()
    report.update_by = context.user_id
    await session.flush()
    return await get_report(session, context, report_id)


async def _get(session: AsyncSession, report_id: int) -> WkWeekly:
    """按 ID 取周报，不存在时抛 404。"""
    report = await session.get(WkWeekly, report_id)
    if report is None or report.deleted:
        raise NotFoundError("周报不存在")
    return report


async def can_view_project_weekly(
    session: AsyncSession, context: AuthContext, project: PrjProject
) -> bool:
    """项目周报可见性：项目经理 + 管理汇总周报的角色。

    口径说明：
    - 项目经理（含组内 PM、PMO、公司领导、系统管理员）必须能看，否则自动生成的
      周报没人核对确认；
    - 其他角色需具备 `weekly:project:view`（当前只授予 ADMIN / EXEC / PMO 等
      全公司范围角色），且项目归属部门在其数据范围内；
    - 部门领导不再拥有该权限，只能看自己作为 PM 的项目周报；
    - 项目组成员、普通员工不再默认可见。
    """
    if await is_project_manager(session, context, project):
        return True
    if not context.has_permission(PROJECT_WEEKLY_VIEW_PERM):
        return False
    return context.can_see_dept(project.dept_id)


async def _can_manage(
    session: AsyncSession, context: AuthContext, report: WkWeekly
) -> bool:
    """编辑 / 确认权限：个人周总结限本人，项目周报限项目经理。"""
    if report.scope == WeeklyScope.PERSONAL:
        return report.user_id == context.user_id
    project = await session.get(PrjProject, report.project_id)
    if project is None or project.deleted:
        return False
    return await can_manage_project_weekly(session, context, project)


async def _can_view(
    session: AsyncSession, context: AuthContext, report: WkWeekly
) -> bool:
    """查看权限：个人总结限本人或持有「个人周总结查阅」的管理层；项目周报限 PM 与领导层。"""
    if report.scope == WeeklyScope.PERSONAL:
        return report.user_id == context.user_id or context.has_permission(
            PERSONAL_WEEKLY_READ_PERM
        )
    project = await session.get(PrjProject, report.project_id)
    if project is None or project.deleted:
        return False
    return await can_view_project_weekly(session, context, project)
