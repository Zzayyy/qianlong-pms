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
  ArrowUpDown,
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
  listProjects,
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
  userOptions,
  type UserOption,
  type WorklogDayTarget,
  type WorklogIssue,
  type WorklogMyIssue
} from '@/api'
import WorklogDetailBody from '@/components/WorklogDetailBody.vue'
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
type TabKey = 'mine' | 'team' | 'meeting'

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
  MEETING_EXTERNAL: 'is-meeting',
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
  void nextTick(() => {
    measureRailOverflow()
    measureSelectedTitle()
  })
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
  // 本周工时分布只统计本人填报，无填报权限的只读账号（如公司领导）不请求也不展示
  if (!canCreate.value) return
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
  // 近一年工作热力只统计本人填报，无填报权限的只读账号不请求也不展示
  if (!canCreate.value) return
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
// 无填报权限的只读账号（如公司领导）自己不写日志，默认落在能看到全部成员的「团队日志」
const tab = ref<TabKey>(canCreate.value ? 'mine' : 'team')
const rows = ref<WorklogRow[]>([])
const total = ref(0)
const listLoading = ref(false)
const exporting = ref(false)
const page = reactive({ pageNum: 1, pageSize: 20 })

/** 本周（周一至今天）。 */
const thisWeekRange = () => {
  const end = new Date()
  const start = new Date()
  // 周一为一周起点
  start.setDate(end.getDate() - ((end.getDay() + 6) % 7))
  return [isoOf(start), isoOf(end)]
}

/** 本月（1 号至今天）。 */
const monthRange = () => {
  const end = new Date()
  const start = new Date(end.getFullYear(), end.getMonth(), 1)
  return [isoOf(start), isoOf(end)]
}

const filters = reactive({
  dateRange: thisWeekRange(),
  projectId: '',
  keyword: ''
})

/** 团队日志的提交人筛选（仅团队日志生效）；画像「查看全部」带入与手动选择共用此条件。 */
const authorId = ref('')
const authorName = ref('')
const authorOptions = ref<UserOption[]>([])
const authorOptionsLoading = ref(false)

const loadAuthorOptions = async () => {
  authorOptionsLoading.value = true
  try {
    const rows = await userOptions()
    authorOptions.value = (Array.isArray(rows) ? rows : [])
      .slice()
      .sort((a, b) =>
        String(a.realName || a.username || '').localeCompare(
          String(b.realName || b.username || ''),
          'zh-CN'
        )
      )
  } catch {
    authorOptions.value = []
  } finally {
    authorOptionsLoading.value = false
  }
}

/** 提交人下拉项：画像带入的提交人若不在人员选项里，补一条兜底避免显示成裸 ID。 */
const authorSelectOptions = computed(() => {
  const list = authorOptions.value.map((item) => ({
    id: String(item.id),
    label: item.realName || item.username || `用户 ${item.id}`
  }))
  if (authorId.value && !list.some((item) => item.id === String(authorId.value))) {
    list.unshift({
      id: String(authorId.value),
      label: authorName.value || `用户 ${authorId.value}`
    })
  }
  return list
})

const onAuthorChange = (value: string) => {
  const raw = String(value || '')
  authorName.value = raw
    ? authorSelectOptions.value.find((item) => item.id === raw)?.label || ''
    : ''
  searchLogs()
}

/** 日期快捷筛选：今日 / 本周（默认） / 本月，手动改日期即视为自定义。 */
type DatePreset = 'day' | 'week' | 'month'
const datePreset = ref<DatePreset | ''>('week')

/** 列表/导出的日期区间：快捷筛选与手选共用同一个区间。 */
const listDates = (): (string | undefined)[] => {
  const range = filters.dateRange || []
  return [range[0], range[1]]
}

/** 快捷日期：写入区间后立即查询；再次点击当前快捷项则取消日期筛选（看全部日期）。 */
const applyPreset = (preset: DatePreset) => {
  if (datePreset.value === preset) {
    datePreset.value = ''
    filters.dateRange = []
    searchLogs()
    return
  }
  datePreset.value = preset
  if (preset === 'day') {
    const today = localToday()
    filters.dateRange = [today, today]
  } else if (preset === 'week') {
    filters.dateRange = thisWeekRange()
  } else {
    filters.dateRange = monthRange()
  }
  searchLogs()
}

/** 手选区间日期：取消快捷高亮。 */
const onRangePicked = () => {
  datePreset.value = ''
  searchLogs()
}

/** 会议日志四类（含历史类型）合并查询；列表只回已生效状态。 */
const MEETING_LOG_TYPES = 'MEETING,MEETING_COMPANY,MEETING_DEPT,MEETING_EXTERNAL,MEETING_PROJECT'
const EFFECTIVE_STATUS = 'SUBMITTED,PENDING_APPROVE,CONFIRMED'

let logsSeq = 0
const loadLogs = async () => {
  const seq = ++logsSeq
  listLoading.value = true
  try {
    const [dateFrom, dateTo] = listDates()
    const params: Record<string, unknown> = {
      scope: tab.value === 'mine' ? 'mine' : 'visible',
      pageNum: page.pageNum,
      pageSize: page.pageSize,
      keyword: filters.keyword.trim() || undefined,
      dateFrom,
      dateTo
    }
    if (tab.value === 'meeting') {
      // 会议不绑项目：不带项目筛选，类型合并四类，仅看已生效
      params.status = EFFECTIVE_STATUS
      params.logType = MEETING_LOG_TYPES
    } else {
      params.projectId = filters.projectId || undefined
    }
    if (tab.value === 'team') {
      // 团队日志只看已生效的日志，草稿仍仅作者可见
      params.status = EFFECTIVE_STATUS
      if (authorId.value) {
        params.userId = authorId.value
      } else {
        params.excludeUserId = currentUserId.value || undefined
      }
    }
    const data = await listWorklogs(params)
    if (seq !== logsSeq) return
    rows.value = (data.list || []) as unknown as WorklogRow[]
    total.value = Number(data.total || 0)
    markLoaded()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    if (seq === logsSeq) listLoading.value = false
  }
}

const searchLogs = () => {
  page.pageNum = 1
  loadLogs()
}

/** 列表空状态：会议与团队日志的口径不同，提示分开写。 */
const emptyText = computed(() => {
  if (tab.value === 'mine') {
    return canCreate.value
      ? '当前范围内还没有日志，在上方直接填写即可'
      : '当前范围内还没有日志'
  }
  if (tab.value === 'meeting') return '当前范围内没有会议日志，可放宽日期范围查看'
  if (authorId.value) return '该提交人在当前范围内没有团队日志'
  return canCreate.value ? '当前没有可查看的团队日志' : '当前范围内没有可查看的日志'
})

const resetFilters = () => {
  const isMeeting = tab.value === 'meeting'
  filters.projectId = ''
  filters.keyword = ''
  if (tab.value === 'team') {
    authorId.value = ''
    authorName.value = ''
  }
  datePreset.value = isMeeting ? 'month' : 'week'
  filters.dateRange = isMeeting ? monthRange() : thisWeekRange()
  searchLogs()
}

/** 进入会议页签前的筛选：离开时恢复，避免把「我的 / 团队」的默认本周和项目筛选改掉。 */
let filtersBeforeMeeting: {
  preset: DatePreset | ''
  range: string[]
  projectId: string
} | null = null

/** 会议页签默认本月，并清掉不适用于会议的项目筛选。 */
const applyMeetingRange = () => {
  filtersBeforeMeeting = {
    preset: datePreset.value,
    range: [...filters.dateRange],
    projectId: filters.projectId
  }
  datePreset.value = 'month'
  filters.dateRange = monthRange()
  filters.projectId = ''
}

/** 仅切换页签及对应筛选状态，不触发列表加载（由调用方决定何时加载）。 */
const prepareTab = (key: TabKey): boolean => {
  if (tab.value === key) return false
  if (tab.value === 'meeting' && filtersBeforeMeeting) {
    datePreset.value = filtersBeforeMeeting.preset
    filters.dateRange = filtersBeforeMeeting.range
    filters.projectId = filtersBeforeMeeting.projectId
    filtersBeforeMeeting = null
  }
  tab.value = key
  if (key === 'meeting') applyMeetingRange()
  return true
}

