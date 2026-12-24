import type { AxiosRequestConfig } from 'axios'
import { del, download, fileObjectUrl, get, post, put, upload, type Page } from './http'

export type { Page }
/** 带鉴权取图（图片需转 objectURL 才能预览）。 */
export { fileObjectUrl }

/* ------------------------------ 认证 ------------------------------ */

export interface LoginResult {
  token: string
  expiresIn: number
  user: { id: string; username: string; realName: string; deptId: string; status: string }
  roles: string[]
  permissions: string[]
  mustChangePassword?: boolean
}

export interface Profile {
  id: string
  username: string
  realName: string
  deptId: string
  deptName?: string
  mobile?: string
  email?: string
  roles: string[]
  /** 角色中文名（后端按角色排序返回，兼容旧接口缺失时前端回退显示编码） */
  roleNames?: string[]
  permissions: string[]
  allScope: boolean
  mustChangePassword?: boolean
}

export const login = (username: string, password: string) =>
  post<LoginResult>('/auth/login', { username, password })

export const logout = () => post<null>('/auth/logout', { token: localStorage.getItem('pms_token') })

export const profile = () => get<Profile>('/auth/profile')

/** 本人维护手机号 / 邮箱；邮箱用于接收系统通知，保存后立即生效。 */
export const updateMyProfile = (data: { mobile: string; email: string }) =>
  put<{ id: string; mobile: string; email: string }>('/auth/profile', data)

/** 本人修改密码：成功后所有已签发令牌失效，需要重新登录。 */
export const changePassword = (oldPassword: string, newPassword: string) =>
  put<null>('/auth/password', { oldPassword, newPassword })

/* ------------------------------ 项目 ------------------------------ */

export const listProjects = (params: Record<string, unknown>) =>
  get<Page<Record<string, unknown>>>('/projects', params)

export const createProject = (data: Record<string, unknown>) =>
  post<{ id: string; projectCode: string; status: string }>('/projects', data)

export interface ProjectFormOptions {
  approvalEnabled: boolean
  /** 先开工后补审批的补办期限（自然日） */
  retroDays: number
  /** 阶段标记完成前是否必须上传交付文档 */
  stageDocRequired: boolean
  defaultDeptId: string
}

export const projectOptions = () => get<ProjectFormOptions>('/projects/options')

/** 立项审批列表行：每个项目取最新一条审批记录。 */
export interface ProjectApprovalItem {
  projectId: string
  projectCode: string
  projectName: string
  projectStatus: string
  approvalStatus: 'PENDING' | 'APPROVED' | 'REJECTED'
  action: string
  submitterId: string
  submitterName: string
  submitTime: string
  approverId: string
  approverName: string
  approveTime: string
  reason: string
  canApprove: boolean
}

export const listProjectApprovals = (params: Record<string, unknown> = {}) =>
  get<Page<ProjectApprovalItem>>('/projects/approvals', params)

export const projectDetail = (id: string) => get<Record<string, unknown>>(`/projects/${id}`)

/** 立项后维护基础信息（所属部门 / 合同金额），只传要改的字段。 */
export const updateProject = (id: string, data: Record<string, unknown>) =>
  put<Record<string, unknown>>(`/projects/${id}`, data)

/** 审批中一次性完善立项信息（基础信息/PM/总监/成员/阶段，后端只记一条汇总留痕）。 */
export const setupProject = (id: string, data: Record<string, unknown>) =>
  put<{ id: string; status: string }>(`/projects/${id}/setup`, data)

export const submitProject = (id: string) => post<{ status: string }>(`/projects/${id}/submit`)

export const approveProject = (id: string) => post<{ status: string }>(`/projects/${id}/approve`)

export const rejectProject = (id: string, reason: string) =>
  post<{ status: string }>(`/projects/${id}/reject`, { reason })

/** 项目状态流转：后端字段为 `target`（非 status）；`reason` 必填（写入变更记录）。 */
export const changeProjectStatus = (
  id: string,
  target: string,
  extra: { reason?: string; suspendReason?: string; suspendNote?: string } = {}
) => put<{ status: string }>(`/projects/${id}/status`, { target, ...extra })

export const listStages = (id: string) => get<Record<string, unknown>[]>(`/projects/${id}/stages`)

export const createStage = (id: string, data: Record<string, unknown>) =>
  post<{ id: string }>(`/projects/${id}/stages`, data)

export const updateStage = (id: string, stageId: string, data: Record<string, unknown>) =>
  put<{ id: string }>(`/projects/${id}/stages/${stageId}`, data)

/** 删除阶段：`reason` 可选，留空时由后端自动生成并写入项目变更记录（DELETE 走查询串）。 */
export const deleteStage = (id: string, stageId: string, reason = '') =>
  del<unknown>(`/projects/${id}/stages/${stageId}`, reason ? { reason } : undefined)

export const stageStatus = (id: string, stageId: string, target: string, reason = '') =>
  put<{ id: string; status: string }>(`/projects/${id}/stages/${stageId}/status`, {
    target,
    ...(reason ? { reason } : {})
  })

export const listTasks = (id: string) => get<Record<string, unknown>[]>(`/projects/${id}/tasks`)

export const createTask = (id: string, data: Record<string, unknown>) =>
  post<{ id: string }>(`/projects/${id}/tasks`, data)

export const updateTask = (id: string, taskId: string, data: Record<string, unknown>) =>
  put<{ id: string }>(`/projects/${id}/tasks/${taskId}`, data)

export const deleteTask = (id: string, taskId: string) =>
  del<unknown>(`/projects/${id}/tasks/${taskId}`)

export const updateTaskProgress = (id: string, taskId: string, progress: number) =>
  put<{ progress: number }>(`/projects/${id}/tasks/${taskId}/progress`, { progress })

export const recalcProgress = (id: string) => get<{ progress: number }>(`/projects/${id}/progress`)

export const listMilestones = (id: string) =>
  get<Record<string, unknown>[]>(`/projects/${id}/milestones`)

export const createMilestone = (id: string, data: Record<string, unknown>) =>
  post<{ id: string }>(`/projects/${id}/milestones`, data)

export const updateMilestone = (id: string, milestoneId: string, data: Record<string, unknown>) =>
  put<{ id: string }>(`/projects/${id}/milestones/${milestoneId}`, data)

/** 删除里程碑：`reason` 必填，写入项目变更记录（DELETE 走查询串）。 */
export const deleteMilestone = (id: string, milestoneId: string, reason = '') =>
  del<unknown>(`/projects/${id}/milestones/${milestoneId}`, reason ? { reason } : undefined)

export const milestoneStatus = (id: string, milestoneId: string, target: string, reason = '') =>
  put<{ id: string; status: string }>(`/projects/${id}/milestones/${milestoneId}/status`, {
    target,
    ...(reason ? { reason } : {})
  })

/** 项目总监（可多人，变更审批会签）。 */
export const projectDirectors = (id: string) =>
  get<Record<string, unknown>[]>(`/projects/${id}/directors`)

export const setProjectDirectors = (id: string, userIds: string[]) =>
  put<Record<string, unknown>[]>(`/projects/${id}/directors`, { userIds })

/** 项目/节点文档。 */
export const projectAttachments = (id: string, params: Record<string, unknown> = {}) =>
  get<Record<string, unknown>[]>(`/projects/${id}/attachments`, params)

/** 项目「问题」页签：Bug / 生产问题数量、工时占比与列表。 */
export interface ProjectIssueRow {
  id: string
  issueNo: string
  issueType: string
  title: string
  status: string
  severity: string
  ownerName: string
  foundDate: string
  closeDate: string
}

export interface ProjectIssueStats {
  bugTotal: number
  prodTotal: number
  openTotal: number
  bugOpen: number
  prodOpen: number
  projectHours: number
  issueHours: number
  hoursRatio: number
  bySeverity: Record<string, number>
  byStatus: Record<string, number>
  list: ProjectIssueRow[]
}

