"""项目周期数据模型（设计稿 04 §4.2）。"""

from __future__ import annotations

from sqlalchemy import BigInteger, Date, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from pms.core.database import Base, CommonMixin
from pms.project.state import MilestoneStatus, ProjectStatus, TaskStatus


class PrjProject(Base, CommonMixin):
    """项目 `t_prj_project`。"""

    __tablename__ = "t_prj_project"

    project_code: Mapped[str] = mapped_column(String(32), default="")
    project_name: Mapped[str] = mapped_column(String(200), default="")
    #: 简要说明（前端限 200 字，用于列表/详情一句话说明项目做什么）
    summary: Mapped[str] = mapped_column(String(200), default="")
    project_type: Mapped[str] = mapped_column(String(32), default="DEV")
    secret_level: Mapped[str] = mapped_column(String(16), default="INTERNAL")
    level: Mapped[str] = mapped_column(String(16), default="NORMAL")
    dept_id: Mapped[int] = mapped_column(BigInteger, default=0)
    pm_id: Mapped[int] = mapped_column(BigInteger, default=0)
    sponsor_id: Mapped[int] = mapped_column(BigInteger, default=0)
    customer_id: Mapped[int | None] = mapped_column(BigInteger, default=None)
    opportunity_id: Mapped[int | None] = mapped_column(BigInteger, default=None)
    contract_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0)
    budget_man_month: Mapped[float] = mapped_column(Numeric(10, 2), default=0)
    actual_man_month: Mapped[float] = mapped_column(Numeric(10, 2), default=0)
    #: 项目级预计工时（小时）：立项后在「编辑项目信息」手填，详情卡片按「预计 / 实际」展示
    plan_hours: Mapped[float] = mapped_column(Numeric(10, 2), default=0)
    plan_start: Mapped[str | None] = mapped_column(Date, default=None)
    plan_end: Mapped[str | None] = mapped_column(Date, default=None)
    actual_start: Mapped[str | None] = mapped_column(Date, default=None)
    actual_end: Mapped[str | None] = mapped_column(Date, default=None)
    progress: Mapped[float] = mapped_column(Numeric(5, 2), default=0)
    health: Mapped[str] = mapped_column(String(16), default="GREEN")
    status: Mapped[str] = mapped_column(String(32), default=ProjectStatus.APPROVING)
    #: 当前待审批立项的提交人（用于回避：本人不能审批自己提交的 PRE / 补审批立项）
    submit_by: Mapped[int] = mapped_column(BigInteger, default=0)
    # 补审批标记：0=不涉及，1=待补审批（已开工，等领导确认），2=补审批被驳回（项目仍继续执行）
    retro_approval: Mapped[int] = mapped_column(Integer, default=0)
    # 补审批期限（自然日）：逾期在列表/详情高亮提示，不阻断业务
    retro_due: Mapped[str | None] = mapped_column(Date, default=None)
    version: Mapped[int] = mapped_column(Integer, default=0)
    remark: Mapped[str] = mapped_column(Text, default="")
    terminate_reason: Mapped[str] = mapped_column(Text, default="")
    #: 暂停原因（编码）与备注：仅在已暂停状态展示，恢复/流转后清空，历史留在变更记录
    suspend_reason: Mapped[str] = mapped_column(String(32), default="")
    suspend_note: Mapped[str] = mapped_column(String(200), default="")
    # 项目级「自动通知」开关：1=开启（默认），0=关闭后不再为该项目的业务事件排队邮件
    notify_enabled: Mapped[int] = mapped_column(Integer, default=1)


class PrjApprovalLog(Base, CommonMixin):
    """立项审批记录 `t_prj_approval_log`（提交 / 通过 / 驳回全量留痕）。"""

    __tablename__ = "t_prj_approval_log"

    project_id: Mapped[int] = mapped_column(BigInteger, default=0)
    #: SUBMIT=提交审批 / APPROVE=审批通过 / REJECT=审批驳回
    action: Mapped[str] = mapped_column(String(16), default="SUBMIT")
    operator_id: Mapped[int] = mapped_column(BigInteger, default=0)
    reason: Mapped[str] = mapped_column(Text, default="")
    from_status: Mapped[str] = mapped_column(String(32), default="")
    to_status: Mapped[str] = mapped_column(String(32), default="")