const switchTab = (key: TabKey) => {
  if (!prepareTab(key)) return
  page.pageNum = 1
  loadLogs()
}

const isMine = (row: any) => String(row.userId) === currentUserId.value
/** 当天提交的已确认日志也允许本人修正；更早的已确认日志仍需 PM 撤销确认。 */
const canEditConfirmed = (row: any) => {
  if (String(row.status) !== 'CONFIRMED') return false
  const today = localToday()
  return (
    String(row.logDate || '').slice(0, 10) === today ||
    String(row.submitTime || '').slice(0, 10) === today
  )
}
const canEditOwn = (row: any) =>
  isMine(row) &&
  (['DRAFT', 'REJECTED', 'SUBMITTED', 'PENDING_APPROVE'].includes(String(row.status)) ||
    canEditConfirmed(row))
const canModifyRow = (row: any) => tab.value !== 'team' && canEditOwn(row)
/** 已提交的日志不再显示「提交/删除」，重新编辑并提交即可覆盖。 */
const canSubmitRow = (row: any) =>
  isMine(row) && tab.value !== 'team' && ['DRAFT', 'REJECTED'].includes(String(row.status))
const canDeleteRow = canSubmitRow

const authorLabel = (row: any) =>
  row.realName || row.userName || (String(row.userId) === currentUserId.value ? '我' : `用户 ${row.userId}`)