export const projectIssueStats = (id: string) =>
  get<ProjectIssueStats>(`/projects/${id}/issues`)

export const uploadProjectFile = (form: FormData) =>
  upload<Record<string, unknown>>('/files', form)

export const deleteProjectFile = (fileId: string) => del<unknown>(`/files/${fileId}`)

export const downloadProjectFile = (fileId: string, fileName: string) =>
  download(`/files/${fileId}/download`, fileName)

/** 项目文档里的图片缩略图：接口要鉴权，先转成 objectURL 再给 img 用。 */
export const projectFileObjectUrl = (fileId: string) =>
  fileObjectUrl(`/files/${fileId}/download`)

/** 项目近期动态：变更、风险与问题关键事件按时间倒序合并。 */
export interface ProjectActivity {
  id: string
  /** RISK / ISSUE 来自风险台账，CHANGE 来自变更记录，BUG / PROD 来自问题跟踪 */
  type: 'RISK' | 'ISSUE' | 'CHANGE' | 'BUG' | 'PROD'
  typeLabel: string
  title: string
  /** 变更动态使用：字段级变更摘要，如「自动通知：是 → 否」 */
  detail?: string
  /** 风险等级 HIGH/MEDIUM/LOW，变更级别 L1/L2/L3，问题严重程度（可能为空） */
  level: string
  status: string
  operatorName: string
  /** 问题动态使用：用于跳转问题详情 */
  issueId?: string
  issueNo?: string
  /** YYYY-MM-DD HH:mm */
  time: string
}

export const projectActivities = (id: string, limit = 10) =>
  get<ProjectActivity[]>(`/projects/${id}/activities`, { limit })

/** 风险与问题（risk_type 区分 RISK / ISSUE）。 */
export const listRisks = (id: string, params: Record<string, unknown> = {}) =>
  get<Record<string, unknown>[]>(`/projects/${id}/risks`, params)

export const createRisk = (id: string, data: Record<string, unknown>) =>
  post<{ id: string }>(`/projects/${id}/risks`, data)

export const updateRisk = (id: string, riskId: string, data: Record<string, unknown>) =>
  put<{ id: string }>(`/projects/${id}/risks/${riskId}`, data)

export const changeRiskStatus = (id: string, riskId: string, status: string) =>
  put<{ id: string; status: string }>(`/projects/${id}/risks/${riskId}/status`, { status })

export const deleteRisk = (id: string, riskId: string) =>
  del<unknown>(`/projects/${id}/risks/${riskId}`)

/**
 * 项目风险预警：只读建议（进度延期 / 里程碑逾期 / 日志问题），
 * 转正后才写风险台账，避免自动项污染统计口径。
 */
export const listProjectAlerts = (id: string) =>
  get<{ list: Record<string, unknown>[]; count: number }>(`/projects/${id}/alerts`)

export const convertProjectAlert = (id: string, key: string) =>
  post<{ id: string }>(`/projects/${id}/alerts/convert`, { key })

export const ignoreProjectAlert = (id: string, key: string, days = 7) =>
  post<{ mutedUntil: string }>(`/projects/${id}/alerts/ignore`, { key, days })

/** 一键忽略多条预警（只忽略仍在待处理状态的 key）。 */
export const ignoreAllProjectAlerts = (id: string, keys: string[], days = 7) =>
  post<{ count: number; mutedUntil: string }>(`/projects/${id}/alerts/ignore-all`, {
    keys,
    days
  })

export const listMembers = (id: string) => get<Record<string, unknown>[]>(`/projects/${id}/members`)

export const addMember = (id: string, data: Record<string, unknown>) =>
  post<{ id: string }>(`/projects/${id}/members`, data)

export const removeMember = (id: string, memberId: string) =>
  del<null>(`/projects/${id}/members/${memberId}`)

/** 调整成员组内角色：`reason` 必填，写入项目变更记录。 */
export const updateProjectMember = (
  id: string,
  memberId: string,
  data: Record<string, unknown>
) => put<{ id: string; roleInProject: string }>(`/projects/${id}/members/${memberId}`, data)

/** 变更项目负责人：`reason` 必填，写入项目变更记录。 */
export const changeProjectPm = (id: string, pmId: string, reason = '') =>
  put<{ id: string; pmId: string }>(`/projects/${id}/pm`, {
    pmId,
    ...(reason ? { reason } : {})
  })

/* ------------------------------ 变更 ------------------------------ */

/** 周期排期明细：角色（开发/测试…）+ 负责人 + 日期范围。 */
export interface ChangeSchedule {
  id?: string
  roleName: string
  ownerId: string | number
  ownerName?: string
  planStart: string
  planEnd: string
  remark?: string
  applied?: number
}

export interface ChangeOptions {
  scheduleRoles: string[]
  changeTypes: string[]
  dimensions: string[]
  statuses: string[]
  /** 可发起变更的项目状态（R-CHG-02，后端下发，避免前端硬编码漂移）。 */
  projectStatuses: string[]
  /** 是否开放「发起变更申请」入口；false 时变更记录页只做台账 */
  approvalEnabled?: boolean
}

export const listChanges = (params: Record<string, unknown>) =>
  get<Page<Record<string, unknown>>>('/changes', params)

/** 变更页面选项（排期角色、类型/状态枚举，后台可调）。 */
export const changeOptions = (config?: AxiosRequestConfig) =>
  get<ChangeOptions>('/changes/options', undefined, config)

export const changeDetail = (id: string) => get<Record<string, unknown>>(`/changes/${id}`)

export const createChange = (data: Record<string, unknown>) =>
  post<{ id: string; requestCode: string }>('/changes', data)

/** 编辑草稿基本信息（标题/原因/内容/期望结果/紧急）。 */
export const updateChange = (id: string, data: Record<string, unknown>) =>
  put<{ id: string; title: string; status: string }>(`/changes/${id}`, data)

/** 整体覆盖保存周期排期。 */
export const saveChangeSchedules = (id: string, items: ChangeSchedule[]) =>
  put<{ count: number }>(`/changes/${id}/schedules`, { items })

export const submitChange = (id: string) => post<{ status: string }>(`/changes/${id}/submit`)

export const assessChange = (id: string, data: Record<string, unknown>) =>
  post<{ level: string; status: string }>(`/changes/${id}/assess`, data)

/** 审批意见：后端字段为 `opinion`。 */
export const approveChange = (id: string, opinion = '') =>
  post<{ status: string }>(`/changes/${id}/approve`, { opinion })

export const rejectChange = (id: string, opinion = '') =>
  post<{ status: string }>(`/changes/${id}/reject`, { opinion })

export const changeAction = (id: string, action: string, payload: Record<string, unknown> = {}) =>
  post<{ status: string }>(`/changes/${id}/${action}`, payload)

/* ------------------------------ 日志 ------------------------------ */

export const saveWorklog = (data: Record<string, unknown>) =>
  post<Record<string, unknown>>('/worklogs', data)

/** 更新自己的草稿 / 被驳回日志。 */
export const updateWorklog = (id: string, data: Record<string, unknown>) =>
  put<Record<string, unknown>>(`/worklogs/${id}`, data)

export const worklogAction = (id: string, action: string, payload: Record<string, unknown> = {}) =>
  post<Record<string, unknown>>(`/worklogs/${id}/${action}`, payload)

export const listWorklogs = (params: Record<string, unknown>) =>
  get<Page<Record<string, unknown>>>('/worklogs', params)

/** 项目团队日志汇总（实时口径，与周报正文里的生成快照可能不同）。 */
export interface TeamWorklogSummary {
  logCount: number
  totalHours: number
  memberCount: number
  members: { userId: string; name: string; logCount: number; hours: number }[]
  byDay: { date: string; count: number; hours: number }[]
}

export interface TeamWorklogPage extends Page<Record<string, unknown>> {
  summary: TeamWorklogSummary
  /** 普通项目成员受组内角色隔离：仅能查看本人与同角色成员日志（开发与测试互看） */
  roleRestricted?: boolean
}

