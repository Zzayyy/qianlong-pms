<script setup lang="ts">
import {
  computed,
  onActivated,
  onDeactivated,
  onMounted,
  onUnmounted,
  ref,
  watch,
  type Component
} from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  ArrowRight,
  Briefcase,
  Bug,
  ClipboardCheck,
  ClipboardList,
  FileText,
  FolderKanban,
  FolderPlus,
  GitPullRequest,
  Handshake,
  NotebookPen,
  Package,
  RefreshCw,
  Settings2,
  ShieldAlert,
  Sparkles,
  Users,
  Zap
} from 'lucide-vue-next'
import {
  changeOptions,
  myTodo,
  readAllWorklogReminders,
  readNotice,
  readWorklogReminder,
  workbench,
  workbenchActivities,
  type TodoItem,
  type WorkbenchActivity,
  type WorkbenchData,
  type WorkbenchIssue,
  type WorkbenchProject,
  type WorkbenchReminder
} from '@/api'
import { useUserStore } from '@/stores/user'
import { issueNoText } from '@/utils/issue'
import { useKeepAliveRefresh } from '@/utils/keepAlive'
import ExecWorkbench from '@/components/ExecWorkbench.vue'
import WorkbenchSwitchButton from '@/components/WorkbenchSwitchButton.vue'

defineOptions({ name: 'HomePage' })

const store = useUserStore()
const router = useRouter()
/** ADMIN / PMO 且有公司看板权限时，可在「个人工作台」和「公司工作台」间切换；EXEC 默认公司工作台 */
const canSwitchWorkbench = computed(
  () =>
    (store.roles.includes('ADMIN') || store.roles.includes('PMO')) &&
    store.has('report:company:view')
)
const workbenchView = ref<'exec' | 'personal'>(
  store.roles.includes('EXEC') ? 'exec' : 'personal'
)
const isExecLeader = computed(
  () =>
    workbenchView.value === 'exec' &&
    (store.roles.includes('EXEC') || canSwitchWorkbench.value)
)
const switchTransition = ref<'wb-push-fwd' | 'wb-push-back'>('wb-push-fwd')
const switching = ref(false)

const switchWorkbenchView = (val: string | number | boolean | undefined) => {
  if (!canSwitchWorkbench.value || switching.value) return
  const mode: 'exec' | 'personal' = val === 'exec' ? 'exec' : 'personal'
  if (workbenchView.value === mode) return
  // 个人 -> 公司从右侧整幅滑入覆盖，公司 -> 个人反向从左侧滑回
  switchTransition.value = mode === 'exec' ? 'wb-push-fwd' : 'wb-push-back'
  switching.value = true
  workbenchView.value = mode
  window.setTimeout(() => {
    switching.value = false
  }, 500)
}

const onStageTransitionSettle = () => {
  switching.value = false
}

/* ------------------------------ 数据 ------------------------------ */

const data = ref<WorkbenchData | null>(null)
const loading = ref(false)
const todos = ref<TodoItem[]>([])
const todoLoading = ref(false)
const issueTab = ref<'BUG' | 'PROD'>('BUG')

/** 页面内时钟：问候语/日期/「今天·昨天」依赖它才能在跨时段时自动重算 */
const now = ref(new Date())
/** 本地标记已读等操作会让服务端结果短暂滞后，刷新返回时据此丢弃过期覆盖 */
let mutationSeq = 0

const stats = computed(() => data.value?.stats)
const projects = computed(() => data.value?.projects ?? [])
const bugs = computed(() => data.value?.bugs ?? [])
const prodIssues = computed(() => data.value?.prodIssues ?? [])
const reminders = computed(() => data.value?.reminders ?? [])
const reminderTotal = computed(() => data.value?.reminderTotal ?? 0)

/* 最新动态：普通角色默认「与我相关」，有公司看板权限的领导/PMO 默认「全公司」 */
const activityScope = ref<'mine' | 'company'>(
  store.has('report:company:view') ? 'company' : 'mine'
)
const companyActivities = ref<WorkbenchActivity[]>([])
const companyLoaded = ref(false)
const feedLoading = ref(false)
const mineActivities = computed(() => data.value?.activities ?? [])
const activities = computed(() =>
  (activityScope.value === 'company' ? companyActivities.value : mineActivities.value).slice(0, 8)
)

const loadCompanyActivities = async (silent = false) => {
  if (feedLoading.value) return
  if (!silent) feedLoading.value = true
  try {
    companyActivities.value =
      (await workbenchActivities('company', undefined, silent ? { silent: true } : undefined)) ||
      []
  } catch {
    if (!silent) companyActivities.value = []
  } finally {
    companyLoaded.value = true
    if (!silent) feedLoading.value = false
  }
}

const switchActivityScope = (scope: 'mine' | 'company') => {
  if (scope === activityScope.value) return
  activityScope.value = scope
  if (scope === 'company' && !companyLoaded.value) {
    void loadCompanyActivities()
  }
  if (feedMoreVisible.value) void loadFeedMore(scope)
}

/** 「查看更多」抽屉：两种范围都用同一个抽屉，懒加载最近 30 条 */
const FEED_MORE_LIMIT = 30
const feedMoreVisible = ref(false)
const feedMoreLoading = ref(false)
const feedMoreActivities = ref<WorkbenchActivity[]>([])
let feedMoreSeq = 0

const loadFeedMore = async (scope: 'mine' | 'company' = activityScope.value) => {
  const seq = ++feedMoreSeq
  feedMoreLoading.value = true
  try {
    const rows = (await workbenchActivities(scope, FEED_MORE_LIMIT)) || []
    if (seq !== feedMoreSeq) return
    feedMoreActivities.value = rows
  } catch {
    if (seq === feedMoreSeq) feedMoreActivities.value = []
  } finally {
    if (seq === feedMoreSeq) feedMoreLoading.value = false
  }
}

const openFeedMore = () => {
  feedMoreVisible.value = true
  void loadFeedMore(activityScope.value)
}

const goFromFeedMore = (activity: WorkbenchActivity) => {
  feedMoreVisible.value = false
  go(activityPath(activity))
}

let workbenchInFlight = false
/** 最近一次工作台请求结束时间，用于从后台标签切回时判断是否需要补刷 */
let lastLoadedAt = Date.now()

/** `silent` 用于后台定时刷新：不显示整页 loading、失败不把已有内容清空 */
const loadWorkbench = async (silent = false) => {
  if (workbenchInFlight) return
  workbenchInFlight = true
  if (!silent) loading.value = true
  const seq = mutationSeq
  try {
    const next = await workbench(silent ? { silent: true } : undefined)
    if (!silent || seq === mutationSeq) data.value = next
  } catch {
    if (!silent) data.value = null
  } finally {
    workbenchInFlight = false
    if (!silent) loading.value = false
    lastLoadedAt = Date.now()
  }
}

/** 只保留真正需要我确认/审批的事项：「我的任务」没有独立明细页，点进去只是项目列表，不再占位。 */
const APPROVAL_KEYS = new Set([
  'weekly-confirm',
  'log-confirm',
  'project-approve',
  'change-approve'
])
const pendingTodos = computed(() => todos.value.filter((item) => APPROVAL_KEYS.has(item.key)))

const TODO_ICONS: Record<string, Component> = {
  'weekly-confirm': FileText,
  'log-confirm': Users,
  'project-approve': ClipboardCheck,
  'change-approve': GitPullRequest
}
const todoIcon = (key: string) => TODO_ICONS[key] ?? Zap