/** 一条日志可能覆盖多个项目：列表按明细拼名称，悬浮看各项目工时。 */
const rowProjectList = (row: any) => (row.projects?.length ? row.projects : [])
const rowProjectText = (row: any) => {
  const list = rowProjectList(row)
  const base = !list.length
    ? row.projectName || '非项目'
    : list.map((item: any) => item.projectName || '未知项目').join('、')
  // 关联 Bug / 生产问题的日志带上问题编号，避免列表里只看到项目名找不到对应问题
  if (row.issueId && row.issueNo) return `${base} · ${row.issueNo}`
  return base
}
const rowProjectTitle = (row: any) => {
  const list = rowProjectList(row)
  const base = !list.length
    ? row.projectName || ''
    : list
        .map((item: any) => `${item.projectName || '未知项目'} ${Number(item.hours || 0)}h`)
        .join('，')
  if (row.issueId) {
    const issue = [row.issueNo, row.issueTitle].filter(Boolean).join(' ')
    if (issue) return base ? `${base} · ${issue}` : issue
  }
  return base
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

/** 只读账号没有填报范围，团队/全员日志的项目筛选改取当前账号可见的项目列表。 */
const loadFilterProjects = async () => {
  try {
    const data = await listProjects({ pageNum: 1, pageSize: 200 })
    const list = (data.list || []) as unknown as Record<string, unknown>[]
    options.value = {
      ...options.value,
      projects: list.map((item) => ({
        id: String(item.id || ''),
        projectCode: String(item.projectCode || ''),
        projectName: String(item.projectName || ''),
        status: String(item.status || '')
      }))
    }
  } catch {
    /* 选项加载失败保留空列表，不影响日志查看 */
  }
}

const loadOptions = async () => {
  // 填报选项接口只对 worklog:create 开放；公司领导等只读账号不请求，避免进来就报 403
  if (!canCreate.value) {
    await loadFilterProjects()
    return
  }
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

/** 右侧已有 Bug / 生产问题标签：展示名去掉编号类型前缀与标题里重复的【生产问题】等前缀。 */
const cleanIssueTitle = (value: string | undefined) =>
  String(value || '')
    .replace(/^\s*(?:【\s*(?:生产问题|bug|缺陷)\s*】\s*)+/i, '')
    .trim()
const shortIssueNo = (value: string | undefined) =>
  String(value || '')
    .replace(/^\s*(?:BUG|PRD)-/i, '')
    .trim()
const issueDisplayName = (issueNo: string | undefined, title: string | undefined) =>
  [shortIssueNo(issueNo), cleanIssueTitle(title)].filter(Boolean).join(' ')

/** 混排列表：会议固定在第一条，其后依次是项目、Bug、生产问题。 */
const railRows = computed<RailRow[]>(() => {
  const keyword = railKeyword.value.trim().toLowerCase()
  const match = (...values: (string | undefined)[]) =>
    !keyword || values.join(' ').toLowerCase().includes(keyword)
  const rows: RailRow[] = []
  if (match('会议', 'meeting')) {
    rows.push({ key: 'MEETING', kind: 'MEETING', title: '会议', sub: '部门 / 公司 / 对外会议' })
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
          title: issueDisplayName(item.issueNo, item.title) || item.issueNo,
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

/* 左栏对象名与已选对象标题：仅文本被截断时才启用 el-tooltip，短文本不重复提示 */
const railListRef = ref<HTMLElement>()
const railTitleOverflow = ref<Record<string, boolean>>({})
const measureRailOverflow = () => {
  const root = railListRef.value
  const next: Record<string, boolean> = {}
  root?.querySelectorAll<HTMLElement>('.rail-item').forEach((item) => {
    const key = item.dataset.railKey || ''
    const name = item.querySelector<HTMLElement>('.rail-item-name')
    if (key && name) {
      next[key] =
        name.scrollHeight > name.clientHeight + 1 || name.scrollWidth > name.clientWidth + 1
    }
  })
  railTitleOverflow.value = next
}
const selectedTitleRef = ref<HTMLElement>()
const selectedTitleOverflow = ref(false)
const measureSelectedTitle = () => {
  const el = selectedTitleRef.value
  selectedTitleOverflow.value = Boolean(el && el.scrollWidth > el.clientWidth + 1)
}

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
    return issue ? issueDisplayName(issue.issueNo, issue.title) : '关联问题'
  }
  return projectOf(item.projectId)?.projectName || '未知项目'
})

const pickedCount = computed(() => (selectedKey.value ? 1 : 0))

/* ------------------------------ 已写清单（按所选日期） ------------------------------ */
const dayTargets = ref<WorklogDayTarget[]>([])

const loadDayTargets = async () => {
  if (!canCreate.value || !form.logDate) {
    dayTargets.value = []
    return
  }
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
    (item) =>
      // 项目和问题是两个对象：关联问题的日志只算到问题行，不再让项目行重复显示「已写」
      String(item.issueId || '0') === '0' &&
      String(item.projectId || '0') !== '0' &&
      String(item.projectId) === projectId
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

/** 某对象最近一次填写的日期（按本人最近日志匹配对象，会议不参与排序）。 */
const railRecentDate = (row: RailRow) => {
  if (row.kind === 'MEETING') return ''
  const logs = sortedMyLogs.value
  if (row.issue) {
    const issueId = String(row.issue.id)
    const hit = logs.find(
      (log) => String(log.issueId || '0') !== '0' && String(log.issueId) === issueId
    )
    return hit ? String(hit.logDate || '') : ''
  }
  const projectId = String(row.project?.id || '')
  if (!projectId) return ''
  const hit = logs.find((log) => {
    if (String(log.issueId || '0') !== '0') return false
    if (String(log.logType || 'PROJECT').toUpperCase() !== 'PROJECT') return false
    const ids = [
      String(log.projectId || ''),
      ...((log.projects || []) as any[]).map((entry) => String(entry.projectId || ''))
    ]
    return ids.includes(projectId)
  })
  return hit ? String(hit.logDate || '') : ''
}

/** 左栏排序方式：默认「最近填写优先」，可一键切回原分类顺序（本地记忆选择）。 */
const RAIL_SORT_KEY = 'pms:worklog:rail-sort'
const readRailSort = (): 'recent' | 'default' => {
  try {
    return localStorage.getItem(RAIL_SORT_KEY) === 'default' ? 'default' : 'recent'
  } catch {
    return 'recent'
  }
}
const railSortMode = ref<'recent' | 'default'>(readRailSort())
const toggleRailSort = () => {
  railSortMode.value = railSortMode.value === 'recent' ? 'default' : 'recent'
  try {
    localStorage.setItem(RAIL_SORT_KEY, railSortMode.value)
  } catch {
    /* 本地存储不可用时仅本次会话生效 */
  }
}

/**
 * 左栏排序：会议固定顶部；其余对象中，
 * 1）最近填写过且当前日期还没写的置顶（最近填的靠前）；
 * 2）当前日期已写的紧随其后；
 * 3）其余保持原分类顺序，项目多时常用对象不用翻。
 */
const orderedRailRows = computed<RailRow[]>(() => {
  const base = railRows.value
  if (railSortMode.value === 'default') return base
  const head = base.filter((row) => row.kind === 'MEETING')
  const rest = base.filter((row) => row.kind !== 'MEETING')
  const ranked = rest.map((row, index) => {
    const recent = railRecentDate(row)
    const written = targetsOfRow(row).length > 0
    return {
      row,
      index,
      recent,
      rank: !written && recent ? 0 : written ? 1 : 2
    }
  })
  ranked.sort((a, b) => {
    if (a.rank !== b.rank) return a.rank - b.rank
    if (a.recent !== b.recent) return String(b.recent).localeCompare(String(a.recent))
    return a.index - b.index
  })
  return [...head, ...ranked.map((item) => item.row)]
})

/** 是否因「最近填写过且当前日期未写」被置顶，用于行内「最近」标记。 */
const isRailRecentRow = (row: RailRow) =>
  railSortMode.value === 'recent' &&
  row.kind !== 'MEETING' &&
  Boolean(railRecentDate(row)) &&
  targetsOfRow(row).length === 0

/** 当日已填清单：类型 + 对象名 + 工时，点条目打开日志详情。 */
const dayRows = computed(() =>
  dayTargets.value.map((item) => {
    const isMeeting = !isProjectType(item.logType)
    const isIssue = String(item.issueId || '0') !== '0'
    return {
      id: String(item.worklogId),
      status: item.status,
      logDate: form.logDate,
      submitTime: item.submitTime || '',
      target: isMeeting
        ? logTypeLabel(item.logType)
        : isIssue
          ? issueDisplayName(item.issueNo, item.issueTitle) || '问题'
          : item.projectName || '未知项目',
      kind: isMeeting ? logTypeLabel(item.logType) : isIssue ? (item.issueType === 'PROD' ? '生产问题' : 'Bug') : '项目',
      kindClass: isMeeting ? 'MEETING' : isIssue ? (item.issueType === 'PROD' ? 'PROD' : 'BUG') : 'PROJECT',
      hours: Number(item.hours || 0),
      content: item.content
    }
  })
)

const openDayLog = (row: any) => {
  // 可改的直接把原内容载入编辑区；已确认/他人日志仍走详情
  if (canEditOwn(row)) void openEdit(row)
  else void openDetail({ id: row.id })
}

/** 新增时工时默认 0，由填写人按实际投入录入，不再预填一整天。 */
const defaultHours = () => (formMode.value === 'create' ? 0 : undefined)

/** 打开「风险」就展开「问题与阻塞」：项目风险台账的正文取自这里。 */
const onRiskToggle = (value: string | number | boolean) => {
  if (value) problemOpen.value = true
}

/* 问题下钻：只为编辑历史日志时按项目补齐问题名（对象本身在左栏选） */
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
}

/** 选中会议：不绑项目、不填明细，只手工填工时与内容。 */
const selectMeeting = () => {
  if (selectedKey.value === 'MEETING') {
    clearSelection()
    return
  }
  form.logType = 'MEETING_DEPT'
  form.items.splice(0, form.items.length)
  // 会议不写明日计划，切过去时清掉之前项目日志的残留
  form.plan = ''
}

/** 日期列时刻：同一天提交时补上 HH:mm 分辨先后；补填日志提交日不同，完整时间放悬浮提示。 */
const logClock = (row: any) => {
  const raw = String(row.submitAt || '').trim()
  if (!raw) return ''
  const [day, clock = ''] = raw.split(' ')
  if (!clock || day !== String(row.logDate || '')) return ''
  return clock.slice(0, 5)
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
  MEETING: '部门会议',
  MEETING_COMPANY: '公司会议',
  MEETING_DEPT: '部门会议',
  MEETING_EXTERNAL: '对外会议',
  MEETING_PROJECT: '项目会议'
}

const logTypeLabel = (value: string | undefined) =>
  LOG_TYPE_LABELS[String(value || 'PROJECT').toUpperCase()] || '项目'
const isProjectType = (value: string | undefined) => !value || value === 'PROJECT'
/** 会议类日志：不绑项目、不写明日计划，但可以标记风险。 */
const isMeetingType = (value: string | undefined) =>
  String(value || '').toUpperCase().startsWith('MEETING')
/** 历史通用会议与项目会议统一归到部门会议；公司会议 / 对外会议保留原分类。 */
const normalizeMeetingType = (value: string | undefined) => {
  const code = String(value || '').toUpperCase()
  return code === 'MEETING_COMPANY' || code === 'MEETING_EXTERNAL' ? code : 'MEETING_DEPT'
}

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
      logType: isMeetingType(worklog.logType)
        ? normalizeMeetingType(worklog.logType)
        : worklog.logType || 'PROJECT',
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
    // 编辑历史日志时把项目问题列表补回来：已关闭问题不在左栏，靠它显示关联对象名
    form.items.forEach((item) => {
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
  // 日期被清空时不发请求，避免后端因缺少 logDate 报 422
  if (!form.logDate) {
    dayTargets.value = []
    daySummary.value = null
    return
  }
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

/** 补填窗口日期条：前 N 天（不含今天）的已填 / 未填状态，点击即可切换补填日期。 */
const backfillDays = computed(() => {
  const maxDays = Math.max(Number(options.value.backfillMaxDays ?? 5), 0)
  const today = localToday()
  const [year, month, day] = today.split('-').map(Number)
  const base = new Date(year, (month || 1) - 1, day || 1)
  const byDate = new Map(heatmapDays.value.map((item) => [item.date, item]))
  const weekNames = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']
  const items: {
    date: string
    label: string
    weekday: string
    filled: boolean
    hours: number
  }[] = []
  for (let offset = 1; offset <= maxDays; offset += 1) {
    const current = shiftDate(base, -offset)
    const date = isoOf(current)
    const point = byDate.get(date)
    const count = Number(point?.count || 0)
    items.push({
      date,
      label: offset === 1 ? '昨天' : date.slice(5),
      weekday: weekNames[current.getDay()],
      filled: count > 0,
      hours: Math.round(Number(point?.hours || 0) * 10) / 10
    })
  }
  return items
})

/** 前 N 天里还有未填的日期才显示补填条；全部已填时隐藏（今天是否已填不影响判断）。 */
const hasMissingBackfill = computed(() => backfillDays.value.some((day) => !day.filled))

const pickBackfillDate = (date: string) => {
  if (!date) return
  if (form.logDate === date) {
    // 再次点击已选中的补填日期：取消选择，回到今天
    const today = localToday()
    if (form.logDate !== today) {
      form.logDate = today
      loadDaySummary()
    }
    return
  }
  if (!canBackfill(date)) {
    ElMessage.warning(
      `该日期已超出 ${options.value.backfillMaxDays} 天补填窗口，请联系项目经理处理`
    )
    return
  }
  form.logDate = date
  loadDaySummary()
}

const backfillDayTitle = (day: {
  date: string
  weekday: string
  filled: boolean
  hours: number
}) => {
  const base = `${day.date} ${day.weekday} · ${day.filled ? `已填 ${day.hours}h` : '未填'}`
  return form.logDate === day.date ? `${base} · 再次点击取消，回到今天` : base
}

/* ------------------------------ 写日志辅助：承接上次 / 复制上次 / 常用短语 / 工时快捷 ------------------------------ */
const HOUR_PRESETS = [0.5, 1, 2, 4, 8]

const currentHours = computed(() =>
  isProjectType(form.logType)
    ? Number(form.items[0]?.hours || 0)
    : Number(form.totalHours || 0)
)

/** 编辑已有日志时，当日汇总里已包含这条的工时，算「剩余」要扣掉避免重复计算。 */
const editingSavedHours = computed(() => {
  if (formMode.value !== 'edit' || !form.id) return 0
  const saved = dayTargets.value.find((item) => String(item.worklogId) === String(form.id))
  return Number(saved?.hours || 0)
})

/** 按今日预警工时算还能填多少（已填合计含其他日志，不含当前未保存的输入）。 */
const remainingHours = computed(() => {
  const warn = Number(dayStrip.value.warn || options.value.warnHours || 8)
  const used = Math.max(Number(dayStrip.value.hours || 0) - editingSavedHours.value, 0)
  const remain = Math.round((warn - used) * 10) / 10
  return remain > 0 ? remain : 0
})

const setHoursQuick = (hours: number) => {
  const max = Number(options.value.maxHours || 24)
  const value = Math.min(Math.max(Number(hours) || 0, 0), max)
  if (isProjectType(form.logType)) {
    if (!form.items.length) return
    form.items[0].hours = value
  } else {
    form.totalHours = value
  }
}

const onHoursPresetChange = (value: string | number | boolean | undefined) => {
  if (value === undefined) return
  setHoursQuick(Number(value))
}

/** 最近本人日志：仅用于「带入上次计划」「复制上次内容」的本地匹配，不新增后端接口。 */
const myRecentLogs = ref<any[]>([])

const loadMyRecentLogs = async () => {
  if (!canCreate.value) return
  try {
    const data = await listWorklogs({ scope: 'mine', pageNum: 1, pageSize: 50 })
    myRecentLogs.value = (data.list || []) as unknown as any[]
  } catch {
    myRecentLogs.value = []
  }
}

/** 按日期、ID 倒序，保证「上次」取到的是最近一条（后端已倒序，这里兜底）。 */
const sortedMyLogs = computed(() =>
  [...myRecentLogs.value].sort((a, b) => {
    const dateCmp = String(b.logDate || '').localeCompare(String(a.logDate || ''))
    if (dateCmp !== 0) return dateCmp
    return String(b.id || '').localeCompare(String(a.id || ''))
  })
)

/** 当前日期（含当天此前）且排除正在编辑的这条。 */
const candidateLogs = computed(() => {
  const curDate = String(form.logDate || '')
  return sortedMyLogs.value.filter(
    (row) =>
      String(row.id) !== String(form.id || '') &&
      String(row.logDate || '') <= curDate
  )
})

/** 上一次（严格早于当前日期）有内容的「明日计划」，按最近一天汇总去重。 */
const lastPlan = computed(() => {
  const curDate = String(form.logDate || '')
  const rows = candidateLogs.value.filter(
    (row) => String(row.logDate || '') < curDate && String(row.plan || '').trim()
  )
  if (!rows.length) return null
  const latestDate = String(rows[0].logDate || '')
  const texts: string[] = []
  rows
    .filter((row) => String(row.logDate || '') === latestDate)
    .forEach((row) => {
      const text = String(row.plan || '').trim()
      if (text && !texts.includes(text)) texts.push(text)
    })
  return texts.length ? { date: latestDate, text: texts.join('\n') } : null
})

/** 同对象（项目 / 问题 / 会议类型）最近一条有填写内容的日志。 */
const lastObjectLog = computed(() => {
  if (!pickedCount.value) return null
  const rows = candidateLogs.value.filter((row) => String(row.content || '').trim())
  if (!rows.length) return null
  if (!isProjectType(form.logType)) {
    const type = String(form.logType || '').toUpperCase()
    return rows.find((row) => String(row.logType || '').toUpperCase() === type) || null
  }
  const item = form.items[0]
  if (!item) return null
  if (item.issueId) {
    return (
      rows.find(
        (row) =>
          String(row.issueId || '0') !== '0' && String(row.issueId) === String(item.issueId)
      ) || null
    )
  }
  const projectId = String(item.projectId || '')
  if (!projectId) return null
  return (
    rows.find((row) => {
      if (String(row.issueId || '0') !== '0') return false
      if (String(row.logType || 'PROJECT').toUpperCase() !== 'PROJECT') return false
      const ids = [
        String(row.projectId || ''),
        ...((row.projects || []) as any[]).map((entry) => String(entry.projectId || ''))
      ]
      return ids.includes(projectId)
    }) || null
  )
})

const appendFieldText = (field: 'content' | 'plan', text: string) => {
  const incoming = String(text || '').trim()
  if (!incoming) return
  const current = String(form[field] || '').trim()
  form[field] = current ? `${current}\n${incoming}` : incoming
}

const applyLastPlan = () => {
  if (!lastPlan.value) return
  appendFieldText('content', lastPlan.value.text)
  ElMessage.success(`已带入 ${lastPlan.value.date} 的明日计划`)
}

const applyLastObjectContent = () => {
  const row = lastObjectLog.value
  if (!row) return
  appendFieldText('content', String(row.content || ''))
  ElMessage.success(`已复制 ${row.logDate} 的填写内容`)
}

const fillPlanNone = () => {
  const current = String(form.plan || '').trim()
  if (!current) {
    form.plan = '暂无'
    return
  }
  if (!current.includes('暂无')) form.plan = `${current}\n暂无`
}

/** 个人常用短语：按账号缓存在本地，先在本地管理（新增 / 删除 / 点击插入）。 */
const PHRASE_STORAGE_PREFIX = 'pms:worklog:phrases:'
const DEFAULT_PHRASES = ['需求评审', '联调', '问题排查', '上线支持']
const phraseDraft = ref('')
const phrases = ref<string[]>([])

const phraseStorageKey = () => `${PHRASE_STORAGE_PREFIX}${currentUserId.value || 'guest'}`

const loadPhrases = () => {
  try {
    const raw = localStorage.getItem(phraseStorageKey())
    if (raw === null) {
      phrases.value = [...DEFAULT_PHRASES]
      return
    }
    const parsed = JSON.parse(raw)
    phrases.value = Array.isArray(parsed)
      ? parsed.filter((item): item is string => typeof item === 'string' && Boolean(item.trim()))
      : []
  } catch {
    phrases.value = [...DEFAULT_PHRASES]
  }
}

const savePhrases = () => {
  try {
    localStorage.setItem(phraseStorageKey(), JSON.stringify(phrases.value))
  } catch {
    /* 本地存储不可用时仅本次会话生效 */
  }
}

const addPhrase = () => {
  const text = phraseDraft.value.trim()
  if (!text) return
  if (phrases.value.includes(text)) {
    ElMessage.info('该短语已存在')
    phraseDraft.value = ''
    return
  }
  if (phrases.value.length >= 20) {
    ElMessage.warning('最多保存 20 条常用短语')
    return
  }
  phrases.value.unshift(text)
  phraseDraft.value = ''
  savePhrases()
}

const removePhrase = (index: number) => {
  phrases.value.splice(index, 1)
  savePhrases()
}

const insertPhrase = (field: 'content' | 'plan', text: string) => {
  appendFieldText(field, text)
}

const validateForm = () => {
  if (!form.logDate) {
    ElMessage.warning('请选择日期')
    return false
  }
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
    ElMessage.warning(isMeetingType(form.logType) ? '请填写会议内容' : '请填写工作内容')
    return false
  }
  if (!isMeetingType(form.logType) && !form.plan.trim()) {
    ElMessage.warning('请填写明日计划')
    return false
  }
  return true
}

const persistForm = async (submitAfter: boolean) => {
  if (!canCreate.value || formSaving.value || formSubmitting.value) return
  if (!validateForm()) return
  // 勾了风险却没写「问题与阻塞」：项目风险台账里只会落一条没有正文的条目，提交前拦一下
  if (
    submitAfter &&
    (isProjectType(form.logType) || isMeetingType(form.logType)) &&
    form.riskFlag &&
    !form.problem.trim()
  ) {
    problemOpen.value = true
    ElMessage.warning('勾选了风险，请在「问题与阻塞」里写一句风险说明')
    return
  }
  if (submitAfter) {
    try {
      await ElMessageBox.confirm(
        '提交后当天内仍可再修改，跨天或归档后不可改，确认提交？',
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
    const riskAllowed = isProject || isMeetingType(form.logType)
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
      riskFlag: riskAllowed ? form.riskFlag : false,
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
const canEditDetail = computed(() => {
  const row = detailWorklog.value
  if (!isOwner.value || !row) return false
  return (
    ['DRAFT', 'REJECTED', 'SUBMITTED', 'PENDING_APPROVE'].includes(String(row.status)) ||
    canEditConfirmed(row)
  )
})
const canSubmitDetail = computed(
  () => isOwner.value && ['DRAFT', 'REJECTED'].includes(String(detailWorklog.value?.status))
)
const canDeleteDetail = computed(() => canSubmitDetail.value)
/** 只读详情不显示底部操作条：抽屉本身点遮罩即可关闭 */
const hasDetailActions = computed(
  () => canDeleteDetail.value || canEditDetail.value || canSubmitDetail.value
)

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

const TAB_KEYS: TabKey[] = ['mine', 'team', 'meeting']

/** 读取 URL 上的页签参数（如 `/worklogs?tab=team`）。 */
const readTabQuery = (): TabKey | '' => {
  const raw = route.query.tab
  const value = Array.isArray(raw) ? raw[0] : raw
  // 无填报权限的只读账号没有「我的日志」页签，URL 带 tab=mine 时回落默认页签
  if (value === 'mine' && !canCreate.value) return ''
  return TAB_KEYS.includes(value as TabKey) ? (value as TabKey) : ''
}

const readQueryText = (key: string) => {
  const raw = route.query[key]
  return String((Array.isArray(raw) ? raw[0] : raw) || '')
}

/** 画像「查看全部」：本人落「我的日志」，他人落「团队日志」并带提交人筛选与日期范围。 */
const applyPersonQuery = async (): Promise<boolean> => {
  const targetUserId = readQueryText('userId')
  if (!targetUserId) return false
  const isSelf = targetUserId === currentUserId.value
  // 本人有填报权限才落「我的日志」；无填报权限的只读账号同样落到「团队日志」并按本人筛选
  const toMine = isSelf && canCreate.value
  const targetTab: TabKey = toMine ? 'mine' : 'team'
  prepareTab(targetTab)
  authorId.value = toMine ? '' : targetUserId
  authorName.value = toMine ? '' : readQueryText('userName')
  const dateFrom = readQueryText('dateFrom')
  const dateTo = readQueryText('dateTo')
  // 画像「查看全部」不带日期：清空日期筛选，展示该成员全部日志；显式带区间时才按区间过滤
  filters.dateRange = dateFrom && dateTo ? [dateFrom, dateTo] : []
  datePreset.value = ''
  page.pageNum = 1
  await loadLogs()
  await router.replace({ path: route.path, query: {} })
  return true
}

/** 项目详情「写日志」：按路由参数预选填报项目（需在填报范围内且进行中）。 */
const preselectProject = async (projectId: string) => {
  if (!projectId) return
  if (!options.value.projects.length) await loadOptions()
  const project = projectOf(projectId)
  if (!project) {
    ElMessage.warning('该项目不在你的填报范围内')
    return
  }
  if (project.status !== 'IN_PROGRESS') {
    ElMessage.warning('仅进行中的项目可填写项目日志')
    return
  }
  selectProject(project)
}

/** 处理站内通知/待办跳转：指定页签、日志详情或催办抽屉。 */
const handleNoticeQuery = async () => {
  if (await applyPersonQuery()) return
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
    return
  }
  // 工作台「写今日日志」/ 项目详情「写日志」：直接进入今天的填报态，
  // 带 projectId 时预选该项目，省掉再选一次对象
  const rawCreate = route.query.create
  const create = Array.isArray(rawCreate) ? rawCreate[0] : rawCreate
  const rawProject = route.query.projectId
  const projectId = String((Array.isArray(rawProject) ? rawProject[0] : rawProject) || '')
  if (create === '1') {
    openCreateForDate(localToday())
    if (canCreate.value && formMode.value === 'create') {
      await preselectProject(projectId)
    }
    await router.replace({ path: route.path, query: {} })
  }
}

watch(
  () => [
    route.query.worklogId,
    route.query.reminders,
    route.query.tab,
    route.query.create,
    route.query.projectId,
    route.query.userId,
    route.query.userName,
    route.query.dateFrom,
    route.query.dateTo
  ],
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
    loadMyRecentLogs(),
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
      scope: tab.value === 'mine' ? 'mine' : 'visible',
      keyword: filters.keyword.trim() || undefined,
      dateFrom,
      dateTo,
      excludeUserId:
        tab.value === 'team' && !authorId.value ? currentUserId.value || undefined : undefined
    }
    if (tab.value === 'meeting') {
      params.status = EFFECTIVE_STATUS
      params.logType = MEETING_LOG_TYPES
    } else {
      params.projectId = filters.projectId || undefined
    }
    if (tab.value === 'team') {
      params.status = EFFECTIVE_STATUS
      if (authorId.value) params.userId = authorId.value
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
      '提交后当天内仍可再修改，跨天或归档后不可改，确认提交？',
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

/* 放在所有状态与辅助函数初始化之后：watch 注册时会立即读取一次源值，
   避免在 setup 中途求值 selectedTitle / orderedRailRows 触发未初始化变量 */
watch(
  orderedRailRows,
  () => void nextTick(measureRailOverflow),
  { flush: 'post' }
)
watch(
  selectedTitle,
  () => void nextTick(measureSelectedTitle),
  { flush: 'post' }
)

onMounted(() => {
  syncWidth()
  window.addEventListener('resize', syncWidth)
  loadPhrases()
  const initialTab = readTabQuery()
  if (initialTab) {
    // 直接带 ?tab=meeting 进入时也按本月展示
    if (initialTab === 'meeting') applyMeetingRange()
    tab.value = initialTab
  }
  Promise.all([
    loadOptions(),
    loadAuthorOptions(),
    loadLogs(),
    loadMyRecentLogs(),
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
          <div class="rail-head-ops">
            <button
              type="button"
              class="rail-sort"
              :class="{ 'is-recent': railSortMode === 'recent' }"
              :title="
                railSortMode === 'recent'
                  ? '当前按最近填写优先排序，点击切回默认顺序'
                  : '当前为默认顺序（项目 → Bug → 生产问题），点击切换最近填写优先'
              "
              @click="toggleRailSort"
            >
              <ArrowUpDown :size="12" :stroke-width="1.9" />
              {{ railSortMode === 'recent' ? '最近优先' : '默认排序' }}
            </button>
            <span class="rail-count" title="只列出进行中的项目与未关闭的 Bug / 生产问题">
              {{ orderedRailRows.length }} 条<template v-if="writtenCount"> · 已写 {{ writtenCount }}</template>
            </span>
          </div>
        </div>
        <el-input
          v-model="railKeyword"
          class="rail-search"
          placeholder="搜索项目 / Bug / 生产问题 / 会议"
          clearable
          :prefix-icon="Search"
        />
        <div ref="railListRef" v-loading="railLoading" class="rail-list">
          <el-tooltip
            v-for="row in orderedRailRows"
            :key="row.key"
            :content="row.title"
            placement="right"
            :show-after="300"
            :disabled="!railTitleOverflow[row.key]"
            popper-class="rail-item-tip"
          >
            <div
              class="rail-item"
              :class="{
                'is-active': isRowPicked(row),
                'is-pinned': row.kind === 'MEETING'
              }"
              :data-rail-key="row.key"
              role="button"
              tabindex="0"
              @click="selectRailRow(row)"
              @keydown.enter="selectRailRow(row)"
              @keydown.space.prevent="selectRailRow(row)"
            >
              <span
                v-if="row.kind === 'MEETING' || writtenText(row) || isRailRecentRow(row)"
                class="rail-flags"
              >
                <em
                  v-if="row.kind === 'MEETING'"
                  class="rail-flag is-pinned"
                  title="会议为快捷入口，固定显示在顶部"
                >
                  常驻
                </em>
                <em
                  v-if="writtenText(row)"
                  class="rail-flag is-written"
                  :title="`${form.logDate} ${writtenText(row)}`"
                >
                  {{ writtenText(row) }}
                </em>
                <em
                  v-if="isRailRecentRow(row)"
                  class="rail-flag is-recent"
                  title="最近填写过，当前日期还未写，已置顶"
                >
                  最近
                </em>
              </span>
              <span class="rail-check" :class="{ 'is-on': isRowPicked(row) }">
                <Check v-if="isRowPicked(row)" :size="12" :stroke-width="3" />
              </span>
              <span class="rail-item-main">
                <span class="rail-item-name">{{ row.title }}</span>
                <span class="rail-item-sub">
                  <span class="rail-item-code">{{ row.sub }}</span>
                </span>
              </span>
              <span class="rail-kind" :class="`is-${row.kind}`">
                {{ RAIL_KIND_LABEL[row.kind] }}
              </span>
            </div>
          </el-tooltip>
          <div v-if="!orderedRailRows.length" class="rail-empty">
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
            <el-tooltip
              v-if="selectedTitle"
              :content="selectedTitle"
              placement="bottom"
              :show-after="300"
              :disabled="!selectedTitleOverflow"
              popper-class="rail-item-tip"
            >
              <span ref="selectedTitleRef" class="editor-project">{{ selectedTitle }}</span>
            </el-tooltip>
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
            <!-- 日期 + 工时 + 会议类型 + 风险：对象已在左栏「我的工作」选定，这里不再重复选 -->
            <div v-if="form.items.length || !isProjectType(form.logType)" class="field meta-hours">
              <div class="field-label">
                <label>工时 <em>*</em></label>
                <span v-if="remainingHours > 0" class="field-ops field-ops--links">
                  <el-button
                    link
                    type="primary"
                    size="small"
                    :title="`今日已填 ${dayStrip.hours}h，按 ${dayStrip.warn}h 预警线补齐剩余工时`"
                    @click="setHoursQuick(remainingHours)"
                  >
                    补满剩余 {{ remainingHours }}h
                  </el-button>
                </span>
              </div>
              <div class="hours-control">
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
                <el-radio-group
                  :model-value="currentHours"
                  size="small"
                  class="hours-quick"
                  aria-label="工时快捷选项"
                  @change="onHoursPresetChange"
                >
                  <el-radio-button
                    v-for="hours in HOUR_PRESETS"
                    :key="hours"
                    :value="hours"
                  >
                    {{ hours }}h
                  </el-radio-button>
                </el-radio-group>
              </div>
            </div>
            <div v-if="isMeetingType(form.logType)" class="field meta-meeting">
              <label>会议类型 <em>*</em></label>
              <el-radio-group v-model="form.logType" size="small">
                <el-radio-button value="MEETING_DEPT">部门会议</el-radio-button>
                <el-radio-button value="MEETING_COMPANY">公司会议</el-radio-button>
                <el-radio-button value="MEETING_EXTERNAL">对外会议</el-radio-button>
              </el-radio-group>
            </div>
            <div v-if="isProjectType(form.logType) || isMeetingType(form.logType)" class="field meta-risk">
              <label>风险</label>
              <el-switch v-model="form.riskFlag" @change="onRiskToggle" />
            </div>
          </div>
        </div>

        <!-- 补填窗口：前 N 天有未填日期时才出现，标出已填 / 未填，点一下直接切换补填日期 -->
        <div v-if="formMode === 'create' && hasMissingBackfill" class="fill-days">
          <span class="fill-days-label">补填日期</span>
          <div class="fill-days-list">
            <button
              v-for="day in backfillDays"
              :key="day.date"
              type="button"
              class="fill-day"
              :class="{
                'is-active': form.logDate === day.date,
                'is-filled': day.filled
              }"
              :title="backfillDayTitle(day)"
              @click="pickBackfillDate(day.date)"
            >
              <span class="fill-day-name">{{ day.label }}</span>
              <span class="fill-day-state">
                <i aria-hidden="true"></i>
                {{ day.filled ? '已填' : '未填' }}
              </span>
            </button>
          </div>
        </div>

        <div class="form-grid">
          <div class="field" :class="isMeetingType(form.logType) ? 'span-full' : 'span-3'">
            <div class="field-label">
              <label>{{ isMeetingType(form.logType) ? '会议内容' : '工作内容' }} <em>*</em></label>
              <span class="field-ops field-ops--links">
                <el-button
                  v-if="!isMeetingType(form.logType)"
                  link
                  type="primary"
                  size="small"
                  :disabled="!lastPlan"
                  :title="lastPlan ? `带入 ${lastPlan.date} 的明日计划` : '暂无历史明日计划可带入'"
                  @click="applyLastPlan"
                >
                  带入上次计划
                </el-button>
                <el-button
                  v-if="pickedCount"
                  link
                  type="primary"
                  size="small"
                  :disabled="!lastObjectLog"
                  :title="
                    lastObjectLog ? `复制 ${lastObjectLog.logDate} 的填写内容` : '暂无该对象的历史日志'
                  "
                  @click="applyLastObjectContent"
                >
                  复制上次内容
                </el-button>
                <el-popover placement="bottom-end" :width="272" trigger="click">
                  <template #reference>
                    <el-button link type="primary" size="small" title="插入个人常用短语">
                      常用短语
                    </el-button>
                  </template>
                  <div class="phrase-panel">
                    <div class="phrase-head">
                      <span>常用短语</span>
                      <span>点击插入到{{ isMeetingType(form.logType) ? '会议内容' : '工作内容' }}</span>
                    </div>
                    <div v-if="phrases.length" class="phrase-list">
                      <span
                        v-for="(phrase, index) in phrases"
                        :key="`${phrase}-${index}`"
                        class="phrase-tag"
                      >
                        <button
                          type="button"
                          class="phrase-insert"
                          :title="phrase"
                          @click="insertPhrase('content', phrase)"
                        >
                          {{ phrase }}
                        </button>
                        <button
                          type="button"
                          class="phrase-remove"
                          aria-label="删除短语"
                          title="删除这条短语"
                          @click="removePhrase(index)"
                        >
                          ×
                        </button>
                      </span>
                    </div>
                    <p v-else class="phrase-empty">还没有常用短语，在下方添加一条</p>
                    <div class="phrase-add">
                      <el-input
                        v-model="phraseDraft"
                        size="small"
                        maxlength="60"
                        placeholder="新增常用短语，回车保存"
                        @keyup.enter="addPhrase"
                      />
                      <el-button
                        size="small"
                        type="primary"
                        :disabled="!phraseDraft.trim()"
                        @click="addPhrase"
                      >
                        添加
                      </el-button>
                    </div>
                  </div>
                </el-popover>
              </span>
            </div>
            <el-input
              v-model="form.content"
              type="textarea"
              :rows="12"
              maxlength="1000"
              show-word-limit
              :placeholder="
                isMeetingType(form.logType)
                  ? '会议讨论了什么？写清要点与结论'
                  : '今天完成了什么？写清产出与结果'
              "
            />
          </div>
          <div v-if="!isMeetingType(form.logType)" class="field span-3">
            <div class="field-label">
              <label>明日计划 <em>*</em></label>
              <span class="field-ops field-ops--links">
                <el-button
                  link
                  type="primary"
                  size="small"
                  title="没有计划时一键填入「暂无」"
                  @click="fillPlanNone"
                >
                  填「暂无」
                </el-button>
                <el-popover placement="bottom-end" :width="272" trigger="click">
                  <template #reference>
                    <el-button link type="primary" size="small" title="插入个人常用短语">
                      常用短语
                    </el-button>
                  </template>
                  <div class="phrase-panel">
                    <div class="phrase-head">
                      <span>常用短语</span>
                      <span>点击插入到明日计划</span>
                    </div>
                    <div v-if="phrases.length" class="phrase-list">
                      <span
                        v-for="(phrase, index) in phrases"
                        :key="`${phrase}-${index}`"
                        class="phrase-tag"
                      >
                        <button
                          type="button"
                          class="phrase-insert"
                          :title="phrase"
                          @click="insertPhrase('plan', phrase)"
                        >
                          {{ phrase }}
                        </button>
                        <button
                          type="button"
                          class="phrase-remove"
                          aria-label="删除短语"
                          title="删除这条短语"
                          @click="removePhrase(index)"
                        >
                          ×
                        </button>
                      </span>
                    </div>
                    <p v-else class="phrase-empty">还没有常用短语，在下方添加一条</p>
                    <div class="phrase-add">
                      <el-input
                        v-model="phraseDraft"
                        size="small"
                        maxlength="60"
                        placeholder="新增常用短语，回车保存"
                        @keyup.enter="addPhrase"
                      />
                      <el-button
                        size="small"
                        type="primary"
                        :disabled="!phraseDraft.trim()"
                        @click="addPhrase"
                      >
                        添加
                      </el-button>
                    </div>
                  </div>
                </el-popover>
              </span>
            </div>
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
              <span class="problem-sign" :class="{ 'is-filled': form.problem?.trim() }">
                {{ problemOpen ? '−' : '+' }}
              </span>
              问题与阻塞
              <span class="problem-hint">可选</span>
            </button>
            <el-input
              v-if="problemOpen"
              v-model="form.problem"
              type="textarea"
              :rows="3"
              maxlength="500"
              show-word-limit
              placeholder="遇到的技术/协作/资源问题"
            />
          </div>
        </div>

        <!-- 当日已填清单：没有填写记录时整块不出现，避免空状态再占一行小字 -->
        <div v-if="dayRows.length" class="editor-day">
          <div class="editor-day-head">
            <span>当日已填</span>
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
            v-if="canCreate"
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
            {{ canCreate ? '团队日志' : '全员日志' }}
          </button>
          <button
            type="button"
            :class="{ 'is-active': tab === 'meeting' }"
            @click="switchTab('meeting')"
          >
            会议记录
          </button>
        </div>
        <div class="list-ops">
          <span class="list-total">
            <template v-if="tab === 'team'">
              <el-tooltip
                content="同一项目内按组内角色隔离：开发与测试互相可见，其余普通成员只看同角色日志；项目经理、项目总监、部门领导、PMO / 公司领导可看全部"
                placement="top"
              >
                <span style="border-bottom: 1px dashed currentColor; cursor: help">按角色可见</span>
              </el-tooltip>
              · 仅展示已生效日志 ·
            </template>
            <template v-else-if="tab === 'meeting'">
              <el-tooltip
                content="部门会议：本人、直属上级、同部门成员可查看；公司会议：仅本人与公司领导、PMO、部门领导、系统管理员可查看；仅展示已生效日志"
                placement="top"
              >
                <span style="border-bottom: 1px dashed currentColor; cursor: help">会议可见范围</span>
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
        <el-select
          v-if="tab === 'team'"
          v-model="authorId"
          class="f-author"
          placeholder="全部提交人"
          clearable
          filterable
          :loading="authorOptionsLoading"
          @change="onAuthorChange"
        >
          <el-option
            v-for="item in authorSelectOptions"
            :key="item.id"
            :label="item.label"
            :value="item.id"
          />
        </el-select>
        <div class="date-presets" role="group" aria-label="日期快捷筛选">
          <button
            type="button"
            :class="{ 'is-active': datePreset === 'day' }"
            :title="datePreset === 'day' ? '再次点击取消日期筛选' : '只看今天'"
            @click="applyPreset('day')"
          >
            今日
          </button>
          <button
            type="button"
            :class="{ 'is-active': datePreset === 'week' }"
            :title="datePreset === 'week' ? '再次点击取消日期筛选' : '只看本周'"
            @click="applyPreset('week')"
          >
            本周
          </button>
          <button
            type="button"
            :class="{ 'is-active': datePreset === 'month' }"
            :title="datePreset === 'month' ? '再次点击取消日期筛选' : '只看本月'"
            @click="applyPreset('month')"
          >
            本月
          </button>
        </div>
        <el-date-picker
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
        <el-select
          v-if="tab !== 'meeting'"
          v-model="filters.projectId"
          class="f-project"
          placeholder="全部项目"
          clearable
          filterable
          @change="searchLogs"
        >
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
          :prefix-icon="Search"
          clearable
          @keyup.enter="searchLogs"
          @clear="searchLogs"
        />
        <div class="filter-actions">
          <el-button type="primary" :loading="listLoading" @click="searchLogs">查询</el-button>
          <el-button @click="resetFilters">重置</el-button>
        </div>
      </div>

      <el-table v-loading="listLoading" :data="rows" size="small">
        <el-table-column label="日期" width="146">
          <template #default="{ row }">
            <span :title="row.submitAt ? `提交于 ${row.submitAt}` : ''">
              {{ row.logDate }}
              <span v-if="logClock(row)" class="log-clock">{{ logClock(row) }}</span>
            </span>
          </template>
        </el-table-column>
        <el-table-column :label="tab === 'meeting' ? '会议类型' : '项目 / 类型'" min-width="170">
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
        <el-table-column v-if="tab !== 'mine'" label="提交人" width="120">
          <template #default="{ row }">{{ authorLabel(row) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="190">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDetail(row)">详情</el-button>
            <el-button v-if="canModifyRow(row)" link type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button v-if="canSubmitRow(row)" link type="primary" @click="submitRow(row)">提交</el-button>
            <el-button v-if="canDeleteRow(row)" link type="danger" @click="deleteRow(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty :description="emptyText" :image-size="76" />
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

    <div v-if="canCreate" class="pms-card insight-card">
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

    <el-drawer
      v-model="detailVisible"
      title="日志详情"
      size="min(680px, 94vw)"
      :class="{ 'is-readonly': !hasDetailActions }"
      class="pms-drawer-flush"
    >
      <WorklogDetailBody v-loading="detailLoading" :detail="detail" />
      <template #footer>
        <div class="drawer-footer">
          <el-button v-if="canDeleteDetail" type="danger" link @click="detail && removeRow(detail.worklog)">
            删除日志
          </el-button>
          <span class="footer-spacer"></span>
          <el-button
            v-if="canEditDetail && detail"
            type="primary"
            plain
            @click="openEdit(detail.worklog)"
          >
            编辑
          </el-button>
          <el-button v-if="canSubmitDetail" type="primary" @click="runDetailAction('submit')">
            提交
          </el-button>
        </div>
      </template>
    </el-drawer>

    <el-drawer v-model="reminderVisible" title="催办提醒" size="min(520px, 94vw)" class="pms-drawer-flush">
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
  align-items: center;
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

.rail-head-ops {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: none;
}

/* 排序切换：当前模式高亮，点一下在「最近优先 / 默认排序」间切换 */
.rail-sort {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  height: 24px;
  padding: 0 7px;
  border: 1px solid var(--pms-line);
  border-radius: 6px;
  background: var(--pms-surface);
  font-family: inherit;
  font-size: 11.5px;
  color: var(--pms-text-3);
  white-space: nowrap;
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease,
    color 0.16s ease;
}

.rail-sort:hover {
  border-color: var(--pms-brand-line);
  color: var(--pms-text);
}

.rail-sort.is-recent {
  border-color: var(--pms-brand-line);
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
  font-weight: 500;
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
  position: relative;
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

/* 行右上角状态角标：常驻 / 已写 / 最近贴在卡片内角，与卡片融为一体 */
.rail-flags {
  position: absolute;
  top: 0;
  right: 0;
  z-index: 2;
  display: flex;
  align-items: center;
  overflow: hidden;
  border-radius: 0 7px 0 7px;
  pointer-events: none;
}

.rail-flag {
  padding: 0 6px;
  border: 0;
  font-size: 10px;
  font-style: normal;
  font-weight: 600;
  line-height: 16px;
  white-space: nowrap;
}

.rail-flag.is-pinned {
  background: #e8f5ee;
  color: var(--pms-ok);
}

.rail-flag.is-written {
  background: var(--pms-ok-weak);
  color: var(--pms-ok);
}

.rail-flag.is-recent {
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

/* 会议固定置顶的快捷入口：虚线边框，和真实项目/问题行区分 */
.rail-item.is-pinned {
  border-style: dashed;
  background: #f7fbf9;
}

.rail-item.is-pinned:hover {
  background: #f1f8f5;
}

.rail-item.is-pinned.is-active {
  border-style: solid;
  background: #eef4ff;
}

/* 项目名很长时折两行再省略；完整名称悬停看 el-tooltip 提示 */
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

.editor-title .editor-project {
  overflow: hidden;
  max-width: 100%;
  font-weight: 600;
  color: var(--pms-primary-deep);
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 顶部一行：日期（窄）+ 工时 + 关联对象 + 风险，四个块的标签与控件顶端对齐 */
.log-meta {
  display: flex;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
}

.log-meta-fields {
  display: flex;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 12px;
  min-width: 0;
}

/* 标签行统一固定高度，保证日期/工时/会议类型/风险下方控件顶边严格对齐 */
.log-meta .field > label,
.log-meta .field-label {
  height: 20px;
  line-height: 20px;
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
  width: 150px;
}

.log-meta .meta-risk {
  flex: none;
}

.log-meta .meta-meeting {
  flex: none;
}

/* 会议类型与工时快捷统一为同款分段单选：与 34px 输入框等高，缩短切选中动画避免点选迟滞 */
.log-meta .meta-meeting :deep(.el-radio-button__inner),
.log-meta .hours-quick :deep(.el-radio-button__inner) {
  padding: 11px 8px;
  font-variant-numeric: tabular-nums;
  transition:
    background-color 0.12s ease,
    color 0.12s ease,
    border-color 0.12s ease,
    box-shadow 0.12s ease;
}

/* 会议等非项目日志没有明细，工时在顶部单独填；快捷值与会议类型统一为同款分段单选 */
.log-meta .meta-hours {
  flex: 0 1 auto;
  min-width: 130px;
  max-width: 100%;
}

.hours-control {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}

.log-meta .meta-hours .hours-control :deep(.el-input-number) {
  flex: none;
  width: 100px;
  height: 34px;
}

.log-meta .meta-hours .hours-control :deep(.el-input-number .el-input__wrapper) {
  height: 34px;
  min-height: 34px;
  padding-top: 0;
  padding-bottom: 0;
  line-height: 32px;
}

/* 补填日期条：近 N 天快捷切换，已填 / 未填 / 今天一眼可见 */
.fill-days {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin: -4px 0 14px;
  min-width: 0;
}

.fill-days-label {
  flex: none;
  font-size: 12px;
  color: var(--pms-text-3);
  white-space: nowrap;
}

.fill-days-list {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
}

.fill-day {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 28px;
  padding: 0 10px;
  border: 1px solid var(--pms-line);
  border-radius: 999px;
  background: var(--pms-surface);
  font-family: inherit;
  font-size: 12px;
  color: var(--pms-text-2);
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease,
    color 0.16s ease,
    box-shadow 0.16s ease;
}

.fill-day:hover {
  border-color: var(--pms-brand-line);
  background: #f8faff;
}

.fill-day-name {
  font-weight: 500;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.fill-day-state {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  font-weight: 400;
  color: var(--pms-text-3);
  white-space: nowrap;
}

.fill-day-state i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: #c4ccd8;
}

.fill-day.is-filled .fill-day-state {
  color: var(--pms-ok);
}

.fill-day.is-filled .fill-day-state i {
  background: var(--pms-teal);
}

.fill-day.is-active {
  border-color: var(--pms-primary);
  background: var(--pms-primary-weak);
  box-shadow: 0 0 0 2px rgba(53, 109, 243, 0.1);
}

.fill-day.is-active .fill-day-name {
  font-weight: 600;
  color: var(--pms-primary-deep);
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

/* 问题与阻塞：默认收起的折叠入口；标题常驻红色，提醒这里才是风险正文 */
.problem-toggle {
  display: inline-flex;
  align-items: center;
  align-self: flex-start;
  gap: 6px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--pms-danger);
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
}

.problem-sign {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 14px;
  height: 14px;
  border: 1px solid var(--pms-danger-line);
  border-radius: 4px;
  background: #fff;
  color: var(--pms-danger);
  font-size: 11px;
  line-height: 1;
}

/* 已填写时只换个颜色提示，不再多写一行说明文字 */
.problem-sign.is-filled {
  border-color: var(--pms-danger);
  background: var(--pms-danger);
  color: #fff;
}

/* 右侧「可选」小字：说明这是选填项，不跟标题抢注意力 */
.problem-hint {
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

/* 当日已填清单：只在有记录时出现，撑满卡片底部，超出时列表内部滚动 */
.editor-day {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  gap: 6px;
  min-height: 0;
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
  border: 1px solid #d5e0f0;
  border-radius: 8px;
  background: #f8faff;
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.16s ease,
    background-color 0.16s ease,
    box-shadow 0.16s ease;
}

.editor-day-item:hover {
  border-color: var(--pms-primary);
  background: #f4f8ff;
}

.editor-day-item:focus-visible {
  border-color: var(--pms-primary);
  box-shadow: 0 0 0 2px rgba(53, 109, 243, 0.12);
  outline: none;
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

.filter-row :deep(.f-author) {
  flex: 0 0 180px;
}

.filter-row :deep(.f-project) {
  flex: 0 0 200px;
}

.filter-row :deep(.f-keyword) {
  flex: 1 1 240px;
  min-width: 180px;
  max-width: 360px;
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

/* 日期后面的提交时刻：弱化成次级信息，不影响日期本身的辨识 */
.log-clock {
  margin-left: 6px;
  font-size: 11.5px;
  color: var(--pms-text-3);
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
  font-weight: 600;
  color: var(--pms-label);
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

/* 填写区字段标题右侧的文字入口：与标签基线对齐、不撑高标题行 */
.field-ops--links {
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 2px 4px;
}

.field-ops--links :deep(.el-button) {
  height: auto;
  margin-left: 0;
  padding: 0 2px;
  font-size: 12px;
  font-weight: 500;
}

/* 常用短语浮层：列表可滚动，底部新增 */
.phrase-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.phrase-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--pms-text);
}

.phrase-head span:last-child {
  font-size: 11px;
  font-weight: 400;
  color: var(--pms-text-3);
}

.phrase-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  max-height: 156px;
  overflow-y: auto;
}

.phrase-tag {
  display: inline-flex;
  align-items: center;
  height: 26px;
  overflow: hidden;
  border: 1px solid var(--pms-line);
  border-radius: 6px;
  background: #f8faff;
}

.phrase-insert {
  max-width: 170px;
  height: 100%;
  padding: 0 8px;
  overflow: hidden;
  border: 0;
  background: transparent;
  font-size: 12px;
  color: var(--pms-text-2);
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: pointer;
}

.phrase-insert:hover {
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.phrase-remove {
  display: grid;
  place-items: center;
  width: 20px;
  height: 100%;
  padding: 0;
  border: 0;
  border-left: 1px solid var(--pms-line);
  background: transparent;
  font-size: 13px;
  line-height: 1;
  color: var(--pms-text-3);
  cursor: pointer;
}

.phrase-remove:hover {
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
}

.phrase-empty {
  margin: 0;
  font-size: 12px;
  color: var(--pms-text-3);
}

.phrase-add {
  display: flex;
  align-items: center;
  gap: 6px;
}

.phrase-add :deep(.el-input) {
  flex: 1;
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

/* 只读详情：底部没有操作时不显示整条 footer，点遮罩关闭即可 */
.is-readonly :deep(.el-drawer__footer) {
  display: none;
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
    max-width: none;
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

/* 左栏对象名与已选对象标题的完整内容提示（挂载在 body 下，按宽度换行） */
.rail-item-tip.el-popper {
  max-width: 320px;
  line-height: 1.5;
  white-space: normal;
  overflow-wrap: anywhere;
}
</style>