class PrjMember(Base, CommonMixin):
    """项目成员 `t_prj_member`。

    `role_in_project` 支持一人多角色：多个角色码用英文逗号拼接（如 `DEV,TEST`），
    单值时与历史数据完全兼容（如 `PM` / `MEMBER`）。
    """

    __tablename__ = "t_prj_member"

    project_id: Mapped[int] = mapped_column(BigInteger, default=0)
    user_id: Mapped[int] = mapped_column(BigInteger, default=0)
    dept_id: Mapped[int] = mapped_column(BigInteger, default=0)
    role_in_project: Mapped[str] = mapped_column(String(64), default="MEMBER")
    allocation: Mapped[float] = mapped_column(Numeric(5, 2), default=100)
    join_date: Mapped[str | None] = mapped_column(Date, default=None)
    leave_date: Mapped[str | None] = mapped_column(Date, default=None)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")


class PrjDirector(Base, CommonMixin):
    """项目总监 `t_prj_director`（项目级授权，一个项目可多人，变更审批会签）。

    「项目总监」是**权限而非岗位**：由管理员/PMO 在项目内指派，被指派者自动进入项目组
    并取得该项目变更申请的审核权（`change` 审批链第一节点，多人会签）。
    """

    __tablename__ = "t_prj_director"

    project_id: Mapped[int] = mapped_column(BigInteger, default=0)
    user_id: Mapped[int] = mapped_column(BigInteger, default=0)
    assigned_by: Mapped[int] = mapped_column(BigInteger, default=0)


class PrjRequirement(Base, CommonMixin):
    """项目关联的原始需求 `t_prj_requirement`。

    一个项目可以承接多条原始需求（如一次建设覆盖多条客户诉求），
    关联在立项时选择、可选可不选；需求表在 CRM（`t_crm_requirement`）。
    """

    __tablename__ = "t_prj_requirement"

    project_id: Mapped[int] = mapped_column(BigInteger, default=0, index=True)
    requirement_id: Mapped[int] = mapped_column(BigInteger, default=0)


class PrjProduct(Base, CommonMixin):
    """项目关联的产品档案 `t_prj_product`。

    一个项目可关联多个产品（交付范围），关联在立项/编辑时维护；
    产品档案在 CRM（`t_crm_product`）。
    """

    __tablename__ = "t_prj_product"

    project_id: Mapped[int] = mapped_column(BigInteger, default=0, index=True)
    product_id: Mapped[int] = mapped_column(BigInteger, default=0)


class PrjStage(Base, CommonMixin):
    """项目阶段 `t_prj_stage`。"""

    __tablename__ = "t_prj_stage"

    project_id: Mapped[int] = mapped_column(BigInteger, default=0)
    stage_name: Mapped[str] = mapped_column(String(128), default="")
    owner_id: Mapped[int] = mapped_column(BigInteger, default=0)
    seq: Mapped[int] = mapped_column(Integer, default=1)
    weight: Mapped[float] = mapped_column(Numeric(8, 2), default=0)
    plan_start: Mapped[str | None] = mapped_column(Date, default=None)
    plan_end: Mapped[str | None] = mapped_column(Date, default=None)
    actual_start: Mapped[str | None] = mapped_column(Date, default=None)
    actual_end: Mapped[str | None] = mapped_column(Date, default=None)
    progress: Mapped[float] = mapped_column(Numeric(5, 2), default=0)
    status: Mapped[str] = mapped_column(String(32), default=TaskStatus.NOT_STARTED)


class PrjStageMember(Base, CommonMixin):
    """阶段参与人 `t_prj_stage_member`。

    负责人仍是 `t_prj_stage.owner_id`（单人），本表只存参与人（可多人），
    构成「负责人 + 参与人」两层分工；新建任务时优先从所属阶段成员里选负责人。
    """

    __tablename__ = "t_prj_stage_member"

    stage_id: Mapped[int] = mapped_column(BigInteger, default=0)
    user_id: Mapped[int] = mapped_column(BigInteger, default=0)
    role_in_stage: Mapped[str] = mapped_column(String(32), default="MEMBER")


class PrjMilestone(Base, CommonMixin):
    """里程碑 `t_prj_milestone`。"""

    __tablename__ = "t_prj_milestone"

    project_id: Mapped[int] = mapped_column(BigInteger, default=0)
    milestone_name: Mapped[str] = mapped_column(String(128), default="")
    milestone_type: Mapped[str] = mapped_column(String(32), default="NORMAL")
    plan_date: Mapped[str | None] = mapped_column(Date, default=None)
    actual_date: Mapped[str | None] = mapped_column(Date, default=None)
    owner_id: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[str] = mapped_column(String(32), default=MilestoneStatus.PENDING)
    delay_days: Mapped[int] = mapped_column(Integer, default=0)
    remark: Mapped[str] = mapped_column(String(500), default="")