let todosInFlight = false
const loadTodos = async (silent = false) => {
  if (!store.has('report:view') || todosInFlight) return
  todosInFlight = true
  if (!silent) todoLoading.value = true
  try {
    todos.value = (await myTodo(silent ? { silent: true } : undefined)) || []
  } catch {
    if (!silent) todos.value = []
  } finally {
    todosInFlight = false
    if (!silent) todoLoading.value = false
  }
}

/* ------------------------------ 定时器与静默刷新 ------------------------------ */

/** 工作台是后端多表聚合接口，后台刷新不宜太密；5 分钟足够感知他人变更 */
const BACKGROUND_REFRESH_MS = 5 * 60 * 1000
/** 问候语与日期只需本地重算，1 分钟更新一次时钟即可，不额外请求后端 */
const CLOCK_TICK_MS = 60 * 1000

let clockTimer: number | undefined
let refreshTimer: number | undefined
let silentRefreshing = false

const silentRefresh = async () => {
  if (isExecLeader.value) return
  if (silentRefreshing || workbenchInFlight) return
  if (document.visibilityState === 'hidden') return
  silentRefreshing = true
  try {
    await Promise.all([
      loadWorkbench(true),
      loadTodos(true),
      loadChangeCapability(true),
      activityScope.value === 'company' ? loadCompanyActivities(true) : Promise.resolve()
    ])
  } finally {
    silentRefreshing = false
  }
}

const syncClock = () => {
  now.value = new Date()
}

const onVisibilityChange = () => {
  if (document.visibilityState !== 'visible') return
  syncClock()
  if (Date.now() - lastLoadedAt >= BACKGROUND_REFRESH_MS) void silentRefresh()
}

const startTimers = () => {
  stopTimers()
  clockTimer = window.setInterval(syncClock, CLOCK_TICK_MS)
  refreshTimer = window.setInterval(() => void silentRefresh(), BACKGROUND_REFRESH_MS)
  document.addEventListener('visibilitychange', onVisibilityChange)
}

const stopTimers = () => {
  if (clockTimer) window.clearInterval(clockTimer)
  if (refreshTimer) window.clearInterval(refreshTimer)
  clockTimer = undefined
  refreshTimer = undefined
  document.removeEventListener('visibilitychange', onVisibilityChange)
}

/** 管理员在两种视图间切换时：进入领导视图暂停个人页定时器，切回时恢复并按需静默刷新 */
watch(isExecLeader, (execMode) => {
  if (execMode) {
    stopTimers()
    return
  }
  syncClock()
  startTimers()
  if (Date.now() - lastLoadedAt >= 60_000) void silentRefresh()
})

/** 非 EXEC 角色：keep-alive 切回超过 60 秒静默刷新（不闪 loading 遮罩） */
const { markLoaded: markHomeLoaded } = useKeepAliveRefresh(async () => {
  if (isExecLeader.value) return
  await silentRefresh()
  markHomeLoaded()
}, 60_000)

onMounted(() => {
  if (isExecLeader.value) return
  void loadWorkbench().then(() => markHomeLoaded())
  void loadTodos()
  void loadChangeCapability()
  // 有公司数据权限的角色（领导/PMO/管理员）默认看全公司动态，避免「与我相关」为空
  if (activityScope.value === 'company') {
    void loadCompanyActivities()
  }
  startTimers()
})

onActivated(() => {
  if (!isExecLeader.value) startTimers()
})
onDeactivated(stopTimers)
onUnmounted(stopTimers)

const refresh = () => {
  syncClock()
  void loadWorkbench()
  void loadTodos()
  void loadChangeCapability()
  if (activityScope.value === 'company') {
    void loadCompanyActivities()
  }
}

/* ------------------------------ 问候与身份 ------------------------------ */

const greeting = computed(() => {
  const hour = now.value.getHours()
  if (hour < 6) return '夜深了'
  if (hour < 12) return '早上好'
  if (hour < 14) return '中午好'
  if (hour < 18) return '下午好'
  return '晚上好'
})

const pad = (value: number) => String(value).padStart(2, '0')
const isoOf = (value: Date) =>
  `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`

const todayText = computed(() => {
  const current = now.value
  const week = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][current.getDay()]
  return `${current.getFullYear()}年${current.getMonth() + 1}月${current.getDate()}日 ${week}`
})

const ROLE_LABEL: Record<string, string> = {
  ADMIN: '系统管理员',
  EXEC: '公司领导',
  PRODUCT_DIRECTOR: '产品总监',
  PMO: 'PMO',
  DEPT_HEAD: '部门领导',
  SALES: '销售',
  PM: '项目经理',
  DEV: '开发',
  TEST: '测试',
  OPS: '运维'
}

/** 角色展示顺序：先业务岗，再管理岗，避免身兼数职时只看到管理动作。 */
const ROLE_ORDER = [
  'TEST',
  'DEV',
  'OPS',
  'SALES',
  'PRODUCT_DIRECTOR',
  'PM',
  'DEPT_HEAD',
  'PMO',
  'ADMIN',
  'EXEC'
]

const roles = computed(() => {
  const list = [...(store.profile?.roles ?? [])]
  return list.sort((a, b) => {
    const left = ROLE_ORDER.indexOf(a)
    const right = ROLE_ORDER.indexOf(b)
    return (left < 0 ? 99 : left) - (right < 0 ? 99 : right)
  })
})

const roleText = computed(() => {
  const labels = roles.value.map((code) => ROLE_LABEL[code] || code)
  return labels.length ? labels.join(' / ') : '系统用户'
})

const subText = computed(() =>
  [store.profile?.deptName, roleText.value].filter(Boolean).join(' · ')
)

/* ------------------------------ 快捷操作 ------------------------------ */

interface QuickAction {
  key: string
  label: string
  to: string
  icon: Component
  permission?: string
  /** 任一权限满足即可展示（用于「领导或项目经理」这类入口）。 */
  anyPermission?: string[]
  /** 需同时具备的权限（如周报入口还要求能填日志）。 */
  allPermissions?: string[]
  tone: 'primary' | 'warning' | 'danger' | 'teal' | 'purple'
}

/** 动作清单：只放「点一下就去做」的入口，写日志已在页头常驻，不重复占位。 */
const ACTIONS: Record<string, QuickAction> = {
  'bug-create': {
    key: 'bug-create',
    label: '提交 Bug',
    to: '/bugs/new',
    icon: Bug,
    permission: 'issue:view',
    tone: 'danger'
  },
  'prod-issue': {
    key: 'prod-issue',
    label: '提报生产问题',
    to: '/prod-issues/new',
    icon: ShieldAlert,
    permission: 'issue:view',
    tone: 'warning'
  },
  'project-create': {
    key: 'project-create',
    label: '新建项目',
    to: '/projects?create=1',
    icon: FolderPlus,
    permission: 'project:create',
    tone: 'primary'
  },
  'project-approve': {
    key: 'project-approve',
    label: '待审批项目',
    to: '/approvals?approvalStatus=PENDING',
    icon: ClipboardCheck,
    // 立项审批人：当前仅 PMO / 公司领导 / 系统管理员持有 project:approve
    permission: 'project:approve',
    tone: 'warning'
  },
  'weekly-personal': {
    key: 'weekly-personal',
    label: '生成我的周总结',
    to: '/weeklies?generate=personal',
    icon: FileText,
    permission: 'weekly:view',
    allPermissions: ['worklog:create'],
    tone: 'teal'
  },
  'weekly-project': {
    key: 'weekly-project',
    label: '生成项目周报',
    to: '/weeklies?generate=project',
    icon: Sparkles,
    permission: 'weekly:view',
    anyPermission: ['weekly:project:view', 'project:edit'],
    allPermissions: ['worklog:create'],
    tone: 'purple'
  },
  'change-create': {
    key: 'change-create',
    label: '发起变更',
    to: '/changes?create=1',
    icon: GitPullRequest,
    permission: 'change:create',
    tone: 'purple'
  },
  'customer-create': {
    key: 'customer-create',
    label: '新增客户',
    to: '/crm?create=customer',
    icon: Briefcase,
    permission: 'crm:customer:manage',
    tone: 'primary'
  },
  'opp-create': {
    key: 'opp-create',
    label: '新增商机',
    to: '/crm?create=opportunity',
    icon: Handshake,
    permission: 'crm:opp:manage',
    tone: 'teal'
  },
  'requirement-create': {
    key: 'requirement-create',
    label: '新增原始需求',
    to: '/crm?create=requirement',
    icon: ClipboardList,
    permission: 'crm:opp:manage',
    tone: 'purple'
  },
  'product-create': {
    key: 'product-create',
    label: '新增产品',
    to: '/products?create=1',
    icon: Package,
    permission: 'crm:product:manage',
    tone: 'primary'
  }
}