/** 项目团队日志：只回已生效日志；项目经理/领导层或项目成员（受「项目组互看」开关控制）。 */
export const projectTeamWorklogs = (params: Record<string, unknown>) =>
  get<TeamWorklogPage>('/worklogs/team', params)

/** 按当前筛选条件导出工作日志 CSV。 */
export const exportWorklogs = (params: Record<string, unknown>) => {
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      query.set(key, String(value))
    }
  })
  const date = new Date().toISOString().slice(0, 10)
  return download(`/worklogs/export?${query.toString()}`, `worklogs-${date}.csv`)
}

/** 按当日 / 本周 / 本月汇总个人工时。 */
export const worklogSummary = (params: Record<string, unknown>) =>
  get<Record<string, unknown>>('/worklogs/summary', params)

/** 填报选项：补填天数上限、工时阈值与我参与的项目。 */
export const worklogOptions = () => get<Record<string, unknown>>('/worklogs/options')

/** 某项目下可关联的问题单（Bug / 生产问题），日志明细下拉用。 */
export const worklogIssues = (projectId: string) =>
  get<WorklogIssue[]>('/worklogs/issues', { projectId })

/** 进行中项目下未关闭的问题（左栏快捷填报）。 */
export const myWorklogIssues = (issueType = '') =>
  get<WorklogMyIssue[]>('/worklogs/my-issues', { issueType })

export interface WorklogIssue {
  id: string
  issueNo: string
  title: string
  issueType: string
  status: string
}

export interface WorklogMyIssue extends WorklogIssue {
  projectId: string
  projectName: string
  /** 关联产品（生产问题常见），0/空串表示未关联 */
  productId?: string
  productName?: string
}

/** 某人某天的累计工时与预警提示（不禁止提交）。 */
export const worklogDaySummary = (date: string, userId?: number) =>
  get<Record<string, unknown>>('/worklogs/day-summary', { date, userId })

/** 某天我已填的日志对象（左栏「已写」标记与当日清单）。 */
export const worklogDayTargets = (date: string) =>
  get<WorklogDayTarget[]>('/worklogs/day-targets', { logDate: date })

export interface WorklogDayTarget {
  worklogId: string
  logType: string
  status: string
  content: string
  hours: number
  projectId: string
  projectName: string
  issueId: string
  issueNo: string
  issueTitle: string
  issueType: string
  /** 提交日期，用于判断当天提交的已确认日志是否还能再改 */
  submitTime?: string
}

export const worklogDetail = (id: string) => get<Record<string, unknown>>(`/worklogs/${id}`)

export const deleteWorklog = (id: string) => del<{ id: string }>(`/worklogs/${id}`)

export const worklogStats = (params: Record<string, unknown>) =>
  get<Record<string, number>>('/worklogs/stats', params)

export const worklogComments = (id: string) =>
  get<Record<string, unknown>[]>(`/worklogs/${id}/comments`)

export const addWorklogComment = (id: string, content: string, parentId: string | number = 0) =>
  post<{ id: string; parentId: string }>(`/worklogs/${id}/comments`, { content, parentId })

export const deleteWorklogComment = (worklogId: string, commentId: string) =>
  del<{ id: string }>(`/worklogs/${worklogId}/comments/${commentId}`)

/** 日志催办提醒（默认本人待处理）。 */
export const worklogReminders = (params: Record<string, unknown>) =>
  get<Page<Record<string, unknown>>>('/worklogs/reminders', params)

export const readWorklogReminder = (id: string) =>
  post<{ id: string; status: string }>(`/worklogs/reminders/${id}/read`)

export const readAllWorklogReminders = () =>
  post<{ count: number }>('/worklogs/reminders/read-all')

/** 指定日期待催办人员（需 worklog:manage）。 */
export const worklogReminderTargets = (date: string, includeReminded = false) =>
  get<Record<string, unknown>[]>('/worklogs/reminder-targets', {
    date,
    ...(includeReminded ? { includeReminded: true } : {})
  })

/** 手动发起催办。 */
export const worklogRemind = (data: {
  userId: string | number
  logDate: string
  content?: string
}) => post<{ id: string }>('/worklogs/reminders', data)

/* ------------------------------ 周报总结 ------------------------------ */

/** 周报（项目周报 / 个人周总结）。 */
export interface WeeklyItem {
  id: string
  reportNo: string
  scope: 'PROJECT' | 'PERSONAL'
  projectId: string
  projectName: string
  userId: string
  userName: string
  weekStart: string
  weekEnd: string
  weekLabel: string
  title: string
  /** GENERATED=待确认（可编辑）；CONFIRMED=已确认 */
  status: 'GENERATED' | 'CONFIRMED'
  source: 'AUTO' | 'MANUAL'
  revision: number
  aiUsed: number
  aiModel: string
  aiMessage: string
  confirmBy: string
  confirmName: string
  confirmTime: string
  createTime: string
  /** 详情接口返回 */
  content?: string
  stats?: Record<string, unknown>
  /** 详情接口返回：当前用户能否编辑 / 确认（项目周报为项目经理/PMO/管理员，个人为本人） */
  canManage?: boolean
  /** 详情接口返回：当前用户能否生成 / 重新生成（无日志填报权限的账号不能生成个人周总结） */
  canGenerate?: boolean
}

/** 项目周报汇总行：未生成周报的项目也会返回，状态为 MISSING。 */
export interface WeeklySummaryRow {
  projectId: string
  projectCode: string
  projectName: string
  deptId: string
  deptName: string
  pmId: string
  pmName: string
  /** 当前用户能否生成该项目周报（未生成时决定「去生成」是否展示） */
  canGenerate?: boolean
  reportId: string
  reportNo: string
  reportTitle: string
  reportStatus: 'GENERATED' | 'CONFIRMED' | 'MISSING'
  revision: number
  source: string
  confirmName: string
  confirmTime: string
  weekStart: string
  weekEnd: string
  weekLabel: string
}

/** 部门分组：统计为当前筛选后的项目口径。 */
export interface WeeklySummaryDept {
  deptId: string
  deptName: string
  projectCount: number
  generatedCount: number
  confirmedCount: number
  pendingCount: number
  missingCount: number
  projects: WeeklySummaryRow[]
}

export interface WeeklySummaryStats {
  projectCount: number
  generatedCount: number
  confirmedCount: number
  pendingCount: number
  missingCount: number
  reportRate: number
  confirmRate: number
}

/** 本部门成员参与、但项目归属其他部门的项目（部门视图只读参考）。 */
export interface WeeklyParticipationRow {
  projectId: string
  projectCode: string
  projectName: string
  deptId: string
  deptName: string
  pmName: string
  /** 本部门参与人数（按人去重） */
  memberCount: number
  reportStatus: 'GENERATED' | 'CONFIRMED' | 'MISSING'
  confirmName: string
  confirmTime: string
}

export interface WeeklySummaryData {
  weekStart: string
  weekEnd: string
  weekLabel: string
  summary: WeeklySummaryStats
  departments: WeeklySummaryDept[]
  /** 本部门成员参与的其他部门项目；全公司范围且未选部门时为空 */
  participation: WeeklyParticipationRow[]
  filteredCount: number
  /** 状态筛选前的项目数（仍受周次/部门/项目筛选影响） */
  allProjectCount: number
}

/** 项目周报汇总：按周 / 部门 / 项目查看收齐情况，仅领导层可用。 */
export const weeklySummary = (params: Record<string, unknown>) =>
  get<WeeklySummaryData>('/weeklies/summary', params)

export interface PersonalSummaryMember {
  userId: string
  userName: string
  deptId: string
  deptName: string
  reportId: string
  reportStatus: 'GENERATED' | 'CONFIRMED' | 'MISSING'
  submitTime: string
  confirmName: string
  confirmTime: string
}

