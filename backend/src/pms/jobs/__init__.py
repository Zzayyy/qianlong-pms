"""定时任务（设计稿 07 §7 / 08 §3）：日志催办、看板日聚合、变更审批超时提醒。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date, datetime, time, timedelta
from typing import Any, Final

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from pms.audit.lock import DEFAULT_TTL_SECONDS, acquire, release
from pms.audit.retention import DEFAULT_KEEP_MONTHS, purge_audit
from pms.common.logging import get_logger
from pms.core.database import get_session_factory
from pms.notice import mail as mail_service
from pms.notice import service as notice_service
from pms.org.models import SysUser
from pms.report import service as report_service
from pms.system.config_service import ConfigService
from pms.weekly import service as weekly_service
from pms.worklog import service as worklog_service
from pms.worklog.models import WlReminder, WlWorklog
from pms.worklog.rules import WorklogStatus, is_weekend, previous_workday

logger = get_logger(__name__)

AUDIT_KEEP_MONTHS_KEY: Final[str] = "audit.keepMonths"

_SUBMITTED_STATUSES: Final[list[str]] = [
    WorklogStatus.SUBMITTED,
    WorklogStatus.PENDING_APPROVE,
    WorklogStatus.CONFIRMED,
]

_scheduler: AsyncIOScheduler | None = None


async def run_exclusive(
    lock_name: str,
    func: Callable[[], Awaitable[Any]],
    *,
    enable_key: str = "job.enabled",
    ttl_key: str = "job.lock.ttlSeconds",
) -> Any:
    """多实例去重执行：抢到 `t_sys_job_lock` 的进程才真正执行任务。"""
    factory = get_session_factory()
    async with factory() as session:
        config = ConfigService(session)
        if not await config.get_bool(enable_key):
            logger.info("任务 %s 已关闭（%s=false），跳过", lock_name, enable_key)
            return None
        ttl = await config.get_int(ttl_key) or DEFAULT_TTL_SECONDS
        got = await acquire(session, lock_name, ttl)
    if not got:
        logger.info("任务 %s 由其他实例执行，本实例跳过", lock_name)
        return None
    try:
        return await func()
    finally:
        async with factory() as session:
            await release(session, lock_name)


async def job_remind_worklogs(
    day: str | None = None, *, notify: bool = False, same_day: bool = False
) -> int:
    """日志催办：为「未提交日志」的在岗用户生成催办记录。

    默认是 T+1 兜底：09:00 催「上一个工作日」（周一取上周五），周末不催；
    `same_day=True` 时催当天（工作日 15:00），提醒当天提交不算迟填。
    `notify=True` 时同时写入站内通知；调度器执行时开启，测试/脚本默认只记录催办。
    """
    today = date.today()
    if day:
        target = date.fromisoformat(day)
    elif is_weekend(today):
        # 周末不发催办：周五的漏填留到周一 09:00（否则周六早上催也没人看）
        logger.info("催办跳过：%s 为非工作日", today)
        return 0
    else:
        target = today if same_day else previous_workday(today)
    if is_weekend(target):
        logger.info("催办跳过：%s 为非工作日", target)
        return 0
    day_text = target.isoformat()
    factory = get_session_factory()
    count = 0
    async with factory() as session:
        config = ConfigService(session)
        if not await config.get_bool("worklog.remind.enabled"):
            logger.info("日志未填提醒已关闭（worklog.remind.enabled=false）")
            return 0
        users = (await session.execute(
            select(SysUser).where(SysUser.deleted == 0, SysUser.status == "ENABLED")
        )).scalars().all()
        # 管理者/领导岗自己安排补填，不做系统催办（与手动催办对象口径一致）
        leaders = await worklog_service.leader_user_ids(session)
        for user in users:
            if user.id in leaders:
                continue
            # 一人一天允许多条日志，只能用 `first()` 判存在，否则多行会抛 MultipleResultsFound
            exists = (
                await session.execute(
                    select(WlWorklog.id)
                    .where(
                        WlWorklog.deleted == 0,
                        WlWorklog.user_id == user.id,
                        WlWorklog.log_date == day_text,
                        WlWorklog.status.in_(_SUBMITTED_STATUSES),
                    )
                    .limit(1)
                )
            ).scalars().first()
            if exists is not None:
                continue
            duplicated = (
                await session.execute(
                    select(WlReminder.id)
                    .where(
                        WlReminder.deleted == 0,
                        WlReminder.user_id == user.id,
                        WlReminder.log_date == day_text,
                        WlReminder.remind_type == "AUTO",
                    )
                    .limit(1)
                )
            ).scalars().first()
            if duplicated is not None:
                continue
            content = (
                f"{day_text} 的日志还没提交，当天提交不算迟填"
                if same_day
                else f"请补填 {day_text} 的工作日志"
            )
            reminder = await worklog_service.create_reminder(
                session,
                user_id=user.id,
                log_date=day_text,
                remind_type="AUTO",
                content=content,
            )
            if notify:
                await notice_service.create_notice(
                    session,
                    receiver_id=user.id,
                    title="今日日志未提交" if same_day else "工作日志催办",
                    content=content,
                    notice_type="REMINDER",
                    biz_type="WORKLOG_REMINDER",
                    biz_id=reminder.id,
                )
            count += 1
        await session.commit()
    logger.info("日志催办完成：新增 %s 条（%s）", count, day_text)
    return count


async def job_remind_overdue_issues(day: str | None = None) -> int:
    """问题超期提醒：工作日站内每日提醒 + 首次超期汇总邮件。

    - 站内：未关闭、已填预计完成时间且早于今天；同一问题同一负责人每天一条；
    - 邮件：每个「问题 + 负责人」只提醒一次；同一负责人本轮多个首次超期问题
      合并为一封，已邮件提醒过的问题不再进入邮件，后续靠站内每日提醒。
    `day` 仅用于测试/补跑时指定比较日期，站内去重与邮件已发判断按实际当天/记录。
    """
    from pms.issue.models import IssIssue, IssOverdueMail
    from pms.issue.state import IssueStatus
    from pms.system.models import SysNotice

    today = date.today()
    if is_weekend(today):
        logger.info("问题超期提醒跳过：%s 为非工作日", today)
        return 0
    target = date.fromisoformat(day) if day else today
    factory = get_session_factory()
    count = 0
    mail_count = 0
    async with factory() as session:
        config = ConfigService(session)
        if not await config.get_bool("issue.remind.enabled"):
            logger.info("问题超期提醒已关闭（issue.remind.enabled=false）")
            return 0
        rows = list(
            (
                await session.execute(
                    select(IssIssue).where(
                        IssIssue.deleted == 0,
                        IssIssue.status != IssueStatus.CLOSED,
                        IssIssue.owner_id > 0,
                        IssIssue.expect_finish_date.is_not(None),
                        IssIssue.expect_finish_date < target,
                    )
                )
            )
            .scalars()
            .all()
        )
        day_start = datetime.combine(today, time.min)
        day_end = day_start + timedelta(days=1)
        for issue in rows:
            biz_type = "ISSUE_PROD" if issue.issue_type == "PROD" else "ISSUE_BUG"
            duplicate = (
                await session.execute(
                    select(SysNotice.id)
                    .where(
                        SysNotice.deleted == 0,
                        SysNotice.receiver_id == issue.owner_id,
                        SysNotice.notice_type == "ISSUE_REMINDER",
                        SysNotice.biz_type == biz_type,
                        SysNotice.biz_id == issue.id,
                        SysNotice.create_time >= day_start,
                        SysNotice.create_time < day_end,
                    )
                    .limit(1)
                )
            ).scalars().first()
            if duplicate is not None:
                continue
            due = issue.expect_finish_date
            if due is None:
                continue
            days = (target - due).days
            type_label = "生产问题" if issue.issue_type == "PROD" else "Bug"
            await notice_service.create_notice(
                session,
                receiver_id=int(issue.owner_id),
                title=f"{type_label} {issue.issue_no} 已超期 {days} 天",
                content=(
                    f"{issue.title}：预计处理完成 {due.isoformat()}，"
                    f"已超期 {days} 天，请尽快处理。"
                ),
                notice_type="ISSUE_REMINDER",
                biz_type=biz_type,
                biz_id=int(issue.id),
            )
            count += 1

        # 首次超期汇总邮件：同一负责人本轮最多一封，只含尚未邮件提醒过的问题
        if (
            rows
            and await config.get_bool("issue.remind.mailEnabled")
            and await mail_service.mail_ready(session) is not None
        ):
            existing_rows = (
                await session.execute(
                    select(IssOverdueMail.issue_id, IssOverdueMail.owner_id).where(
                        IssOverdueMail.deleted == 0,
                        IssOverdueMail.issue_id.in_([int(issue.id) for issue in rows]),
                    )
                )
            ).all()
            notified = {
                (int(issue_id), int(owner_id))
                for issue_id, owner_id in existing_rows
            }
            groups: dict[int, list[IssIssue]] = {}
            for issue in rows:
                key = (int(issue.id), int(issue.owner_id))
                if key in notified:
                    continue
                groups.setdefault(int(issue.owner_id), []).append(issue)
            for owner_id, group in groups.items():
                group.sort(
                    key=lambda item: (item.expect_finish_date or target, int(item.id))
                )
                payloads: list[dict[str, object]] = []
                for issue in group:
                    due = issue.expect_finish_date
                    if due is None:
                        continue
                    is_prod = issue.issue_type == "PROD"
                    link = await mail_service.absolute_link(
                        session,
                        f"/prod-issues/{issue.id}" if is_prod else f"/bugs/{issue.id}",
                    )
                    payloads.append(
                        {
                            "no": issue.issue_no,
                            "title": issue.title,
                            "type": "生产问题" if is_prod else "Bug",
                            "expectFinishDate": due.isoformat(),
                            "overdueDays": (target - due).days,
                            "link": link,
                        }
                    )
                if not payloads:
                    continue
                sent = await mail_service.notify_event(
                    session,
                    "ISSUE_OVERDUE_FIRST",
                    biz_type="ISSUE_OVERDUE",
                    biz_id=int(owner_id),
                    context={
                        "owner": {
                            "name": await mail_service.user_name(session, owner_id)
                        },
                        "issueCount": len(payloads),
                        "issues": payloads,
                        "time": today.isoformat(),
                    },
                    user_ids={int(owner_id)},
                )
                if sent <= 0:
                    continue
                for issue in group:
                    session.add(
                        IssOverdueMail(
                            issue_id=int(issue.id),
                            owner_id=int(owner_id),
                            create_by=0,
                        )
                    )
                mail_count += 1
        await session.commit()
    logger.info(
        "问题超期提醒完成：站内 %s 条，首次邮件 %s 封（%s）",
        count,
        mail_count,
        target.isoformat(),
    )
    return count


async def job_aggregate_daily(day: str | None = None) -> dict[str, int]:
    """看板日聚合：写项目与人员工时快照（按天幂等覆盖）。"""
    factory = get_session_factory()
    async with factory() as session:
        result = await report_service.aggregate_daily(session, day)
        await session.commit()
    logger.info("日聚合完成：%s", result)
    return result


async def job_refresh_progress() -> int:
    """按计划时间刷新全部项目的阶段与项目进度（每日 00:30）。

    阶段进度只跟计划起止日期走，日期每过一天数值就会变，因此需要定时刷新
    落库值（项目列表、看板、周报读的都是库里的 `progress`）。
    """
    from pms.project import service as project_service
    from pms.project.models import PrjProject

    factory = get_session_factory()
    count = 0
    async with factory() as session:
        project_ids = (
            (await session.execute(select(PrjProject.id).where(PrjProject.deleted == 0)))
            .scalars()
            .all()
        )
        for project_id in project_ids:
            await project_service.recalc_progress(session, int(project_id))
            count += 1
        await session.commit()
    logger.info("项目进度刷新完成：%s 个项目", count)
    return count


async def job_change_sla(_session: AsyncSession | None = None) -> int:
    """变更审批超时提醒：统计超过 SLA 仍未审批的节点数量（当前仅记录日志）。"""
    from datetime import datetime

    from pms.change.models import ChgApproval, ChgRequest

    factory = get_session_factory()
    count = 0
    async with factory() as session:
        rows = (
            await session.execute(
                select(ChgApproval, ChgRequest.request_code)
                .join(ChgRequest, ChgRequest.id == ChgApproval.request_id)
                .where(
                    ChgApproval.deleted == 0,
                    ChgApproval.status == "PENDING",
                    ChgRequest.deleted == 0,
                )
            )
        ).all()
        now = datetime.now()
        for approval, request_code in rows:
            created = approval.create_time
            if isinstance(created, datetime) and (now - created).days > approval.sla_days:
                count += 1
                logger.warning(
                    "变更 %s 第 %s 节点（%s）已超 SLA %s 天",
                    request_code,
                    approval.seq,
                    approval.node_role,
                    approval.sla_days,
                )
    logger.info("变更审批超时检查完成：超时节点 %s 个", count)
    return count


async def job_cleanup_audit(keep_months: int | None = None) -> dict[str, Any]:
    """审计日志过期清理：删除超出保留期的操作审计与登录日志。"""
    factory = get_session_factory()
    async with factory() as session:
        config = ConfigService(session)
        months = keep_months or await config.get_int(AUDIT_KEEP_MONTHS_KEY) or DEFAULT_KEEP_MONTHS
        report = await purge_audit(session, keep_months=months)
    logger.info(
        "审计日志清理完成：删除 %s 行，涉及 %s 张表",
        report["total"],
        len(report["tables"]),
    )
    return report


async def job_dispatch_mail() -> dict[str, object]:
    """邮件待发队列派发：每分钟执行一次，失败直接标记失败、不自动重试。"""
    factory = get_session_factory()
    async with factory() as session:
        result = await mail_service.dispatch_pending(session)
    if any(result.values()):
        logger.info("邮件派发完成：%s", result)
    return result


async def job_generate_weeklies() -> dict[str, int]:
    """项目周报自动生成：每周五 12:00 为在建项目生成本周周报。

    开关 `weekly.auto.enabled`；已确认的周报不会被覆盖（返回 `skipped`）。
    """
    factory = get_session_factory()
    async with factory() as session:
        config = ConfigService(session)
        if not await config.get_bool("weekly.auto.enabled"):
            logger.info("项目周报自动生成已关闭（weekly.auto.enabled=false）")
            return {"generated": 0, "skipped": 0}
        result = await weekly_service.auto_generate_weeklies(session)
        await session.commit()
    return result


async def job_generate_personal_weeklies() -> dict[str, int]:
    """个人周总结自动生成 + 草稿提醒：每周五 12:10。

    只给本周有已生效日志、且当周还没有记录的员工生成草稿（不覆盖手工内容）；
    开关 `weekly.personal.auto.enabled`，提醒开关 `weekly.personal.remind.enabled`。
    """
    factory = get_session_factory()
    async with factory() as session:
        config = ConfigService(session)
        result: dict[str, int] = {"generated": 0, "skipped": 0}
        if await config.get_bool("weekly.personal.auto.enabled"):
            result = await weekly_service.auto_generate_personal_weeklies(session)
        else:
            logger.info(
                "个人周总结自动生成已关闭（weekly.personal.auto.enabled=false）"
            )
        reminded = 0
        if await config.get_bool("weekly.personal.remind.enabled"):
            reminded = await weekly_service.remind_all_personal_drafts(session)
        await session.commit()
    logger.info(
        "个人周总结任务完成：生成 %s 个，跳过 %s 个，提醒 %s 人",
        result.get("generated", 0),
        result.get("skipped", 0),
        reminded,
    )
    return {**result, "reminded": reminded}


async def _mail_exclusive() -> Any:
    """邮件派发（带分布式锁）。"""
    return await run_exclusive("mail_dispatch", job_dispatch_mail)


async def _remind_exclusive() -> Any:
    """日志催办（带分布式锁，同时推送站内通知）。"""
    return await run_exclusive(
        "worklog_remind", lambda: job_remind_worklogs(notify=True)
    )


async def _remind_today_exclusive() -> Any:
    """当日日志提醒（工作日 15:00，带分布式锁，同时推送站内通知）。"""
    return await run_exclusive(
        "worklog_remind_today", lambda: job_remind_worklogs(notify=True, same_day=True)
    )


async def _issue_remind_exclusive() -> Any:
    """问题超期提醒（带分布式锁，仅站内通知）。"""
    return await run_exclusive("issue_remind", job_remind_overdue_issues)


async def _aggregate_exclusive() -> Any:
    """看板日聚合（带分布式锁）。"""
    return await run_exclusive("report_aggregate", job_aggregate_daily)


async def _progress_exclusive() -> Any:
    """项目进度刷新（带分布式锁）。"""
    return await run_exclusive("progress_refresh", job_refresh_progress)


async def _sla_exclusive() -> Any:
    """变更审批超时提醒（带分布式锁）。"""
    return await run_exclusive("change_sla", job_change_sla)


async def _audit_cleanup_exclusive() -> Any:
    """审计日志过期清理（带分布式锁）。"""
    return await run_exclusive("audit_cleanup", job_cleanup_audit)


async def _weekly_exclusive() -> Any:
    """项目周报自动生成（带分布式锁）。"""
    return await run_exclusive("weekly_generate", job_generate_weeklies)


async def _personal_weekly_exclusive() -> Any:
    """个人周总结自动生成 + 草稿提醒（带分布式锁）。"""
    return await run_exclusive(
        "weekly_personal_generate", job_generate_personal_weeklies
    )


def build_scheduler() -> AsyncIOScheduler:
    """按固定时间创建调度器（不启动）。

    所有任务都经 `run_exclusive` 包装：多实例部署时同一时刻只有一个实例执行。
    """
    scheduler = AsyncIOScheduler(timezone="Asia/Shanghai")
    scheduler.add_job(
        _remind_exclusive,
        CronTrigger(day_of_week="mon-fri", hour=9, minute=0),
        id="worklog_remind",
        name="日志催办（工作日 09:00，催上一个工作日）",
        replace_existing=True,
    )
    scheduler.add_job(
        _remind_today_exclusive,
        CronTrigger(day_of_week="mon-fri", hour=15, minute=0),
        id="worklog_remind_today",
        name="当日日志提醒（工作日 15:00）",
        replace_existing=True,
    )
    scheduler.add_job(
        _issue_remind_exclusive,
        CronTrigger(day_of_week="mon-fri", hour=9, minute=10),
        id="issue_remind",
        name="问题超期提醒（工作日 09:10）",
        replace_existing=True,
    )
    scheduler.add_job(
        _aggregate_exclusive,
        CronTrigger(hour=1, minute=0),
        id="report_aggregate",
        name="看板日聚合（每日 01:00）",
        replace_existing=True,
    )
    scheduler.add_job(
        _progress_exclusive,
        CronTrigger(hour=0, minute=30),
        id="progress_refresh",
        name="项目进度刷新（每日 00:30）",
        replace_existing=True,
    )
    scheduler.add_job(
        _sla_exclusive,
        CronTrigger(hour=2, minute=0),
        id="change_sla",
        name="变更审批超时提醒（每日 02:00）",
        replace_existing=True,
    )
    scheduler.add_job(
        _audit_cleanup_exclusive,
        CronTrigger(day=1, hour=3, minute=0),
        id="audit_cleanup",
        name="审计日志过期清理（每月 1 日 03:00）",
        replace_existing=True,
    )
    scheduler.add_job(
        _weekly_exclusive,
        CronTrigger(day_of_week="fri", hour=12, minute=0),
        id="weekly_generate",
        name="项目周报自动生成（每周五 12:00）",
        replace_existing=True,
    )
    scheduler.add_job(
        _personal_weekly_exclusive,
        CronTrigger(day_of_week="fri", hour=12, minute=10),
        id="weekly_personal_generate",
        name="个人周总结草稿生成与提醒（每周五 12:10）",
        replace_existing=True,
    )
    scheduler.add_job(
        _mail_exclusive,
        CronTrigger(minute="*"),
        id="mail_dispatch",
        name="邮件通知派发（每分钟）",
        replace_existing=True,
    )
    return scheduler


def start_scheduler() -> AsyncIOScheduler | None:
    """启动调度器（重复调用安全）。"""
    global _scheduler
    if _scheduler is None:
        _scheduler = build_scheduler()
    if not _scheduler.running:
        _scheduler.start()
        logger.info("定时任务已启动：%s", [job.name for job in _scheduler.get_jobs()])
    return _scheduler


def shutdown_scheduler() -> None:
    """停止调度器。"""
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("定时任务已停止")
    _scheduler = None
