<script setup lang="ts">
defineOptions({ name: 'WorklogsPage' })
import {
  computed,
  nextTick,
  onActivated,
  onDeactivated,
  onMounted,
  onUnmounted,
  reactive,
  ref,
  watch
} from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowRight,
  Bell,
  BellRing,
  CalendarClock,
  Check,
  Download,
  FileText,
  RefreshCw,
  Search,
  X
} from 'lucide-vue-next'
import {
  addWorklogComment,
  deleteWorklog,
  deleteWorklogComment,
  exportWorklogs,
  listTasks,
  listWorklogs,
  myWorklogIssues,
  readAllWorklogReminders,
  readWorklogReminder,
  saveWorklog,
  updateWorklog,
  worklogAction,
  worklogComments,
  worklogDaySummary,
  worklogDayTargets,
  worklogDetail,
  worklogIssues,
  worklogOptions,
  worklogRemind,
  worklogReminderTargets,
  worklogReminders,
  worklogSummary,
  type WorklogDayTarget,
  type WorklogIssue,
  type WorklogMyIssue
} from '@/api'
import { useUserStore } from '@/stores/user'
import { useKeepAliveRefresh } from '@/utils/keepAlive'

interface WorklogProject {
  id: string
  projectCode: string
  projectName: string
  status: string
}

interface WorklogOption {
  backfillMaxDays: number
  warnHours: number
  maxHours: number
  step: number
  today: string
  projects: WorklogProject[]
}

/** 项目下的任务（日志下钻用，选填）。 */
interface WorklogTask {
  id: string
  taskName: string
  progress: number
  planHours: number
  status: string
}

interface WorklogRow {
  id: string
  worklogNo: string
  userId: string
  userName: string
  realName: string
  logType: string
  projectId: string
  projectName: string
  taskId: string
  taskName: string
  issueId: string
  issueNo: string
  issueTitle: string
  issueType: string
  logDate: string
  totalHours: number
  content: string
  problem: string
  plan: string
  status: string
  isLate: number
  lateDays: number
  riskFlag: number
  submitTime: string
  confirmTime: string
  rejectReason: string
}

interface WorklogItem {
  projectId: string
  projectName: string
  taskId: string
  taskName: string
  issueId: string
  issueNo: string
  issueTitle: string
  issueType: string
  hours: number
  content: string
  progressAfter: number
}

interface WorklogDetail {
  worklog: WorklogRow
  items: WorklogItem[]
}

interface WorklogComment {
  id: string
  userId: string
  userName: string
  realName: string
  content: string
  parentId: string
  createTime: string
}

interface CommentReply extends WorklogComment {
  replyToName: string
}

interface CommentNode extends WorklogComment {
  replies: CommentReply[]
}

interface DaySummary {
  date: string
  totalHours: number
  warnHours: number
  maxHours: number
  logCount: number
  overWarn: boolean
  warning: string
}

interface DayPoint {
  date: string
  hours: number
  count: number
}

interface ReminderRow {
  id: string
  userId: string
  userName: string
  realName: string
  logDate: string
  remindType: string
  content: string
  status: string
  createTime: string
}

interface ReminderTarget {
  id: string
  username: string
  realName: string
  deptId: string
  deptName: string
  /** 该日期已经催办过（仅“显示已催办成员”时返回） */
  reminded?: boolean
}

interface ProjectHours {
  projectId: string
  projectName: string
  hours: number
  logCount: number
}

interface WorklogSummary {
  period: string
  dateFrom: string
  dateTo: string
  totalHours: number
  logCount: number
  filledDays: number
  requiredDays: number
  fillRate: number
  onTimeRate: number
  avgHoursPerWorkday: number
  lateCount: number
  warnHours: number
  maxHours: number
  overWarn: boolean
  byStatus: Record<string, number>
  byProject: ProjectHours[]
  days: DayPoint[]
}

type TagType = 'success' | 'warning' | 'info' | 'danger'
type TabKey = 'mine' | 'team'

const store = useUserStore()
const route = useRoute()
const router = useRouter()
const canCreate = computed(() => store.has('worklog:create'))
const canManageWorklog = computed(() => store.has('worklog:manage'))
const currentUserId = computed(() => String(store.profile?.id || ''))
/**
 * 管理者/领导岗（全公司数据范围，或有日志确认/管理权限）：
 * 自己安排补填，页面不展示催办提醒（与后端催办口径一致）。
 */
const isLeader = computed(
  () =>
    Boolean(store.profile?.allScope) ||
    store.has('worklog:confirm') ||
    store.has('worklog:manage')
)

const STATUS_META: Record<string, { label: string; type: TagType }> = {
  DRAFT: { label: '草稿', type: 'info' },
  SUBMITTED: { label: '已提交', type: 'warning' },
  PENDING_APPROVE: { label: '补填待审批', type: 'warning' },
  CONFIRMED: { label: '已生效', type: 'success' },
  REJECTED: { label: '已驳回', type: 'danger' }
}
const statusMeta = (status: string) =>
  STATUS_META[status] || { label: status || '-', type: 'info' as TagType }

/** 日志类型 / 状态的颜色档，与样式里的 .is-xxx 一一对应（仅用于区分，不承载业务含义） */
const LOG_TYPE_TONE: Record<string, string> = {
  PROJECT: 'is-project',
  PERSONAL: 'is-personal',
  MEETING: 'is-meeting',
  MEETING_COMPANY: 'is-meeting',
  MEETING_DEPT: 'is-meeting',
  MEETING_PROJECT: 'is-meeting'
}
const logTypeTone = (value: string | undefined) =>
  LOG_TYPE_TONE[String(value || 'PROJECT').toUpperCase()] || 'is-project'

const STATUS_TONE: Record<string, string> = {
  DRAFT: 'is-draft',
  SUBMITTED: 'is-submitted',
  PENDING_APPROVE: 'is-pending',
  CONFIRMED: 'is-confirmed',
  REJECTED: 'is-rejected'
}
const statusTone = (status: string) =>
  STATUS_TONE[String(status || 'DRAFT').toUpperCase()] || 'is-draft'