export interface PersonalSummaryDept {
  deptId: string
  deptName: string
  /** 应报人数 */
  headcount: number
  generatedCount: number
  confirmedCount: number
  pendingCount: number
  missingCount: number
  members: PersonalSummaryMember[]
}

export interface PersonalSummaryStats {
  headcount: number
  generatedCount: number
  confirmedCount: number
  pendingCount: number
  missingCount: number
  reportRate: number
  confirmRate: number
}

export interface PersonalSummaryData {
  weekStart: string
  weekEnd: string
  weekLabel: string
  summary: PersonalSummaryStats
  departments: PersonalSummaryDept[]
  /** 状态 / 关键字筛选后的人数 */
  filteredCount: number
  /** 范围内应报人数（不含筛选） */
  allHeadcount: number
}

/** 个人周总结汇总：按周 / 部门统计提交与确认情况，只返回状态不含正文。 */
export const personalWeeklySummary = (params: Record<string, unknown>) =>
  get<PersonalSummaryData>('/weeklies/personal-summary', params)

/** 催办个人周总结：给范围内未生成 / 待确认的本人发站内通知。 */
export const remindPersonalWeeklies = (data: Record<string, unknown>) =>
  post<{ count: number; weekLabel: string }>('/weeklies/personal-summary/remind', data)

export interface WeeklyOptions {
  weekStart: string
  weekEnd: string
  weekLabel: string
  prevWeekStart: string
  today: string
  projects: {
    id: string
    projectCode: string
    projectName: string
    status: string
    /** 当前用户是否该项目的项目经理（决定能否生成周报） */
    canGenerate?: boolean
  }[]
  /** 每周五 12:00 自动生成项目周报的开关 */
  autoEnabled: boolean
  /** 每周五 12:10 自动生成个人周总结草稿的开关 */
  personalAutoEnabled?: boolean
  aiConfigured: boolean
  /** 能否查看项目周报：领导层或有汇总权限，或本人是任一项目的项目经理 */
  canViewProjectWeekly: boolean
}

/** 周报页面初始化数据：默认周、可生成项目、自动任务与 AI 配置状态。 */
export const weeklyOptions = () => get<WeeklyOptions>('/weeklies/options')

/** 周报列表：scope=PROJECT 看项目周报，scope=PERSONAL 看本人周总结。 */
export const listWeeklies = (params: Record<string, unknown>) =>
  get<Page<WeeklyItem>>('/weeklies', params)

/** 项目周报清单行：没生成周报的项目也会返回（status=MISSING）。 */
export interface WeeklyBoardRow {
  /** 周报 ID；未生成时为空 */
  id: string
  projectId: string
  projectCode: string
  projectName: string
  weekStart: string
  weekLabel: string
  title: string
  status: 'GENERATED' | 'CONFIRMED' | 'MISSING'
  /** 未生成且尚未到自动生成时间（周五 12:00） */
  autoPending: boolean
  source: string
  revision: number
  aiUsed: number
  confirmName: string
  confirmTime: string
  createTime: string
  /** 当前用户能否生成周报（实际项目经理 / PMO / 管理员） */
  canGenerate?: boolean
  /** 当前用户能否编辑 / 确认周报 */
  canManage?: boolean
}

/** 项目周报清单（含未生成）：项目经理看自己负责的项目，管理层按数据范围。 */
export const projectWeeklyBoard = (params: Record<string, unknown>) =>
  get<Page<WeeklyBoardRow>>('/weeklies/project-board', params)

/** 本人某一周的个人周总结状态：始终返回一行，没生成时 status=MISSING。 */
export interface MyWeeklyState {
  id: string
  weekStart: string
  weekEnd: string
  weekLabel: string
  title: string
  status: 'GENERATED' | 'CONFIRMED' | 'MISSING'
  source: string
  revision: number
  aiUsed: number
  confirmName: string
  confirmTime: string
  createTime: string
  autoEnabled: boolean
  /** 本周有日志且还没到周五 12:10 自动生成时间 */
  autoPending: boolean
  /** 本周是否有已生效日志 */
  hasLogs: boolean
  isCurrentWeek: boolean
}

export const myWeeklyState = (params: Record<string, unknown>) =>
  get<MyWeeklyState>('/weeklies/my-week', params)

export const weeklyDetail = (id: string) => get<WeeklyItem>(`/weeklies/${id}`)

/** 生成（或重新生成）周报：项目周报需项目经理，个人周总结限本人。AI 汇总耗时较长，单独放宽超时。 */
export const generateWeekly = (data: {
  scope: 'PROJECT' | 'PERSONAL'
  projectId?: string
  weekStart?: string
}) => post<WeeklyItem>('/weeklies/generate', data, { timeout: 180000 })

/** 生成前的依据日志预览（只读，口径与生成一致）。 */
export interface WeeklyPreviewEntry {
  date: string
  user: string
  project: string
  task: string
  hours: number
  content: string
  /** 这条日志还涉及的其他项目：周报会提示 AI 不得写入这些项目的内容 */
  relatedProjects?: string[]
  problem: string
  plan: string
}

export interface WeeklyPreview {
  projectId: string
  projectCode: string
  projectName: string
  weekStart: string
  weekEnd: string
  weekLabel: string
  dateFrom: string
  dateTo: string
  totalHours: number
  logCount: number
  memberCount: number
  riskLogCount: number
  members: { name: string; hours: number; logCount: number }[]
  byDay: { date: string; hours: number; count: number }[]
  entries: WeeklyPreviewEntry[]
}

export const weeklyPreview = (params: Record<string, unknown>) =>
  get<WeeklyPreview>('/weeklies/preview', params)

/** 确认前编辑标题 / 正文。 */
export const updateWeekly = (id: string, data: { title?: string; content: string }) =>
  put<WeeklyItem>(`/weeklies/${id}`, data)

/** 确认归档，之后不再随日志变化。 */
export const confirmWeekly = (id: string) => post<WeeklyItem>(`/weeklies/${id}/confirm`)

/* ---------------------------- 周报提示词模板 ---------------------------- */

/** 周报提示词模板：按「范围 + 部门」存放，deptId 为 0 表示全公司默认。 */
export interface WeeklyPromptItem {
  id: string
  scope: 'PROJECT' | 'PERSONAL'
  scopeLabel: string
  deptId: string
  deptName: string
  name: string
  systemPrompt: string
  userPrompt: string
  /** 1=启用，0=停用 */
  enabled: number
  /** 1=系统内置默认模板（不可删除，可编辑/停用） */
  builtin: number
  remark: string
  /** 是否为我所在部门当前实际使用的模板 */
  effective: boolean
  /** 当前账号能否编辑（部门领导不能改全公司默认模板） */
  canEdit: boolean
  updateBy: string
  updateTime: string
}

export interface WeeklyPromptList {
  items: WeeklyPromptItem[]
  /** 是否可维护全公司默认模板（系统管理员 / PMO） */
  canManageGlobal: boolean
  deptId: string
  deptPath: string
}

export const listWeeklyPrompts = (params?: Record<string, unknown>) =>
  get<WeeklyPromptList>('/weekly-prompts', params)

/** 模板可用的占位符说明。 */
export const weeklyPromptVariables = () =>
  get<{ key: string; remark: string }[]>('/weekly-prompts/variables')

export const createWeeklyPrompt = (data: Record<string, unknown>) =>
  post<{ id: string }>('/weekly-prompts', data)

export const updateWeeklyPrompt = (id: string, data: Record<string, unknown>) =>
  put<{ id: string; enabled: number }>(`/weekly-prompts/${id}`, data)

export const deleteWeeklyPrompt = (id: string) =>
  del<{ deleted: number }>(`/weekly-prompts/${id}`)

/** 以现有模板为蓝本复制到指定部门（常用：从全公司默认复制出部门版）。 */
export const copyWeeklyPrompt = (id: string, data: { deptId: string | number; name?: string }) =>
  post<{ id: string }>(`/weekly-prompts/${id}/copy`, data)