const ROLE_ACTIONS: Record<string, string[]> = {
  TEST: ['bug-create', 'prod-issue', 'weekly-personal'],
  DEV: ['bug-create', 'requirement-create', 'weekly-personal'],
  OPS: ['prod-issue', 'bug-create', 'weekly-personal'],
  SALES: ['requirement-create', 'opp-create', 'customer-create', 'weekly-personal'],
  PRODUCT_DIRECTOR: ['product-create', 'requirement-create', 'customer-create', 'weekly-personal'],
  PM: ['project-create', 'weekly-project', 'requirement-create', 'bug-create'],
  DEPT_HEAD: ['weekly-project', 'weekly-personal', 'requirement-create', 'bug-create'],
  PMO: ['project-approve', 'weekly-project', 'project-create', 'requirement-create', 'weekly-personal'],
  ADMIN: ['project-approve', 'weekly-project', 'weekly-personal', 'customer-create', 'opp-create'],
  EXEC: ['project-approve', 'requirement-create']
}

const ACTION_FALLBACK = [
  'project-approve',
  'bug-create',
  'prod-issue',
  'project-create',
  'weekly-personal',
  'weekly-project',
  'requirement-create',
  'opp-create',
  'customer-create',
  'product-create',
  'change-create'
]

const QUICK_LIMIT = 6
const QUICK_DEFAULT_LIMIT = 4

/** 变更审批入口是否开启；未开启时快捷操作里不出现「发起变更」。 */
const changeApprovalEnabled = ref(false)
const loadChangeCapability = async (silent = false) => {
  if (!store.has('change:view')) return
  try {
    const data = await changeOptions(silent ? { silent: true } : undefined)
    changeApprovalEnabled.value = data.approvalEnabled === true
  } catch {
    if (!silent) changeApprovalEnabled.value = false
  }
}

const permittedActions = computed(() =>
  Object.values(ACTIONS).filter((action) => {
    // 商机入口暂时整体隐藏，恢复时移除此判断即可
    if (action.key === 'opp-create') return false
    if (action.permission && !store.has(action.permission)) return false
    if (action.anyPermission?.length && !action.anyPermission.some((code) => store.has(code))) {
      return false
    }
    if (action.allPermissions?.some((code) => !store.has(code))) {
      return false
    }
    return action.key !== 'change-create' || changeApprovalEnabled.value
  })
)

const permittedActionMap = computed(
  () => new Map(permittedActions.value.map((action) => [action.key, action]))
)

/** 角色推荐：按角色顺序取前四个，作为未自定义时的默认展示。 */
const defaultActionKeys = computed(() => {
  const keys: string[] = []
  roles.value.forEach((role) => keys.push(...(ROLE_ACTIONS[role] ?? [])))
  keys.push(...ACTION_FALLBACK)
  return Array.from(new Set(keys))
    .filter((key) => permittedActionMap.value.has(key))
    .slice(0, QUICK_DEFAULT_LIMIT)
})

/** 快捷操作偏好按登录账号隔离，多人共用浏览器时不会串。 */
const quickPrefKey = () => `pms_home_quick_actions_${store.profile?.id || 'anon'}`

const readQuickPref = (): string[] | null => {
  try {
    const raw = localStorage.getItem(quickPrefKey())
    if (!raw) return null
    const saved: unknown = JSON.parse(raw)
    if (!Array.isArray(saved)) return null
    const keys = saved
      .filter((item): item is string => typeof item === 'string')
      .slice(0, QUICK_LIMIT)
    return keys.length ? keys : null
  } catch {
    return null
  }
}

const customQuickKeys = ref<string[] | null>(readQuickPref())

const quickActions = computed(() => {
  const actionsOf = (keys: string[]) =>
    keys
      .map((key) => permittedActionMap.value.get(key))
      .filter((action): action is QuickAction => Boolean(action))
  const custom = customQuickKeys.value ? actionsOf(customQuickKeys.value) : []
  return custom.length ? custom : actionsOf(defaultActionKeys.value)
})

const quickConfigVisible = ref(false)
const quickDraft = ref<string[]>([])
/** 实际可选上限：权限只有 3 项时就显示 3，不要固定写 6 */
const quickLimit = computed(() => Math.min(QUICK_LIMIT, permittedActions.value.length))

const openQuickConfig = () => {
  quickDraft.value = quickActions.value.map((action) => action.key)
  quickConfigVisible.value = true
}

const saveQuickConfig = () => {
  if (!quickDraft.value.length) {
    ElMessage.warning('请至少选择一个快捷操作')
    return
  }
  const keys = quickDraft.value
    .filter((key) => permittedActionMap.value.has(key))
    .slice(0, QUICK_LIMIT)
  customQuickKeys.value = keys
  localStorage.setItem(quickPrefKey(), JSON.stringify(keys))
  quickConfigVisible.value = false
  ElMessage.success('快捷操作已保存')
}

const restoreQuickConfig = () => {
  customQuickKeys.value = null
  localStorage.removeItem(quickPrefKey())
  quickConfigVisible.value = false
  ElMessage.success('已恢复角色默认快捷操作')
}

/* ------------------------------ 统计卡片 ------------------------------ */

interface StatCard {
  key: string
  label: string
  value: number
  sub: string
  icon: Component
  tone: 'primary' | 'danger' | 'warning' | 'teal' | 'purple'
  to: string
}

const statCards = computed<StatCard[]>(() => {
  const s = stats.value
  return [
    {
      key: 'projects',
      label: '我的项目',
      value: s?.projectActive ?? 0,
      sub: `进行中 ${s?.projectRunning ?? 0} 个`,
      icon: FolderKanban,
      tone: 'primary',
      to: '/projects?scope=member'
    },
    {
      key: 'bugs',
      label: '待处理 Bug',
      value: s?.bugOpen ?? 0,
      sub: `累计关闭 ${s?.bugClosed ?? 0} 个`,
      icon: Bug,
      tone: 'danger',
      to: '/bugs?scope=MINE_OWNER&status=OPEN'
    },
    {
      key: 'prod',
      label: '待处理生产问题',
      value: s?.prodOpen ?? 0,
      sub: `累计关闭 ${s?.prodClosed ?? 0} 个`,
      icon: ShieldAlert,
      tone: 'warning',
      to: '/prod-issues?scope=MINE_OWNER&status=OPEN'
    },
    {
      key: 'logs',
      label: '本月日志',
      value: s?.monthWorklogs ?? 0,
      sub: `本周 ${s?.weekWorklogs ?? 0} 篇`,
      icon: NotebookPen,
      tone: 'teal',
      to: '/worklogs'
    },
    {
      key: 'meetings',
      label: '本月会议',
      value: s?.monthMeetings ?? 0,
      sub: `本周 ${s?.weekMeetings ?? 0} 次`,
      icon: Users,
      tone: 'purple',
      to: '/worklogs?tab=meeting'
    }
  ]
})