class PrjTask(Base, CommonMixin):
    """WBS 任务 `t_prj_task`。"""

    __tablename__ = "t_prj_task"

    project_id: Mapped[int] = mapped_column(BigInteger, default=0)
    stage_id: Mapped[int] = mapped_column(BigInteger, default=0)
    parent_id: Mapped[int] = mapped_column(BigInteger, default=0)
    task_code: Mapped[str] = mapped_column(String(64), default="")
    task_name: Mapped[str] = mapped_column(String(200), default="")
    owner_id: Mapped[int] = mapped_column(BigInteger, default=0)
    plan_start: Mapped[str | None] = mapped_column(Date, default=None)
    plan_end: Mapped[str | None] = mapped_column(Date, default=None)
    plan_hours: Mapped[float] = mapped_column(Numeric(10, 2), default=0)
    actual_hours: Mapped[float] = mapped_column(Numeric(10, 2), default=0)
    weight: Mapped[float] = mapped_column(Numeric(8, 2), default=0)
    progress: Mapped[float] = mapped_column(Numeric(5, 2), default=0)
    priority: Mapped[str] = mapped_column(String(16), default="MEDIUM")
    # 任务类型：REQ / DEV / TEST / DOC / OPS，空值=未分类（仅作分类标签，不参与计算）
    task_type: Mapped[str] = mapped_column(String(16), default="")
    status: Mapped[str] = mapped_column(String(32), default=TaskStatus.NOT_STARTED)
    depend_on: Mapped[str] = mapped_column(String(256), default="")


class PrjRisk(Base, CommonMixin):
    """风险与问题 `t_prj_risk`（`risk_type` 区分 RISK / ISSUE）。"""

    __tablename__ = "t_prj_risk"

    project_id: Mapped[int] = mapped_column(BigInteger, default=0)
    risk_type: Mapped[str] = mapped_column(String(16), default="RISK")
    title: Mapped[str] = mapped_column(String(200), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    level: Mapped[str] = mapped_column(String(16), default="MEDIUM")
    probability: Mapped[float] = mapped_column(Numeric(5, 2), default=0)
    impact: Mapped[str] = mapped_column(String(256), default="")
    strategy: Mapped[str] = mapped_column(String(256), default="")
    owner_id: Mapped[int] = mapped_column(BigInteger, default=0)
    due_date: Mapped[str | None] = mapped_column(Date, default=None)
    close_time: Mapped[str | None] = mapped_column(Date, default=None)
    status: Mapped[str] = mapped_column(String(16), default="OPEN")
    # 来源：MANUAL=人工登记，WORKLOG=日志自动生成，ALERT=预警转正
    source: Mapped[str] = mapped_column(String(16), default="MANUAL")
    # 幂等键（如 WORKLOG:WL2026...、STAGE_DELAY:12）：同一条日志/同一个预警只落一条风险
    source_key: Mapped[str] = mapped_column(String(128), default="")


class PrjAlertMute(Base, CommonMixin):
    """预警忽略 `t_prj_alert_mute`：忽略后在 `muted_until` 之前不再提示同一个预警。"""

    __tablename__ = "t_prj_alert_mute"

    project_id: Mapped[int] = mapped_column(BigInteger, default=0)
    alert_key: Mapped[str] = mapped_column(String(128), default="")
    muted_until: Mapped[str | None] = mapped_column(Date, default=None)


class PrjBaseline(Base, CommonMixin):
    """基线 `t_prj_baseline`（立项/变更时冻结）。"""

    __tablename__ = "t_prj_baseline"

    project_id: Mapped[int] = mapped_column(BigInteger, default=0)
    baseline_type: Mapped[str] = mapped_column(String(32), default="SCOPE")
    baseline_name: Mapped[str] = mapped_column(String(128), default="")
    version: Mapped[str] = mapped_column(String(32), default="V1.0")
    content_json: Mapped[str] = mapped_column(Text, default="")
    frozen_by: Mapped[int] = mapped_column(BigInteger, default=0)
    frozen_time: Mapped[str] = mapped_column(String(32), default="")
    change_id: Mapped[int | None] = mapped_column(BigInteger, default=None)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")


class PrjAttachment(Base, CommonMixin):
    """项目附件 `t_prj_attachment`（关联 `t_sys_file`）。"""

    __tablename__ = "t_prj_attachment"

    project_id: Mapped[int] = mapped_column(BigInteger, default=0)
    biz_type: Mapped[str] = mapped_column(String(32), default="PROJECT")
    biz_id: Mapped[int] = mapped_column(BigInteger, default=0)
    file_id: Mapped[int] = mapped_column(BigInteger, default=0)
    file_name: Mapped[str] = mapped_column(String(256), default="")
    size: Mapped[int] = mapped_column(BigInteger, default=0)