/* ------------------------------ 我的消息 ------------------------------ */

export interface NoticeItem {
  id: string
  title: string
  content: string
  noticeType: string
  bizType: string
  bizId: string
  readStatus: number
  createTime: string
}

export const listNotices = (params: Record<string, unknown>) =>
  get<Page<NoticeItem>>('/notices', params)

export const noticeUnreadCount = () => get<{ count: number }>('/notices/unread-count')

/** 通知读/删后广播，顶部铃铛据此立即刷新未读数。 */
const notifyNoticeChanged = () => {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new Event('pms-notice-change'))
  }
}

export const readNotice = (id: string) =>
  post<{ id: string; readStatus: number }>(`/notices/${id}/read`).then((res) => {
    notifyNoticeChanged()
    return res
  })

export const readAllNotices = () =>
  post<{ count: number }>('/notices/read-all').then((res) => {
    notifyNoticeChanged()
    return res
  })

export const readNotices = (ids: string[]) =>
  post<{ count: number }>('/notices/read', { ids }).then((res) => {
    notifyNoticeChanged()
    return res
  })

export const deleteNotice = (id: string) =>
  del<{ id: string }>(`/notices/${id}`).then((res) => {
    notifyNoticeChanged()
    return res
  })

/* ------------------------------ 邮件通知 ------------------------------ */

export interface MailConfig {
  enabled: boolean
  smtpHost: string
  smtpPort: number
  security: string
  smtpUser: string
  /** 解密后的密码（仅 sys:config 管理员可见） */
  password: string
  passwordSet: boolean
  smtpFrom: string
  fromName: string
  timeoutSeconds: number
  keepDays: number
  excludeOperator: boolean
  testTo: string
}

export interface MailTemplate {
  eventCode: string
  name: string
  message: string
  subject: string
  body: string
  receiverRoles: string
  enabled: boolean
  customized: boolean
}

export interface MailLog {
  id: string
  eventCode: string
  eventName: string
  recipient: string
  recipientName: string
  subject: string
  status: string
  retryCount: number
  error: string
  bizType: string
  bizId: string
  sentAt: string
  createTime: string
}

/** 写邮件收件人选项：人员（含是否维护邮箱）、部门、角色。 */
export interface MailUserOption {
  id: string
  username: string
  realName: string
  deptId: string
  /** 邮箱地址（仅写邮件页管理员可见，用于核对收件人） */
  email?: string
  hasEmail: boolean
}

export interface MailDeptOption {
  id: string
  parentId: string
  deptName: string
  userCount: number
}

export interface MailRoleOption {
  roleCode: string
  roleName: string
  userCount: number
}

export interface MailOptions {
  ready: boolean
  sender: string
  fromName: string
  testTo: string
  users: MailUserOption[]
  depts: MailDeptOption[]
  roles: MailRoleOption[]
}

/** 发送前收件人预统计。 */
export interface MailEstimate {
  recipients: number
  noEmail: number
  total: number
  names: string[]
  testTo: string
  ready: boolean
}

export interface MailFailure {
  recipient: string
  name: string
  error: string
}

export interface MailSendResult {
  recipients: number
  queued: number
  skipped: number
  sent: number
  failed: number
  retry: number
  failures: MailFailure[]
}

/** 发送记录详情（含正文 HTML）。 */
export interface MailLogDetail extends MailLog {
  body: string
}

export const mailConfig = () => get<MailConfig>('/mail/config')

export const saveMailConfig = (data: Record<string, unknown>) =>
  put<{ saved: number }>('/mail/config', data)

export const testMail = (to: string) => post<{ sent: boolean }>('/mail/test', { to })

/** 写邮件页面选项（人员 / 部门 / 角色 + 邮件通道状态）。 */
export const mailOptions = () => get<MailOptions>('/mail/options')

/** 发送前预统计收件人（实际可投递人数与无邮箱跳过人数）。 */
export const mailRecipients = (data: Record<string, unknown>) =>
  post<MailEstimate>('/mail/recipients', data)

/** 手动发信：收件人按人员 / 角色 / 部门取并集。 */
export const sendMail = (data: Record<string, unknown>) => post<MailSendResult>('/mail/send', data)

export const mailTemplates = () => get<MailTemplate[]>('/mail/templates')

export const saveMailTemplate = (eventCode: string, data: Record<string, unknown>) =>
  put<{ eventCode: string }>(`/mail/templates/${eventCode}`, data)

export const resetMailTemplate = (eventCode: string) =>
  post<{ eventCode: string }>(`/mail/templates/${eventCode}/reset`)

/** 通知规则开关：只改事件启用状态，不改模板正文。 */
export const setMailTemplateEnabled = (eventCode: string, enabled: boolean) =>
  put<{ eventCode: string; enabled: boolean }>(`/mail/templates/${eventCode}/enabled`, {
    enabled
  })

export const mailLogs = (params: Record<string, unknown>) =>
  get<Page<MailLog>>('/mail/logs', params)

export const mailLogDetail = (id: string) => get<MailLogDetail>(`/mail/logs/${id}`)

export const resendMail = (id: string) => post<{ resent: boolean }>(`/mail/logs/${id}/resend`)

/** 我的邮件：只包含发送成功且收件邮箱为当前用户的通知。 */
export interface MyMailItem {
  id: string
  eventCode: string
  eventName: string
  subject: string
  /** 发件人显示名，取系统参数 notify.mail.fromName */
  fromName: string
  sentAt: string
}

export interface MyMailDetail extends MyMailItem {
  recipient: string
  body: string
  bizType: string
  bizId: string
  /** 后端按业务单据解析出的详情路由，旧邮件也能直达具体页面 */
  targetPath: string
}

export const myMails = (params: Record<string, unknown>) =>
  get<Page<MyMailItem>>('/mail/inbox', params)

export const myMailDetail = (id: string) => get<MyMailDetail>(`/mail/inbox/${id}`)

/* ------------------------------ 看板 ------------------------------ */

/** 我的待办项（工作台卡片：我的任务 / 我负责的项目 / 待确认日志 / 待审批变更等）。 */
export interface TodoItem {
  key: string
  label: string
  desc: string
  count: number
  path: string
  tone: 'primary' | 'warning' | 'danger'
}

export const myTodo = (config?: AxiosRequestConfig) =>
  get<TodoItem[]>('/reports/my-todo', undefined, config)

/* ------------------------------ 工作台 ------------------------------ */

/** 工作台统计：与我相关的项目 / 问题 / 日志 / 会议数量。 */
export interface WorkbenchStats {
  projectActive: number
  projectRunning: number
  bugOpen: number
  bugClosed: number
  prodOpen: number
  prodClosed: number
  monthWorklogs: number
  weekWorklogs: number
  monthMeetings: number
  weekMeetings: number
}

/** 我参与的项目（工作台列表）。 */
export interface WorkbenchProject {
  id: string
  code: string
  name: string
  status: string
  health: string
  progress: number
  planEnd: string
  myRole: string
  pmName: string
  /** 项目下未关闭的 Bug 数 */
  bugOpen: number
  /** 项目下未关闭的生产问题数 */
  prodOpen: number
  /** 计划结束日已过的天数，0 表示未延期 */
  overdueDays: number
  /** 未读指派通知 ID，非空时展示「新」，点开条目后标记已读 */
  noticeId: string
}

/** 我负责的问题（Bug / 生产问题共用）。 */
export interface WorkbenchIssue {
  id: string
  issueNo: string
  title: string
  status: string
  severity: string
  priority: string
  projectName: string
  /** 预计处理完成日期（YYYY-MM-DD），未设置为空串 */
  expectFinishDate?: string
  /** 未关闭且预计完成日早于今天的超期天数；未逾期为 0 */
  overdueDays?: number
  updateTime: string
  /** 未读指派通知 ID，非空时展示「新」 */
  noticeId: string
}