const localToday = () => {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${now.getFullYear()}-${month}-${day}`
}

const timeText = (value: string) => (value ? value.replace('T', ' ').slice(0, 16) : '—')

const isNarrow = ref(false)
const syncWidth = () => {
  isNarrow.value = window.innerWidth <= 768
}

const isoOf = (value: Date) => {
  const month = String(value.getMonth() + 1).padStart(2, '0')
  const day = String(value.getDate()).padStart(2, '0')
  return `${value.getFullYear()}-${month}-${day}`
}

/* ------------------------------ 本周概览 ------------------------------ */
const summary = ref<WorklogSummary | null>(null)
const summaryLoading = ref(false)

const loadSummary = async () => {
  summaryLoading.value = true
  try {
    summary.value = (await worklogSummary({
      period: 'week',
      date: localToday()
    })) as unknown as WorklogSummary
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    summaryLoading.value = false
  }
}

const weekRange = computed(() => {
  const data = summary.value
  if (!data) return ''
  return `${data.dateFrom.slice(5)} ~ ${data.dateTo.slice(5)}`
})

const maxProjectHours = computed(() =>
  Math.max(...(summary.value?.byProject || []).map((item) => Number(item.hours || 0)), 1)
)
const projectWidth = (item: ProjectHours) =>
  `${Math.max((Number(item.hours || 0) / maxProjectHours.value) * 100, 3)}%`

/* ------------------------------ 近半年工作热力 ------------------------------ */
interface HeatCell {
  date: string
  hours: number
  count: number
  future: boolean
}

const heatmapDays = ref<DayPoint[]>([])
const heatmapStart = ref('')
const heatmapRange = ref('')
const heatmapLoading = ref(false)
const heatTip = ref<HeatCell | null>(null)
const heatTipBelow = ref(false)
const heatTipPos = reactive({ left: 0, top: 0 })

const shiftDate = (base: Date, days: number) => {
  const next = new Date(base)
  next.setDate(next.getDate() + days)
  return next
}

const heatmapWeeks = computed<HeatCell[][]>(() => {
  if (!heatmapStart.value) return []
  const [year, month, day] = heatmapStart.value.split('-').map(Number)
  const start = new Date(year, month - 1, day)
  const today = localToday()
  const byDate = new Map(heatmapDays.value.map((item) => [item.date, item]))
  const weeks: HeatCell[][] = []
  for (let week = 0; week < 53; week += 1) {
    const cells: HeatCell[] = []
    for (let weekday = 0; weekday < 7; weekday += 1) {
      const date = isoOf(shiftDate(start, week * 7 + weekday))
      const item = byDate.get(date)
      cells.push({
        date,
        hours: Number(item?.hours || 0),
        count: Number(item?.count || 0),
        future: date > today
      })
    }
    weeks.push(cells)
  }
  return weeks
})

/** 月份刻度：按周一所在月切换，间隔不足 3 周时跳过，避免文字重叠。 */
const heatmapMonths = computed(() => {
  const marks: { index: number; month: number; label: string }[] = []
  heatmapWeeks.value.forEach((week, index) => {
    const month = Number(week[0].date.slice(5, 7))
    const last = marks[marks.length - 1]
    if (last && last.month === month) return
    if (!last || index - last.index >= 3) {
      marks.push({ index, month, label: `${month}月` })
    }
  })
  return marks
})

const heatmapTotal = computed(() =>
  Math.round(
    heatmapDays.value.reduce((sum, item) => sum + Number(item.hours || 0), 0) * 10
  ) / 10
)

const heatLevel = (hours: number) => {
  if (hours <= 0) return 'is-l0'
  if (hours < 4) return 'is-l1'
  if (hours < 6) return 'is-l2'
  if (hours < 8) return 'is-l3'
  return 'is-l4'
}

const showHeatTip = (cell: HeatCell, event: MouseEvent) => {
  if (cell.future) return
  const target = event.currentTarget as HTMLElement | null
  const panel = target?.closest('.heatmap-panel') as HTMLElement | null
  if (!target || !panel) return
  const cellRect = target.getBoundingClientRect()
  const panelRect = panel.getBoundingClientRect()
  const offsetTop = cellRect.top - panelRect.top
  heatTipBelow.value = offsetTop < 62
  heatTip.value = cell
  const center = cellRect.left - panelRect.left + cellRect.width / 2
  heatTipPos.left = Math.max(58, Math.min(panelRect.width - 58, center))
  heatTipPos.top = heatTipBelow.value
    ? cellRect.bottom - panelRect.top + 8
    : offsetTop - 8
}

const hideHeatTip = () => {
  heatTip.value = null
  heatTipBelow.value = false
}

const loadHeatmap = async () => {
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const mondayOffset = (today.getDay() + 6) % 7
  const start = shiftDate(today, -(52 * 7 + mondayOffset))
  const dateFrom = isoOf(start)
  const dateTo = isoOf(today)
  heatmapStart.value = dateFrom
  heatmapRange.value = `${dateFrom} ~ ${dateTo}`
  heatmapLoading.value = true
  try {
    const data = (await worklogSummary({
      period: 'custom',
      dateFrom,
      dateTo
    })) as unknown as { days?: DayPoint[] }
    heatmapDays.value = data.days || []
  } catch {
    heatmapDays.value = []
  } finally {
    heatmapLoading.value = false
  }
}

/* ------------------------------ 催办提醒 ------------------------------ */
const reminderBadge = ref<ReminderRow[]>([])
const openReminderCount = ref(0)
const reminderVisible = ref(false)
const reminderLoading = ref(false)
const reminderRows = ref<ReminderRow[]>([])
const reminderTotal = ref(0)
const reminderOnlyOpen = ref(true)
const reminderPage = reactive({ pageNum: 1, pageSize: 10 })

const latestReminder = computed(() => reminderBadge.value[0] || null)
const latestReminderDate = computed(() =>
  String(latestReminder.value?.logDate || '').slice(0, 10)
)

/** 提醒条可在本次会话内收起；出现新的催办（数量或最新一条变化）时自动恢复。 */
const REMINDER_DISMISS_KEY = 'pms_worklog_reminder_dismissed'
const dismissedSignature = ref(sessionStorage.getItem(REMINDER_DISMISS_KEY) || '')
const reminderSignature = computed(
  () => `${openReminderCount.value}:${latestReminder.value?.id || ''}`
)
const showReminderStrip = computed(
  () =>
    !isLeader.value &&
    openReminderCount.value > 0 &&
    dismissedSignature.value !== reminderSignature.value
)
const dismissReminderStrip = () => {
  dismissedSignature.value = reminderSignature.value
  sessionStorage.setItem(REMINDER_DISMISS_KEY, reminderSignature.value)
}

/** 是否仍在补填窗口内（与填报表单的日期选择器口径一致）。 */
const canBackfill = (value: string) => {
  const text = String(value || '').slice(0, 10)
  if (!text) return true
  const target = new Date(`${text}T00:00:00`)
  if (Number.isNaN(target.getTime())) return true
  const start = new Date()
  start.setHours(0, 0, 0, 0)
  start.setDate(start.getDate() - Number(options.value.backfillMaxDays ?? 5))
  return target >= start
}

/** 提醒条上的日期快捷入口：按日期倒序，最多展示 3 个。 */
const reminderDates = computed(() => {
  const groups = new Map<string, number>()
  reminderBadge.value.forEach((row) => {
    const key = String(row.logDate || '').slice(0, 10)
    if (!key) return
    groups.set(key, (groups.get(key) || 0) + 1)
  })
  return Array.from(groups.entries())
    .sort((a, b) => b[0].localeCompare(a[0]))
    .slice(0, 3)
    .map(([date, count]) => ({
      date,
      count,
      label: date.slice(5),
      expired: !canBackfill(date)
    }))
})

const reminderMoreDates = computed(() => {
  const dates = new Set(
    reminderBadge.value.map((row) => String(row.logDate || '').slice(0, 10))
  )
  dates.delete('')
  return Math.max(dates.size - 3, 0)
})

const reminderSummary = computed(() => {
  const latest = latestReminder.value
  if (!latest) return '请尽快补填遗漏的工作日志'
  const content = String(latest.content || '').trim()
  if (content) return content
  return `最近一条催办要求补填 ${String(latest.logDate || '').slice(0, 10)} 的工作日志`
})

/** 最新一条仍在补填窗口内时才展示「立即补填」，避免按钮点了只能报错。 */
const latestBackfillable = computed(
  () => !latestReminderDate.value || canBackfill(latestReminderDate.value)
)

const loadReminderBadge = async () => {
  // 管理/领导岗不提示催办，连请求也省掉
  if (isLeader.value) {
    reminderBadge.value = []
    openReminderCount.value = 0
    return
  }
  try {
    const data = await worklogReminders({ status: 'OPEN', pageNum: 1, pageSize: 5 })
    reminderBadge.value = (data.list || []) as unknown as ReminderRow[]
    openReminderCount.value = Number(data.total || 0)
  } catch {
    openReminderCount.value = 0
  }
}

const loadReminderList = async () => {
  reminderLoading.value = true
  try {
    const data = await worklogReminders({
      status: reminderOnlyOpen.value ? 'OPEN' : '',
      pageNum: reminderPage.pageNum,
      pageSize: reminderPage.pageSize
    })
    reminderRows.value = (data.list || []) as unknown as ReminderRow[]
    reminderTotal.value = Number(data.total || 0)
  } catch {
    reminderRows.value = []
  } finally {
    reminderLoading.value = false
  }
}

const openReminders = () => {
  reminderVisible.value = true
  reminderPage.pageNum = 1
  loadReminderList()
}

const switchReminderFilter = (onlyOpen: boolean) => {
  reminderOnlyOpen.value = onlyOpen
  reminderPage.pageNum = 1
  loadReminderList()
}

const markReminderRead = async (row: ReminderRow) => {
  try {
    await readWorklogReminder(row.id)
    ElMessage.success('已标记为已读')
    await Promise.all([loadReminderBadge(), loadReminderList()])
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

const readAllReminders = async () => {
  try {
    const result = await readAllWorklogReminders()
    const count = Number(result.count || 0)
    if (count > 0) ElMessage.success(`已处理 ${count} 条催办`)
    else ElMessage.info('没有待处理的催办')
    reminderPage.pageNum = 1
    await Promise.all([loadReminderBadge(), loadReminderList()])
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

/* ------------------------------ 管理端发起催办 ------------------------------ */
const reminderDialogVisible = ref(false)
const reminderTargets = ref<ReminderTarget[]>([])
const reminderTargetsLoading = ref(false)
const reminderSending = ref(false)
const reminderForm = reactive({
  logDate: localToday(),
  userIds: [] as string[],
  content: '',
  /** 是否把当天已催办过的人一起列出来（便于二次催办） */
  includeReminded: false
})

const loadReminderTargets = async () => {
  reminderTargetsLoading.value = true
  try {
    reminderTargets.value = (await worklogReminderTargets(
      reminderForm.logDate,
      reminderForm.includeReminded
    )) as unknown as ReminderTarget[]
  } catch {
    reminderTargets.value = []
  } finally {
    reminderTargetsLoading.value = false
  }
}

/** 按部门分组展示，人多时更好找。 */
const reminderGroups = computed(() => {
  const groups = new Map<string, ReminderTarget[]>()
  for (const item of reminderTargets.value) {
    const name = item.deptName || '未分配部门'
    groups.set(name, [...(groups.get(name) || []), item])
  }
  return [...groups].map(([name, items]) => ({ name, items }))
})

const openReminderDialog = () => {
  reminderForm.logDate = localToday()
  reminderForm.userIds = []
  reminderForm.content = ''
  reminderForm.includeReminded = false
  reminderDialogVisible.value = true
  loadReminderTargets()
}

const onReminderDateChange = () => {
  reminderForm.userIds = []
  loadReminderTargets()
}

/** 催办只能针对已过去的日期，未来日期直接禁选。 */
const disableFutureDate = (value: Date) => value.getTime() > Date.now()

/** 切换“含已催办成员”时重拉列表并清空已选，避免选中项不在新列表里。 */
const onReminderScopeChange = () => {
  reminderForm.userIds = []
  loadReminderTargets()
}

const selectAllTargets = () => {
  reminderForm.userIds = reminderTargets.value.map((item) => String(item.id))
}

const sendReminders = async () => {
  if (!reminderForm.userIds.length) {
    ElMessage.warning('请选择催办对象')
    return
  }
  if (reminderSending.value) return
  reminderSending.value = true
  const content =
    reminderForm.content.trim() || `请补填 ${reminderForm.logDate} 的工作日志`
  try {
    const results = await Promise.allSettled(
      reminderForm.userIds.map((userId) =>
        worklogRemind({ userId, logDate: reminderForm.logDate, content })
      )
    )
    const success = results.filter((item) => item.status === 'fulfilled').length
    const failed = results.length - success
    if (success) ElMessage.success(`已向 ${success} 人发送催办`)
    if (failed) ElMessage.warning(`${failed} 人催办失败，请稍后重试`)
    reminderDialogVisible.value = false
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    reminderSending.value = false
  }
}

/* ------------------------------ 日志列表 ------------------------------ */
const tab = ref<TabKey>('mine')
const rows = ref<WorklogRow[]>([])
const total = ref(0)
const listLoading = ref(false)
const exporting = ref(false)
const page = reactive({ pageNum: 1, pageSize: 10 })

/** 本周（周一至今天）。 */
const thisWeekRange = () => {
  const end = new Date()
  const start = new Date()
  // 周一为一周起点
  start.setDate(end.getDate() - ((end.getDay() + 6) % 7))
  return [isoOf(start), isoOf(end)]
}

/** 最近两周（含今天）。 */
const defaultRange = () => {
  const end = new Date()
  const start = new Date()
  start.setDate(start.getDate() - 13)
  return [isoOf(start), isoOf(end)]
}

const filters = reactive({
  dateRange: thisWeekRange(),
  projectId: '',
  keyword: ''
})

/** 日期快捷筛选：当日 / 本周（默认） / 最近两周，手动改日期即视为自定义。 */
type DatePreset = 'day' | 'week' | 'fortnight'
const datePreset = ref<DatePreset | ''>('week')
/** 「当日」模式下的单日期 */
const dayDate = ref(localToday())

/** 列表/导出的日期区间：当日模式只看这一天。 */
const listDates = (): (string | undefined)[] => {
  if (datePreset.value === 'day') return [dayDate.value, dayDate.value]
  const range = filters.dateRange || []
  return [range[0], range[1]]
}

/** 快捷日期：写入单日/区间后立即查询。 */
const applyPreset = (preset: DatePreset) => {
  datePreset.value = preset
  if (preset === 'day') {
    dayDate.value = localToday()
  } else if (preset === 'week') {
    filters.dateRange = thisWeekRange()
  } else {
    filters.dateRange = defaultRange()
  }
  searchLogs()
}

/** 手选区间日期：取消快捷高亮。 */
const onRangePicked = () => {
  datePreset.value = ''
  searchLogs()
}

const loadLogs = async () => {
  listLoading.value = true
  try {
    const [dateFrom, dateTo] = listDates()
    const params: Record<string, unknown> = {
      scope: tab.value === 'team' ? 'visible' : 'mine',
      pageNum: page.pageNum,
      pageSize: page.pageSize,
      projectId: filters.projectId || undefined,
      keyword: filters.keyword.trim() || undefined,
      dateFrom,
      dateTo
    }
    if (tab.value === 'team') {
      // 团队日志只看已生效的日志，草稿仍仅作者可见
      params.status = 'SUBMITTED,PENDING_APPROVE,CONFIRMED'
      params.excludeUserId = currentUserId.value || undefined
    }
    const data = await listWorklogs(params)
    rows.value = (data.list || []) as unknown as WorklogRow[]
    total.value = Number(data.total || 0)
    markLoaded()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    listLoading.value = false
  }
}

const searchLogs = () => {
  page.pageNum = 1
  loadLogs()
}

const resetFilters = () => {
  datePreset.value = 'week'
  filters.dateRange = thisWeekRange()
  filters.projectId = ''
  filters.keyword = ''
  dayDate.value = localToday()
  searchLogs()
}

const switchTab = (key: TabKey) => {
  if (tab.value === key) return
  tab.value = key
  page.pageNum = 1
  loadLogs()
}

const editable = (row: any) =>
  tab.value !== 'team' &&
  String(row.userId) === currentUserId.value &&
  ['DRAFT', 'REJECTED'].includes(String(row.status))

const authorLabel = (row: any) =>
  row.realName || row.userName || (String(row.userId) === currentUserId.value ? '我' : `用户 ${row.userId}`)

/** 详情文本：去掉多余空行，避免内容里连续换行把版面撑得很长。 */
const displayText = (value: unknown) => {
  const text = String(value ?? '').trim()
  return text ? text.replace(/\n{3,}/g, '\n\n') : ''
}

/** 一条日志可能覆盖多个项目：列表按明细拼名称，悬浮看各项目工时。 */
const rowProjectList = (row: any) => (row.projects?.length ? row.projects : [])
const rowProjectText = (row: any) => {
  const list = rowProjectList(row)
  if (!list.length) return row.projectName || '非项目'
  return list.map((item: any) => item.projectName || '未知项目').join('、')
}
const rowProjectTitle = (row: any) => {
  const list = rowProjectList(row)
  if (!list.length) return row.projectName || ''
  return list
    .map((item: any) => `${item.projectName || '未知项目'} ${Number(item.hours || 0)}h`)
    .join('，')
}

/* ------------------------------ 选项与项目列表 ------------------------------ */
const options = ref<WorklogOption>({
  backfillMaxDays: 5,
  warnHours: 8,
  maxHours: 24,
  step: 0.5,
  today: localToday(),
  projects: []
})

const loadOptions = async () => {
  try {
    options.value = (await worklogOptions()) as unknown as WorklogOption
  } catch {
    /* 使用默认配置兜底 */
  }
}

/* ------------------------------ 左栏：我的工作 ------------------------------ */
/* 项目 / Bug / 生产问题 / 会议混排成一条列表；一条日志只对应一个对象 */
const railKeyword = ref('')

type RailKind = 'MEETING' | 'PROJECT' | 'BUG' | 'PROD'

interface RailRow {
  key: string
  kind: RailKind
  title: string
  sub: string
  project?: WorklogProject
  issue?: WorklogMyIssue
}

const RAIL_KIND_LABEL: Record<RailKind, string> = {
  MEETING: '会议',
  PROJECT: '项目',
  BUG: 'Bug',
  PROD: '生产问题'
}

const projectOf = (projectId: string) =>
  options.value.projects.find((item) => String(item.id) === projectId) || null

const myIssues = ref<Record<'BUG' | 'PROD', WorklogMyIssue[]>>({ BUG: [], PROD: [] })
const myIssuesLoaded = ref<Record<'BUG' | 'PROD', boolean>>({ BUG: false, PROD: false })
const myIssuesLoading = ref<Record<'BUG' | 'PROD', boolean>>({ BUG: false, PROD: false })

const loadMyIssues = async (type: 'BUG' | 'PROD') => {
  if (myIssuesLoaded.value[type] || myIssuesLoading.value[type]) return
  myIssuesLoading.value = { ...myIssuesLoading.value, [type]: true }
  try {
    const rows = await myWorklogIssues(type)
    myIssues.value = { ...myIssues.value, [type]: Array.isArray(rows) ? rows : [] }
  } catch {
    myIssues.value = { ...myIssues.value, [type]: [] }
  } finally {
    myIssuesLoaded.value = { ...myIssuesLoaded.value, [type]: true }
    myIssuesLoading.value = { ...myIssuesLoading.value, [type]: false }
  }
}

const loadAllMyIssues = () =>
  canCreate.value ? Promise.all([loadMyIssues('BUG'), loadMyIssues('PROD')]) : Promise.resolve()

/** 问题副标题：所属项目 · 关联产品（生产问题常见）。 */
const issueSub = (issue: WorklogMyIssue) =>
  [issue.projectName, issue.productName].filter(Boolean).join(' · ') || '未关联项目'

/** 混排列表：会议固定在第一条，其后依次是项目、Bug、生产问题。 */
const railRows = computed<RailRow[]>(() => {
  const keyword = railKeyword.value.trim().toLowerCase()
  const match = (...values: (string | undefined)[]) =>
    !keyword || values.join(' ').toLowerCase().includes(keyword)
  const rows: RailRow[] = []
  if (match('会议', 'meeting')) {
    rows.push({ key: 'MEETING', kind: 'MEETING', title: '会议', sub: '公司 / 部门会议' })
  }
  // 只列在办对象：进行中的项目（已完成 / 已验收 / 已终止的项目留给项目页与历史台账）
  options.value.projects
    .filter((item) => item.status === 'IN_PROGRESS' && match(item.projectName, item.projectCode))
    .forEach((item) =>
      rows.push({
        key: `P:${item.id}`,
        kind: 'PROJECT',
        title: item.projectName,
        sub: item.projectCode,
        project: item
      })
    )
  ;(['BUG', 'PROD'] as const).forEach((type) => {
    myIssues.value[type]
      .filter((item) => match(item.issueNo, item.title, item.projectName, item.productName))
      .forEach((item) =>
        rows.push({
          key: `I:${item.id}`,
          kind: type,
          title: `${item.issueNo} ${item.title}`.trim(),
          sub: issueSub(item),
          issue: item
        })
      )
  })
  return rows
})

const railLoading = computed(() => myIssuesLoading.value.BUG || myIssuesLoading.value.PROD)

/** 当前日志绑定的对象：会议 / 问题 / 项目（单选）。 */
const selectedKey = computed(() => {
  if (!isProjectType(form.logType)) return 'MEETING'
  const item = form.items[0]
  if (!item) return ''
  return item.issueId ? `I:${item.issueId}` : `P:${item.projectId}`
})

const isRowPicked = (row: RailRow) => selectedKey.value === row.key

/** 编辑器标题右侧显示的当前对象名。 */
const selectedTitle = computed(() => {
  if (selectedKey.value === 'MEETING') return '会议'
  const item = form.items[0]
  if (!item) return ''
  if (item.issueId) {
    const findIssue = (rows: WorklogIssue[]) =>
      rows.find((row) => String(row.id) === item.issueId)
    // 历史日志可能关联已关闭问题（左栏不再列），回退到项目问题缓存里取名字
    const issue =
      findIssue(myIssues.value.BUG) ||
      findIssue(myIssues.value.PROD) ||
      findIssue(issueMap.value[String(item.projectId)] || [])
    return issue ? `${issue.issueNo} ${issue.title}`.trim() : '关联问题'
  }
  return projectOf(item.projectId)?.projectName || '未知项目'
})

const pickedCount = computed(() => (selectedKey.value ? 1 : 0))

/** 单选模式下日志只有一个归属项目，关联对象下拉/工时都取这一条。 */
const currentProjectId = computed(() => form.items[0]?.projectId || '')

/* ------------------------------ 已写清单（按所选日期） ------------------------------ */
const dayTargets = ref<WorklogDayTarget[]>([])

const loadDayTargets = async () => {
  if (!canCreate.value) return
  try {
    const rows = await worklogDayTargets(form.logDate)
    dayTargets.value = Array.isArray(rows) ? rows : []
  } catch {
    dayTargets.value = []
  }
}

/** 左栏某一行对应的已写记录：问题按问题 ID，项目按项目 ID，会议按类型。 */
const targetsOfRow = (row: RailRow): WorklogDayTarget[] => {
  if (row.kind === 'MEETING') {
    return dayTargets.value.filter((item) => !isProjectType(item.logType))
  }
  if (row.issue) {
    const issueId = String(row.issue.id)
    return dayTargets.value.filter(
      (item) => String(item.issueId || '0') !== '0' && String(item.issueId) === issueId
    )
  }
  const projectId = String(row.project?.id || '')
  return dayTargets.value.filter(
    (item) => String(item.projectId || '0') !== '0' && String(item.projectId) === projectId
  )
}

/** 行内「已写」标记：一条显示工时，多条显示条数 + 合计。 */
const writtenText = (row: RailRow) => {
  const list = targetsOfRow(row)
  if (!list.length) return ''
  const hours =
    Math.round(list.reduce((sum, item) => sum + (Number(item.hours) || 0), 0) * 10) / 10
  return list.length > 1 ? `已写 ${list.length} 条 · ${hours}h` : `已写 ${hours}h`
}

const writtenCount = computed(() => dayTargets.value.length)

/** 当日已填清单：类型 + 对象名 + 工时，点条目打开日志详情。 */
const dayRows = computed(() =>
  dayTargets.value.map((item) => {
    const isMeeting = !isProjectType(item.logType)
    const isIssue = String(item.issueId || '0') !== '0'
    return {
      id: String(item.worklogId),
      target: isMeeting
        ? logTypeLabel(item.logType)
        : isIssue
          ? `${item.issueNo || '问题'} ${item.issueTitle || ''}`.trim()
          : item.projectName || '未知项目',
      kind: isMeeting ? logTypeLabel(item.logType) : isIssue ? (item.issueType === 'PROD' ? '生产问题' : 'Bug') : '项目',
      kindClass: isMeeting ? 'MEETING' : isIssue ? (item.issueType === 'PROD' ? 'PROD' : 'BUG') : 'PROJECT',
      hours: Number(item.hours || 0),
      content: item.content
    }
  })
)

const openDayLog = (row: any) => {
  void openDetail({ id: row.id })
}

/** 新增时工时默认 0，由填写人按实际投入录入，不再预填一整天。 */
const defaultHours = () => (formMode.value === 'create' ? 0 : undefined)

/* 任务下钻：按项目懒加载任务列表（任务选填，不选只记项目级工时） */
const taskMap = ref<Record<string, WorklogTask[]>>({})
const taskLoading = ref<Record<string, boolean>>({})

const loadProjectTasks = async (projectId: string) => {
  const key = String(projectId || '')
  if (!key || taskMap.value[key] !== undefined || taskLoading.value[key]) return
  taskLoading.value = { ...taskLoading.value, [key]: true }
  try {
    const rows = (await listTasks(key)) as unknown as WorklogTask[]
    taskMap.value = { ...taskMap.value, [key]: Array.isArray(rows) ? rows : [] }
  } catch {
    taskMap.value = { ...taskMap.value, [key]: [] }
  } finally {
    taskLoading.value = { ...taskLoading.value, [key]: false }
  }
}

const tasksOf = (projectId: string) => taskMap.value[String(projectId)] || []

/* 问题下钻：Bug / 生产问题也能作为日志关联对象（与任务二选一） */
const issueMap = ref<Record<string, WorklogIssue[]>>({})
const issueLoading = ref<Record<string, boolean>>({})

const loadProjectIssues = async (projectId: string) => {
  const key = String(projectId || '')
  if (!key || issueMap.value[key] !== undefined || issueLoading.value[key]) return
  issueLoading.value = { ...issueLoading.value, [key]: true }
  try {
    const rows = await worklogIssues(key)
    issueMap.value = { ...issueMap.value, [key]: Array.isArray(rows) ? rows : [] }
  } catch {
    issueMap.value = { ...issueMap.value, [key]: [] }
  } finally {
    issueLoading.value = { ...issueLoading.value, [key]: false }
  }
}

/**
 * 按类型取问题（下拉里 Bug / 生产问题分组展示）。
 * 已关闭的问题不再作为新选择，但编辑历史日志时要保留当前已选中的那一条。
 */
const issuesOf = (projectId: string, type: 'BUG' | 'PROD') => {
  const key = String(projectId)
  const selected = form.items.find((item) => item.projectId === key)?.issueId
  return (issueMap.value[key] || []).filter(
    (item) =>
      item.issueType === type && (item.status !== 'CLOSED' || String(item.id) === selected)
  )
}

/** 明细「关联对象」：任务与问题互斥，用前缀区分同一个下拉的值。 */
const targetValue = (item: LogFormItem) =>
  item.issueId ? `issue:${item.issueId}` : item.taskId ? `task:${item.taskId}` : ''

const setTarget = (item: LogFormItem, value: string) => {
  const [kind, id] = String(value || '').split(':')
  item.taskId = kind === 'task' ? id || '' : ''
  item.issueId = kind === 'issue' ? id || '' : ''
}

/** 问题展示名：「Bug BUG-001 标题」/「生产问题 PROD-002 标题」。 */
const issueLabel = (issue: {
  issueNo?: string
  title?: string
  issueTitle?: string
  issueType?: string
}) =>
  `${issue.issueType === 'PROD' ? '生产问题' : 'Bug'} ${issue.issueNo || ''} ${
    issue.title || issue.issueTitle || ''
  }`.trim()

/** 清空选择：回到空白的「写日志」状态。 */
const clearSelection = () => {
  form.logType = 'PROJECT'
  form.items.splice(0, form.items.length)
}

/** 选中项目：一条日志只绑一个项目，再次点击即取消。 */
const selectProject = (project: WorklogProject) => {
  if (selectedKey.value === `P:${project.id}`) {
    clearSelection()
    return
  }
  form.logType = 'PROJECT'
  const key = String(project.id)
  form.items.splice(0, form.items.length, {
    projectId: key,
    taskId: '',
    issueId: '',
    hours: defaultHours(),
    progressAfter: 0
  })
  void loadProjectTasks(key)
  void loadProjectIssues(key)
}

/** 选中 Bug / 生产问题：以该问题为对象，所属项目自动带出。 */
const selectIssue = (issue: WorklogMyIssue) => {
  const iid = String(issue.id)
  if (selectedKey.value === `I:${iid}`) {
    clearSelection()
    return
  }
  const pid = String(issue.projectId || '')
  if (!pid || !projectOf(pid)) {
    ElMessage.warning('该问题所属项目不在你的填报范围内')
    return
  }
  form.logType = 'PROJECT'
  form.items.splice(0, form.items.length, {
    projectId: pid,
    taskId: '',
    issueId: iid,
    hours: defaultHours(),
    progressAfter: 0
  })
  void loadProjectTasks(pid)
  void loadProjectIssues(pid)
}

/** 选中会议：不绑项目、不填明细，只手工填工时与内容。 */
const selectMeeting = () => {
  if (selectedKey.value === 'MEETING') {
    clearSelection()
    return
  }
  form.logType = 'MEETING'
  form.items.splice(0, form.items.length)
}

/** 左栏点击分发：会议 / 项目 / 问题三选一。 */
const selectRailRow = (row: RailRow) => {
  if (row.kind === 'MEETING') selectMeeting()
  else if (row.issue) selectIssue(row.issue)
  else if (row.project) selectProject(row.project)
}

const disabledDate = (time: Date) => {
  const maxDays = Number(options.value.backfillMaxDays ?? 5)
  const start = new Date()
  start.setHours(0, 0, 0, 0)
  start.setDate(start.getDate() - maxDays)
  return time.getTime() > Date.now() || time.getTime() < start.getTime()
}

/* ------------------------------ 填写 / 编辑 ------------------------------ */
const LOG_TYPE_LABELS: Record<string, string> = {
  PROJECT: '项目',
  PERSONAL: '个人',
  STUDY: '学习',
  OUTING: '外出',
  MEETING: '会议',
  MEETING_COMPANY: '公司会议',
  MEETING_DEPT: '部门会议',
  MEETING_PROJECT: '项目会议'
}

const logTypeLabel = (value: string | undefined) =>
  LOG_TYPE_LABELS[String(value || 'PROJECT').toUpperCase()] || '项目'
const isProjectType = (value: string | undefined) => !value || value === 'PROJECT'

const editorRef = ref<HTMLElement>()
const formMode = ref<'create' | 'edit'>('create')
const formSaving = ref(false)
const formSubmitting = ref(false)
/** 日志明细：一条日志可同时记多个项目，各自带工时。 */
interface LogFormItem {
  projectId: string
  taskId: string
  issueId: string
  hours: number | undefined
  progressAfter: number
}

const form = reactive({
  id: '',
  logType: 'PROJECT',
  logDate: localToday(),
  items: [] as LogFormItem[],
  /** 会议等非项目日志没有明细，工时单独填写 */
  totalHours: 0,
  riskFlag: false,
  content: '',
  problem: '',
  plan: ''
})
const daySummary = ref<DaySummary | null>(null)
/** 「问题与阻塞」默认收起，编辑已有内容或点开时才展开 */
const problemOpen = ref(false)

const resetForm = () => {
  problemOpen.value = false
  Object.assign(form, {
    id: '',
    logType: 'PROJECT',
    logDate: localToday(),
    items: [] as LogFormItem[],
    totalHours: 0,
    riskFlag: false,
    content: '',
    problem: '',
    plan: ''
  })
}

/**
 * 滚动到编辑区：只在「打开某条日志进入编辑」或「催办跳转补填」时用。
 * 左栏点选对象不再滚动，否则页面会往上弹、两个卡片标题被顶到视口顶部。
 */
const focusEditor = () => {
  nextTick(() => editorRef.value?.scrollIntoView({ behavior: 'smooth', block: 'start' }))
}

/** 从催办日期直接进入补填；超出窗口时提示。 */
const openCreateForDate = (date: string) => {
  if (!canCreate.value) {
    openReminders()
    return
  }
  const target = String(date || '').slice(0, 10)
  if (target && !canBackfill(target)) {
    ElMessage.warning(
      `该日期已超出 ${options.value.backfillMaxDays} 天补填窗口，请联系项目经理处理`
    )
    return
  }
  formMode.value = 'create'
  resetForm()
  if (target) form.logDate = target
  loadDaySummary()
  focusEditor()
}

const openEdit = async (row: any) => {
  try {
    const data = (await worklogDetail(row.id)) as unknown as WorklogDetail
    const worklog = data.worklog
    formMode.value = 'edit'
    // 历史日志可能没有明细（只有主表项目），补一条避免编辑后工时丢失
    const rawItems = data.items?.length
      ? data.items
      : worklog.projectId
        ? [
            {
              projectId: worklog.projectId,
              taskId: worklog.taskId,
              issueId: worklog.issueId,
              hours: worklog.totalHours,
              progressAfter: 0
            }
          ]
        : []
    Object.assign(form, {
      id: worklog.id,
      logType: worklog.logType || 'PROJECT',
      logDate: worklog.logDate,
      items: rawItems
        .map((item: any) => ({
          projectId: String(item.projectId || ''),
          taskId: String(item.taskId || ''),
          issueId: String(item.issueId || ''),
          hours: Number(item.hours) || undefined,
          progressAfter: Number(item.progressAfter || 0)
        }))
        .filter((item) => item.projectId),
      // 会议/学习等非项目日志没有明细，工时取主表
      totalHours: Number(worklog.totalHours || 0),
      riskFlag: Boolean(worklog.riskFlag),
      content: worklog.content || '',
      problem: worklog.problem || '',
      plan: worklog.plan || ''
    })
    // 已有问题描述时展开，避免编辑时看不到内容
    problemOpen.value = Boolean(worklog.problem)
    // 回显关联下拉：编辑历史日志时按项目把任务/问题列表补回来
    form.items.forEach((item) => {
      void loadProjectTasks(item.projectId)
      void loadProjectIssues(item.projectId)
    })
    await loadDaySummary()
    detailVisible.value = false
    focusEditor()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

/** 取消编辑：清空并回到「写日志」状态。 */
const cancelEdit = () => {
  formMode.value = 'create'
  resetForm()
  loadDaySummary()
}

const loadDaySummary = async () => {
  // 日期一变，左栏「已写」标记与当日清单同步刷新
  void loadDayTargets()
  try {
    daySummary.value = (await worklogDaySummary(form.logDate)) as unknown as DaySummary
  } catch {
    daySummary.value = null
  }
}

const dayStrip = computed(() => {
  const data = daySummary.value
  const warn = Number(data?.warnHours ?? options.value.warnHours ?? 8)
  const hours = Number(data?.totalHours || 0)
  return {
    hours,
    warn,
    count: Number(data?.logCount || 0),
    over: hours > warn
  }
})

const validateForm = () => {
  if (isProjectType(form.logType)) {
    if (!form.items.length) {
      ElMessage.warning('请从左侧选择一个项目或问题')
      return false
    }
    if (form.items.some((item) => !item.hours || Number(item.hours) <= 0)) {
      ElMessage.warning('请填写大于 0 的工时')
      return false
    }
  } else if (!form.totalHours || Number(form.totalHours) <= 0) {
    ElMessage.warning('请填写大于 0 的工时')
    return false
  }
  if (!form.content.trim()) {
    ElMessage.warning('请填写工作内容')
    return false
  }
  if (!form.plan.trim()) {
    ElMessage.warning('请填写明日计划')
    return false
  }
  return true
}

const persistForm = async (submitAfter: boolean) => {
  if (!canCreate.value || formSaving.value || formSubmitting.value) return
  if (!validateForm()) return
  if (submitAfter) {
    try {
      await ElMessageBox.confirm(
        '提交后日志进入确认流程，将不能再修改或删除，确认提交？',
        '提交日志',
        { type: 'warning', confirmButtonText: '提交' }
      )
    } catch {
      return
    }
  }
  if (submitAfter) formSubmitting.value = true
  else formSaving.value = true
  try {
    const isProject = isProjectType(form.logType)
    // 一条日志只对应一个项目/问题，内容整段写入该明细，周报按项目取用
    const items = isProject
      ? form.items.map((item) => ({
          projectId: String(item.projectId),
          taskId: String(item.taskId || 0),
          issueId: String(item.issueId || 0),
          hours: Number(item.hours || 0),
          content: form.content.trim(),
          progressAfter: Number(item.progressAfter || 0)
        }))
      : []
    const payload = {
      logType: form.logType,
      logDate: form.logDate,
      // 主表字段取第一条项目：老列表/团队视角仍能按单项目显示
      projectId: items[0]?.projectId || 0,
      taskId: items[0]?.taskId || 0,
      issueId: items[0]?.issueId || 0,
      totalHours: isProject
        ? items.reduce((sum, item) => sum + item.hours, 0)
        : Number(form.totalHours || 0),
      content: form.content.trim(),
      problem: form.problem,
      plan: form.plan,
      riskFlag: isProject ? form.riskFlag : false,
      progressAfter: 0,
      items
    }
    const saved =
      formMode.value === 'edit' ? await updateWorklog(form.id, payload) : await saveWorklog(payload)
    const savedId = String(saved.id || form.id)
    form.id = savedId
    formMode.value = 'edit'
    if (saved.warning) ElMessage.warning(String(saved.warning))

    if (submitAfter) {
      const result = await worklogAction(savedId, 'submit')
      if (result.warning) {
        ElMessage.warning(String(result.warning))
      } else {
        ElMessage.success(
          result.status === 'PENDING_APPROVE' ? '已提交，等待补填审批' : '日志已提交'
        )
      }
    } else {
      ElMessage.success('草稿已保存')
    }
    formMode.value = 'create'
    resetForm()
    await refreshAll()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    formSaving.value = false
    formSubmitting.value = false
  }
}

/* ------------------------------ 详情与评论 ------------------------------ */
const detailVisible = ref(false)
const detailLoading = ref(false)
const detail = ref<WorklogDetail | null>(null)
const comments = ref<WorklogComment[]>([])
const commentText = ref('')
const commentSaving = ref(false)
const commentInput = ref<any>()
const replyTo = ref<WorklogComment | null>(null)

const detailWorklog = computed(() => detail.value?.worklog || null)
const isOwner = computed(
  () => String(detailWorklog.value?.userId || '') === currentUserId.value
)
const canEditDetail = computed(
  () => isOwner.value && ['DRAFT', 'REJECTED'].includes(String(detailWorklog.value?.status))
)
const canSubmitDetail = computed(
  () => isOwner.value && ['DRAFT', 'REJECTED'].includes(String(detailWorklog.value?.status))
)
const canDeleteDetail = computed(() => canEditDetail.value)

const openDetail = async (row: any) => {
  detailVisible.value = true
  detailLoading.value = true
  detail.value = null
  comments.value = []
  replyTo.value = null
  try {
    const [data, commentRows] = await Promise.all([
      worklogDetail(row.id),
      worklogComments(row.id)
    ])
    detail.value = data as unknown as WorklogDetail
    comments.value = (commentRows || []) as unknown as WorklogComment[]
  } catch {
    detailVisible.value = false
  } finally {
    detailLoading.value = false
  }
}

const TAB_KEYS: TabKey[] = ['mine', 'team']

/** 读取 URL 上的页签参数（如 `/worklogs?tab=team`）。 */
const readTabQuery = (): TabKey | '' => {
  const raw = route.query.tab
  const value = Array.isArray(raw) ? raw[0] : raw
  return TAB_KEYS.includes(value as TabKey) ? (value as TabKey) : ''
}

/** 处理站内通知/待办跳转：指定页签、日志详情或催办抽屉。 */
const handleNoticeQuery = async () => {
  const tabQuery = readTabQuery()
  if (tabQuery) {
    switchTab(tabQuery)
    await router.replace({ path: route.path, query: {} })
    return
  }
  const rawWorklogId = route.query.worklogId
  const worklogId = Array.isArray(rawWorklogId) ? rawWorklogId[0] : rawWorklogId
  if (worklogId) {
    await openDetail({ id: String(worklogId) })
    await router.replace({ path: route.path, query: {} })
    return
  }
  const rawReminders = route.query.reminders
  const reminders = Array.isArray(rawReminders) ? rawReminders[0] : rawReminders
  if (reminders === '1') {
    openReminders()
    await router.replace({ path: route.path, query: {} })
  }
}

watch(
  () => [route.query.worklogId, route.query.reminders, route.query.tab],
  () => handleNoticeQuery()
)

const reloadDetail = async (id: string) => {
  if (!id) return
  try {
    const [data, commentRows] = await Promise.all([worklogDetail(id), worklogComments(id)])
    detail.value = data as unknown as WorklogDetail
    comments.value = (commentRows || []) as unknown as WorklogComment[]
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

const commentAuthor = (comment: WorklogComment) =>
  comment.realName || comment.userName || '用户'
const commentInitial = (comment: WorklogComment) => commentAuthor(comment).slice(0, 1)

/**
 * 评论树：根评论下平铺其所有后代回复。
 * 每条回复保留直接父评论作者，用于展示“回复 某人”。
 */
const commentTree = computed<CommentNode[]>(() => {
  const byId = new Map(comments.value.map((item) => [String(item.id), item]))
  const children = new Map<string, WorklogComment[]>()
  comments.value.forEach((item) => {
    const parentId = String(item.parentId || '0')
    if (parentId === '0') return
    const list = children.get(parentId) || []
    list.push(item)
    children.set(parentId, list)
  })

  const collectReplies = (rootId: string): CommentReply[] => {
    const result: CommentReply[] = []
    const walk = (parentId: string) => {
      for (const child of children.get(parentId) || []) {
        const parent = byId.get(String(child.parentId))
        result.push({
          ...child,
          replyToName: parent ? commentAuthor(parent) : ''
        })
        walk(String(child.id))
      }
    }
    walk(rootId)
    return result
  }

  return comments.value
    .filter((item) => !item.parentId || String(item.parentId) === '0')
    .map((root) => ({
      ...root,
      replies: collectReplies(String(root.id))
    }))
})

const commentPlaceholder = computed(() =>
  replyTo.value
    ? `回复 ${commentAuthor(replyTo.value)}…`
    : '补充说明、反馈或确认意见…'
)

const startReply = (comment: WorklogComment) => {
  replyTo.value = comment
  nextTick(() => commentInput.value?.focus())
}

const cancelReply = () => {
  replyTo.value = null
}

const addComment = async () => {
  const worklog = detailWorklog.value
  const content = commentText.value.trim()
  if (!worklog || !content || commentSaving.value) return
  commentSaving.value = true
  try {
    await addWorklogComment(worklog.id, content, replyTo.value?.id || 0)
    commentText.value = ''
    replyTo.value = null
    comments.value = (await worklogComments(
      worklog.id
    )) as unknown as WorklogComment[]
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    commentSaving.value = false
  }
}

const canDeleteComment = (comment: WorklogComment) =>
  String(comment.userId) === currentUserId.value || canManageWorklog.value

const removeComment = async (comment: WorklogComment) => {
  const worklog = detailWorklog.value
  if (!worklog) return
  const hasReplies = comments.value.some(
    (item) => String(item.parentId) === String(comment.id)
  )
  try {
    await ElMessageBox.confirm(
      hasReplies ? '删除后其下的回复也会一并删除，确认删除？' : '确认删除这条评论？',
      '删除评论',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    await deleteWorklogComment(worklog.id, comment.id)
    ElMessage.success('评论已删除')
    if (String(replyTo.value?.id) === String(comment.id)) replyTo.value = null
    comments.value = (await worklogComments(
      worklog.id
    )) as unknown as WorklogComment[]
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

/* ------------------------------ 列表操作 ------------------------------ */
const refreshAll = async () => {
  await Promise.all([
    loadLogs(),
    loadSummary(),
    loadReminderBadge(),
    loadDaySummary(),
    loadHeatmap()
  ])
  if (detailVisible.value && detailWorklog.value) await reloadDetail(detailWorklog.value.id)
}

const { markLoaded } = useKeepAliveRefresh(refreshAll)

/**
 * 项目 / 问题状态可能在其他页面被改过（验收、关闭 Bug 等），回到本页时刷新左栏，
 * 避免已完成项目、已关闭问题继续留在「我的工作」里（keep-alive 不会重跑 onMounted）。
 */
let railDeactivated = false
onDeactivated(() => {
  railDeactivated = true
})
onActivated(() => {
  if (!railDeactivated) return
  railDeactivated = false
  myIssuesLoaded.value = { BUG: false, PROD: false }
  void Promise.all([loadOptions(), loadAllMyIssues(), loadDayTargets()])
})

const exportLogs = async () => {
  if (exporting.value) return
  exporting.value = true
  try {
    const [dateFrom, dateTo] = listDates()
    const params: Record<string, unknown> = {
      scope: tab.value === 'team' ? 'visible' : 'mine',
      projectId: filters.projectId || undefined,
      keyword: filters.keyword.trim() || undefined,
      dateFrom,
      dateTo,
      excludeUserId: tab.value === 'team' ? currentUserId.value || undefined : undefined
    }
    if (tab.value === 'team') {
      params.status = 'SUBMITTED,PENDING_APPROVE,CONFIRMED'
    }
    await exportWorklogs(params)
    ElMessage.success('导出已开始')
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    exporting.value = false
  }
}

const submitRow = async (row: any) => {
  try {
    await ElMessageBox.confirm(
      '提交后日志进入确认流程，将不能再修改或删除，确认提交？',
      '提交日志',
      { type: 'warning', confirmButtonText: '提交' }
    )
  } catch {
    return
  }
  try {
    const result = await worklogAction(row.id, 'submit')
    if (result.warning) ElMessage.warning(String(result.warning))
    else ElMessage.success(result.status === 'PENDING_APPROVE' ? '已提交，等待补填审批' : '日志已提交')
    await refreshAll()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

/** 列表直接删除草稿/被驳回日志（仅本人可删，后端同样校验）。 */
const deleteRow = async (row: any) => {
  try {
    await ElMessageBox.confirm(
      `确认删除 ${row.logDate} 的这条日志？删除后不可恢复。`,
      '删除日志',
      { type: 'warning', confirmButtonText: '删除' }
    )
  } catch {
    return
  }
  try {
    await deleteWorklog(String(row.id))
    ElMessage.success('日志已删除')
    // 正在编辑的就是这条时，清空填写区避免继续往已删除的日志里写
    if (String(form.id) === String(row.id)) {
      formMode.value = 'create'
      resetForm()
    }
    await refreshAll()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

const removeRow = async (row: any) => {
  try {
    await ElMessageBox.confirm(`确认删除 ${row.logDate} 的这条日志？`, '删除日志', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await deleteWorklog(row.id)
    ElMessage.success('日志已删除')
    if (detailWorklog.value?.id === row.id) detailVisible.value = false
    if (form.id && String(form.id) === String(row.id)) {
      formMode.value = 'create'
      resetForm()
    }
    await refreshAll()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

const runDetailAction = async (action: string, payload: Record<string, unknown> = {}) => {
  const worklog = detailWorklog.value
  if (!worklog) return
  try {
    const result = await worklogAction(worklog.id, action, payload)
    if (result.warning) ElMessage.warning(String(result.warning))
    else ElMessage.success('操作成功')
    await refreshAll()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

onMounted(() => {
  syncWidth()
  window.addEventListener('resize', syncWidth)
  const initialTab = readTabQuery()
  if (initialTab) tab.value = initialTab
  Promise.all([
    loadOptions(),
    loadLogs(),
    loadSummary(),
    loadReminderBadge(),
    loadDaySummary(),
    loadHeatmap(),
    loadAllMyIssues()
  ]).then(() => handleNoticeQuery())
})

onUnmounted(() => window.removeEventListener('resize', syncWidth))
</script>

<template>
  <div class="pms-page">
    <transition name="reminder">
      <section
        v-if="showReminderStrip"
        class="reminder-strip"
        role="status"
        aria-live="polite"
      >
        <span class="reminder-icon">
          <Bell :size="17" :stroke-width="1.9" />
        </span>

        <div class="reminder-main">
          <div class="reminder-title">
            <b><span class="reminder-count">{{ openReminderCount }}</span> 条日志催办待补填</b>
            <span class="reminder-tag">待处理</span>
          </div>
          <div class="reminder-sub">
            <span class="reminder-desc" :title="reminderSummary">{{ reminderSummary }}</span>
            <span v-if="reminderDates.length" class="reminder-dates">
              <button
                v-for="item in reminderDates"
                :key="item.date"
                type="button"
                class="date-chip"
                :class="{ 'is-expired': item.expired }"
                :title="
                  item.expired ? `${item.date} 已超出补填窗口` : `补填 ${item.date} 的工作日志`
                "
                @click="openCreateForDate(item.date)"
              >
                <CalendarClock :size="12" :stroke-width="1.9" />
                {{ item.label }}
                <span v-if="item.count > 1" class="date-chip-count">{{ item.count }}</span>
              </button>
              <button
                v-if="reminderMoreDates"
                type="button"
                class="date-chip is-more"
                @click="openReminders"
              >
                +{{ reminderMoreDates }} 天
              </button>
            </span>
          </div>
        </div>

        <div class="reminder-actions">
          <el-button
            v-if="canCreate && latestReminderDate && latestBackfillable"
            type="primary"
            size="small"
            @click="openCreateForDate(latestReminderDate)"
          >
            立即补填 {{ latestReminderDate.slice(5) }}
            <ArrowRight :size="13" :stroke-width="2" />
          </el-button>
          <el-button link type="primary" size="small" @click="openReminders">
            查看全部
          </el-button>
          <button
            type="button"
            class="reminder-close"
            aria-label="本次会话内不再提示"
            title="本次会话内不再提示"
            @click="dismissReminderStrip"
          >
            <X :size="14" :stroke-width="1.9" />
          </button>
        </div>
      </section>
    </transition>

    <div v-if="canCreate" class="log-layout">
      <!-- 左侧：项目 / Bug / 生产问题 / 会议混排，单选后右侧填这一条日志 -->
      <aside class="pms-card project-rail">
        <div class="rail-head">
          <h3>我的工作</h3>
          <span class="rail-count" title="只列出进行中的项目与未关闭的 Bug / 生产问题">
            {{ railRows.length }} 条<template v-if="writtenCount"> · 已写 {{ writtenCount }}</template>
          </span>
        </div>
        <el-input
          v-model="railKeyword"
          class="rail-search"
          placeholder="搜索项目 / Bug / 生产问题 / 会议"
          clearable
          :prefix-icon="Search"
        />
        <div v-loading="railLoading" class="rail-list">
          <div
            v-for="row in railRows"
            :key="row.key"
            class="rail-item"
            :class="{ 'is-active': isRowPicked(row) }"
            :title="row.title"
            role="button"
            tabindex="0"
            @click="selectRailRow(row)"
            @keydown.enter="selectRailRow(row)"
            @keydown.space.prevent="selectRailRow(row)"
          >
            <span class="rail-check" :class="{ 'is-on': isRowPicked(row) }">
              <Check v-if="isRowPicked(row)" :size="12" :stroke-width="3" />
            </span>
            <span class="rail-item-main">
              <span class="rail-item-name">{{ row.title }}</span>
              <span class="rail-item-sub">
                <span class="rail-item-code">{{ row.sub }}</span>
                <em
                  v-if="writtenText(row)"
                  class="rail-written"
                  :title="`${form.logDate} ${writtenText(row)}`"
                >
                  {{ writtenText(row) }}
                </em>
              </span>
            </span>
            <span class="rail-kind" :class="`is-${row.kind}`">
              {{ RAIL_KIND_LABEL[row.kind] }}
            </span>
          </div>
          <div v-if="!railRows.length" class="rail-empty">
            {{ railKeyword ? '没有匹配的对象' : '暂无可填报的项目或问题' }}
          </div>
        </div>
        <p v-if="!options.projects.length" class="rail-tip">
          请联系项目经理把你加入项目成员后再填写
        </p>
      </aside>

      <!-- 右侧：填写区 -->
      <section ref="editorRef" class="pms-card editor-card">
        <div class="editor-head">
          <div class="editor-title">
            <h3>{{ formMode === 'edit' ? '编辑日志' : '写日志' }}</h3>
            <span v-if="selectedTitle" class="editor-project">{{ selectedTitle }}</span>
          </div>
          <div class="editor-head-ops">
            <span v-if="!pickedCount" class="type-chip is-none">未选对象</span>
            <span v-else class="type-chip" :class="logTypeTone(form.logType)">
              {{ isProjectType(form.logType) ? '项目日志' : logTypeLabel(form.logType) }}
            </span>
          </div>
        </div>

        <div class="log-meta">
          <div class="log-meta-fields">
            <div class="field meta-date">
              <label>日期 <em>*</em></label>
              <el-date-picker
                v-model="form.logDate"
                type="date"
                value-format="YYYY-MM-DD"
                :disabled-date="disabledDate"
                @change="loadDaySummary"
              />
            </div>
            <!-- 工时与日期两个必填挨着放，其后才是选填的关联对象 -->
            <div v-if="form.items.length || !isProjectType(form.logType)" class="field meta-hours">
              <label>工时 <em>*</em></label>
              <el-input-number
                v-if="form.items.length"
                v-model="form.items[0].hours"
                :step="Number(options.step || 0.5)"
                :min="0"
                :max="Number(options.maxHours || 24)"
                controls-position="right"
              />
              <el-input-number
                v-else
                v-model="form.totalHours"
                :step="Number(options.step || 0.5)"
                :min="0"
                :max="Number(options.maxHours || 24)"
                controls-position="right"
              />
            </div>
            <div v-if="form.items.length" class="field meta-target">
              <label>关联对象</label>
              <el-select
                :model-value="targetValue(form.items[0])"
                clearable
                filterable
                placeholder="任务 / Bug / 生产问题（选填）"
                :loading="taskLoading[currentProjectId] || issueLoading[currentProjectId]"
                @update:model-value="(value: string) => setTarget(form.items[0], String(value || ''))"
                @visible-change="
                  (open: boolean) => {
                    if (!open) return
                    loadProjectTasks(currentProjectId)
                    loadProjectIssues(currentProjectId)
                  }
                "
              >
                <el-option-group v-if="tasksOf(currentProjectId).length" label="任务">
                  <el-option
                    v-for="task in tasksOf(currentProjectId)"
                    :key="`task-${task.id}`"
                    :label="task.taskName"
                    :value="`task:${task.id}`"
                  >
                    <span class="task-opt">
                      <span class="task-opt-name">{{ task.taskName }}</span>
                      <span class="task-opt-meta">
                        {{ Math.round(Number(task.progress || 0)) }}%
                      </span>
                    </span>
                  </el-option>
                </el-option-group>
                <el-option-group v-if="issuesOf(currentProjectId, 'BUG').length" label="Bug">
                  <el-option
                    v-for="issue in issuesOf(currentProjectId, 'BUG')"
                    :key="`bug-${issue.id}`"
                    :label="issueLabel(issue)"
                    :value="`issue:${issue.id}`"
                  />
                </el-option-group>
                <el-option-group
                  v-if="issuesOf(currentProjectId, 'PROD').length"
                  label="生产问题"
                >
                  <el-option
                    v-for="issue in issuesOf(currentProjectId, 'PROD')"
                    :key="`prod-${issue.id}`"
                    :label="issueLabel(issue)"
                    :value="`issue:${issue.id}`"
                  />
                </el-option-group>
              </el-select>
            </div>
            <div v-if="isProjectType(form.logType)" class="field meta-risk">
              <label>风险</label>
              <el-switch v-model="form.riskFlag" />
            </div>
          </div>
        </div>

        <div class="form-grid">
          <div class="field span-3">
            <label>工作内容 <em>*</em></label>
            <el-input
              v-model="form.content"
              type="textarea"
              :rows="12"
              maxlength="1000"
              show-word-limit
              placeholder="今天完成了什么？写清产出与结果"
            />
          </div>
          <div class="field span-3">
            <label>明日计划 <em>*</em></label>
            <el-input
              v-model="form.plan"
              type="textarea"
              :rows="12"
              maxlength="500"
              show-word-limit
              placeholder="明天要做什么？没有计划可写「暂无」"
            />
          </div>
          <!-- 问题与阻塞默认收起，点开才占版面；填写过自动展开 -->
          <div class="field span-full">
            <button type="button" class="problem-toggle" @click="problemOpen = !problemOpen">
              <span class="problem-sign">{{ problemOpen ? '−' : '+' }}</span>
              问题与阻塞
              <span class="problem-note">
                {{ form.problem ? '已填写' : '可选，遇到阻碍时再填' }}
              </span>
            </button>
            <el-input
              v-if="problemOpen"
              v-model="form.problem"
              type="textarea"
              :rows="3"
              maxlength="500"
              show-word-limit
              placeholder="遇到的技术/协作/资源问题（可选）"
            />
          </div>
        </div>

        <!-- 当日已填清单：填满卡片底部剩余空间，点条目看日志详情 -->
        <div class="editor-day">
          <div class="editor-day-head">
            <span>当日已填清单</span>
            <span class="editor-day-count">
              {{ dayRows.length }} 条 ·
              <b :class="{ over: dayStrip.over }">{{ dayStrip.hours }}h</b>
              <span v-if="dayStrip.over" class="over-badge">超预警</span>
            </span>
          </div>
          <div class="editor-day-list">
            <button
              v-for="(row, index) in dayRows"
              :key="`${row.id}-${index}`"
              type="button"
              class="editor-day-item"
              :title="row.content || row.target"
              @click="openDayLog(row)"
            >
              <span class="rail-kind" :class="`is-${row.kindClass}`">{{ row.kind }}</span>
              <span class="editor-day-name">{{ row.target }}</span>
              <span class="editor-day-hours">{{ row.hours }}h</span>
            </button>
            <p v-if="!dayRows.length" class="editor-day-empty">
              {{ form.logDate }} 还没有填日志
            </p>
          </div>
        </div>

        <!-- 提交区：吸底常驻，表单再长也不用滚到底才找得到提交 -->
        <div class="editor-foot">
          <span class="footer-spacer"></span>
          <el-button v-if="formMode === 'edit'" @click="cancelEdit">取消编辑</el-button>
          <el-button
            type="primary"
            :loading="formSubmitting"
            :disabled="formSaving"
            @click="persistForm(true)"
          >
            提交
          </el-button>
        </div>
      </section>
    </div>

    <div class="pms-card list-card">
      <div class="list-head">
        <div class="seg">
          <button
            type="button"
            :class="{ 'is-active': tab === 'mine' }"
            @click="switchTab('mine')"
          >
            我的日志
          </button>
          <button
            type="button"
            :class="{ 'is-active': tab === 'team' }"
            @click="switchTab('team')"
          >
            团队日志
          </button>
        </div>
        <div class="list-ops">
          <span class="list-total">
            <template v-if="tab === 'team'">
              <el-tooltip
                content="同一项目内按组内角色隔离：普通成员只看与自己角色相同的成员日志；项目经理、项目总监、部门领导、PMO / 公司领导可看全部"
                placement="top"
              >
                <span style="border-bottom: 1px dashed currentColor; cursor: help">按角色可见</span>
              </el-tooltip>
              · 仅展示已生效日志 ·
            </template>
            共 {{ total }} 条
          </span>
          <el-tooltip content="按周汇总日志，AI 生成周报 / 个人周总结" placement="top">
            <el-button size="small" :icon="FileText" @click="router.push('/weeklies')">
              周报总结
            </el-button>
          </el-tooltip>
          <template v-if="canManageWorklog">
            <span class="ops-divider" aria-hidden="true"></span>
            <el-tooltip
              content="向未提交日志的成员发送催办（仅日志管理员可见）"
              placement="top"
            >
              <el-button size="small" :icon="BellRing" @click="openReminderDialog">
                发起催办
              </el-button>
            </el-tooltip>
          </template>
          <el-tooltip content="刷新日志与概览" placement="top">
            <el-button
              circle
              size="small"
              aria-label="刷新"
              :icon="RefreshCw"
              :loading="listLoading || summaryLoading"
              @click="refreshAll"
            />
          </el-tooltip>
          <el-tooltip content="导出当前筛选结果" placement="top">
            <el-button
              circle
              size="small"
              aria-label="导出"
              :icon="Download"
              :loading="exporting"
              @click="exportLogs"
            />
          </el-tooltip>
        </div>
      </div>

      <div class="filter-row">
        <div class="date-presets" role="group" aria-label="日期快捷筛选">
          <button
            type="button"
            :class="{ 'is-active': datePreset === 'day' }"
            @click="applyPreset('day')"
          >
            当日
          </button>
          <button
            type="button"
            :class="{ 'is-active': datePreset === 'week' }"
            @click="applyPreset('week')"
          >
            本周
          </button>
          <button
            type="button"
            :class="{ 'is-active': datePreset === 'fortnight' }"
            @click="applyPreset('fortnight')"
          >
            近两周
          </button>
        </div>
        <el-date-picker
          v-if="datePreset === 'day'"
          v-model="dayDate"
          class="f-range"
          type="date"
          placeholder="选择日期"
          value-format="YYYY-MM-DD"
          @change="searchLogs"
        />
        <el-date-picker
          v-else
          v-model="filters.dateRange"
          class="f-range"
          type="daterange"
          unlink-panels
          range-separator="至"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
          value-format="YYYY-MM-DD"
          @change="onRangePicked"
        />
        <el-select v-model="filters.projectId" class="f-project" placeholder="全部项目" clearable filterable>
          <el-option
            v-for="item in options.projects"
            :key="String(item.id)"
            :label="`${item.projectName}（${item.projectCode}）`"
            :value="String(item.id)"
          />
        </el-select>
        <el-input
          v-model="filters.keyword"
          class="f-keyword"
          placeholder="搜索工作内容 / 问题 / 编号"
          clearable
          @keyup.enter="searchLogs"
        />
        <div class="filter-actions">
          <el-button type="primary" :loading="listLoading" @click="searchLogs">查询</el-button>
          <el-button @click="resetFilters">重置</el-button>
        </div>
      </div>

      <el-table v-loading="listLoading" :data="rows" size="small">
        <el-table-column label="日期" width="110">
          <template #default="{ row }">{{ row.logDate }}</template>
        </el-table-column>
        <el-table-column label="项目 / 类型" min-width="170">
          <template #default="{ row }">
            <span class="type-mark" :class="logTypeTone(row.logType)" aria-hidden="true"></span>
            <span
              v-if="isProjectType(row.logType)"
              class="project-cell"
              :title="rowProjectTitle(row)"
            >
              {{ rowProjectText(row) }}
            </span>
            <span v-else class="type-text" :class="logTypeTone(row.logType)">
              {{ logTypeLabel(row.logType) }}
            </span>
            <span v-if="row.riskFlag" class="risk-badge">风险</span>
          </template>
        </el-table-column>
        <el-table-column
          prop="content"
          label="工作内容"
          min-width="240"
          show-overflow-tooltip
          class-name="pms-mobile-hide"
        />
        <el-table-column label="工时" width="80" align="right">
          <template #default="{ row }">
            <span class="hours-cell">{{ row.totalHours }}h</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <span class="status-badge" :class="statusTone(row.status)">
              <i aria-hidden="true"></i>{{ statusMeta(row.status).label }}
            </span>
          </template>
        </el-table-column>
        <el-table-column v-if="tab === 'team'" label="提交人" width="120">
          <template #default="{ row }">{{ authorLabel(row) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="190">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDetail(row)">详情</el-button>
            <template v-if="editable(row)">
              <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
              <el-button link type="primary" @click="submitRow(row)">提交</el-button>
              <el-button link type="danger" @click="deleteRow(row)">删除</el-button>
            </template>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty
            :description="
              tab === 'mine'
                ? '最近两周还没有日志，在上方直接填写即可'
                : '当前没有可查看的团队日志'
            "
            :image-size="76"
          />
        </template>
      </el-table>

      <el-pagination
        v-model:current-page="page.pageNum"
        v-model:page-size="page.pageSize"
        :total="total"
        :page-sizes="[10, 20, 50]"
        :layout="isNarrow ? 'prev, pager, next' : 'total, sizes, prev, pager, next'"
        class="pager"
        @current-change="loadLogs"
        @size-change="searchLogs"
      />
    </div>

    <div class="pms-card insight-card">
        <div class="insight-head">
          <h3>本周工时分布</h3>
          <span>{{ weekRange }}</span>
        </div>

        <div class="insight-stats">
          <div>
            <b>{{ summary?.totalHours ?? 0 }}</b>
            <span>合计工时 (h)</span>
          </div>
          <div>
            <b>{{ summary?.avgHoursPerWorkday ?? 0 }}</b>
            <span>日均工时 (h)</span>
          </div>
          <div>
            <b>{{ summary?.filledDays ?? 0 }}/{{ summary?.requiredDays ?? 0 }}</b>
            <span>填报天数</span>
          </div>
        </div>

        <div class="project-bars">
          <div class="project-bars-head">
            <span>项目工时</span>
            <span v-if="(summary?.byProject?.length ?? 0) > 6">仅显示前 6 项</span>
          </div>
          <template v-if="summary?.byProject?.length">
            <div
              v-for="item in summary.byProject.slice(0, 6)"
              :key="`${item.projectId}-${item.projectName}`"
              class="project-bar"
            >
              <span class="pb-name">{{ item.projectName }}</span>
              <span class="pb-track">
                <span class="pb-fill" :style="{ width: projectWidth(item) }"></span>
              </span>
              <span class="pb-hours">{{ item.hours }}h</span>
            </div>
          </template>
          <div v-else class="stats-empty">本周暂无工时</div>
        </div>

        <div v-loading="heatmapLoading" class="heatmap-panel">
          <div class="heatmap-head">
            <span>近一年工作热力</span>
            <span>{{ heatmapRange }}</span>
          </div>
          <div class="heatmap-scroll">
            <div class="heatmap-body">
              <div class="heatmap-weekdays">
                <span v-for="(label, index) in ['一', '', '三', '', '五', '', '']" :key="index">
                  {{ label }}
                </span>
              </div>
              <div class="heatmap-main">
                <div
                  class="heatmap-months"
                  :style="{ gridTemplateColumns: `repeat(${heatmapWeeks.length}, minmax(0, 1fr))` }"
                >
                  <span
                    v-for="mark in heatmapMonths"
                    :key="`${mark.month}-${mark.index}`"
                    :style="{ gridColumn: mark.index + 1 }"
                  >
                    {{ mark.label }}
                  </span>
                </div>
                <div class="heatmap-grid">
                  <div v-for="(week, weekIndex) in heatmapWeeks" :key="weekIndex" class="heatmap-week">
                    <span
                      v-for="cell in week"
                      :key="cell.date"
                      class="heat-cell"
                      :class="[
                        heatLevel(cell.hours),
                        { 'is-future': cell.future, 'is-today': cell.date === localToday() }
                      ]"
                      @mouseenter="showHeatTip(cell, $event)"
                      @mouseleave="hideHeatTip"
                    ></span>
                  </div>
                </div>
              </div>
            </div>
          </div>
          <div class="heatmap-foot">
            <span>累计 {{ heatmapTotal }}h</span>
            <span class="heatmap-legend">
              少
              <i class="heat-cell is-l0"></i>
              <i class="heat-cell is-l1"></i>
              <i class="heat-cell is-l2"></i>
              <i class="heat-cell is-l3"></i>
              <i class="heat-cell is-l4"></i>
              多
            </span>
          </div>
          <div
            v-if="heatTip"
            class="heatmap-tooltip"
            :class="{ 'is-below': heatTipBelow }"
            :style="{ left: `${heatTipPos.left}px`, top: `${heatTipPos.top}px` }"
          >
            <b>{{ heatTip.date }}</b>
            <span>{{ heatTip.hours }} 小时 · {{ heatTip.count }} 条日志</span>
          </div>
        </div>
    </div>

    <el-drawer v-model="detailVisible" title="日志详情" size="min(680px, 94vw)">
      <div v-loading="detailLoading" class="detail">
        <template v-if="detail">
          <div class="detail-head">
            <div>
              <h3>
                {{
                  isProjectType(detail.worklog.logType)
                    ? detail.worklog.projectName || '非项目'
                    : logTypeLabel(detail.worklog.logType)
                }}
              </h3>
              <p class="detail-meta">
                {{ detail.worklog.logDate }} · {{ detail.worklog.worklogNo }}
                <template v-if="detail.worklog.userId">
                  · {{ detail.worklog.realName || detail.worklog.userName }}
                </template>
              </p>
            </div>
            <div class="detail-tags">
              <span
                v-if="!isProjectType(detail.worklog.logType)"
                class="type-chip"
                :class="logTypeTone(detail.worklog.logType)"
              >
                {{ logTypeLabel(detail.worklog.logType) }}
              </span>
              <span class="status-badge" :class="statusTone(detail.worklog.status)">
                <i aria-hidden="true"></i>{{ statusMeta(detail.worklog.status).label }}
              </span>
              <span v-if="detail.worklog.riskFlag" class="risk-badge">风险</span>
            </div>
          </div>

          <div class="metrics">
            <div class="metric is-date">
              <span>日期</span>
              <b>{{ detail.worklog.logDate }}</b>
            </div>
            <div class="metric is-hours">
              <span>工时</span>
              <b>{{ detail.worklog.totalHours }}h</b>
            </div>
            <div class="metric is-linked">
              <span>关联</span>
              <b>{{
                detail.worklog.taskName ||
                (detail.worklog.issueNo
                  ? issueLabel({
                      issueNo: detail.worklog.issueNo,
                      issueTitle: detail.worklog.issueTitle,
                      issueType: detail.worklog.issueType
                    })
                  : '未关联')
              }}</b>
            </div>
            <div class="metric" :class="detail.worklog.lateDays > 0 ? 'is-late' : 'is-submit'">
              <span>{{ detail.worklog.lateDays > 0 ? '补填' : '提交时间' }}</span>
              <b>
                {{
                  detail.worklog.lateDays > 0
                    ? `${detail.worklog.lateDays} 天`
                    : timeText(detail.worklog.submitTime)
                }}
              </b>
            </div>
          </div>

          <el-alert
            v-if="detail.worklog.rejectReason"
            type="error"
            :closable="false"
            show-icon
            :title="`驳回原因：${detail.worklog.rejectReason}`"
            style="margin-bottom: 4px"
          />

          <section class="detail-section">
            <h4>工作内容</h4>
            <p class="detail-text">{{ displayText(detail.worklog.content) || '—' }}</p>
          </section>
          <section class="detail-section">
            <h4>明日计划</h4>
            <p class="detail-text">{{ displayText(detail.worklog.plan) || '—' }}</p>
          </section>
          <!-- 问题与阻塞少填：没内容时整块不出现，有内容才排在明日计划下方 -->
          <section v-if="displayText(detail.worklog.problem)" class="detail-section is-problem">
            <h4>问题与阻塞</h4>
            <p class="detail-text">{{ displayText(detail.worklog.problem) }}</p>
          </section>

          <section v-if="detail.items.length" class="detail-section">
            <h4>任务 / 问题明细</h4>
            <el-table :data="detail.items" size="small">
              <el-table-column prop="projectName" label="项目" min-width="150">
                <template #default="{ row }">{{ row.projectName || '非项目' }}</template>
              </el-table-column>
              <el-table-column prop="taskName" label="任务 / 问题" min-width="150">
                <template #default="{ row }">
                  {{
                    row.taskName ||
                    (row.issueNo
                      ? issueLabel({
                          issueNo: row.issueNo,
                          issueTitle: row.issueTitle,
                          issueType: row.issueType
                        })
                      : '未关联')
                  }}
                </template>
              </el-table-column>
              <el-table-column label="工时" width="84" align="right">
                <template #default="{ row }">{{ row.hours }}h</template>
              </el-table-column>
            </el-table>
          </section>

          <section class="detail-section">
            <h4>沟通记录</h4>
            <div v-if="commentTree.length" class="comment-list">
              <div v-for="item in commentTree" :key="item.id" class="comment-thread">
                <div class="comment">
                  <span class="avatar">{{ commentInitial(item) }}</span>
                  <div class="comment-main">
                    <div class="comment-head">
                      <b>{{ commentAuthor(item) }}</b>
                      <span>{{ timeText(item.createTime) }}</span>
                    </div>
                    <p>{{ item.content }}</p>
                    <div class="comment-ops">
                      <el-button link type="primary" @click="startReply(item)">回复</el-button>
                      <el-button
                        v-if="canDeleteComment(item)"
                        link
                        type="danger"
                        @click="removeComment(item)"
                      >
                        删除
                      </el-button>
                    </div>
                  </div>
                </div>

                <div v-if="item.replies.length" class="comment-replies">
                  <div v-for="reply in item.replies" :key="reply.id" class="comment is-reply">
                    <span class="avatar">{{ commentInitial(reply) }}</span>
                    <div class="comment-main">
                      <div class="comment-head">
                        <b>{{ commentAuthor(reply) }}</b>
                        <span class="reply-to">回复 {{ reply.replyToName || commentAuthor(item) }}</span>
                        <span>{{ timeText(reply.createTime) }}</span>
                      </div>
                      <p>{{ reply.content }}</p>
                      <div class="comment-ops">
                        <el-button link type="primary" @click="startReply(reply)">回复</el-button>
                        <el-button
                          v-if="canDeleteComment(reply)"
                          link
                          type="danger"
                          @click="removeComment(reply)"
                        >
                          删除
                        </el-button>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
            <el-empty v-else description="暂无沟通记录" :image-size="64" />
            <div v-if="replyTo" class="reply-tip">
              <span>回复 {{ commentAuthor(replyTo) }}</span>
              <el-button link @click="cancelReply">取消</el-button>
            </div>
            <div class="comment-editor">
              <el-input
                ref="commentInput"
                v-model="commentText"
                type="textarea"
                :rows="2"
                maxlength="1000"
                show-word-limit
                :placeholder="commentPlaceholder"
              />
              <el-button
                type="primary"
                :loading="commentSaving"
                :disabled="!commentText.trim()"
                @click="addComment"
              >
                {{ replyTo ? '回复' : '发送' }}
              </el-button>
            </div>
          </section>
        </template>
      </div>
      <template #footer>
        <div class="drawer-footer">
          <el-button v-if="canDeleteDetail" type="danger" link @click="detail && removeRow(detail.worklog)">
            删除日志
          </el-button>
          <span class="footer-spacer"></span>
          <el-button @click="detailVisible = false">关闭</el-button>
          <el-button v-if="canEditDetail && detail" @click="openEdit(detail.worklog)">编辑</el-button>
          <el-button v-if="canSubmitDetail" type="primary" @click="runDetailAction('submit')">
            提交
          </el-button>
        </div>
      </template>
    </el-drawer>

    <el-drawer v-model="reminderVisible" title="催办提醒" size="min(520px, 94vw)">
      <div class="reminder-panel">
        <div class="reminder-toolbar">
          <div class="seg">
            <button
              type="button"
              :class="{ 'is-active': reminderOnlyOpen }"
              @click="switchReminderFilter(true)"
            >
              待处理
            </button>
            <button
              type="button"
              :class="{ 'is-active': !reminderOnlyOpen }"
              @click="switchReminderFilter(false)"
            >
              全部
            </button>
          </div>
          <span class="reminder-total">共 {{ reminderTotal }} 条</span>
        </div>

        <div v-loading="reminderLoading" class="reminder-list">
          <div
            v-for="item in reminderRows"
            :key="String(item.id)"
            class="reminder-item"
            :class="{ 'is-read': item.status === 'READ' }"
          >
            <div class="ri-head">
              <span
                class="status-badge"
                :class="item.status === 'READ' ? 'is-draft' : 'is-submitted'"
              >
                <i aria-hidden="true"></i>{{ item.status === 'READ' ? '已读' : '待处理' }}
              </span>
              <span class="ri-date">{{ item.logDate }}</span>
              <span class="ri-type">{{ item.remindType === 'AUTO' ? '系统催办' : '手动催办' }}</span>
            </div>
            <p class="ri-content">{{ item.content || '请补填工作日志' }}</p>
            <div class="ri-foot">
              <span>{{ timeText(item.createTime) }}</span>
              <el-button
                v-if="item.status === 'OPEN'"
                link
                type="primary"
                @click="markReminderRead(item)"
              >
                标记已读
              </el-button>
            </div>
          </div>
          <el-empty
            v-if="!reminderRows.length && !reminderLoading"
            description="没有催办提醒"
            :image-size="64"
          />
        </div>

        <el-pagination
          v-model:current-page="reminderPage.pageNum"
          v-model:page-size="reminderPage.pageSize"
          :total="reminderTotal"
          :layout="isNarrow ? 'prev, pager, next' : 'prev, pager, next, total'"
          class="pager"
          @current-change="loadReminderList"
        />
      </div>
      <template #footer>
        <div class="drawer-footer">
          <span class="footer-spacer"></span>
          <el-button v-if="reminderOnlyOpen && reminderTotal" @click="readAllReminders">
            全部已读
          </el-button>
          <el-button @click="reminderVisible = false">关闭</el-button>
        </div>
      </template>
    </el-drawer>

    <el-dialog
      v-model="reminderDialogVisible"
      title="发起催办"
      width="90%"
      style="max-width: 560px"
    >
      <div class="reminder-form">
        <div class="field">
          <label>日期 <em>*</em></label>
          <el-date-picker
            v-model="reminderForm.logDate"
            type="date"
            value-format="YYYY-MM-DD"
            :disabled-date="disableFutureDate"
            @change="onReminderDateChange"
          />
        </div>
        <div class="field">
          <div class="field-label">
            <label>
              催办对象 <em>*</em>
              <span v-if="!reminderTargetsLoading" class="reminder-total-tip">
                待催办 {{ reminderTargets.length }} 人
              </span>
            </label>
            <span class="field-ops">
              <el-checkbox
                v-model="reminderForm.includeReminded"
                size="small"
                @change="onReminderScopeChange"
              >
                含已催办
              </el-checkbox>
              <el-button
                link
                type="primary"
                :disabled="!reminderTargets.length"
                @click="selectAllTargets"
              >
                全选
              </el-button>
              <el-button
                link
                :disabled="!reminderForm.userIds.length"
                @click="reminderForm.userIds = []"
              >
                清空
              </el-button>
            </span>
          </div>
          <el-select
            v-model="reminderForm.userIds"
            multiple
            filterable
            collapse-tags
            collapse-tags-tooltip
            :max-collapse-tags="3"
            popper-class="reminder-target-popper"
            placeholder="选择尚未提交日志的成员"
            :loading="reminderTargetsLoading"
          >
            <el-option-group
              v-for="group in reminderGroups"
              :key="group.name"
              :label="group.name"
            >
              <el-option
                v-for="item in group.items"
                :key="String(item.id)"
                :label="`${item.realName || item.username}（${item.deptName || '未分配部门'}）`"
                :value="String(item.id)"
              >
                <span class="target-name">{{ item.realName || item.username }}</span>
                <span v-if="item.reminded" class="target-reminded">已催办</span>
              </el-option>
            </el-option-group>
          </el-select>
          <p
            v-if="!reminderTargetsLoading && !reminderTargets.length"
            class="field-tip"
          >
            该日期没有待催办人员（均已提交或已催办）
          </p>
        </div>
        <div class="field">
          <label>催办内容</label>
          <el-input
            v-model="reminderForm.content"
            type="textarea"
            :rows="3"
            maxlength="500"
            show-word-limit
            :placeholder="`默认：请补填 ${reminderForm.logDate} 的工作日志`"
          />
        </div>
      </div>
      <template #footer>
        <el-button @click="reminderDialogVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="reminderSending"
          :disabled="!reminderForm.userIds.length"
          @click="sendReminders"
        >
          发送催办
        </el-button>
      </template>
    </el-dialog>

  </div>
</template>

<style scoped>
/* ---------------- 催办提醒条 ---------------- */
/* 两行紧凑布局：标题行（条数 + 待处理）+ 说明行（说明 + 日期快捷入口），
   右侧操作与内容垂直居中，避免按钮孤零零飘在右上角 */
.reminder-strip {
  position: relative;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-bottom: 14px;
  padding: 11px 14px 11px 15px;
  border: 1px solid #f2e2c4;
  border-left: 3px solid var(--pms-warn);
  border-radius: var(--pms-radius);
  background: linear-gradient(120deg, #fff9ee 0%, #fffdf8 55%, #fff 100%);
}

.reminder-icon {
  flex: none;
  width: 32px;
  height: 32px;
  display: grid;
  place-items: center;
  border-radius: 9px;
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.reminder-main {
  flex: 1 1 300px;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.reminder-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
}

.reminder-title b {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--pms-text);
}

/* 条数单独着色放大：一眼看清还有几条没补 */
.reminder-count {
  font-size: 16px;
  font-weight: 700;
  line-height: 1;
  color: var(--pms-warn);
  font-variant-numeric: tabular-nums;
}

.reminder-tag {
  display: inline-flex;
  align-items: center;
  height: 18px;
  padding: 0 6px;
  border-radius: 5px;
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
  font-size: 11px;
  font-weight: 600;
}

/* 说明与日期快捷入口同一行：说明过长先省略，日期入口始终可见 */
.reminder-sub {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 10px;
  min-width: 0;
}

.reminder-desc {
  flex: 0 1 auto;
  min-width: 0;
  overflow: hidden;
  font-size: 12.5px;
  font-weight: 400;
  line-height: 1.5;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.reminder-dates {
  display: inline-flex;
  flex: none;
  flex-wrap: wrap;
  gap: 6px;
}

.date-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 25px;
  padding: 0 8px;
  border: 1px solid #f0dfc0;
  border-radius: 6px;
  background: #fff;
  color: #8a6413;
  font-family: inherit;
  font-size: 12px;
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease,
    color 0.16s ease;
}

.date-chip:hover {
  border-color: var(--pms-warn);
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.date-chip.is-expired {
  border-style: dashed;
  background: #fafbfe;
  color: var(--pms-text-3);
  cursor: not-allowed;
}

.date-chip.is-expired:hover {
  border-color: #f0dfc0;
  background: #fafbfe;
  color: var(--pms-text-3);
}

.date-chip.is-more {
  border-style: dashed;
  color: var(--pms-text-2);
}

.date-chip-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 15px;
  height: 15px;
  padding: 0 4px;
  border-radius: 8px;
  background: rgba(214, 138, 18, 0.14);
  font-size: 10.5px;
}

.reminder-actions {
  flex: none;
  display: flex;
  align-items: center;
  gap: 6px;
  margin-left: auto;
}

.reminder-actions :deep(.el-button > span) {
  gap: 4px;
}

.reminder-close {
  width: 26px;
  height: 26px;
  display: grid;
  place-items: center;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--pms-text-3);
  cursor: pointer;
  transition:
    background-color 0.16s ease,
    color 0.16s ease;
}

.reminder-close:hover {
  background: rgba(22, 35, 61, 0.06);
  color: var(--pms-text);
}

.reminder-enter-active,
.reminder-leave-active {
  transition:
    opacity 0.18s ease,
    transform 0.18s ease;
}

.reminder-enter-from,
.reminder-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}

.reminder-panel {
  padding: 4px 20px 20px;
}

.reminder-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.reminder-total {
  font-size: 12.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.reminder-list {
  display: grid;
  gap: 10px;
  min-height: 120px;
}

.reminder-item {
  padding: 12px;
  border: 1px solid var(--pms-line);
  border-radius: 10px;
  background: #fffdf7;
}

.reminder-item.is-read {
  background: #fafbfe;
}

.ri-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--pms-text-3);
}

.ri-date {
  font-weight: 500;
  color: var(--pms-text-2);
  font-variant-numeric: tabular-nums;
}

.ri-type {
  margin-left: auto;
}

.ri-content {
  margin: 8px 0 6px;
  font-size: 13px;
  line-height: 1.65;
  color: var(--pms-text-2);
  white-space: pre-wrap;
  word-break: break-word;
}

.ri-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11.5px;
  color: var(--pms-text-3);
}

/* ---------------- 页头与内联填写 ---------------- */
/* 左侧项目栏 + 右侧填写区：宽屏并排，窄屏自动堆叠 */
.log-layout {
  display: grid;
  /* 左侧给 320px：项目名可以放两行，@ 按钮也不会贴着滚动条 */
  grid-template-columns: 320px minmax(0, 1fr);
  /* 两栏等高：左侧项目栏与右侧表单底边对齐 */
  align-items: stretch;
  gap: 16px;
  margin-bottom: 14px;
}

.project-rail {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 0;
}

.rail-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.rail-head h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--pms-text);
}

/* 左栏与填写区标题共用品牌渐变短条，和系统其他页面标题呼应 */
.rail-head h3::before,
.editor-title h3::before {
  content: '';
  display: inline-block;
  width: 4px;
  height: 15px;
  margin-right: 8px;
  border-radius: 2px;
  background: var(--pms-brand-grad);
  vertical-align: -2px;
}

.rail-count {
  font-size: 13px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

/* 左栏搜索框：和标题一起放大，默认尺寸（32px / 14px）而不是 small */
.rail-search :deep(.el-input__wrapper) {
  padding: 1px 12px;
}

.rail-search :deep(.el-input__inner) {
  font-size: 14px;
}

.rail-search :deep(.el-input__prefix) {
  font-size: 15px;
}

/* 行尾类型标签：固定宽度保证「项目 / 会议 / Bug / 生产问题」左右对齐 */
.rail-kind {
  flex: 0 0 56px;
  box-sizing: border-box;
  align-self: center;
  padding: 1px 0;
  border-radius: 999px;
  background: #eef2f8;
  color: var(--pms-text-3);
  font-size: 10.5px;
  font-weight: 500;
  line-height: 16px;
  text-align: center;
  white-space: nowrap;
}

.rail-kind.is-PROJECT {
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.rail-kind.is-BUG {
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.rail-kind.is-PROD {
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
}

.rail-kind.is-MEETING {
  background: var(--pms-ok-weak);
  color: var(--pms-ok);
}

/* 左栏高度不再由条目数决定：卡片高度跟随右侧表单，列表内部滚动，
   这样左右两张卡片始终等高，也不会因为项目多把整行顶得很长 */
.rail-list {
  display: flex;
  flex: 1 1 0;
  flex-direction: column;
  gap: 6px;
  min-height: 140px;
  overflow-x: hidden;
  overflow-y: auto;
  padding-right: 4px;
}

.rail-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
  padding: 8px 10px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fbfcff;
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease,
    box-shadow 0.16s ease;
}

/* 单选勾选框：一条日志只对应一个对象 */
.rail-check {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 16px;
  height: 16px;
  margin-top: 1px;
  border: 1px solid #cfd8e6;
  border-radius: 4px;
  background: #fff;
  color: #fff;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease;
}

.rail-check.is-on {
  border-color: var(--pms-primary);
  background: var(--pms-primary);
}

.rail-item-main {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}


.rail-item:hover {
  border-color: var(--pms-primary);
  background: #f4f8ff;
}

.rail-item.is-active {
  border-color: var(--pms-primary);
  background: #eef4ff;
  box-shadow: inset 0 0 0 1px var(--pms-primary);
}

/* 项目名很长时折两行再省略；完整名称看行的 title 提示 */
.rail-item-name {
  display: -webkit-box;
  overflow: hidden;
  font-size: 13px;
  font-weight: 500;
  line-height: 1.45;
  color: var(--pms-text);
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  overflow-wrap: anywhere;
}

.rail-item.is-active .rail-item-name {
  color: var(--pms-primary-deep);
}

.rail-item-sub {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.rail-item-code {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  font-size: 11px;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 该对象在所选日期已写过：绿色小字标记 */
.rail-written {
  flex: none;
  font-style: normal;
  font-size: 10.5px;
  font-weight: 500;
  color: var(--pms-ok);
  white-space: nowrap;
}

.rail-empty {
  padding: 14px 10px;
  border: 1px dashed var(--pms-line);
  border-radius: 8px;
  font-size: 12.5px;
  color: var(--pms-text-3);
  text-align: center;
}

.rail-tip {
  margin: 0;
  font-size: 11.5px;
  line-height: 1.6;
  color: #b8770f;
}

/* 右栏卡片纵向撑满：表单在上，当日已填清单吃掉底部剩余空间 */
.editor-card {
  display: flex;
  flex-direction: column;
  margin-bottom: 0;
}

.editor-project {
  overflow: hidden;
  max-width: 100%;
  font-weight: 500;
  color: var(--pms-primary-deep);
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 顶部一行：日期（窄）+ 工时 + 关联对象 + 风险，四个块的标签与控件顶端对齐 */
.log-meta {
  display: flex;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 16px;
  margin-bottom: 16px;
}

.log-meta-fields {
  display: flex;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 16px;
  min-width: 0;
}

/* 控件统一 34px 高：日期、工时、关联对象、开关的顶边与底边都在同一条线上 */
.log-meta :deep(.el-input__wrapper),
.log-meta :deep(.el-select__wrapper) {
  min-height: 34px;
}

.log-meta :deep(.el-input__inner) {
  font-size: 14px;
}

/* 开关默认 32px，和输入框差 2px；统一到 34px 让轨道与左侧控件居中对齐 */
.log-meta :deep(.el-switch) {
  height: 34px;
}

.log-meta .meta-date {
  flex: none;
  width: 180px;
}

.log-meta .meta-risk {
  flex: none;
}

/* 单选模式：关联对象与工时并到日期这一行，不再单独占一块 */
.log-meta .meta-target {
  flex: 0 0 240px;
}

/* 会议等非项目日志没有明细，工时在顶部单独填 */
.log-meta .meta-hours {
  flex: none;
  width: 130px;
}



/* 关联对象下拉（选填）：任务 / Bug / 生产问题，不选时工时只记到项目 */
.task-opt {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.task-opt-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.task-opt-meta {
  flex: none;
  font-size: 12px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

/* 本周工时分布（移到底部）：左侧统计与项目工时，右侧热力图 */
.insight-card {
  display: grid;
  grid-template-columns: minmax(320px, 380px) minmax(0, 1fr);
  align-items: start;
  gap: 14px 24px;
  min-width: 0;
}

.insight-head,
.insight-stats,
.project-bars {
  grid-column: 1;
}

.insight-card .heatmap-panel {
  grid-column: 2;
  grid-row: 2 / span 2;
}

.insight-stats {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #f7f9fd;
}

.insight-stats div {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.insight-stats b {
  font-size: 15px;
  font-weight: 600;
  line-height: 1.2;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.insight-stats span {
  font-size: 11px;
  color: var(--pms-text-3);
}

.insight-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
}

.insight-head h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
}

.insight-head span {
  font-size: 12px;
  color: var(--pms-text-3);
}

.project-bars {
  display: grid;
  align-content: start;
  gap: 8px;
}

.project-bars-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.stats-empty {
  padding: 14px 12px;
  border: 1px dashed var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
  font-size: 12.5px;
  color: var(--pms-text-3);
}

.project-bar {
  display: grid;
  grid-template-columns: 92px minmax(0, 1fr) 48px;
  align-items: center;
  gap: 10px;
}

.pb-name {
  overflow: hidden;
  font-size: 12.5px;
  color: var(--pms-text-2);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pb-track {
  height: 8px;
  overflow: hidden;
  border-radius: 5px;
  background: #eef2f8;
}

.pb-fill {
  display: block;
  height: 100%;
  border-radius: 5px;
  background: var(--pms-primary);
}

.pb-hours {
  font-size: 12px;
  color: var(--pms-text-2);
  text-align: right;
  font-variant-numeric: tabular-nums;
}

/* ---------------- 右侧热力图 ---------------- */
.insight-card .heatmap-panel {
  position: relative;
  min-width: 0;
  padding: 0 0 0 22px;
  border-left: 1px solid var(--pms-line-soft);
}

.insight-card .heatmap-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
  font-size: 12px;
  color: var(--pms-text-3);
}

.insight-card .heatmap-scroll {
  padding: 6px 0 0;
  overflow: visible;
}

.insight-card .heatmap-body {
  display: grid;
  grid-template-columns: 14px minmax(0, 1fr);
  align-items: stretch;
  gap: 6px;
}

.insight-card .heatmap-main {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.insight-card .heatmap-months {
  display: grid;
  gap: 2px;
  height: 14px;
  font-size: 9.5px;
  line-height: 14px;
  color: var(--pms-text-3);
}

.insight-card .heatmap-months span {
  white-space: nowrap;
}

.insight-card .heatmap-weekdays {
  display: grid;
  grid-template-rows: repeat(7, 1fr);
  gap: 2px;
  width: 14px;
  padding-top: 18px;
  font-size: 9px;
  line-height: 1;
  color: var(--pms-text-3);
  text-align: center;
  align-items: center;
}

.insight-card .heatmap-grid {
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: minmax(0, 1fr);
  gap: 2px;
  min-width: 0;
}

.insight-card .heatmap-week {
  display: grid;
  grid-template-rows: repeat(7, auto);
  gap: 2px;
}

.insight-card .heat-cell {
  display: block;
  box-sizing: border-box;
  width: 100%;
  height: auto;
  aspect-ratio: 1 / 1;
  border-radius: 2px;
  background: #ebedf0;
  transition:
    transform 0.1s ease,
    outline-color 0.1s ease;
}

.insight-card .heat-cell.is-l1 {
  background: #c6dbff;
}

.insight-card .heat-cell.is-l2 {
  background: #8ab4ff;
}

.insight-card .heat-cell.is-l3 {
  background: #4d87ff;
}

.insight-card .heat-cell.is-l4 {
  background: #1f5fe0;
}

.insight-card .heat-cell.is-future {
  background: transparent;
  border: 1px dashed #e7ecf4;
}

.insight-card .heat-cell.is-today {
  outline: none;
  /* 用内阴影描边，避免描边外扩盖住相邻格子 */
  box-shadow: inset 0 0 0 1px var(--pms-primary-deep);
}

.insight-card .heat-cell:not(.is-future):hover {
  outline: 1px solid rgba(31, 95, 224, 0.45);
  outline-offset: 1px;
  transform: scale(1.15);
}

.insight-card .heatmap-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.insight-card .heatmap-legend {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.insight-card .heatmap-legend .heat-cell {
  flex: none;
  width: 10px;
  height: 10px;
  aspect-ratio: auto;
  border-radius: 2px;
}

.insight-card .heatmap-tooltip {
  position: absolute;
  z-index: 5;
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 6px 8px;
  border-radius: 6px;
  background: #1f2328;
  color: #fff;
  font-size: 11.5px;
  line-height: 1.45;
  white-space: nowrap;
  pointer-events: none;
  transform: translate(-50%, -100%);
  box-shadow: 0 6px 18px rgba(15, 23, 42, 0.18);
}

.insight-card .heatmap-tooltip::after {
  position: absolute;
  top: 100%;
  left: 50%;
  width: 0;
  height: 0;
  border: 4px solid transparent;
  border-top-color: #1f2328;
  content: '';
  transform: translateX(-50%);
}

.insight-card .heatmap-tooltip.is-below {
  transform: translate(-50%, 0);
}

.insight-card .heatmap-tooltip.is-below::after {
  top: auto;
  bottom: 100%;
  border-top-color: transparent;
  border-bottom-color: #1f2328;
}

.insight-card .heatmap-tooltip b {
  font-size: 12px;
  font-weight: 600;
}

.insight-card .heatmap-tooltip span {
  color: #c9d1d9;
}

.editor-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}

.editor-head-ops {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

/* 问题与阻塞：默认收起的折叠入口 */
.problem-toggle {
  display: inline-flex;
  align-items: center;
  align-self: flex-start;
  gap: 6px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--pms-text-2);
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
}

.problem-toggle:hover {
  color: var(--pms-primary-deep);
}

.problem-sign {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 14px;
  height: 14px;
  border: 1px solid var(--pms-line);
  border-radius: 4px;
  background: #fff;
  font-size: 11px;
  line-height: 1;
}

.problem-note {
  font-size: 11.5px;
  font-weight: 400;
  color: var(--pms-text-3);
}

.editor-title {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 10px;
  min-width: 0;
}

.editor-title h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}

.editor-title span {
  font-size: 13px;
  color: var(--pms-text-3);
}

/* 提交区：吸在内容区底部常驻，表单再长也不用滚到底才找得到「提交」；
   左右通栏（抵消卡片内边距），滚到卡片末尾时自然落回底部 */
.editor-foot {
  position: sticky;
  bottom: 0;
  z-index: 3;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin: 14px -20px 0;
  padding: 12px 20px 4px;
  border-top: 1px solid var(--pms-line-soft);
  background: var(--pms-surface);
}

/* 当日已填清单：撑满卡片底部，超出时列表内部滚动，不会把卡片越撑越高 */
.editor-day {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  gap: 6px;
  min-height: 72px;
  max-height: 280px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed var(--pms-line);
}

.editor-day-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--pms-text-2);
}

.editor-day-count {
  font-size: 11px;
  font-weight: 400;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

/* 清单双列排布：同样高度能多放一倍条目，视觉也更整齐 */
.editor-day-list {
  display: grid;
  flex: 1 1 auto;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  align-content: start;
  gap: 6px;
  min-height: 0;
  overflow-y: auto;
}

.editor-day-item {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 5px 8px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: #fafbfe;
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease;
}

.editor-day-item:hover {
  border-color: var(--pms-primary);
  background: #f4f8ff;
}

.editor-day-name {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  font-size: 12px;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.editor-day-hours {
  flex: none;
  font-size: 11.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.editor-day-empty {
  margin: 0;
  padding: 6px 2px;
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.editor-day-count b {
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: var(--pms-text-2);
}

.editor-day-count b.over {
  color: #c47f17;
}

/* ---------------- 列表 ---------------- */
.list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}

.seg {
  display: inline-flex;
  gap: 2px;
  padding: 3px;
  border: 1px solid #e3e9f4;
  border-radius: 10px;
  background: #eef2f8;
}

.seg button {
  height: 30px;
  padding: 0 16px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--pms-text-2);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition:
    background-color 0.16s ease,
    color 0.16s ease;
}

.seg button:hover {
  color: var(--pms-text);
}

.seg button.is-active {
  background: var(--pms-surface);
  color: var(--pms-primary-deep);
  box-shadow: 0 1px 2px rgba(16, 35, 70, 0.08);
}

.list-ops {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-left: auto;
}

/* 管理动作（发起催办）与个人动作之间的细分隔线 */
.ops-divider {
  width: 1px;
  height: 16px;
  margin: 0 2px;
  background: var(--pms-line);
}

.list-total {
  margin-right: 2px;
  font-size: 12.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.filter-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
}

/* 日期快捷：独立胶囊，不用页签那套方框，避免和「我的日志 / 团队日志」撞脸 */
.date-presets {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 6px;
}

.date-presets button {
  height: 28px;
  padding: 0 12px;
  border: 1px solid var(--pms-line);
  border-radius: 999px;
  background: #fff;
  color: var(--pms-text-2);
  font-size: 12.5px;
  font-weight: 500;
  line-height: 1;
  cursor: pointer;
  transition:
    color 0.16s ease,
    border-color 0.16s ease,
    background-color 0.16s ease;
}

.date-presets button:hover {
  border-color: var(--pms-primary);
  color: var(--pms-primary-deep);
}

.date-presets button.is-active {
  border-color: var(--pms-primary);
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
  font-weight: 600;
}

/* Element Plus 组件根节点不带 scoped 属性，尺寸规则需用 :deep 命中 */
.filter-row :deep(.f-range) {
  flex: 0 0 260px;
}

.filter-row :deep(.f-project) {
  flex: 0 0 200px;
}

.filter-row :deep(.f-keyword) {
  flex: 1 1 220px;
  min-width: 180px;
}

.filter-row :deep(.el-date-editor),
.filter-row :deep(.el-select),
.filter-row :deep(.el-input) {
  width: 100%;
}

.filter-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
  white-space: nowrap;
}

.project-cell {
  display: inline-block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: bottom;
}

/* 工时：直接右对齐显示纯数字，不再套浅底胶囊，避免和表头错位、看着像输入框 */
.hours-cell {
  color: var(--pms-text);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

/* ---------------- 类型 / 状态色标 ----------------
   色彩只用来区分「日志类型」和「流转状态」两类信息：
   类型用小圆点 + 彩色文字，状态用柔和底色的胶囊；正文保持中性色。 */
.type-mark {
  display: inline-block;
  width: 6px;
  height: 6px;
  margin-right: 6px;
  border-radius: 50%;
  vertical-align: 1px;
  background: var(--pms-text-3);
}

.type-mark.is-project,
.type-chip.is-project::before {
  background: var(--pms-primary);
}

.type-mark.is-personal,
.type-chip.is-personal::before {
  background: var(--pms-purple);
}

.type-mark.is-meeting,
.type-chip.is-meeting::before {
  background: var(--pms-teal);
}

.type-text {
  font-weight: 500;
}

.type-text.is-project {
  color: var(--pms-primary-deep);
}

.type-text.is-personal {
  color: var(--pms-purple-text);
}

.type-text.is-meeting {
  color: var(--pms-ok);
}

.type-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 22px;
  padding: 0 8px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: #f4f7fc;
  color: var(--pms-text-2);
  font-size: 11.5px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}

.type-chip::before {
  content: '';
  flex: none;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--pms-text-3);
}

.type-chip.is-project {
  border-color: var(--pms-brand-line);
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.type-chip.is-personal {
  border-color: var(--pms-purple-line);
  background: var(--pms-purple-weak);
  color: var(--pms-purple-text);
}

.type-chip.is-meeting {
  border-color: var(--pms-teal-line);
  background: var(--pms-ok-weak);
  color: var(--pms-ok);
}

.type-chip.is-none {
  border-color: var(--pms-line);
  background: #f3f5f9;
  color: var(--pms-text-3);
}

.status-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 22px;
  padding: 0 8px;
  border: 1px solid transparent;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}

.status-badge i {
  flex: none;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: currentColor;
  opacity: 0.85;
}

.status-badge.is-draft {
  border-color: #e4e9f1;
  background: #f3f5f9;
  color: #5b6b80;
}

.status-badge.is-submitted {
  border-color: var(--pms-warn-line);
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.status-badge.is-pending {
  border-color: var(--pms-purple-line);
  background: var(--pms-purple-weak);
  color: var(--pms-purple-text);
}

.status-badge.is-confirmed {
  border-color: var(--pms-teal-line);
  background: var(--pms-ok-weak);
  color: var(--pms-ok);
}

.status-badge.is-rejected {
  border-color: var(--pms-danger-line);
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
}

.risk-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 20px;
  margin-left: 6px;
  padding: 0 7px;
  border: 1px solid var(--pms-danger-line);
  border-radius: 6px;
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
  font-size: 11px;
  font-weight: 500;
  line-height: 1;
  vertical-align: 1px;
}

.risk-badge::before {
  content: '';
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: currentColor;
}

/* 当日工时超预警：与风险徽章同尺寸，换成琥珀色 */
.over-badge {
  display: inline-flex;
  align-items: center;
  height: 20px;
  margin-left: 6px;
  padding: 0 7px;
  border: 1px solid var(--pms-warn-line);
  border-radius: 6px;
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
  font-size: 11px;
  font-weight: 500;
  line-height: 1;
  vertical-align: 1px;
}

.pager {
  flex-wrap: wrap;
  row-gap: 8px;
  margin-top: 14px;
  justify-content: flex-end;
}

/* ---------------- 填写表单 ---------------- */
.form-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 14px 16px;
}

.field {
  display: flex;
  flex-direction: column;
  grid-column: span 2;
  gap: 8px;
  min-width: 0;
}

.field > label,
.field-label > label {
  font-size: 13.5px;
  font-weight: 500;
  color: var(--pms-text-2);
}

.field-label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.reminder-total-tip {
  margin-left: 6px;
  font-size: 11.5px;
  font-weight: 400;
  color: var(--pms-text-3);
}

/* 二次催办时标记该成员当天已催过 */
.target-reminded {
  margin-left: 6px;
  padding: 0 5px;
  border-radius: 4px;
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
  font-size: 11px;
  font-weight: 500;
}

.field-ops {
  display: flex;
  align-items: center;
  gap: 4px;
}

.field-tip {
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  color: #b8770f;
}

.reminder-form {
  display: grid;
  gap: 16px;
}

.field em {
  margin-left: 2px;
  font-style: normal;
  color: var(--el-color-danger);
}

.field.span-full {
  grid-column: 1 / -1;
}

.field.span-3 {
  grid-column: span 3;
}



.field :deep(.el-date-editor),
.field :deep(.el-select),
.field :deep(.el-input-number) {
  width: 100%;
}

.drawer-footer {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  width: 100%;
}

.footer-spacer {
  flex: 1;
}

/* ---------------- 详情抽屉 ---------------- */
.detail {
  padding: 4px 20px 24px;
}

.detail-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.detail-head h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}

.detail-meta {
  margin: 5px 0 0;
  font-size: 12px;
  color: var(--pms-text-3);
}

.detail-tags {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: none;
}

.metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin: 16px 0 14px;
}

.metric {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 10px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
  min-width: 0;
}

/* 详情四格：各给一层很浅的底色，扫读时能快速定位信息类型 */
.metric.is-date {
  border-color: var(--pms-brand-line);
  background: #f5f9ff;
}

.metric.is-hours {
  border-color: var(--pms-teal-line);
  background: #f4fcf8;
}

.metric.is-linked {
  border-color: var(--pms-purple-line);
  background: #f8f5ff;
}

.metric.is-submit {
  border-color: var(--pms-line);
  background: var(--pms-bg-soft);
}

.metric.is-late {
  border-color: var(--pms-warn-line);
  background: #fff8ec;
}

.metric.is-late span {
  color: var(--pms-warn);
}

.metric span {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.metric b {
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.detail-section {
  margin-top: 14px;
}

.detail-section h4 {
  margin: 0 0 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
}

/* 问题与阻塞：淡琥珀底 + 左侧细条，提示这是需要额外关注的一段内容 */
.detail-section.is-problem {
  padding: 10px 12px;
  border: 1px solid var(--pms-warn-line);
  border-left: 3px solid var(--pms-orange);
  border-radius: 8px;
  background: #fff9f0;
}

.detail-section.is-problem h4 {
  color: var(--pms-warn);
}

.detail-section.is-problem .detail-text {
  border-color: var(--pms-warn-line);
  background: #fffdf8;
}

.detail-text {
  margin: 0;
  max-height: 280px;
  padding: 10px 12px;
  overflow-y: auto;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
  font-size: 13px;
  line-height: 1.7;
  color: var(--pms-text-2);
  white-space: pre-wrap;
  word-break: break-word;
}

.comment-list {
  display: grid;
  gap: 12px;
}

.comment-thread {
  display: grid;
  gap: 10px;
}

.comment-replies {
  display: grid;
  gap: 10px;
  margin-left: 38px;
  padding-left: 12px;
  border-left: 2px solid var(--pms-line-soft);
}

.comment {
  display: flex;
  gap: 10px;
}

.comment.is-reply .avatar {
  width: 24px;
  height: 24px;
  font-size: 11px;
}

.comment-ops {
  margin-top: 4px;
}

.reply-to {
  color: var(--pms-primary-deep);
}

.reply-tip {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
  font-size: 12px;
  color: var(--pms-text-3);
}

.comment .avatar {
  flex: none;
  width: 28px;
  height: 28px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
  font-size: 12px;
  font-weight: 600;
}

.comment-main {
  min-width: 0;
}

.comment-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.comment-head b {
  font-size: 12.5px;
  color: var(--pms-text);
}

.comment-head span {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.comment-main p {
  margin: 3px 0 0;
  font-size: 13px;
  line-height: 1.65;
  color: var(--pms-text-2);
  white-space: pre-wrap;
  word-break: break-word;
}

.comment-editor {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  margin-top: 12px;
}

.comment-editor :deep(.el-textarea) {
  flex: 1;
}

@media (max-width: 1080px) {
  .log-layout {
    grid-template-columns: minmax(0, 1fr);
  }

  /* 单列布局下卡片按内容撑高，清单限制高度避免越写越长 */
  .editor-day-list {
    max-height: 160px;
  }

  .rail-list {
    max-height: 220px;
  }

  .insight-card {
    grid-template-columns: minmax(0, 1fr);
  }

  .insight-card .heatmap-panel {
    grid-column: 1;
    grid-row: auto;
    padding: 14px 0 0;
    border-top: 1px solid var(--pms-line-soft);
    border-left: 0;
  }
}

@media (max-width: 768px) {
  .editor-head {
    align-items: flex-start;
  }

  .editor-head .seg {
    width: 100%;
  }

  .editor-head .seg button {
    flex: 1;
  }

  .editor-foot > .el-button,
  .editor-foot > .el-button + .el-button {
    flex: 1;
    margin-left: 0;
  }

  .editor-foot .day-text {
    width: 100%;
  }

  .list-head .seg {
    width: 100%;
  }

  .list-head .seg button {
    flex: 1;
    padding: 0 10px;
  }

  .list-ops {
    width: 100%;
    margin-left: 0;
    justify-content: space-between;
  }

  .reminder-strip {
    gap: 10px;
    padding: 11px 12px;
  }

  .reminder-main {
    flex: 1 1 calc(100% - 42px);
  }

  .reminder-desc {
    white-space: normal;
  }

  .reminder-actions {
    width: 100%;
    margin-left: 0;
    padding-left: 42px;
    justify-content: flex-start;
    flex-wrap: wrap;
  }

  .reminder-panel {
    padding: 4px 14px 16px;
  }

  .filter-row > * {
    flex: 1 1 100%;
    min-width: 0;
  }

  .filter-row :deep(.f-range),
  .filter-row :deep(.f-project),
  .filter-row :deep(.f-keyword) {
    flex: 1 1 100%;
    min-width: 0;
  }

  .filter-actions {
    width: 100%;
    margin-left: 0;
    justify-content: flex-end;
  }

  .form-grid {
    grid-template-columns: 1fr;
  }

  .field,
  .field.span-full,
  .field.span-3 {
    grid-column: auto;
  }

  .metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .detail {
    padding: 4px 14px 20px;
  }

  .pager {
    justify-content: center;
  }
}
</style>

<style>
/* 催办对象下拉（挂载在 body 下，不能写在 scoped 里）：
   部门分组标题做弱化处理并加浅底，人员项缩进，避免和姓名看起来一样 */
.reminder-target-popper .el-select-group__title {
  height: 28px;
  padding: 0 12px;
  background: var(--pms-bg-soft);
  color: var(--pms-text-3);
  font-size: 11.5px;
  font-weight: 500;
  line-height: 28px;
  letter-spacing: 0.02em;
}

.reminder-target-popper .el-select-group .el-select-dropdown__item {
  padding-left: 22px;
}
</style>