/* ------------------------------ 项目 / 问题 ------------------------------ */

const STATUS_META: Record<string, { label: string; tone: string }> = {
  APPROVING: { label: '立项审批中', tone: 'warning' },
  APPROVED: { label: '已立项', tone: 'primary' },
  IN_PROGRESS: { label: '进行中', tone: 'primary' },
  SUSPENDED: { label: '已挂起', tone: 'warning' },
  COMPLETED: { label: '已完成', tone: 'success' },
  ACCEPTED: { label: '已验收', tone: 'success' },
  REJECTED: { label: '已驳回', tone: 'danger' },
  TERMINATED: { label: '已终止', tone: 'danger' },
  CLOSED: { label: '已关闭', tone: 'info' }
}
const statusLabel = (status: string) => STATUS_META[status]?.label ?? status ?? '—'
const statusTone = (status: string) => STATUS_META[status]?.tone ?? 'info'

const HEALTH_TONE: Record<string, string> = {
  RED: 'danger',
  YELLOW: 'warning',
  GREEN: 'success'
}
const healthTone = (health: string) => HEALTH_TONE[health] ?? 'info'
const clamp = (value: number) => Math.min(Math.max(Number(value) || 0, 0), 100)

const issueRows = computed(() => (issueTab.value === 'BUG' ? bugs.value : prodIssues.value))
const issueBasePath = computed(() => (issueTab.value === 'BUG' ? '/bugs' : '/prod-issues'))
const issuePath = (issue: WorkbenchIssue) => `${issueBasePath.value}/${issue.id}`

/** 打开条目即视为看过指派通知，顺手标记已读，铃铛未读数由全局事件刷新。 */
const openProject = (project: WorkbenchProject) => {
  if (project.noticeId) {
    void readNotice(project.noticeId).catch(() => {
      /* 已读失败不阻断跳转 */
    })
    project.noticeId = ''
    mutationSeq += 1
  }
  go(`/projects/${project.id}`)
}

const openIssue = (issue: WorkbenchIssue) => {
  if (issue.noticeId) {
    void readNotice(issue.noticeId).catch(() => {
      /* 已读失败不阻断跳转 */
    })
    issue.noticeId = ''
    mutationSeq += 1
  }
  go(issuePath(issue))
}

const issueStatusLabel: Record<string, string> = {
  OPEN: '待处理',
  CLOSED: '已关闭'
}
const issueStatusTone: Record<string, string> = {
  OPEN: 'primary',
  CLOSED: 'success'
}

/* ------------------------------ 动态与催办 ------------------------------ */

const activityPath = (activity: { issueType: string; issueId: string }) =>
  `${activity.issueType === 'PROD' ? '/prod-issues' : '/bugs'}/${activity.issueId}`

const shortTime = (value: string) => {
  if (!value) return ''
  const [day, clock = ''] = value.split(' ')
  const current = now.value
  const yesterday = new Date(current)
  yesterday.setDate(current.getDate() - 1)
  if (day === isoOf(current)) return `今天 ${clock.slice(0, 5)}`
  if (day === isoOf(yesterday)) return `昨天 ${clock.slice(0, 5)}`
  const [, month, date] = day.split('-')
  return `${month}-${date} ${clock.slice(0, 5)}`
}

const monthDay = (value: string) => {
  const [, month, date] = String(value || '').split('-')
  return month && date ? `${Number(month)}月${Number(date)}日` : value
}

/** 催办行标题：当天的催办说「今日未提交」，往期的才是「待补填」 */
const reminderTitle = (item: WorkbenchReminder) =>
  item.logDate === isoOf(now.value) ? '今日日志未提交' : '日志待补填'

/** 卡里有当天催办时，底部按钮从「去补填」换成「去填报」 */
const hasTodayReminder = computed(() =>
  reminders.value.some((row) => row.logDate === isoOf(now.value))
)