/** 本人待处理日志催办。 */
export interface WorkbenchReminder {
  id: string
  logDate: string
  content: string
  remindType: string
  createTime: string
}

/** 最新动态：问题建单 / 解决 / 重开 / 指派。 */
export interface WorkbenchActivity {
  id: string
  operatorName: string
  action: string
  tone: 'primary' | 'success' | 'warning' | 'danger' | 'info' | 'purple'
  issueType: string
  typeLabel: string
  issueId: string
  issueNo: string
  title: string
  time: string
}

/** 公司领导（EXEC）专属工作台：全公司交付、问题、阶段排期与工时聚合。 */
export interface ExecBoardProject {
  id: string
  code: string
  name: string
  status: string
  health: string
  progress: number
  planStart: string
  planEnd: string
  pmName: string
  overdueDays: number
  bugOpen: number
  prodOpen: number
  actualHours: number
}

export interface ExecBoardIssue {
  id: string
  issueType: string
  issueNo: string
  title: string
  status: string
  severity: string
  priority: string
  projectName: string
  overdueDays: number
  updateTime: string
}

export interface ExecBoardStage {
  stageId: string
  projectId: string
  projectName: string
  stageName: string
  ownerId: string
  ownerName: string
  planStart: string
  planEnd: string
  actualStart: string
  status: string
  progress: number
}

export interface ExecBoardData {
  stats: {
    projectRunning: number
    monthDelivery: number
    monthOverdue: number
    nextMonthDelivery: number
    overdueTotal: number
    bugOpen: number
    bugClosedTotal: number
    bugWeekNew: number
    bugWeekClosed: number
    prodOpen: number
    prodClosedTotal: number
    prodWeekNew: number
    prodWeekClosed: number
  }
  projects: ExecBoardProject[]
  topBugs: ExecBoardIssue[]
  topProdIssues: ExecBoardIssue[]
  stages: ExecBoardStage[]
  worklog: {
    count: number
    users: number
    hours: number
    lastSubmitAt: string
    topProjects: { projectId: string; projectName: string; hours: number }[]
  }
}

export interface WorkbenchData {
  stats: WorkbenchStats
  projects: WorkbenchProject[]
  bugs: WorkbenchIssue[]
  prodIssues: WorkbenchIssue[]
  reminders: WorkbenchReminder[]
  reminderTotal: number
  activities: WorkbenchActivity[]
  execBoard?: ExecBoardData
}

/** 工作台聚合：统计、我的项目、我负责的问题、催办与相关动态。 */
export const workbench = (config?: AxiosRequestConfig) =>
  get<WorkbenchData>('/reports/workbench', undefined, config)

/** 公司工作台聚合 (全公司口径): EXEC 默认展示, ADMIN/PMO 凭切换器查看, 不走个人工作台统计。 */
export const execWorkbench = (config?: AxiosRequestConfig) =>
  get<ExecBoardData>('/reports/exec-workbench', undefined, config)

/** 最新动态：`mine` 与我相关，`company` 全公司；`limit` 后端最大 30。 */
export const workbenchActivities = (
  scope: 'mine' | 'company',
  limit?: number,
  config?: AxiosRequestConfig
) =>
  get<WorkbenchActivity[]>(
    '/reports/activities',
    limit ? { scope, limit } : { scope },
    config
  )

/** 公司看板；`days` 仅影响趋势区间（KPI 与表格为实时指标）。 */
export const companyBoard = (days = 30) =>
  get<Record<string, unknown>>('/reports/company', { days })

/** 当前用户数据范围内可查看的部门（部门看板筛选）。 */
export const reportDepts = () =>
  get<{ id: string; parentId: string; deptName: string }[]>('/reports/depts')

/** 部门驳回记录：一次驳回一条，部门按项目/负责人/提报人归口。 */
export interface DeptRejectItem {
  id: string
  issueId: string
  issueNo: string
  issueType: string
  title: string
  source: string
  reason: string
  rejectAt: string
  operatorName: string
  ownerName: string
  reporterName: string
  projectId: string
  projectName: string
  productName: string
  deptId: string
  deptName: string
}

/** 部门看板；`includeSub` 为 true 时连同下级部门一起统计。 */
export const deptBoard = (deptIds: string[], includeSub = false) =>
  get<Record<string, unknown>>('/reports/dept', {
    deptIds: deptIds.join(','),
    ...(includeSub ? { includeSub: true } : {})
  })

/** 部门驳回记录（服务端分页，供部门经理及以上查看）。 */
export const deptRejectRecords = (
  deptIds: string[],
  includeSub = false,
  params: Record<string, unknown> = {}
) =>
  get<Page<DeptRejectItem>>('/reports/dept/rejects', {
    deptIds: deptIds.join(','),
    ...(includeSub ? { includeSub: true } : {}),
    ...params
  })

/** 部门近 N 天趋势（读日聚合快照）。 */
export const deptTrend = (deptIds: string[], includeSub = false, days = 30) =>
  get<Record<string, unknown>>('/reports/dept/trend', {
    deptIds: deptIds.join(','),
    days,
    ...(includeSub ? { includeSub: true } : {})
  })

/** 部门成员近 N 天负载（已确认工时 / 项目数 / 日志填写率）。 */
export const deptMembers = (deptIds: string[], includeSub = false, days = 30) =>
  get<Record<string, unknown>>('/reports/dept/members', {
    deptIds: deptIds.join(','),
    days,
    ...(includeSub ? { includeSub: true } : {})
  })

/** 人员看板可选部门（按数据范围过滤）。 */
export const personDepts = () =>
  get<Record<string, unknown>[]>('/reports/person/depts')

/** 人员看板可选角色（启用中的系统角色）。 */
export const personRoles = () =>
  get<Record<string, unknown>[]>('/reports/person/roles')

/** 人员看板列表：可见部门内每人的项目、问题、任务、工时与填写率。 */
export const personMembers = (params: Record<string, unknown>) =>
  get<Record<string, unknown>>('/reports/person/members', params)

/** 人员工作画像：参与项目、任务、Bug、生产问题、工时与日志情况。 */
export const personProfile = (userId: string, params: Record<string, unknown>) =>
  get<Record<string, unknown>>(`/reports/person/${userId}`, params)

export const projectBoard = (id: string) => get<Record<string, unknown>>(`/reports/project/${id}`)

export const personalBoard = (params: Record<string, unknown>) =>
  get<Record<string, unknown>>('/reports/personal', params)

export const aggregateDaily = (statDate = '') => post<Record<string, number>>('/reports/aggregate', { statDate })

/* ------------------------------ CRM ------------------------------ */

/** 客户中心概览（列表顶部统计卡片）。 */
export const crmSummary = () => get<Record<string, any>>('/crm/summary')

/** 数据范围内可选负责人 / 转项目负责人。 */
export const crmStaff = () => get<Record<string, any>[]>('/crm/staff')

/** 客户中心页面参数（赢单阶段等后台可调）。 */
export const crmOptions = () => get<{ winStage: string }>('/crm/options')

export const listCustomers = (params: Record<string, unknown>) =>
  get<Page<Record<string, unknown>>>('/crm/customers', params)

export const customerDetail = (id: string) => get<Record<string, unknown>>(`/crm/customers/${id}`)

export const createCustomer = (data: Record<string, unknown>) =>
  post<{ id: string; customerCode: string }>('/crm/customers', data)

export const updateCustomer = (id: string, data: Record<string, unknown>) =>
  put<{ id: string }>(`/crm/customers/${id}`, data)

export const deleteCustomer = (id: string) => del<{ id: string }>(`/crm/customers/${id}`)

/* ------------------------------ 产品列表 ------------------------------ */

