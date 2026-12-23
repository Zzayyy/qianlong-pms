"""问题跟踪数据模型（Bug 与生产问题共用一张表）。"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from pms.core.database import Base, CommonMixin
from pms.issue.state import IssueStatus, IssueType, Priority, Severity


class IssIssue(Base, CommonMixin):
    """问题单 `t_iss_issue`。

    `issue_type` 区分 BUG（项目内缺陷）与 PROD（上线后的生产问题），
    两者字段一致，列表页按类型过滤即可，避免维护两套结构。
    """

    __tablename__ = "t_iss_issue"

    issue_no: Mapped[str] = mapped_column(String(32), default="")
    issue_type: Mapped[str] = mapped_column(String(8), default=IssueType.BUG)
    project_id: Mapped[int] = mapped_column(BigInteger, default=0)
    #: 关联产品（`t_crm_product.id`）：项目交付后的问题靠产品归集，0 表示未关联
    product_id: Mapped[int] = mapped_column(BigInteger, default=0)
    #: 版本信息（人工填写，可选）：问题发生时对应的产品/发布版本
    product_version: Mapped[str] = mapped_column(String(64), default="")
    title: Mapped[str] = mapped_column(String(200), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    severity: Mapped[str] = mapped_column(String(16), default=Severity.MEDIUM)
    priority: Mapped[str] = mapped_column(String(16), default=Priority.MEDIUM)
    status: Mapped[str] = mapped_column(String(16), default=IssueStatus.OPEN)
    #: 关闭结论：FIXED / REJECTED / DUPLICATE / CANNOT_REPRO / DEFERRED；仅关闭时写入
    resolution: Mapped[str] = mapped_column(String(16), default="")
    owner_id: Mapped[int] = mapped_column(BigInteger, default=0)
    reporter_id: Mapped[int] = mapped_column(BigInteger, default=0)
    #: 解决人：关闭时写入「关闭时的负责人」（未指派时记操作人）；重开清空
    resolved_by: Mapped[int] = mapped_column(BigInteger, default=0)
    #: 解决时间：与 `close_date` 同源，独立保留避免重开/重复关闭覆盖归因
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    #: 驳回来源：TEST 测试驳回 / BROKER 券商驳回 / OPS 运维驳回；驳回后退回待处理
    reject_source: Mapped[str] = mapped_column(String(16), default="")
    #: 驳回原因：验证方留给负责人的返工说明；重新提交/再次流转时清空
    reject_reason: Mapped[str] = mapped_column(String(500), default="")
    #: 最近一次驳回人与驳回时间
    reject_by: Mapped[int] = mapped_column(BigInteger, default=0)
    reject_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    #: 累计驳回次数：返工后保留，用于识别反复打回的问题
    reject_count: Mapped[int] = mapped_column(Integer, default=0)
    #: 是否可驳回：建单时勾选，验证方（测试 / 券商 / 运维）可打回返工
    rejectable: Mapped[int] = mapped_column(Integer, default=0)
    #: 发现时间：精确到分钟，便于区分同一天内的问题
    found_date: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    #: 预计处理完成日期：由负责人填写/调整，用于未关闭问题的超期判断（关闭不强制）
    expect_finish_date: Mapped[date | None] = mapped_column(Date, default=None)
    #: 关闭时间：关闭时由系统写入，重开清空
    close_date: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    remark: Mapped[str] = mapped_column(String(500), default="")
    #: 累计工时：由工作日志明细（`t_wl_item.issue_id`）在日志确认后汇总回写，只读
    actual_hours: Mapped[float] = mapped_column(Numeric(5, 2), default=0)


class IssLog(Base, CommonMixin):
    """问题操作历史 `t_iss_issue_log`。

    `action`：CREATE 建单 / UPDATE 改字段 / STATUS 状态流转 / DELETE 删除 /
    COMMENT 添加备注；
    `field` 为变更字段（title/ownerId/status…），`old_value`/`new_value` 存人可读文本，
    `content` 存备注正文（纯文本，禅道历史迁移的评论/处理说明）。"""

    __tablename__ = "t_iss_issue_log"

    issue_id: Mapped[int] = mapped_column(BigInteger, default=0)
    action: Mapped[str] = mapped_column(String(16), default="")
    field: Mapped[str] = mapped_column(String(32), default="")
    old_value: Mapped[str] = mapped_column(String(500), default="")
    new_value: Mapped[str] = mapped_column(String(500), default="")
    content: Mapped[str] = mapped_column(Text, default="")
    operator_id: Mapped[int] = mapped_column(BigInteger, default=0)


class IssOverdueMail(Base, CommonMixin):
    """问题首次超期邮件已发记录 `t_iss_overdue_mail`。

    一个「问题 + 负责人」只记一条：首次超期汇总邮件入队成功后写入，
    后续不再重复发邮件，由站内每日超期提醒继续触达。
    """

    __tablename__ = "t_iss_overdue_mail"

    issue_id: Mapped[int] = mapped_column(BigInteger, default=0)
    owner_id: Mapped[int] = mapped_column(BigInteger, default=0)