const readOne = async (item: WorkbenchReminder) => {
  try {
    await readWorklogReminder(item.id)
    mutationSeq += 1
    if (!data.value) return
    data.value.reminders = data.value.reminders.filter((row) => row.id !== item.id)
    data.value.reminderTotal = Math.max(0, data.value.reminderTotal - 1)
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

const readAll = async () => {
  try {
    await readAllWorklogReminders()
    mutationSeq += 1
    if (data.value) {
      data.value.reminders = []
      data.value.reminderTotal = 0
    }
    ElMessage.success('催办已全部标记为已读')
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

/* ------------------------------ 跳转 ------------------------------ */

/** 支持 `/projects?create=1` 这类带查询串的站内跳转。 */
const go = (target: string) => {
  const [path, search] = target.split('?')
  if (!search) {
    router.push(path)
    return
  }
  router.push({ path, query: Object.fromEntries(new URLSearchParams(search)) })
}
</script>

<template>
  <div class="wb-stage">
    <Transition
      :name="switchTransition"
      @after-enter="onStageTransitionSettle"
      @enter-cancelled="onStageTransitionSettle"
    >
      <ExecWorkbench
        v-if="isExecLeader"
        :can-switch-view="canSwitchWorkbench"
        :view-mode="workbenchView"
        @switch-view="switchWorkbenchView"
      />
      <div v-else v-loading="loading" class="pms-page workbench">
    <!-- 问候区：身份 + 最高频写日志，快捷操作收成一行小按钮，不再占大块版面 -->
    <section class="pms-card hero">
      <div class="hero-top">
        <div class="hero-copy">
          <h1>{{ greeting }}，{{ store.profile?.realName || '同事' }}</h1>
          <p>{{ todayText }} · {{ subText }}</p>
        </div>
        <div class="hero-ops">
          <el-button
            v-if="store.has('worklog:create')"
            type="primary"
            :icon="NotebookPen"
            @click="go('/worklogs?create=1')"
          >
            写今日日志
          </el-button>
          <WorkbenchSwitchButton
            v-if="canSwitchWorkbench"
            :model-value="workbenchView"
            @update:model-value="switchWorkbenchView"
          />
          <el-button circle :icon="RefreshCw" :loading="loading" title="刷新" @click="refresh" />
        </div>
      </div>
      <div v-if="permittedActions.length" class="hero-actions">
        <span class="hero-actions-label">快捷操作</span>
        <button
          v-for="action in quickActions"
          :key="action.key"
          type="button"
          class="hero-action"
          :class="`is-${action.tone}`"
          @click="go(action.to)"
        >
          <component :is="action.icon" :size="14" :stroke-width="1.9" />
          {{ action.label }}
        </button>
        <button type="button" class="hero-config" @click="openQuickConfig">
          <Settings2 :size="13" :stroke-width="1.9" />
          自定义
        </button>
      </div>
    </section>

    <!-- 统计卡片：全部来自「与我相关」的聚合接口 -->
    <section class="stat-board" aria-label="我的统计">
      <button
        v-for="card in statCards"
        :key="card.key"
        type="button"
        class="stat"
        @click="go(card.to)"
      >
        <span class="stat-top">
          <span class="stat-icon" :class="`is-${card.tone}`">
            <component :is="card.icon" :size="15" :stroke-width="1.85" />
          </span>
          {{ card.label }}
        </span>
        <span class="stat-value">{{ card.value }}</span>
        <span class="stat-sub">{{ card.sub }}</span>
      </button>
    </section>

    <div class="board">
      <div class="board-main">
        <!-- 我正在参与的项目 -->
        <section class="pms-card">
          <div class="pms-card-head">
            <span class="title">
              <FolderKanban :size="15" :stroke-width="1.9" />
              我正在参与的项目
            </span>
            <button class="head-link" type="button" @click="go('/projects?scope=member')">
              共 {{ stats?.projectActive ?? 0 }} 个
              <ArrowRight :size="13" :stroke-width="1.9" />
            </button>
          </div>

          <div v-if="projects.length" class="project-list">
            <button
              v-for="project in projects"
              :key="project.id"
              type="button"
              class="project-row"
              @click="openProject(project)"
            >
              <span
                class="project-health"
                :class="`is-${healthTone(project.health)}`"
                :title="`健康度：${project.health}`"
              ></span>
              <span class="project-copy">
                <span class="project-title">
                  <b>{{ project.name }}</b>
                  <span v-if="project.noticeId" class="new-chip">新</span>
                  <span v-if="project.overdueDays" class="delay-chip">
                    延期 {{ project.overdueDays }} 天
                  </span>
                </span>
                <span class="project-meta">
                  {{ project.code }} · {{ project.myRole }}
                  <template v-if="project.pmName"> · PM {{ project.pmName }}</template>
                  <span class="project-due" :class="{ 'is-over': project.overdueDays }">
                    · 截止 {{ project.planEnd ? project.planEnd.slice(5) : '—' }}
                  </span>
                </span>
              </span>
              <span
                class="project-metric"
                :class="{ 'is-alert': project.bugOpen > 0 }"
                :title="`未关闭 Bug ${project.bugOpen} 个`"
              >
                <b>{{ project.bugOpen }}</b>
                <em>Bug</em>
              </span>
              <span
                class="project-metric is-prod"
                :class="{ 'is-alert': project.prodOpen > 0 }"
                :title="`未关闭生产问题 ${project.prodOpen} 个`"
              >
                <b>{{ project.prodOpen }}</b>
                <em>生产</em>
              </span>
              <span class="project-progress">
                <span class="project-track">
                  <i
                    :class="`is-${healthTone(project.health)}`"
                    :style="{ width: `${clamp(project.progress)}%` }"
                  ></i>
                </span>
                <b>{{ Math.round(project.progress) }}%</b>
              </span>
              <span class="mini-tag" :class="`is-${statusTone(project.status)}`">
                {{ statusLabel(project.status) }}
              </span>
            </button>
          </div>
          <p v-else class="card-empty">还没有参与中的项目，去项目周期看看。</p>
        </section>

        <!-- 我负责的 Bug / 生产问题 -->
        <section class="pms-card">
          <div class="pms-card-head">
            <span class="title">
              <Bug :size="15" :stroke-width="1.9" />
              我负责的问题
            </span>
            <span class="pms-note">按严重程度排序，只看未关闭</span>
          </div>

          <div class="issue-toolbar">
            <div class="seg">
              <button
                type="button"
                :class="{ 'is-active': issueTab === 'BUG' }"
                @click="issueTab = 'BUG'"
              >
                <span class="seg-dot is-bug"></span>
                Bug <b>{{ stats?.bugOpen ?? 0 }}</b>
              </button>
              <button
                type="button"
                :class="{ 'is-active': issueTab === 'PROD' }"
                @click="issueTab = 'PROD'"
              >
                <span class="seg-dot is-prod"></span>
                生产问题 <b>{{ stats?.prodOpen ?? 0 }}</b>
              </button>
            </div>
            <button class="head-link" type="button" @click="go(`${issueBasePath}?scope=MINE_OWNER`)">
              查看全部
              <ArrowRight :size="13" :stroke-width="1.9" />
            </button>
          </div>

          <div v-if="issueRows.length" class="issue-list">
            <button
              v-for="issue in issueRows"
              :key="issue.id"
              type="button"
              class="issue-row"
              @click="openIssue(issue)"
            >
              <span class="sev-dot" :class="`is-${issue.severity.toLowerCase()}`"></span>
              <span class="issue-copy">
                <b>
                  <span v-if="issue.noticeId" class="new-chip">新</span>
                  {{ issue.issueNo }} · {{ issue.title }}
                </b>
                <span>
                  {{ issue.projectName || '未关联项目' }}
                  <template v-if="issue.updateTime"> · 更新 {{ shortTime(issue.updateTime) }}</template>
                </span>
              </span>
              <span class="issue-tags">
                <span v-if="Number(issue.overdueDays || 0) > 0" class="issue-overdue">
                  超期 {{ issue.overdueDays }} 天
                </span>
                <span class="mini-tag" :class="`is-${issueStatusTone[issue.status]}`">
                  {{ issueStatusLabel[issue.status] || issue.status }}
                </span>
              </span>
            </button>
          </div>
          <p v-else class="card-empty">
            当前没有指派给你的未关闭{{ issueTab === 'BUG' ? ' Bug' : '生产问题' }}。
          </p>
        </section>
      </div>

      <aside class="board-side">
        <!-- 只保留真正需要我确认/审批的事项；没有就不占一张空卡 -->
        <section v-if="pendingTodos.length" class="pms-card">
          <div class="pms-card-head">
            <span class="title">
              <ClipboardList :size="15" :stroke-width="1.9" />
              待你确认
            </span>
            <span class="pms-note">{{ pendingTodos.length }} 项</span>
          </div>

          <div class="pending-list">
            <button
              v-for="item in pendingTodos"
              :key="item.key"
              type="button"
              class="pending-row"
              @click="go(item.path)"
            >
              <span class="pending-icon" :class="`is-${item.tone}`">
                <component :is="todoIcon(item.key)" :size="14" :stroke-width="1.8" />
              </span>
              <span class="pending-copy">
                <b>{{ item.label }}</b>
                <span>{{ item.desc }}</span>
              </span>
              <span class="pending-count" :class="`is-${item.tone}`">{{ item.count }}</span>
            </button>
          </div>
        </section>

        <!-- 日志催办：待补填的日志独立成卡，没催办时整卡不出现 -->
        <section v-if="reminderTotal" class="pms-card">
          <div class="pms-card-head">
            <span class="title">
              <NotebookPen :size="15" :stroke-width="1.9" />
              日志催办
            </span>
            <span class="reminder-count">{{ reminderTotal }}</span>
            <button v-if="reminderTotal > 1" type="button" class="text-btn head-action" @click="readAll">
              全部已读
            </button>
          </div>

          <div
            v-for="item in reminders.slice(0, 3)"
            :key="item.id"
            class="reminder-row"
            :title="item.content"
          >
            <span class="reminder-date">{{ monthDay(item.logDate) }}</span>
            <span class="reminder-copy">
              <b>{{ reminderTitle(item) }}</b>
              <span>{{ item.content }}</span>
            </span>
            <button type="button" class="text-btn" @click="readOne(item)">知道了</button>
          </div>
          <button type="button" class="reminder-more" @click="go('/worklogs?reminders=1')">
            {{ hasTodayReminder ? '去填报' : '去补填' }}
            <ArrowRight :size="13" :stroke-width="1.9" />
          </button>
        </section>

        <!-- 最新动态：所有人都能在「与我相关 / 全公司」之间切换 -->
        <section class="pms-card">
          <div class="pms-card-head">
            <span class="title">
              <Zap :size="15" :stroke-width="1.9" />
              最新动态
            </span>
            <div class="feed-scope">
              <button
                type="button"
                :class="{ 'is-active': activityScope === 'mine' }"
                @click="switchActivityScope('mine')"
              >
                与我相关
              </button>
              <button
                type="button"
                :class="{ 'is-active': activityScope === 'company' }"
                @click="switchActivityScope('company')"
              >
                全公司
              </button>
            </div>
          </div>

          <div v-loading="feedLoading" class="feed-box">
            <div v-if="activities.length" class="feed">
              <button
                v-for="activity in activities"
                :key="activity.id"
                type="button"
                class="feed-item"
                @click="go(activityPath(activity))"
              >
                <span class="feed-dot" :class="`is-${activity.tone}`"></span>
                <span class="feed-copy">
                  <span class="feed-line">
                    <b>{{ activity.operatorName }}</b>
                    {{ activity.action }}
                    <i :class="activity.issueType === 'PROD' ? 'is-prod' : 'is-bug'">
                      {{ activity.typeLabel }}
                    </i>
                    <em>{{ issueNoText(activity.issueNo) }}</em>
                  </span>
                  <span class="feed-title">{{ activity.title }}</span>
                </span>
                <span class="feed-time">{{ shortTime(activity.time) }}</span>
              </button>
            </div>
            <p v-else-if="!feedLoading" class="card-empty">暂无动态。</p>
            <button
              v-if="activities.length >= 8 && !feedLoading"
              type="button"
              class="feed-more-btn"
              @click="openFeedMore"
            >
              查看更多
              <ArrowRight :size="12" :stroke-width="2" />
            </button>
          </div>
        </section>
      </aside>
    </div>

    <el-drawer v-model="feedMoreVisible" title="最新动态" size="min(520px, 94vw)" class="pms-drawer-flush">
      <div class="feed-more">
        <div class="feed-more-bar">
          <div class="feed-scope">
            <button
              type="button"
              :class="{ 'is-active': activityScope === 'mine' }"
              @click="switchActivityScope('mine')"
            >
              与我相关
            </button>
            <button
              type="button"
              :class="{ 'is-active': activityScope === 'company' }"
              @click="switchActivityScope('company')"
            >
              全公司
            </button>
          </div>
        </div>
        <div v-loading="feedMoreLoading" class="feed-box">
          <div v-if="feedMoreActivities.length" class="feed">
            <button
              v-for="activity in feedMoreActivities"
              :key="activity.id"
              type="button"
              class="feed-item"
              @click="goFromFeedMore(activity)"
            >
              <span class="feed-dot" :class="`is-${activity.tone}`"></span>
              <span class="feed-copy">
                <span class="feed-line">
                  <b>{{ activity.operatorName }}</b>
                  {{ activity.action }}
                  <i :class="activity.issueType === 'PROD' ? 'is-prod' : 'is-bug'">
                    {{ activity.typeLabel }}
                  </i>
                  <em>{{ issueNoText(activity.issueNo) }}</em>
                </span>
                <span class="feed-title">{{ activity.title }}</span>
              </span>
              <span class="feed-time">{{ shortTime(activity.time) }}</span>
            </button>
          </div>
          <p v-else-if="!feedMoreLoading" class="card-empty">暂无动态。</p>
        </div>
      </div>
    </el-drawer>

    <el-dialog
      v-model="quickConfigVisible"
      title="自定义快捷操作"
      width="min(560px, 94vw)"
      :close-on-click-modal="false"
    >
      <p class="quick-config-tip">
        勾选要显示在工作台的快捷入口，最多 {{ quickLimit }} 个。
      </p>
      <el-checkbox-group v-model="quickDraft" :max="quickLimit" class="quick-picker">
        <el-checkbox
          v-for="action in permittedActions"
          :key="action.key"
          :value="action.key"
          class="quick-pick"
        >
          <span class="quick-pick-main">
            <component :is="action.icon" :size="14" :stroke-width="1.9" />
            {{ action.label }}
          </span>
          <span v-if="defaultActionKeys.includes(action.key)" class="quick-pick-tag">推荐</span>
        </el-checkbox>
      </el-checkbox-group>
      <template #footer>
        <div class="quick-config-foot">
          <el-button
            link
            type="primary"
            :disabled="!customQuickKeys"
            @click="restoreQuickConfig"
          >
            恢复角色默认
          </el-button>
          <span class="quick-config-count">已选 {{ quickDraft.length }} / {{ permittedActions.length }}</span>
          <el-button @click="quickConfigVisible = false">取消</el-button>
          <el-button type="primary" @click="saveQuickConfig">保存</el-button>
        </div>
      </template>
    </el-dialog>

  </div>
    </Transition>
  </div>
</template>

<style scoped>
/* ------------------------------ 页头 ------------------------------ */
.hero {
  padding: 16px 18px 14px;
  border-color: #dfe7f3;
  background: linear-gradient(120deg, #f7faff 0%, #ffffff 56%);
}

.hero-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px 20px;
}

.hero-copy {
  min-width: 0;
}

.hero-copy h1 {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
  letter-spacing: -0.01em;
  color: var(--pms-text);
}

.hero-copy p {
  margin: 6px 0 0;
  font-size: 12.5px;
  color: var(--pms-text-3);
}

.hero-ops {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.hero-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px dashed var(--pms-line);
}

.hero-actions-label {
  margin-right: 2px;
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--pms-text-3);
}

.hero-action {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px 5px 8px;
  border: 1px solid var(--pms-line);
  border-radius: 999px;
  background: var(--pms-surface);
  color: var(--pms-text-2);
  font-family: inherit;
  font-size: 12px;
  line-height: 1;
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    color 0.15s ease,
    background-color 0.15s ease,
    transform 0.15s ease;
}

.hero-action svg {
  color: var(--pms-primary);
}

.hero-action:hover {
  border-color: var(--pms-brand-line);
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
  transform: translateY(-1px);
}

.hero-action.is-danger svg {
  color: var(--pms-danger);
}

.hero-action.is-warning svg {
  color: var(--pms-warn);
}

.hero-action.is-teal svg {
  color: var(--pms-ok);
}

.hero-action.is-purple svg {
  color: var(--pms-purple-text);
}

.hero-config {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-left: 2px;
  padding: 5px 8px;
  border: 1px dashed var(--pms-line);
  border-radius: 999px;
  background: transparent;
  color: var(--pms-text-3);
  font-family: inherit;
  font-size: 11.5px;
  line-height: 1;
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    color 0.15s ease;
}

.hero-config:hover {
  border-color: var(--pms-brand-line);
  color: var(--pms-primary);
}

/* ------------------------------ 快捷操作设置 ------------------------------ */

.quick-config-tip {
  margin: 0 0 14px;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--pms-text-3);
}

.quick-picker {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.quick-pick {
  width: 100%;
  height: auto;
  margin-right: 0;
  padding: 9px 10px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  box-sizing: border-box;
}

.quick-pick.is-checked {
  border-color: var(--pms-brand-line);
  background: var(--pms-primary-weak);
}

.quick-pick :deep(.el-checkbox__label) {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
  padding-left: 8px;
}

.quick-pick-main {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  font-size: 12.5px;
  color: var(--pms-text);
}

.quick-pick-main svg {
  flex: none;
  color: var(--pms-primary);
}

.quick-pick-tag {
  flex: none;
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--pms-primary-weak);
  color: var(--pms-primary);
  font-size: 10.5px;
  line-height: 1.5;
}

.quick-config-foot {
  display: flex;
  align-items: center;
  gap: 10px;
}

.quick-config-count {
  margin-left: auto;
  font-size: 12px;
  color: var(--pms-text-3);
}

@media (max-width: 560px) {
  .quick-picker {
    grid-template-columns: minmax(0, 1fr);
  }
}

/* ------------------------------ 卡片标题 ------------------------------ */
/* 标题比全局再大一档，图标收进淡蓝方块，避免小灰字被内容淹没 */
.pms-card-head {
  margin-bottom: 12px;
  padding-bottom: 9px;
  border-bottom: 1px solid var(--pms-line-soft);
  font-size: 15.5px;
  font-weight: 700;
  color: var(--pms-text);
}

.pms-card-head .title svg {
  box-sizing: content-box;
  padding: 4px;
  border-radius: 7px;
  background: var(--pms-primary-weak);
  color: var(--pms-primary);
}

/* ------------------------------ 统计卡片 ------------------------------ */
.stat-board {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}

.stat {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  padding: 13px 15px 14px;
  border: 1px solid var(--pms-line);
  border-radius: var(--pms-radius);
  background: var(--pms-surface);
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease;
}

.stat:hover {
  border-color: var(--pms-brand-line);
  box-shadow: 0 8px 20px -16px rgba(29, 43, 69, 0.5);
}

.stat-top {
  display: flex;
  align-items: center;
  gap: 7px;
  overflow: hidden;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--pms-text-2);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stat-icon {
  flex: none;
  width: 24px;
  height: 24px;
  display: grid;
  place-items: center;
  border-radius: 7px;
  background: var(--pms-primary-weak);
  color: var(--pms-primary);
}

.stat-icon.is-danger {
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
}

.stat-icon.is-warning {
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.stat-icon.is-teal {
  background: var(--pms-ok-weak);
  color: var(--pms-ok);
}

.stat-icon.is-purple {
  background: var(--pms-purple-weak);
  color: var(--pms-purple-text);
}

.stat-value {
  margin-top: 3px;
  font-size: 26px;
  font-weight: 600;
  line-height: 1.15;
  letter-spacing: -0.02em;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.stat-sub {
  overflow: hidden;
  font-size: 11.5px;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* ------------------------------ 主体两栏 ------------------------------ */
.board {
  display: grid;
  grid-template-columns: minmax(0, 1.65fr) minmax(0, 1fr);
  align-items: start;
  gap: 14px;
}

.board-main,
.board-side {
  display: grid;
  gap: 14px;
  min-width: 0;
}

.board .pms-card {
  margin-bottom: 0;
}

.head-link {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  margin-left: auto;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--pms-primary);
  font-family: inherit;
  font-size: 12px;
  cursor: pointer;
}

.head-link:hover {
  color: var(--pms-primary-deep);
}

.card-empty {
  margin: 4px 0 2px;
  padding: 10px 0;
  font-size: 12.5px;
  color: var(--pms-text-3);
}

/* ------------------------------ 项目列表 ------------------------------ */
.project-list {
  display: grid;
  gap: 2px;
}

.project-row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-width: 0;
  padding: 10px 8px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.project-row:hover {
  background: #f4f8ff;
}

.project-health {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--pms-text-3);
}

.project-health.is-danger {
  background: var(--pms-red);
}

.project-health.is-warning {
  background: var(--pms-orange);
}

.project-health.is-success {
  background: var(--pms-teal);
}

.project-copy {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.project-title {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.project-title b {
  overflow: hidden;
  min-width: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 未读指派：轻量「新」标记，点开条目后消失 */
.new-chip {
  flex: none;
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
  font-size: 10px;
  font-weight: 600;
  line-height: 1.5;
}

.issue-copy .new-chip {
  margin-right: 4px;
}

/* 延期是项目行最需要第一眼看到的信息，用红色胶囊跟在项目名后 */
.delay-chip {
  flex: none;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1.5;
  white-space: nowrap;
}

.project-meta {
  overflow: hidden;
  font-size: 11.5px;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.project-due {
  font-variant-numeric: tabular-nums;
}

.project-due.is-over {
  color: var(--pms-danger);
  font-weight: 600;
}

/* 项目行上的 Bug / 生产问题计数：0 条保持灰色，有数量才着色 */
.project-metric {
  flex: none;
  width: 38px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0;
}

.project-metric b {
  font-size: 13px;
  font-weight: 600;
  line-height: 1.2;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.project-metric em {
  font-style: normal;
  font-size: 10px;
  line-height: 1.3;
  color: var(--pms-text-3);
}

.project-metric.is-alert b {
  color: var(--pms-danger);
}

.project-metric.is-prod.is-alert b {
  color: var(--pms-warn);
}

.project-progress {
  flex: none;
  width: 130px;
  display: flex;
  align-items: center;
  gap: 8px;
}

.project-track {
  flex: 1;
  height: 5px;
  overflow: hidden;
  border-radius: 3px;
  background: var(--pms-line-soft);
}

.project-track i {
  display: block;
  height: 100%;
  border-radius: 3px;
  background: var(--pms-primary);
}

.project-track i.is-danger {
  background: var(--pms-red);
}

.project-track i.is-warning {
  background: var(--pms-orange);
}

.project-track i.is-success {
  background: var(--pms-teal);
}

.project-progress b {
  width: 34px;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--pms-text-2);
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.mini-tag {
  flex: none;
  padding: 2px 7px;
  border: 1px solid var(--pms-line);
  border-radius: 999px;
  background: #f7f9fc;
  color: var(--pms-text-3);
  font-size: 11px;
  line-height: 1.4;
  white-space: nowrap;
}

.mini-tag.is-primary {
  border-color: var(--pms-brand-line);
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.mini-tag.is-success {
  border-color: var(--pms-teal-line);
  background: var(--pms-ok-weak);
  color: var(--pms-ok);
}

.mini-tag.is-warning {
  border-color: var(--pms-warn-line);
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.mini-tag.is-danger {
  border-color: var(--pms-danger-line);
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
}

/* ------------------------------ 问题列表 ------------------------------ */
.issue-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}

.seg {
  display: inline-flex;
  padding: 2px;
  border-radius: 8px;
  background: #f2f5fb;
}

.seg button {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 10px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--pms-text-3);
  font-family: inherit;
  font-size: 12px;
  cursor: pointer;
  transition:
    background-color 0.15s ease,
    color 0.15s ease;
}

.seg button b {
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

/* 页签前的类型圆点，和动态里的标签同一套颜色 */
.seg-dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
}

.seg-dot.is-bug {
  background: var(--pms-red);
}

.seg-dot.is-prod {
  background: var(--pms-orange);
}

.seg button.is-active {
  background: var(--pms-surface);
  color: var(--pms-text);
  box-shadow: 0 1px 3px rgba(29, 43, 69, 0.12);
}

.issue-list {
  display: grid;
  gap: 2px;
}

.issue-row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-width: 0;
  padding: 10px 8px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.issue-row:hover {
  background: #f4f8ff;
}

.sev-dot {
  flex: none;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--pms-text-3);
}

.sev-dot.is-urgent,
.sev-dot.is-high {
  background: var(--pms-red);
}

.sev-dot.is-medium {
  background: var(--pms-orange);
}

.issue-copy {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.issue-copy b {
  overflow: hidden;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.issue-copy span {
  overflow: hidden;
  font-size: 11.5px;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.issue-tags {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

/* 超期是问题行第一眼要看到的警示，用红色胶囊放在状态标签前 */
.issue-overdue {
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1.5;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

/* ------------------------------ 待你确认 ------------------------------ */
.pending-list {
  display: grid;
  gap: 2px;
}

.pending-row {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  min-width: 0;
  padding: 8px 6px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.pending-row:hover {
  background: #f4f8ff;
}

.pending-icon {
  flex: none;
  width: 26px;
  height: 26px;
  display: grid;
  place-items: center;
  border-radius: 7px;
  background: var(--pms-primary-weak);
  color: var(--pms-primary);
}

.pending-icon.is-warning {
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.pending-icon.is-danger {
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
}

.pending-copy {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.pending-copy b {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--pms-text);
}

.pending-copy span {
  overflow: hidden;
  font-size: 11px;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pending-count {
  flex: none;
  min-width: 20px;
  height: 18px;
  display: inline-grid;
  place-items: center;
  padding: 0 5px;
  border-radius: 999px;
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
  font-size: 11px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.pending-count.is-warning {
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.pending-count.is-danger {
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
}

/* 催办卡：数量用琥珀色徽标，和日志/警示语义一致 */
.reminder-count {
  display: inline-grid;
  place-items: center;
  min-width: 20px;
  height: 19px;
  margin-left: -2px;
  padding: 0 6px;
  border-radius: 999px;
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
  font-size: 11px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.head-action {
  margin-left: auto;
}

.text-btn {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--pms-primary);
  font-family: inherit;
  font-size: 11.5px;
  font-weight: 400;
  cursor: pointer;
}

.text-btn:hover {
  color: var(--pms-primary-deep);
  text-decoration: underline;
}

.reminder-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 0;
}

.reminder-date {
  flex: none;
  padding: 2px 6px;
  border-radius: 5px;
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
  font-size: 10.5px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.reminder-copy {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.reminder-copy b {
  font-size: 12px;
  font-weight: 600;
  color: var(--pms-text-2);
}

.reminder-copy span {
  overflow: hidden;
  font-size: 11px;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.reminder-more {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  margin-top: 4px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--pms-primary);
  font-family: inherit;
  font-size: 12px;
  cursor: pointer;
}

.reminder-more:hover {
  color: var(--pms-primary-deep);
}

/* ------------------------------ 最新动态 ------------------------------ */
/* 动态范围切换：小分段控件，不抢标题的视觉重量 */
.feed-scope {
  display: inline-flex;
  gap: 2px;
  margin-left: auto;
  padding: 2px;
  border-radius: 7px;
  background: #f2f5fb;
}

.feed-scope button {
  padding: 3px 8px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--pms-text-3);
  font-family: inherit;
  font-size: 11.5px;
  line-height: 1.4;
  cursor: pointer;
  transition:
    background-color 0.15s ease,
    color 0.15s ease;
}

.feed-scope button.is-active {
  background: var(--pms-surface);
  color: var(--pms-text);
  box-shadow: 0 1px 2px rgba(29, 43, 69, 0.12);
}

.feed-box {
  min-height: 64px;
}

.feed {
  display: grid;
  gap: 1px;
}

.feed-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  width: 100%;
  min-width: 0;
  padding: 7px 6px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.feed-item:hover {
  background: #f4f8ff;
}

.feed-dot {
  flex: none;
  width: 6px;
  height: 6px;
  margin-top: 6px;
  border-radius: 50%;
  background: var(--pms-text-3);
}

.feed-dot.is-primary {
  background: var(--pms-primary);
}

.feed-dot.is-success {
  background: var(--pms-teal);
}

.feed-dot.is-warning {
  background: var(--pms-orange);
}

.feed-dot.is-danger {
  background: var(--pms-red);
}

.feed-dot.is-purple {
  background: var(--pms-purple);
}

.feed-copy {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.feed-line {
  overflow: hidden;
  font-size: 12px;
  color: var(--pms-text-2);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.feed-line b {
  font-weight: 600;
  color: var(--pms-text);
}

.feed-line i {
  margin: 0 3px;
  padding: 1px 5px;
  border-radius: 4px;
  font-size: 10.5px;
  font-style: normal;
}

/* Bug 与生产问题用两种底色区分：红=缺陷，琥珀=线上问题 */
.feed-line i.is-bug {
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
}

.feed-line i.is-prod {
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.feed-line em {
  color: var(--pms-text-3);
  font-size: 11px;
  font-style: normal;
  font-variant-numeric: tabular-nums;
}

.feed-title {
  overflow: hidden;
  font-size: 11px;
  color: var(--pms-primary);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.feed-time {
  flex: none;
  padding-top: 2px;
  font-size: 10.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.feed-more-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  width: 100%;
  margin-top: 4px;
  padding: 7px 4px 2px;
  border: 0;
  border-top: 1px solid var(--pms-line-soft);
  background: transparent;
  color: var(--pms-text-2);
  font-family: inherit;
  font-size: 12px;
  cursor: pointer;
  transition: color 0.15s ease;
}

.feed-more-btn:hover {
  color: var(--pms-primary-deep);
}

.feed-more {
  padding: 4px 20px 20px;
}

.feed-more-bar {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 12px;
}

.feed-more-bar .feed-scope {
  margin-left: 0;
}

.feed-more .feed-item {
  padding: 9px 6px;
}

.feed-more .feed-title {
  white-space: normal;
  line-height: 1.5;
}

@media (max-width: 768px) {
  .feed-more {
    padding: 4px 14px 16px;
  }
}

/* ------------------------------ 响应式 ------------------------------ */
@media (max-width: 1180px) {
  .board {
    grid-template-columns: minmax(0, 1fr);
  }

  .board-side {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    align-items: start;
  }
}

@media (max-width: 1024px) {
  .stat-board {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 860px) {
  .board-side {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 768px) {
  .hero {
    padding: 14px 14px 12px;
  }

  .hero-copy h1 {
    font-size: 18px;
  }

  .hero-ops {
    width: 100%;
    margin-left: 0;
  }

  .stat-board {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .stat {
    padding: 12px 13px;
  }

  .stat-value {
    font-size: 22px;
  }

  .project-progress {
    display: none;
  }

  .project-metric {
    width: 34px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .hero-action,
  .stat,
  .project-row,
  .issue-row,
  .pending-row,
  .feed-item {
    transition: none;
  }
}
</style>

<style>
/* ---------------- 工作台切换过渡（纯水平整幅滑入覆盖） ---------------- */
.wb-stage {
  position: relative;
  /* 只裁横向滑出画布的溢出，不碰纵向（不设高度锁定），内容多高就显示多高 */
  overflow-x: clip;
  --wb-slide-dur: 0.4s;
  --wb-slide-ease: cubic-bezier(0.4, 0, 0.2, 1);
}

/* 新页面保持在正常文档流：高度随自身实时数据自然增长，绝不会裁掉底部 */
.wb-push-fwd-enter-active,
.wb-push-back-enter-active {
  position: relative;
  z-index: 2;
  background: var(--pms-bg, #f4f7fc);
  transition: transform var(--wb-slide-dur) var(--wb-slide-ease);
  will-change: transform;
}

/* 旧页面垫在下方轻微退开并短暂淡出，不抢主体滑入 */
.wb-push-fwd-leave-active,
.wb-push-back-leave-active {
  position: absolute;
  top: 0;
  left: 0;
  z-index: 1;
  width: 100%;
  box-sizing: border-box;
  pointer-events: none;
  transition: transform 0.28s ease, opacity 0.2s ease-out;
}

/* 个人 -> 公司：从右侧屏幕外整幅水平滑入（全程不透明、无阴影卡片感） */
.wb-push-fwd-enter-from {
  transform: translate3d(100%, 0, 0);
}

.wb-push-fwd-enter-to {
  transform: translate3d(0, 0, 0);
}

.wb-push-fwd-leave-from {
  transform: translate3d(0, 0, 0);
  opacity: 1;
}

.wb-push-fwd-leave-to {
  transform: translate3d(-12%, 0, 0);
  opacity: 0;
}

/* 公司 -> 个人：反向从左侧水平滑回 */
.wb-push-back-enter-from {
  transform: translate3d(-100%, 0, 0);
}

.wb-push-back-enter-to {
  transform: translate3d(0, 0, 0);
}

.wb-push-back-leave-from {
  transform: translate3d(0, 0, 0);
  opacity: 1;
}

.wb-push-back-leave-to {
  transform: translate3d(12%, 0, 0);
  opacity: 0;
}

@media (prefers-reduced-motion: reduce) {
  .wb-push-fwd-enter-active,
  .wb-push-back-enter-active,
  .wb-push-fwd-leave-active,
  .wb-push-back-leave-active {
    transition-duration: 0.01s !important;
  }
}
</style>