/** 产品档案（查看全员开放，维护限产品总监 / 系统管理员）。 */
export interface ProductItem {
  id: string
  productCode: string
  productName: string
  category: string
  /** 当前版本（历史字段名 spec） */
  spec: string
  unit: string
  /** 产品说明（不少于 500 字） */
  description: string
  status: string
  /** 产品来源：LOCAL 自建新品 / ZENTAO 禅道迁移 */
  source: string
  /** 当前用户可见的关联项目数 */
  projectCount?: number
  remark: string
  createTime: string
}

export interface ProductProjectItem {
  id: string
  projectCode: string
  projectName: string
  status: string
  pmId: string
  pmName: string
}

export interface ProductDetail extends ProductItem {
  /** 当前用户可见的关联项目 */
  projects: ProductProjectItem[]
}

/** 产品列表：支持名称 / 编码 / 版本关键字与类别、状态筛选。 */
export const listProducts = (params: Record<string, unknown>) =>
  get<Page<ProductItem>>('/products', params)

export const productDetail = (id: string) => get<ProductDetail>(`/products/${id}`)

/** 产品关联项目摘要（阶段 + 成员，不含完整项目详情）。 */
export const productProjectSummary = (productId: string, projectId: string) =>
  get<Record<string, unknown>>(`/products/${productId}/projects/${projectId}`)

export const createProduct = (data: Record<string, unknown>) =>
  post<ProductItem>('/products', data)

export const updateProduct = (id: string, data: Record<string, unknown>) =>
  put<ProductItem>(`/products/${id}`, data)

export const deleteProduct = (id: string) => del<null>(`/products/${id}`)

export const changeCustomerStatus = (id: string, status: string) =>
  put<{ id: string; status: string }>(`/crm/customers/${id}/status`, { status })

export const customerContacts = (id: string) =>
  get<Record<string, unknown>[]>(`/crm/customers/${id}/contacts`)

export const createContact = (customerId: string, data: Record<string, unknown>) =>
  post<{ id: string }>(`/crm/customers/${customerId}/contacts`, data)

export const updateContact = (id: string, data: Record<string, unknown>) =>
  put<{ id: string; isPrimary: number }>(`/crm/contacts/${id}`, data)

export const deleteContact = (id: string) => del<{ id: string }>(`/crm/contacts/${id}`)

export const listOpportunities = (params: Record<string, unknown>) =>
  get<Page<Record<string, unknown>>>('/crm/opportunities', params)

export const opportunityDetail = (id: string) =>
  get<Record<string, unknown>>(`/crm/opportunities/${id}`)

export const createOpportunity = (data: Record<string, unknown>) =>
  post<{ id: string; oppCode: string }>('/crm/opportunities', data)

export const updateOpportunity = (id: string, data: Record<string, unknown>) =>
  put<{ id: string; stage: string; status: string }>(`/crm/opportunities/${id}`, data)

export const deleteOpportunity = (id: string) =>
  del<{ id: string }>(`/crm/opportunities/${id}`)

export const pushOppStage = (id: string, stage: string, lostReason = '') =>
  put<{ id: string; stage: string; status: string }>(`/crm/opportunities/${id}/stage`, {
    stage,
    lostReason
  })

export const changeOppStatus = (id: string, status: string, lostReason = '') =>
  put<{ id: string; stage: string; status: string }>(`/crm/opportunities/${id}/status`, {
    status,
    lostReason
  })

export const convertOpp = (id: string, data: Record<string, unknown>) =>
  post<{ projectId: string; projectCode: string; projectName: string; status: string }>(
    `/crm/opportunities/${id}/convert`,
    data
  )

export const oppFollows = (id: string) =>
  get<Record<string, unknown>[]>(`/crm/opportunities/${id}/follows`)

export const addOppFollow = (id: string, data: Record<string, unknown>) =>
  post<{ id: string }>(`/crm/opportunities/${id}/follows`, data)

export const deleteOppFollow = (id: string) => del<{ id: string }>(`/crm/follows/${id}`)

/** 原始需求（商机的前置环节）。 */
export const listRequirements = (params: Record<string, unknown>) =>
  get<Page<Record<string, unknown>>>('/crm/requirements', params)

export const requirementDetail = (id: string) =>
  get<Record<string, unknown>>(`/crm/requirements/${id}`)

/** 原始需求关联项目摘要（阶段 + 成员，不含完整项目详情）。 */
export const requirementProjectSummary = (requirementId: string, projectId: string) =>
  get<Record<string, unknown>>(`/crm/requirements/${requirementId}/projects/${projectId}`)

export const createRequirement = (data: Record<string, unknown>) =>
  post<{ id: string; reqCode: string }>('/crm/requirements', data)

export const updateRequirement = (id: string, data: Record<string, unknown>) =>
  put<{ id: string; status: string }>(`/crm/requirements/${id}`, data)

export const convertRequirementToProject = (id: string, data: Record<string, unknown>) =>
  post<{ projectId: string; projectCode: string; projectName: string; status: string }>(
    `/crm/requirements/${id}/convert-project`,
    data
  )

export const deleteRequirement = (id: string) =>
  del<{ id: string }>(`/crm/requirements/${id}`)

export const requirementFiles = (id: string) =>
  get<Record<string, unknown>[]>(`/crm/requirements/${id}/files`)

export const uploadRequirementFile = (form: FormData) =>
  upload<Record<string, unknown>>('/crm/requirements/files', form)

export const deleteRequirementFile = (fileId: string) =>
  del<{ id: string }>(`/crm/requirement-files/${fileId}`)

export const downloadRequirementFile = (fileId: string, fileName: string) =>
  download(`/crm/requirement-files/${fileId}/download`, fileName)

/** 原始需求图片预览 / 正文内嵌图：接口要鉴权，先转 blob objectURL。 */
export const requirementFileObjectUrl = (fileId: string) =>
  fileObjectUrl(`/crm/requirement-files/${fileId}/download`)

/* ------------------------------ 组织与参数 ------------------------------ */

export const deptTree = () => get<Record<string, unknown>[]>('/depts/tree')

/** 部门选择项（只含标识信息，登录即可；选部门下拉一律用它，不占用 org:dept:view）。 */
export interface DeptOption {
  id: string
  parentId: string
  deptName: string
}

export const deptOptions = () => get<DeptOption[]>('/depts/options')

export const createDept = (data: Record<string, unknown>) =>
  post<{ id: string; deptCode: string }>('/depts', data)

export const updateDept = (id: string, data: Record<string, unknown>) =>
  put<{ id: string; deptName: string }>(`/depts/${id}`, data)

export const deleteDept = (id: string) => del<null>(`/depts/${id}`)

export const listUsers = (params: Record<string, unknown>) =>
  get<Page<Record<string, unknown>>>('/users', params)

/** 人员选择项（只含标识信息，登录即可；选人下拉一律用它，不占用 org:user:view）。 */
export interface UserOption {
  id: string
  username: string
  realName: string
  deptId: string
}

export const userOptions = () => get<UserOption[]>('/users/options')

export const createUser = (data: Record<string, unknown>) => post<{ id: string }>('/users', data)

export const updateUser = (id: string, data: Record<string, unknown>) =>
  put<{ id: string }>(`/users/${id}`, data)

export const changeUserStatus = (id: string, status: string) =>
  put<{ id: string; status: string }>(`/users/${id}/status`, { status })

/** 解除登录失败锁定（不重置密码）。 */
export const unlockUser = (id: string) => post<{ id: string }>(`/users/${id}/unlock`)

/** 删除用户（逻辑删除，需 org:user:delete）。 */
export const deleteUser = (id: string) => del<null>(`/users/${id}`)

/** 批量启用/停用。 */
export const batchUserStatus = (userIds: string[], status: string) =>
  post<{ count: number }>('/users/batch-status', { userIds, status })

/** 批量删除（逻辑删除）。 */
export const batchDeleteUsers = (userIds: string[]) =>
  post<{ count: number }>('/users/batch-delete', { userIds })

export const resetUserPassword = (id: string, password: string) =>
  put<null>(`/users/${id}/password`, { password })

