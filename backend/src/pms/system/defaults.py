"""系统参数默认值（设计稿 04 §5）。

任何业务规则阈值必须在此登记默认值；运行时以 `t_sys_config` 为准，
后台「系统参数」修改后即时生效（缓存 5 分钟或主动失效）。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Final

type ConfigValue = str

DEFAULT_CONFIGS: Final[Mapping[str, ConfigValue]] = {
    # ---- 定时任务（多实例去重）----
    "job.enabled": "true",
    "job.lock.ttlSeconds": "300",
    # ---- 审计留痕归档 ----
    "audit.keepMonths": "12",
    # ---- 工作日志 ----
    "worklog.daily.deadlineHour": "24",
    "worklog.backfill.maxDays": "5",
    "worklog.late.maxDays": "3",
    "worklog.hours.maxPerDay": "24",
    "worklog.hours.warnPerDay": "8",
    "worklog.hours.step": "0.5",
    "worklog.project.visible": "true",
    "worklog.dept.visible": "false",
    # 会议日志独立可见性：部门会议对同部门可见，公司会议仅管理层可见
    "worklog.meeting.visible": "true",
    # 团队日志按组内角色隔离：开发与测试互相可见，其余普通成员只看同角色
    "worklog.team.roleScope": "true",
    "worklog.confirm.required": "false",
    "worklog.remind.enabled": "true",
    # ---- 问题跟踪 ----
    "issue.remind.enabled": "true",
    "issue.remind.mailEnabled": "true",
    # ---- 项目可见性（需求 3）----
    "project.dept.visible": "true",
    "project.public.visible": "true",
    "project.code.prefix": "PRJ",
    # ---- 项目节点（阶段/里程碑）----
    # 交付文档默认不强制：阶段可直接标记完成；需要强管控的环境再打开该参数
    "project.stage.docRequired": "false",
    # ---- 变更分级（06 §4.2）----
    "change.level.schedulePct": "10",
    "change.level.costPct": "10",
    "change.level.scheduleDays": "3",
    "change.level.costPct5": "5",
    "change.level.scheduleDaysL3": "10",
    "change.sla.daysL1": "2",
    "change.sla.daysL2": "3",
    "change.sla.daysL3": "5",
    "change.emergency.days": "7",
    # false=只在详情页直接改并自动留痕，不开放「发起变更申请」；true=恢复审批流入口
    "change.approval.enabled": "false",
    "change.schedule.roles": "开发,测试,实施,运维",
    # ---- 立项审批 ----
    # false=新建项目直接通过（可立即开展）；true=保留提交/审批/驳回流程，审批前也可排期
    "approval.project.enabled": "false",
    # 先开工后补审批的补办期限（自然日），逾期在列表/详情提示，不阻断业务
    "project.retro.days": "7",
    # ---- 健康度（08 §2.4）----
    # 各维度开关：false 时该指标不参与健康度判定（红黄都不判），阈值保留备用
    "health.spi.enabled": "true",
    "health.cpi.enabled": "true",
    "health.delay.enabled": "true",
    "health.logFillRate.enabled": "true",
    "health.openIssue.enabled": "true",
    "health.spi.red": "0.8",
    "health.spi.yellow": "0.9",
    "health.cpi.yellow": "0.9",
    "health.delay.redDays": "15",
    "health.delay.yellowDays": "1",
    "health.risk.high.open": "true",
    "health.logFillRate.red": "60",
    "health.logFillRate.yellow": "80",
    "health.openIssue.yellow": "5",
    # ---- 组织 ----
    "org.manager.depth": "1",
    # ---- 客户与商机 ----
    "crm.convert.autoCooperating": "true",
    "crm.opp.winStage": "WON",
    # ---- 周报总结（AI）----
    "weekly.auto.enabled": "true",
    "weekly.personal.auto.enabled": "true",
    "weekly.personal.remind.enabled": "true",
    "weekly.ai.maxLogs": "150",
    # ---- 通知与导出 ----
    "notify.mail.enabled": "true",
    "notify.mail.smtpHost": "",
    "notify.mail.smtpPort": "25",
    "notify.mail.security": "NONE",
    "notify.mail.smtpUser": "",
    "notify.mail.smtpFrom": "",
    "notify.mail.fromName": "PMS 项目管理",
    "notify.mail.password": "",
    "notify.mail.timeoutSeconds": "15",
    "notify.mail.keepDays": "180",
    "notify.mail.excludeOperator": "true",
    "notify.mail.testTo": "",
    # 邮件正文里的「查看项目」等链接需要绝对地址，外部邮箱点开才能进系统
    "notify.mail.publicBase": "",
    "export.watermark": "true",
}

#: 参数中文含义（后台「规则参数」页「说明」列直接展示，必须与实际取值语义一致）。
CONFIG_REMARKS: Final[Mapping[str, str]] = {
    # 定时任务
    "job.enabled": "定时任务总开关；true=启用，多实例通过数据库锁去重执行",
    "job.lock.ttlSeconds": "定时任务锁租期（秒），超时未释放可由其他实例接管",
    # 审计留痕
    "audit.keepMonths": "操作日志/登录日志保留月数，超期数据由定时任务清理",
    # 工作日志
    "worklog.daily.deadlineHour": "当日提交截止小时；该时刻前提交算「及时」，24=当日 24:00",
    "worklog.backfill.maxDays": "允许补填最近多少天（日志日期选择范围）",
    "worklog.late.maxDays": "超过多少天提交视为逾期，需项目经理补填审批后才计入工时",
    "worklog.hours.maxPerDay": "单人单日工时合计上限（小时），超过拒绝保存与提交",
    "worklog.hours.warnPerDay": "单人单日工时预警线（小时），超过仅提示不禁止",
    "worklog.hours.step": "工时填报的最小粒度（小时），如 0.5 表示半小时",
    "worklog.project.visible": "同项目组成员是否可互相查看工作日志；true=可见",
    "worklog.dept.visible": "同部门但不同项目的成员是否可互看日志；false=默认不可见",
    "worklog.meeting.visible": (
        "会议日志可见性开关；true=部门会议对直属上级、同部门成员可看，"
        "公司会议仅本人与公司领导、PMO、部门领导、系统管理员可看；false=仅本人可见"
    ),
    "worklog.team.roleScope": (
        "项目团队日志是否按组内角色隔离；true=开发与测试互相可见，其余普通成员只看到同角色成员的日志，"
        "项目经理/项目总监/部门领导/PMO/公司领导可看全部"
    ),
    "worklog.confirm.required": "日志提交后是否需要项目经理确认；false=提交即生效",
    "worklog.remind.enabled": "未填日志提醒开关（工作日 09:00 催上一个工作日、15:00 催当天）；仅提醒，不阻断其他流程",
    # 问题跟踪
    "issue.remind.enabled": (
        "问题超期提醒开关（工作日 09:10 给负责人发站内通知）；仅提醒，不阻断其他流程"
    ),
    "issue.remind.mailEnabled": (
        "问题首次超期汇总邮件开关（与站内提醒同任务执行；每个问题对负责人只发一次）"
    ),
    # 项目
    "project.dept.visible": "是否允许查看本部门其他成员参与的项目进展；false=仅参与项目可见",
    "project.public.visible": "公开项目是否全员可见；false=仅项目成员与授权角色可见",
    "project.code.prefix": "项目编号前缀，生成规则：前缀-年份-流水号（如 PRJ-2026-001）",
    "project.stage.docRequired": "阶段标记完成前是否必须上传交付文档；false=不校验，可直接完成",
    # 变更分级与审批时限
    "change.level.schedulePct": "工期影响超过该百分比（%）时升为 L3 重大变更",
    "change.level.costPct": "成本影响超过该百分比（%）时升为 L3 重大变更",
    "change.level.scheduleDays": "工期影响超过该天数时升为 L2 重要变更",
    "change.level.costPct5": "成本影响超过该百分比（%）时升为 L2 重要变更",
    "change.level.scheduleDaysL3": "工期影响超过该天数时直接升为 L3 重大变更",
    "change.sla.daysL1": "L1 一般变更审批时限（工作日），超时提醒催办",
    "change.sla.daysL2": "L2 重要变更审批时限（工作日），超时提醒并升级",
    "change.sla.daysL3": "L3 重大变更审批时限（工作日），超时提醒并纳入日报",
    "change.emergency.days": "紧急变更补办审批的期限（自然日），逾期上报 PMO",
    "change.approval.enabled": (
        "是否开放「发起变更申请（先审批后执行）」入口；"
        "false=项目详情直接修改并自动留痕，变更记录页只做台账"
    ),
    "change.schedule.roles": "周期变更排期可选角色（英文逗号分隔），如「开发,测试,实施,运维」",
    # 立项审批
    "approval.project.enabled": "新建项目是否走立项审批；false=直接通过并可立即开展，true=需提交领导确认/驳回",
    "project.retro.days": "先开工后补审批的补办期限（自然日）；逾期仅高亮提示，不阻断执行",
    # 健康度
    "health.spi.enabled": "进度绩效指数 SPI 是否参与健康度判定；false=不因 SPI 标红/标黄",
    "health.cpi.enabled": "成本绩效指数 CPI 是否参与健康度判定；false=不因 CPI 标红",
    "health.delay.enabled": "进度延期是否参与健康度判定；false=不因超期标红/标黄",
    "health.logFillRate.enabled": "日志填写率是否参与健康度判定；false=不因填写率标红/标黄",
    "health.openIssue.enabled": "未关闭问题数是否参与健康度判定；false=不因问题数标黄",
    "health.spi.red": "进度绩效指数 SPI 低于该值时健康度标红",
    "health.spi.yellow": "进度绩效指数 SPI 低于该值时健康度标黄",
    "health.cpi.yellow": "成本绩效指数 CPI 低于该值时健康度标黄",
    "health.delay.redDays": "进度落后超过该天数时健康度标红",
    "health.delay.yellowDays": "进度落后超过该天数时健康度标黄",
    "health.risk.high.open": "存在未关闭的高等级风险时是否直接标红；true=标红",
    "health.logFillRate.red": "日志填写率低于该百分比（%）时标红",
    "health.logFillRate.yellow": "日志填写率低于该百分比（%）时标黄",
    "health.openIssue.yellow": "未关闭问题数超过该值时健康度标黄",
    # 组织
    "org.manager.depth": "直属上级可查看下级的层数；1=仅直接下级",
    # 客户与商机
    "crm.convert.autoCooperating": "商机转项目后是否自动将客户标记为「合作中」",
    "crm.opp.winStage": "商机转项目后自动标记的赢单阶段编码（默认 WON）",
    # 周报总结
    "weekly.auto.enabled": "每周五 12:00 自动生成项目周报的开关；false=只能手动生成",
    "weekly.personal.auto.enabled": "每周五 12:10 为有日志的员工自动生成个人周总结草稿的开关",
    "weekly.personal.remind.enabled": "个人周总结草稿生成后是否自动发送站内提醒（请编辑并确认）",
    "weekly.ai.maxLogs": "送进 AI 的日志条数上限（超出按最近优先截断），控制 token 成本",
    # 通知
    "notify.mail.enabled": "邮件通知开关；false=只发站内信",
    "notify.mail.smtpHost": "SMTP 服务器地址；为空则跳过邮件发送",
    "notify.mail.smtpPort": "SMTP 端口，SSL 常用 465，STARTTLS 常用 587",
    "notify.mail.security": "加密方式：SSL（常用 465）/ STARTTLS（常用 587）/ NONE",
    "notify.mail.smtpUser": "SMTP 登录账号（通常与发件人邮箱一致）",
    "notify.mail.smtpFrom": "发件人邮箱，留空则使用登录账号",
    "notify.mail.fromName": "收件人看到的发件人显示名，如「PMS 项目管理」",
    "notify.mail.password": "SMTP 登录密码/授权码；加密存储，留空表示不修改",
    "notify.mail.timeoutSeconds": "SMTP 连接与发送超时（秒）",
    "notify.mail.keepDays": "邮件发送记录保留天数，超期随归档任务清理",
    "notify.mail.excludeOperator": "是否不给操作人本人发送通知；true=跳过操作人",
    "notify.mail.testTo": "测试收件人白名单；非空时所有邮件只发到该地址",
    "notify.mail.publicBase": (
        "邮件内「查看项目」等链接的系统访问地址，如 https://pms.example.com；"
        "留空时使用 CORS 配置里的第一个前端地址"
    ),
    # 导出
    "export.watermark": "导出 Excel/PDF 时是否添加水印（含导出人与时间）",
}


#: 迁移脚本写入的占位说明，视为「未填写」，展示/回填时以登记的中文含义为准。
_PLACEHOLDER_RE: Final[re.Pattern[str]] = re.compile(r"^v\d+\.\d+\.\d+ 新增参数$")


def remark_of(key: str) -> str:
    """返回参数的中文说明；未登记时返回空串。"""
    return CONFIG_REMARKS.get(key, "")


def effective_remark(key: str, stored: str = "") -> str:
    """返回最终展示的说明：库值为空或占位时回落到登记的中文含义。"""
    text = (stored or "").strip()
    if not text or _PLACEHOLDER_RE.match(text):
        return remark_of(key)
    return text


def config_type(key: str) -> str:
    """按默认值推断参数类型：BOOL / INT / FLOAT / STRING。

    仅用于后台表单控件与保存校验；运行时仍由 `get_int/get_bool` 自行转换。
    """
    fallback = DEFAULT_CONFIGS.get(key)
    if fallback is None:
        return "STRING"
    raw = fallback.strip().lower()
    if raw in {"true", "false"}:
        return "BOOL"
    try:
        int(raw)
    except ValueError:
        pass
    else:
        return "INT"
    try:
        float(raw)
    except ValueError:
        return "STRING"
    return "FLOAT"


CONFIG_GROUPS: Final[Mapping[str, str]] = {
    "job.": "定时任务",
    "audit.": "审计留痕",
    "worklog.": "工作日志",
    "issue.": "问题跟踪",
    "project.": "项目",
    "change.": "变更管理",
    "approval.": "审批",
    "health.": "健康度",
    "org.": "组织",
    "crm.": "客户中心",
    "weekly.": "周报",
    "notify.": "通知",
    "export.": "导出",
}