export const userRoleIds = (id: string) =>
  get<{ userId: string; roleIds: string[] }>(`/users/${id}/roles`)

export const assignUserRoles = (id: string, roleIds: string[]) =>
  post<null>(`/users/${id}/roles`, { roleIds })

export interface RoleItem {
  id: string
  roleCode: string
  roleName: string
  dataScope: string
  customDeptIds: string
  builtin: number
  status: string
  sort: number
  userCount: number
  permCount: number
  /** 是否带「项目周期 › 立项审批」权限（project:approve） */
  approveProject?: boolean
}

export interface PermissionItem {
  id: string
  permCode: string
  permName: string
  permType: string
  parentId: string
}

export const listRoles = () => get<RoleItem[]>('/roles')

export const createRole = (data: Record<string, unknown>) =>
  post<{ id: string; roleCode: string }>('/roles', data)

export const updateRole = (id: string, data: Record<string, unknown>) =>
  put<{ id: string; roleName: string; dataScope: string }>(`/roles/${id}`, data)

export const deleteRole = (id: string) => del<null>(`/roles/${id}`)

export const rolePermissionIds = (id: string) =>
  get<{ roleId: string; permIds: string[] }>(`/roles/${id}/permissions`)

export const updateRolePermissions = (id: string, permIds: string[]) =>
  put<null>(`/roles/${id}/permissions`, { permIds })

export const permissionTree = () => get<PermissionItem[]>('/permissions/tree')

export interface ConfigItem {
  configKey: string
  configValue: string
  valueType: 'BOOL' | 'INT' | 'FLOAT' | 'STRING'
  groupName: string
  defaultValue: string
  remark: string
  builtin: number
}

export const listConfigs = () => get<ConfigItem[]>('/configs')

export const updateConfig = (key: string, value: string) =>
  put<null>(`/configs/${key}`, { configValue: value })

/** 批量保存参数（先整体校验，再统一写库）。 */
export const updateConfigs = (items: { configKey: string; configValue: string }[]) =>
  put<{ updated: number }>('/configs', { items })

/** 恢复指定参数的默认值。 */
export const resetConfigs = (configKeys: string[]) =>
  post<{ reset: number }>('/configs/reset', { configKeys })

export const dictItems = (code: string) => get<Record<string, unknown>[]>(`/dicts/${code}`)

/* ------------------------------ 审计留痕 ------------------------------ */

export const listOperateLogs = (params: Record<string, unknown>) =>
  get<Page<Record<string, unknown>>>('/audit/operate-logs', params)

export const listLoginLogs = (params: Record<string, unknown>) =>
  get<Page<Record<string, unknown>>>('/audit/login-logs', params)

/** 审计日志中出现过的业务模块（筛选下拉）。 */
export const listAuditModules = () => get<string[]>('/audit/modules')

/* ------------------------------ 问题跟踪 ------------------------------ */

export interface IssueItem {
  id: string
  issueNo: string
  issueType: string
  projectId: string
  projectName: string
  /** 关联产品：项目交付后的问题靠产品归集 */
  productId?: string
  productName?: string
  /** 版本信息（生产问题人工填写，可选） */
  productVersion?: string
  title: string
  description: string
  severity: string
  priority: string
  status: string
  /** 关闭结论：FIXED / REJECTED / DUPLICATE / CANNOT_REPRO / DEFERRED */
  resolution?: string
  ownerId: string
  ownerName: string
  reporterId: string
  reporterName: string
  /** 预计处理完成日期（YYYY-MM-DD）：负责人填写，用于未关闭问题超期判断 */
  expectFinishDate?: string
  foundDate: string
  closeDate: string
  /** 驳回：来源 TEST / BROKER / OPS，退回待处理时有效 */
  rejectSource?: string
  rejectReason?: string
  rejectBy?: string
  rejectByName?: string
  rejectAt?: string
  /** 累计驳回次数：返工后保留 */
  rejectCount?: number
  /** 是否可驳回：建单时勾选，只有可驳回的问题才能被验证方打回 */
  rejectable?: boolean
  remark: string
  /** 累计工时：工作日志确认后按关联问题汇总回写 */
  actualHours?: number
  /** 当前用户能否删除：问题管理员任意可删；提报人仅提交窗口内可删 */
  canDelete?: boolean
  createTime: string
}

export interface IssueFormOptions {
  projects: { id: string; projectCode: string; projectName: string; status?: string }[]
  products: { id: string; productCode: string; productName: string }[]
  users: { id: string; name: string }[]
  types: string[]
  statuses: string[]
  resolutions?: string[]
  severities: string[]
  priorities: string[]
  canManage: boolean
}

export interface IssueLogItem {
  id: string
  action: string
  field: string
  oldValue: string
  newValue: string
  /** 备注正文（纯文本，保留换行；禅道历史迁移的评论/处理说明） */
  content: string
  operatorId: string
  operatorName: string
  createTime: string
}

/** 一次驳回记录：来源已结构化，旧记录由后端兼容解析 */
export interface IssueRejectLogItem {
  id: string
  source: string
  reason: string
  operatorId: string
  operatorName: string
  createTime: string
}

export interface IssueAttachment {
  id: string
  fileId: string
  fileName: string
  size: number
  mime: string
  uploader: string
  uploadTime: string
}

export interface IssueDetailData extends IssueItem {
  logs: IssueLogItem[]
  /** 驳回记录：每次驳回一条，新的在前 */
  rejectLogs: IssueRejectLogItem[]
  attachments: IssueAttachment[]
  /** 项目成员 / 提报人 / 负责人 / 问题管理员才可上传附件 */
  canUpload?: boolean
  /** 与 canUpload 同权限：可发表评论 */
  canComment?: boolean
}

export const listIssues = (params: Record<string, unknown>) =>
  get<Page<IssueItem>>('/issues', params)

export const issueOptions = () => get<IssueFormOptions>('/issues/options')

export const issueDetail = (id: string) => get<IssueDetailData>(`/issues/${id}`)

/** 发表评论：写入问题历史记录，不修改问题描述与状态。 */
export const addIssueComment = (id: string, content: string) =>
  post<{ id: string; issueId: string }>(`/issues/${id}/comments`, { content })

/** 问题附件：上传图片/文档后挂在问题项目下。 */
export const uploadIssueFile = (id: string, form: FormData) =>
  upload<IssueAttachment>(`/issues/${id}/attachments`, form)

export const deleteIssueFile = (id: string, fileId: string) =>
  del<unknown>(`/issues/${id}/attachments/${fileId}`)

/** 问题附件下载：走问题自己的接口，不受项目成员限制。 */
export const downloadIssueFile = (id: string, fileId: string, fileName: string) =>
  download(`/issues/${id}/attachments/${fileId}/download`, fileName)

/** 问题图片取 objectURL（同样走问题接口，提报人不是项目成员也能看）。 */
export const issueAttachmentUrl = (id: string, fileId: string) =>
  fileObjectUrl(`/issues/${id}/attachments/${fileId}/download`)

export const createIssue = (data: Record<string, unknown>) =>
  post<{ id: string; issueNo: string; mailCount?: number }>('/issues', data)

export const updateIssue = (id: string, data: Record<string, unknown>) =>
  put<{ id: string }>(`/issues/${id}`, data)

export const changeIssueStatus = (id: string, status: string, resolution = '') =>
  post<{ id: string; status: string; resolution: string; closeDate: string }>(
    `/issues/${id}/status`,
    { status, ...(resolution ? { resolution } : {}) }
  )

/** 驳回：仅已关闭的问题可驳回，退回待处理由负责人返工。 */
export const rejectIssue = (id: string, data: { source: string; reason: string }) =>
  post<{
    id: string
    status: string
    rejectSource: string
    rejectReason: string
    rejectCount: number
  }>(`/issues/${id}/reject`, data)

export const deleteIssue = (id: string) => del<{ id: string }>(`/issues/${id}`)
