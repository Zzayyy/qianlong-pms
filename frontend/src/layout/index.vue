<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, provide, reactive, ref, watch, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  BarChart3,
  Bell,
  Briefcase,
  Building2,
  ChevronDown,
  ChevronRight,
  ClipboardList,
  ClipboardCheck,
  CloudRain,
  Dices,
  EyeOff,
  FileText,
  FolderKanban,
  GitPullRequest,
  House,
  KeyRound,
  LayoutDashboard,
  LogOut,
  Mail,
  Menu,
  Network,
  NotebookPen,
  Package,
  PanelLeftClose,
  PanelLeftOpen,
  ScrollText,
  Settings2,
  Shapes,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
  Snowflake,
  Sparkles,
  TreePine,
  UserRound,
  Users,
  Waves,
  X
} from 'lucide-vue-next'
import TopbarAtmosphere from '@/components/TopbarAtmosphere.vue'
import {
  changePassword,
  listNotices,
  logout,
  noticeUnreadCount,
  readAllNotices,
  readNotice,
  updateMyProfile,
  type NoticeItem
} from '@/api'
import { firstAccessiblePath } from '@/router'
import { noticeRouteOf } from '@/utils/notice'
import { pageTitleOf } from '@/utils/pageTitle'
import { useUserStore } from '@/stores/user'

interface NavLeaf {
  path: string
  label: string
  icon: Component
  /** 为空表示登录即可访问（如个人收件箱） */
  permission?: string
  /** 需同时满足的权限（如无日志填报的只读账号不展示周报总结工作台） */
  allPermissions?: string[]
}

interface NavSection {
  key: string
  label: string
  items: NavLeaf[]
}

interface TabItem {
  path: string
  label: string
  icon: Component
}

const route = useRoute()
const router = useRouter()
const store = useUserStore()

/** 客户中心按权限动态命名：无客户查看权限时实际只有原始需求，菜单/页签统一显示「原始需求」。 */
const navLabel = (path: string, label: string) =>
  path === '/crm' && !store.has('crm:customer:view') ? '原始需求' : label

/* ---------------- 顶栏氛围特效 ---------------- */
const FX_THEMES = ['stars', 'snow', 'rain', 'aurora', 'ambient', 'christmas', 'off'] as const
type FxTheme = (typeof FX_THEMES)[number]
/** 每日随机：按日期固定当天主题，同一天刷新不变，换天才重新抽 */
const FX_DAILY = 'daily'
type FxMode = FxTheme | typeof FX_DAILY
const FX_DAILY_POOL: FxTheme[] = ['stars', 'snow', 'rain', 'aurora', 'ambient', 'christmas']
const FX_THEME_KEY = 'pms:header-fx'
const FX_DAILY_KEY = 'pms:header-fx-daily'

const isFxTheme = (value: string): value is FxTheme =>
  (FX_THEMES as readonly string[]).includes(value)
const isFxMode = (value: string): value is FxMode =>
  value === FX_DAILY || isFxTheme(value)
const isPoolTheme = (value: string): value is FxTheme =>
  (FX_DAILY_POOL as readonly string[]).includes(value)

/** 本地记住上次选的特效主题，读不到（隐身模式等）就回到星尘 */
const readFxMode = (): FxMode => {
  try {
    const saved = window.localStorage.getItem(FX_THEME_KEY)
    if (saved && isFxMode(saved)) return saved
  } catch {
    /* 存储不可用时用默认值 */
  }
  return 'stars'
}

const pad2 = (value: number) => String(value).padStart(2, '0')
const todayText = () => {
  const now = new Date()
  return `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`
}

/**
 * 每日随机：同一天内保持同一个主题（刷新也不变），换天才重新抽一次。
 * 抽的时候避开上一次的主题，避免连续两天看起来“没换”。
 */
const resolveDailyTheme = (): FxTheme => {
  const today = todayText()
  try {
    const raw = window.localStorage.getItem(FX_DAILY_KEY)
    if (raw) {
      const saved = JSON.parse(raw) as { day?: string; theme?: string }
      if (saved.day === today && saved.theme && isPoolTheme(saved.theme)) return saved.theme
      const pool = FX_DAILY_POOL.filter((item) => item !== saved.theme)
      const picked = pool[Math.floor(Math.random() * pool.length)]
      window.localStorage.setItem(FX_DAILY_KEY, JSON.stringify({ day: today, theme: picked }))
      return picked
    }
  } catch {
    /* 存储不可用就退回临时随机 */
  }
  const picked = FX_DAILY_POOL[Math.floor(Math.random() * FX_DAILY_POOL.length)]
  try {
    window.localStorage.setItem(FX_DAILY_KEY, JSON.stringify({ day: today, theme: picked }))
  } catch {
    /* 忽略 */
  }
  return picked
}

const initialMode = readFxMode()
const fxMode = ref<FxMode>(initialMode)
const fxTheme = ref<FxTheme>(initialMode === FX_DAILY ? resolveDailyTheme() : initialMode)

const setFxTheme = (command: string | number | object) => {
  const next = String(command)
  if (!isFxMode(next)) return
  fxMode.value = next
  fxTheme.value = next === FX_DAILY ? resolveDailyTheme() : next
  try {
    window.localStorage.setItem(FX_THEME_KEY, next)
  } catch {
    /* 存储不可用时仅本次生效 */
  }
}

/* ---------------- 侧边导航结构 ---------------- */
const navSections: NavSection[] = [
  {
    key: 'overview',
    label: '概览',
    items: [
      // 工作台是登录后的默认落地页，不设权限点
      { path: '/home', label: '工作台', icon: House },
      { path: '/dashboard', label: '公司看板', icon: LayoutDashboard, permission: 'report:company:view' },
      { path: '/dept-board', label: '部门看板', icon: BarChart3, permission: 'report:dept:view' },
      { path: '/person-board', label: '人员看板', icon: UserRound, permission: 'report:person:view' }
    ]
  },
  {
    key: 'project',
    label: '项目',
    items: [
      { path: '/projects', label: '项目周期', icon: FolderKanban, permission: 'project:view' },
      { path: '/approvals', label: '项目审批', icon: ClipboardCheck, permission: 'project:approve' },
      // Bug 与生产问题共用一套页面，按类型过滤；高频在前，变更记录是留痕查询，放最后
      { path: '/bugs', label: 'Bug 列表', icon: ClipboardList, permission: 'issue:view' },
      { path: '/prod-issues', label: '生产问题', icon: ShieldAlert, permission: 'issue:view' },
      { path: '/changes', label: '项目变更记录', icon: GitPullRequest, permission: 'change:view' }
    ]
  },
  {
    key: 'crm',
    label: '客户',
    items: [
      { path: '/crm', label: '客户中心', icon: Briefcase, permission: 'crm:opp:view' },
      { path: '/products', label: '产品列表', icon: Package, permission: 'crm:product:view' }
    ]
  },
  {
    key: 'collab',
    label: '协同',
    items: [
      { path: '/worklogs', label: '工作日志', icon: NotebookPen, permission: 'worklog:view' },
      // 周报总结是生成/确认周报的工作台：公司领导无填报能力、只用周报统计，不重复展示
      { path: '/weeklies', label: '周报总结', icon: FileText, permission: 'weekly:view', allPermissions: ['worklog:create'] },
      { path: '/weekly-summary', label: '周报统计', icon: ClipboardList, permission: 'weekly:summary:view' },
      // 提示词配置：管理员/PMO 管全公司默认，部门领导管本部门
      { path: '/weekly-prompts', label: '周报提示词', icon: Settings2, permission: 'weekly:prompt:manage' }
    ]
  },
  {
    key: 'message',
    label: '消息',
    items: [
      // 个人收件箱统一放一组：站内消息与系统邮件常显，无需配置权限
      { path: '/messages', label: '我的消息', icon: Bell },
      { path: '/my-mails', label: '我的邮件', icon: Mail }
    ]
  },
  {
    key: 'org',
    label: '组织',
    items: [
      { path: '/users', label: '人员管理', icon: Users, permission: 'org:user:view' },
      { path: '/depts', label: '部门架构', icon: Network, permission: 'org:dept:view' }
    ]
  },
  {
    key: 'system',
    label: '系统',
    items: [
      { path: '/roles', label: '角色权限', icon: ShieldCheck, permission: 'org:role:view' },
      { path: '/configs', label: '规则参数', icon: SlidersHorizontal, permission: 'sys:config' },
      // 邮件中心是系统级配置（模板 / 发送记录 / 自动邮件），与个人「我的邮件」分开归类
      { path: '/mail', label: '邮件中心', icon: Mail, permission: 'sys:config' },
      { path: '/audit', label: '审计留痕', icon: ScrollText, permission: 'sys:log:view' }
    ]
  }
]

const visibleSections = computed(() =>
  navSections
    .map((section) => ({
      ...section,
      items: section.items
        .filter(
          (item) =>
            (!item.permission || store.has(item.permission)) &&
            (!item.allPermissions || item.allPermissions.every((code) => store.has(code)))
        )
        .map((item) => ({ ...item, label: navLabel(item.path, item.label) }))
    }))
    .filter((section) => section.items.length > 0)
)

const flatNav = computed(() =>
  visibleSections.value.flatMap((section) =>
    section.items.map((item) => ({ ...item, section: section.label, total: section.items.length }))
  )
)

/* ---------------- 断点与侧栏折叠 ---------------- */
const width = ref(window.innerWidth)
const onResize = () => {
  width.value = window.innerWidth
  if (width.value > 920) drawer.value = false
}
onMounted(() => {
  window.addEventListener('resize', onResize)
  window.addEventListener('pms-notice-change', loadUnread)
  loadUnread()
  noticeTimer = window.setInterval(loadUnread, 60000)
})
onUnmounted(() => {
  window.removeEventListener('resize', onResize)
  window.removeEventListener('pms-notice-change', loadUnread)
  if (noticeTimer) window.clearInterval(noticeTimer)
})

const isCompact = computed(() => width.value <= 920)
const isMobile = computed(() => width.value <= 768)
const collapsed = ref(false)
const drawer = ref(false)

const go = (path: string) => {
  drawer.value = false
  if (route.path !== path) router.push(path)
}

/** 导航高亮：详情页（如 /projects/:id）也归属到对应列表页的导航项。 */
const navActive = (path: string) => route.path === path || route.path.startsWith(`${path}/`)

/* ---------------- 面包屑 ---------------- */
/**
 * 当前页对应的导航项：精确命中优先，详情页（/projects/:id）通过 meta.parentPath 回挂到列表页，
 * 这样面包屑仍是「首页 > 项目 > 项目周期 > 项目名」四级结构。
 */
const crumbNav = computed(() => {
  const exact = flatNav.value.find((item) => item.path === route.path)
  if (exact) return { item: exact, exact: true }
  const parentPath = route.meta.parentPath as string | undefined
  const parent = parentPath ? flatNav.value.find((item) => item.path === parentPath) : undefined
  return parent ? { item: parent, exact: false } : null
})

const crumbs = computed(() => {
  // 工作台就是首页本身，不再显示「首页 > 工作台」这一层冗余
  if (route.path === '/home') return [{ label: '工作台' }]
  const items: { label: string; path?: string }[] = [{ label: '首页', path: '/home' }]
  const hit = crumbNav.value
  if (hit && hit.item.total > 1) {
    const first = visibleSections.value.find((entry) => entry.label === hit.item.section)?.items[0]
    items.push({ label: hit.item.section, path: first?.path })
  }
  // 详情页多推一层列表页，标题由页面加载数据后通过 setPageTitle 改成项目名
  if (hit && !hit.exact) items.push({ label: hit.item.label, path: hit.item.path })
  const title =
    pageTitleOf(route.path) || navLabel(route.path, (route.meta.title as string) || '')
  if (title) items.push({ label: title })
  return items
})

/* ---------------- 标签栏 ---------------- */
const tabs = ref<TabItem[]>([])
const tabbar = ref<HTMLElement | null>(null)

/**
 * keep-alive 白名单：缓存工作台、台账型业务页与看板，切回时保留视图并静默刷新；
 * 值与页面组件 `defineOptions({ name })` 保持一致，关闭标签后自动移出缓存。
 */
const KEEP_ALIVE_VIEWS: Record<string, string> = {
  '/home': 'HomePage',
  '/dashboard': 'DashboardPage',
  '/dept-board': 'ReportsPage',
  '/projects': 'ProjectsPage',
  '/bugs': 'IssuesPage',
  '/prod-issues': 'IssuesPage',
  '/approvals': 'ApprovalsPage',
  '/changes': 'ChangesPage',
  '/worklogs': 'WorklogsPage',
  '/weeklies': 'WeekliesPage',
  '/weekly-summary': 'WeeklySummaryPage',
  '/crm': 'CrmPage',
  '/person-board': 'PersonBoardPage'
}
const cachedViews = ref<string[]>([])

/** 项目详情（/projects/:id）复用列表页组件，按前缀归到同一个缓存名。 */
const cachedNameOf = (path: string): string | undefined =>
  KEEP_ALIVE_VIEWS[path] ?? (path.startsWith('/projects/') ? 'ProjectsPage' : undefined)

/** 按当前标签页同步缓存白名单（关闭标签时立即释放对应缓存）。 */
const syncCachedViews = () => {
  cachedViews.value = Array.from(
    new Set(
      tabs.value
        .map((tab) => cachedNameOf(tab.path))
        .filter((name): name is string => Boolean(name))
    )
  )
}

const iconOf = (path: string) => {
  if (path === '/403') return ShieldAlert
  const item = flatNav.value.find(
    (entry) => entry.path === path || path.startsWith(`${entry.path}/`)
  )
  if (item) return item.icon
  const parentPath = route.meta.parentPath as string | undefined
  return (
    (parentPath ? flatNav.value.find((entry) => entry.path === parentPath)?.icon : undefined) ??
    LayoutDashboard
  )
}

/** 标签页按账号持久化到 sessionStorage：浏览器刷新后恢复，新开窗口不沿用。 */
const tabsStorageKey = () => `pms:tabs:${store.profile?.username || 'guest'}`

const clearStoredTabs = () => {
  try {
    sessionStorage.removeItem(tabsStorageKey())
  } catch {
    /* 存储不可用时忽略 */
  }
}

const saveTabs = () => {
  try {
    const rows = tabs.value.map((tab) => ({
      path: tab.path,
      label: tabLabel(tab) || tab.label
    }))
    if (!rows.length) {
      sessionStorage.removeItem(tabsStorageKey())
      return
    }
    sessionStorage.setItem(tabsStorageKey(), JSON.stringify(rows))
  } catch {
    /* 存储不可用时忽略 */
  }
}

const restoreTabs = () => {
  let restored: TabItem[] = []
  try {
    const raw = sessionStorage.getItem(tabsStorageKey())
    const parsed = raw ? JSON.parse(raw) : []
    if (Array.isArray(parsed)) {
      const seen = new Set<string>()
      for (const item of parsed) {
        const path = String(item?.path || '')
        if (!path || seen.has(path)) continue
        seen.add(path)
        restored.push({
          path,
          label: String(item?.label || '') || path,
          icon: iconOf(path)
        })
      }
    }
  } catch {
    restored = []
  }
  // 工作台常驻第一个标签页：关掉其他页也有地方可回
  const home = restored.find((tab) => tab.path === '/home')
  const others = restored.filter((tab) => tab.path !== '/home')
  tabs.value = [home ?? { path: '/home', label: '工作台', icon: House }, ...others]
}

restoreTabs()
syncCachedViews()

/** 标签页不设上限，超出宽度时由标签栏横向滚动承载，避免前面的标签被悄悄顶掉。 */
const tabsOverflow = ref(false)
const syncTabsOverflow = () => {
  const el = tabbar.value
  if (el) tabsOverflow.value = el.scrollWidth > el.clientWidth + 1
}

const scrollActiveTab = () => {
  const bar = tabbar.value
  const el = bar?.querySelector<HTMLElement>('.tab.is-active')
  if (!bar || !el || bar.scrollWidth <= bar.clientWidth) return
  const pad = 16
  const left = el.offsetLeft
  const right = left + el.offsetWidth
  let target = bar.scrollLeft
  if (left - pad < bar.scrollLeft) target = Math.max(0, left - pad)
  else if (right + pad > bar.scrollLeft + bar.clientWidth) {
    target = right + pad - bar.clientWidth
  }
  if (target === bar.scrollLeft) return
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  bar.scrollTo({ left: target, behavior: reduce ? 'auto' : 'smooth' })
}

/** 标签栏支持鼠标滚轮横向滚动；触控板横向手势同样适用，滚到尽头时不拦截页面。 */
const onTabsWheel = (event: WheelEvent) => {
  const el = tabbar.value
  if (!el || el.scrollWidth <= el.clientWidth) return
  const raw =
    Math.abs(event.deltaX) > Math.abs(event.deltaY) ? event.deltaX : event.deltaY
  if (!raw) return
  const step =
    event.deltaMode === 1
      ? raw * 24
      : event.deltaMode === 2
        ? raw * el.clientWidth
        : raw
  const before = el.scrollLeft
  el.scrollLeft = before + step
  if (el.scrollLeft !== before) event.preventDefault()
}

const addTab = () => {
  if (!route.meta.title) return
  if (!tabs.value.some((tab) => tab.path === route.path)) {
    tabs.value.push({
      path: route.path,
      label: navLabel(route.path, route.meta.title as string),
      icon: iconOf(route.path)
    })
  }
  syncCachedViews()
  nextTick(() => {
    syncTabsOverflow()
    scrollActiveTab()
  })
}

watch(() => route.path, addTab, { immediate: true })

/**
 * 标签文案：页面若通过 `setPageTitle` 注册了标题（如项目详情用项目名），优先用它，
 * 这样同时打开多个项目标签时靠名字区分，而不是一排「项目详情」。
 */
const tabLabel = (tab: TabItem) => pageTitleOf(tab.path) || navLabel(tab.path, tab.label)

// 标签增删、关闭或页面自定义标题变化时，同步写入当前账号的会话缓存
watch(
  () => tabs.value.map((tab) => `${tab.path}|${tabLabel(tab)}`).join('\n'),
  () => {
    saveTabs()
    nextTick(syncTabsOverflow)
  }
)

const closeTab = (tab: TabItem) => {
  const index = tabs.value.findIndex((item) => item.path === tab.path)
  if (index < 0) return
  const isActive = route.path === tab.path
  tabs.value.splice(index, 1)
  syncCachedViews()
  if (isActive) {
    const next = tabs.value[index] ?? tabs.value[index - 1]
    go(next ? next.path : '/home')
  }
}

const closeCurrentTab = () => {
  const current = tabs.value.find((tab) => tab.path === route.path)
  if (current) closeTab(current)
  else go(route.meta.parentPath ? String(route.meta.parentPath) : '/home')
}

provide('closeCurrentTab', closeCurrentTab)

/* ---------------- 用户 ---------------- */
const realName = computed(() => store.profile?.realName || '未登录')
const username = computed(() => store.profile?.username || '')
const initial = computed(() => (realName.value || username.value || 'U').slice(0, 1).toUpperCase())
const homePath = computed(() => firstAccessiblePath((code) => store.has(code)))
const userSubtitle = computed(() => {
  const parts = [username.value, store.profile?.deptName].filter(Boolean)
  return parts.length ? parts.join(' · ') : '系统用户'
})
const profileRoleNames = computed(() => {
  const names = store.profile?.roleNames || []
  return names.length ? names : store.profile?.roles || []
})

/* ---------------- 标签右键菜单 ---------------- */
type TabCtxAction = 'refresh' | 'close' | 'others' | 'left' | 'right' | 'all'

/** 每个标签页的刷新计数：拼进 RouterView 的 key，变化即重建页面并重新拉取数据。 */
const tabRefresh = reactive<Record<string, number>>({})

const ctxMenu = reactive({ visible: false, x: 0, y: 0, tab: null as TabItem | null })
const ctxMenuEl = ref<HTMLElement | null>(null)
const ctxIndex = computed(() =>
  ctxMenu.tab ? tabs.value.findIndex((item) => item.path === ctxMenu.tab?.path) : -1
)
const ctxSingle = computed(() => tabs.value.length <= 1)
const ctxHasLeft = computed(() => ctxIndex.value > 0)
const ctxHasRight = computed(
  () => ctxIndex.value >= 0 && ctxIndex.value < tabs.value.length - 1
)

const closeContextMenu = () => {
  ctxMenu.visible = false
}

/** 在鼠标位置打开右键菜单，并夹紧到视口内避免溢出。 */
const openContextMenu = async (event: MouseEvent, tab: TabItem) => {
  ctxMenu.tab = tab
  ctxMenu.x = event.clientX
  ctxMenu.y = event.clientY
  ctxMenu.visible = true
  await nextTick()
  const margin = 8
  const width = ctxMenuEl.value?.offsetWidth ?? 156
  const height = ctxMenuEl.value?.offsetHeight ?? 226
  ctxMenu.x = Math.max(margin, Math.min(event.clientX, window.innerWidth - width - margin))
  ctxMenu.y = Math.max(margin, Math.min(event.clientY, window.innerHeight - height - margin))
}

/** 关闭其他标签，只保留右键选中的这个（它不是当前页时跳过去）。 */
const closeOtherTabs = (tab: TabItem) => {
  tabs.value = [tab]
  syncCachedViews()
  if (route.path !== tab.path) go(tab.path)
}

/** 关闭某一侧（左 / 右）的标签；当前页被关掉时跳到保留的标签。 */
const closeSideTabs = (tab: TabItem, side: 'left' | 'right') => {
  const index = tabs.value.findIndex((item) => item.path === tab.path)
  if (index < 0) return
  const removed = side === 'left' ? tabs.value.slice(0, index) : tabs.value.slice(index + 1)
  if (!removed.length) return
  tabs.value = side === 'left' ? tabs.value.slice(index) : tabs.value.slice(0, index + 1)
  syncCachedViews()
  if (removed.some((item) => item.path === route.path)) go(tab.path)
}

/** 关闭全部标签并回到首页。 */
const closeAllTabs = () => {
  if (!tabs.value.length) return
  tabs.value = []
  syncCachedViews()
  const target = homePath.value
  if (route.path === target) addTab()
  else go(target)
}

/** 刷新标签页（含被 keep-alive 缓存的页面）：重建组件实例并重新加载数据。 */
const refreshTab = async (tab: TabItem) => {
  tabRefresh[tab.path] = (tabRefresh[tab.path] || 0) + 1
  if (route.path !== tab.path) await router.push(tab.path)
}

const runCtxAction = (action: TabCtxAction) => {
  const tab = ctxMenu.tab
  ctxMenu.visible = false
  if (!tab) return
  if (action === 'refresh') void refreshTab(tab)
  else if (action === 'close') closeTab(tab)
  else if (action === 'others') closeOtherTabs(tab)
  else if (action === 'left') closeSideTabs(tab, 'left')
  else if (action === 'right') closeSideTabs(tab, 'right')
  else closeAllTabs()
}

const onCtxKeydown = (event: KeyboardEvent) => {
  if (event.key === 'Escape') closeContextMenu()
}

let tabsResizeObserver: ResizeObserver | undefined

onMounted(() => {
  document.addEventListener('click', closeContextMenu)
  window.addEventListener('resize', closeContextMenu)
  window.addEventListener('scroll', closeContextMenu, true)
  window.addEventListener('keydown', onCtxKeydown)
  nextTick(syncTabsOverflow)
  if (tabbar.value && typeof ResizeObserver !== 'undefined') {
    tabsResizeObserver = new ResizeObserver(syncTabsOverflow)
    tabsResizeObserver.observe(tabbar.value)
  }
})
onUnmounted(() => {
  document.removeEventListener('click', closeContextMenu)
  window.removeEventListener('resize', closeContextMenu)
  window.removeEventListener('scroll', closeContextMenu, true)
  window.removeEventListener('keydown', onCtxKeydown)
  tabsResizeObserver?.disconnect()
  tabsResizeObserver = undefined
})

const MOBILE_PATTERN = /^1[3-9][0-9]{9}$/
const profileVisible = ref(false)
const profileSaving = ref(false)
const profileForm = reactive({ mobile: '', email: '' })
let profileOriginalMobile = ''

const openProfile = () => {
  profileForm.mobile = store.profile?.mobile || ''
  profileOriginalMobile = profileForm.mobile.trim()
  profileForm.email = store.profile?.email || ''
  profileVisible.value = true
}

const saveProfile = async () => {
  if (profileSaving.value) return
  const mobile = profileForm.mobile.trim()
  if (mobile && mobile !== profileOriginalMobile && !MOBILE_PATTERN.test(mobile)) {
    ElMessage.warning('手机号格式不正确，请输入 11 位大陆手机号')
    return
  }
  const email = profileForm.email.trim()
  if (email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
    ElMessage.warning('邮箱格式不正确')
    return
  }
  profileSaving.value = true
  try {
    await updateMyProfile({ mobile, email })
    await store.loadProfile()
    profileVisible.value = false
    ElMessage.success('个人信息已保存')
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    profileSaving.value = false
  }
}

const pwdVisible = ref(false)
const pwdSaving = ref(false)
const pwdForm = reactive({ oldPassword: '', newPassword: '', confirmPassword: '' })

const openPassword = () => {
  pwdForm.oldPassword = ''
  pwdForm.newPassword = ''
  pwdForm.confirmPassword = ''
  pwdVisible.value = true
}

const savePassword = async () => {
  if (pwdSaving.value) return
  if (!pwdForm.oldPassword) {
    ElMessage.warning('请输入原密码')
    return
  }
  if (!pwdForm.newPassword) {
    ElMessage.warning('请输入新密码')
    return
  }
  if (pwdForm.newPassword !== pwdForm.confirmPassword) {
    ElMessage.warning('两次输入的新密码不一致')
    return
  }
  pwdSaving.value = true
  try {
    await changePassword(pwdForm.oldPassword, pwdForm.newPassword)
    pwdVisible.value = false
    ElMessage.success('密码已修改，请重新登录')
    clearStoredTabs()
    store.logout()
    tabs.value = []
    router.push('/login')
  } catch {
    /* 错误提示由请求拦截器统一弹出，避免未处理的 Promise 拒绝 */
  } finally {
    pwdSaving.value = false
  }
}

const onUserCommand = async (command: string) => {
  if (command === 'profile') {
    openProfile()
    return
  }
  if (command === 'password') {
    openPassword()
    return
  }
  if (command !== 'logout') return
  try {
    await ElMessageBox.confirm('确认退出当前账号？', '退出登录', {
      confirmButtonText: '退出',
      cancelButtonText: '取消',
      type: 'warning'
    })
  } catch {
    return
  }
  try {
    await logout()
  } catch {
    /* 令牌已失效也允许本地登出 */
  }
  clearStoredTabs()
  store.logout()
  tabs.value = []
  router.push('/login')
}

/* ---------------- 消息通知 ---------------- */
const noticeVisible = ref(false)
const notices = ref<NoticeItem[]>([])
const noticeTotal = ref(0)
const noticeLoading = ref(false)
const unreadCount = ref(0)
let noticeTimer: number | undefined

const noticeTime = (value: string) => (value ? value.replace('T', ' ').slice(5, 16) : '')

const loadUnread = async () => {
  try {
    const data = await noticeUnreadCount()
    unreadCount.value = Number(data.count || 0)
  } catch {
    /* 未读数加载失败不打断页面 */
  }
}

const loadNotices = async () => {
  noticeLoading.value = true
  try {
    const data = await listNotices({ pageNum: 1, pageSize: 10 })
    notices.value = data.list || []
    noticeTotal.value = Number(data.total || 0)
  } catch {
    notices.value = []
  } finally {
    noticeLoading.value = false
  }
}

const openAllNotices = () => {
  noticeVisible.value = false
  router.push('/messages')
}

const openNotice = async (item: NoticeItem) => {
  if (!item.readStatus) {
    try {
      await readNotice(item.id)
      item.readStatus = 1
      unreadCount.value = Math.max(0, unreadCount.value - 1)
    } catch {
      /* 已读失败不阻止跳转 */
    }
  }
  noticeVisible.value = false
  const target = noticeRouteOf(item)
  if (target) await router.push(target)
}

const markAllNotices = async () => {
  try {
    const result = await readAllNotices()
    unreadCount.value = 0
    notices.value = notices.value.map((item) => ({ ...item, readStatus: 1 }))
    ElMessage.success(`已处理 ${Number(result.count || 0)} 条消息`)
    await loadNotices()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}
</script>

<template>
  <div class="app">
    <aside v-if="!isCompact" class="app-side" :class="{ 'is-collapsed': collapsed }">
      <button class="side-brand" type="button" @click="go(homePath)">
        <span class="brand-mark" aria-hidden="true"><i></i><i></i><i></i><i></i></span>
        <span v-if="!collapsed" class="brand-text">
          <span class="brand-name">钱龙 PMS</span>
          <span class="brand-sub">项目管理系统</span>
        </span>
      </button>

      <nav class="side-nav">
        <div v-for="section in visibleSections" :key="section.key" class="side-section">
          <div v-if="!collapsed" class="side-label">{{ section.label }}</div>
          <div v-else class="side-divider" aria-hidden="true"></div>
          <button
            v-for="item in section.items"
            :key="item.path"
            type="button"
            class="side-item"
            :class="{ 'is-active': navActive(item.path) }"
            :title="item.label"
            @click="go(item.path)"
          >
            <component :is="item.icon" :size="16" :stroke-width="1.75" />
            <span v-if="!collapsed" class="side-text">{{ item.label }}</span>
          </button>
        </div>
      </nav>
    </aside>

    <div class="app-body">
      <header class="app-header">
        <TopbarAtmosphere :theme="fxTheme" />
        <button
          v-if="isCompact"
          type="button"
          class="icon-btn"
          aria-label="打开导航"
          @click="drawer = true"
        >
          <Menu :size="18" :stroke-width="1.75" />
        </button>
        <button
          v-else
          type="button"
          class="icon-btn"
          :aria-label="collapsed ? '展开侧边栏' : '收起侧边栏'"
          @click="collapsed = !collapsed"
        >
          <component :is="collapsed ? PanelLeftOpen : PanelLeftClose" :size="17" :stroke-width="1.75" />
        </button>

        <span v-if="isCompact" class="compact-brand">
          <span class="brand-mark" aria-hidden="true"><i></i><i></i><i></i><i></i></span>
          <span class="brand-name">钱龙</span>
        </span>

        <nav v-if="!isMobile" class="crumbs" aria-label="面包屑">
          <template v-for="(crumb, index) in crumbs" :key="crumb.label + index">
            <ChevronRight v-if="index > 0" class="crumb-sep" :size="12" :stroke-width="2" />
            <button v-if="crumb.path && index < crumbs.length - 1" type="button" class="crumb-link" @click="go(crumb.path)">
              <House v-if="index === 0" :size="13" :stroke-width="1.9" />
              <span>{{ crumb.label }}</span>
            </button>
            <span v-else class="crumb-current">{{ crumb.label }}</span>
          </template>
        </nav>

        <div class="header-actions">
          <el-dropdown
            trigger="click"
            placement="bottom-end"
            popper-class="pms-nav-popper"
            @command="setFxTheme"
          >
            <button type="button" class="icon-btn" aria-label="顶栏氛围特效">
              <Sparkles :size="17" :stroke-width="1.75" />
            </button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="stars" :class="{ 'is-active': fxMode === 'stars' }">
                  <Sparkles :size="15" :stroke-width="1.75" class="dd-icon" />
                  <span>星尘</span>
                </el-dropdown-item>
                <el-dropdown-item command="snow" :class="{ 'is-active': fxMode === 'snow' }">
                  <Snowflake :size="15" :stroke-width="1.75" class="dd-icon" />
                  <span>雪花</span>
                </el-dropdown-item>
                <el-dropdown-item command="rain" :class="{ 'is-active': fxMode === 'rain' }">
                  <CloudRain :size="15" :stroke-width="1.75" class="dd-icon" />
                  <span>细雨</span>
                </el-dropdown-item>
                <el-dropdown-item command="aurora" :class="{ 'is-active': fxMode === 'aurora' }">
                  <Waves :size="15" :stroke-width="1.75" class="dd-icon" />
                  <span>极光</span>
                </el-dropdown-item>
                <el-dropdown-item command="ambient" :class="{ 'is-active': fxMode === 'ambient' }">
                  <Shapes :size="15" :stroke-width="1.75" class="dd-icon" />
                  <span>氛围</span>
                </el-dropdown-item>
                <el-dropdown-item command="christmas" :class="{ 'is-active': fxMode === 'christmas' }">
                  <TreePine :size="15" :stroke-width="1.75" class="dd-icon" />
                  <span>圣诞</span>
                </el-dropdown-item>
                <el-dropdown-item command="daily" :class="{ 'is-active': fxMode === 'daily' }">
                  <Dices :size="15" :stroke-width="1.75" class="dd-icon" />
                  <span>每日随机</span>
                </el-dropdown-item>
                <el-dropdown-item divided command="off" :class="{ 'is-active': fxMode === 'off' }">
                  <EyeOff :size="15" :stroke-width="1.75" class="dd-icon" />
                  <span>关闭特效</span>
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>

          <el-popover
            v-model:visible="noticeVisible"
            placement="bottom-end"
            :width="isMobile ? 310 : 360"
            trigger="click"
            popper-class="pms-notice-popper"
            @show="loadNotices"
          >
            <template #reference>
              <el-badge
                :value="unreadCount"
                :max="99"
                :hidden="unreadCount === 0"
                class="notice-badge"
              >
                <button type="button" class="icon-btn" aria-label="我的消息">
                  <Bell :size="18" :stroke-width="1.75" />
                </button>
              </el-badge>
            </template>
            <div class="notice-panel">
              <div class="notice-head">
                <b>我的消息</b>
                <span v-if="unreadCount" class="notice-unread">未读 {{ unreadCount }}</span>
                <el-button
                  v-if="unreadCount"
                  link
                  type="primary"
                  @click="markAllNotices"
                >
                  全部已读
                </el-button>
              </div>
              <div v-loading="noticeLoading" class="notice-list">
                <button
                  v-for="item in notices"
                  :key="String(item.id)"
                  type="button"
                  class="notice-item"
                  :class="{ 'is-unread': !item.readStatus }"
                  @click="openNotice(item)"
                >
                  <span class="notice-dot" :class="{ 'is-hidden': item.readStatus }"></span>
                  <span class="notice-main">
                    <b>{{ item.title }}</b>
                    <p>{{ item.content }}</p>
                    <span>{{ noticeTime(item.createTime) }}</span>
                  </span>
                </button>
                <el-empty
                  v-if="!noticeLoading && !notices.length"
                  description="暂无消息"
                  :image-size="56"
                />
              </div>
              <div class="notice-foot">
                <span>共 {{ noticeTotal }} 条</span>
                <el-button link type="primary" size="small" @click="openAllNotices">
                  查看全部
                </el-button>
              </div>
            </div>
          </el-popover>

          <el-dropdown trigger="click" placement="bottom-end" popper-class="pms-nav-popper" @command="onUserCommand">
            <button type="button" class="user-btn">
              <span class="avatar">{{ initial }}</span>
              <span v-if="!isMobile" class="user-name">{{ realName }}</span>
              <ChevronDown v-if="!isMobile" class="user-caret" :size="13" :stroke-width="1.9" />
            </button>
            <template #dropdown>
              <el-dropdown-menu>
                <div class="popper-user">
                  <span class="pu-avatar">{{ initial }}</span>
                  <span class="pu-text">
                    <span class="pu-name">{{ realName }}</span>
                    <span class="pu-sub">{{ userSubtitle }}</span>
                  </span>
                </div>
                <el-dropdown-item command="profile">
                  <UserRound :size="15" :stroke-width="1.75" class="dd-icon" />
                  <span>个人信息</span>
                </el-dropdown-item>
                <el-dropdown-item command="password">
                  <KeyRound :size="15" :stroke-width="1.75" class="dd-icon" />
                  <span>修改密码</span>
                </el-dropdown-item>
                <el-dropdown-item divided command="logout">
                  <LogOut :size="15" :stroke-width="1.75" class="dd-icon" />
                  <span>退出登录</span>
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </header>

      <div class="tabs-bar">
        <div
          ref="tabbar"
          class="tabs"
          :class="{ 'has-overflow': tabsOverflow }"
          role="tablist"
          @wheel="onTabsWheel"
        >
          <div
            v-for="tab in tabs"
            :key="tab.path"
            class="tab"
            :class="{ 'is-active': route.path === tab.path }"
            role="tab"
            :aria-selected="route.path === tab.path"
            tabindex="0"
            :title="tabLabel(tab)"
            @click="go(tab.path)"
            @keydown.enter.prevent="go(tab.path)"
            @contextmenu.prevent="openContextMenu($event, tab)"
          >
            <component :is="tab.icon" class="tab-icon" :size="14" :stroke-width="1.75" />
            <span class="tab-label">{{ tabLabel(tab) }}</span>
            <span class="tab-close" role="button" aria-label="关闭标签" @click.stop="closeTab(tab)">
              <X :size="12" :stroke-width="2" />
            </span>
          </div>
        </div>
      </div>

      <Teleport to="body">
        <div
          v-if="ctxMenu.visible"
          ref="ctxMenuEl"
          class="tab-ctx"
          role="menu"
          :style="{ left: `${ctxMenu.x}px`, top: `${ctxMenu.y}px` }"
          @contextmenu.prevent
        >
          <button
            type="button"
            class="tab-ctx-item"
            role="menuitem"
            @click="runCtxAction('refresh')"
          >
            刷新
          </button>
          <div class="tab-ctx-sep" aria-hidden="true"></div>
          <button
            type="button"
            class="tab-ctx-item"
            role="menuitem"
            :disabled="ctxSingle"
            @click="runCtxAction('close')"
          >
            关闭当前
          </button>
          <button
            type="button"
            class="tab-ctx-item"
            role="menuitem"
            :disabled="ctxSingle"
            @click="runCtxAction('others')"
          >
            关闭其他
          </button>
          <div class="tab-ctx-sep" aria-hidden="true"></div>
          <button
            type="button"
            class="tab-ctx-item"
            role="menuitem"
            :disabled="!ctxHasLeft"
            @click="runCtxAction('left')"
          >
            关闭左侧
          </button>
          <button
            type="button"
            class="tab-ctx-item"
            role="menuitem"
            :disabled="!ctxHasRight"
            @click="runCtxAction('right')"
          >
            关闭右侧
          </button>
          <div class="tab-ctx-sep" aria-hidden="true"></div>
          <button
            type="button"
            class="tab-ctx-item is-danger"
            role="menuitem"
            @click="runCtxAction('all')"
          >
            关闭全部
          </button>
        </div>
      </Teleport>

      <main class="app-main">
        <RouterView v-slot="{ Component: viewComponent }">
          <transition name="page" mode="out-in">
            <keep-alive :include="cachedViews" :max="8">
              <component :is="viewComponent" :key="`${route.path}:${tabRefresh[route.path] || 0}`" />
            </keep-alive>
          </transition>
        </RouterView>
      </main>
    </div>

    <el-dialog v-model="profileVisible" title="个人信息" width="90%" style="max-width: 480px">
      <div class="profile-head">
        <span class="profile-avatar">{{ initial }}</span>
        <span class="profile-title">
          <b>{{ realName }}</b>
          <span>{{ userSubtitle }}</span>
        </span>
      </div>

      <el-descriptions class="profile-readonly" :column="1" size="small" border>
        <el-descriptions-item label="姓名">{{ store.profile?.realName || '—' }}</el-descriptions-item>
        <el-descriptions-item label="账号">{{ store.profile?.username || '—' }}</el-descriptions-item>
        <el-descriptions-item label="角色">
          <div v-if="profileRoleNames.length" class="profile-roles">
            <el-tag
              v-for="name in profileRoleNames"
              :key="name"
              size="small"
              effect="plain"
            >
              {{ name }}
            </el-tag>
          </div>
          <span v-else>—</span>
        </el-descriptions-item>
        <el-descriptions-item label="部门">{{ store.profile?.deptName || '—' }}</el-descriptions-item>
      </el-descriptions>

      <el-form class="profile-form" label-position="top" @submit.prevent="saveProfile">
        <el-form-item label="手机号">
          <el-input
            v-model="profileForm.mobile"
            maxlength="11"
            inputmode="numeric"
            clearable
            placeholder="选填，11 位大陆手机号"
          />
        </el-form-item>
        <el-form-item label="邮箱">
          <el-input
            v-model="profileForm.email"
            maxlength="128"
            clearable
            placeholder="选填，用于接收系统通知邮件"
            @keyup.enter="saveProfile"
          />
        </el-form-item>
      </el-form>

      <template #footer>
        <el-button @click="profileVisible = false">取消</el-button>
        <el-button type="primary" :loading="profileSaving" @click="saveProfile">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="pwdVisible" title="修改密码" width="90%" style="max-width: 420px">
      <el-form label-position="top" @submit.prevent="savePassword">
        <el-form-item label="原密码">
          <el-input
            v-model="pwdForm.oldPassword"
            type="password"
            show-password
            autocomplete="current-password"
            placeholder="请输入当前密码"
          />
        </el-form-item>
        <el-form-item label="新密码">
          <el-input
            v-model="pwdForm.newPassword"
            type="password"
            show-password
            autocomplete="new-password"
            placeholder="请输入新密码"
          />
        </el-form-item>
        <el-form-item label="确认新密码">
          <el-input
            v-model="pwdForm.confirmPassword"
            type="password"
            show-password
            autocomplete="new-password"
            placeholder="再次输入新密码"
            @keyup.enter="savePassword"
          />
        </el-form-item>
      </el-form>
      <p class="pwd-tip">修改后需要重新登录，其他设备的登录状态也会失效。</p>
      <template #footer>
        <el-button @click="pwdVisible = false">取消</el-button>
        <el-button type="primary" :loading="pwdSaving" @click="savePassword">保存</el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="drawer" direction="ltr" size="264px" :with-header="false" class="pms-drawer-flush">
      <div class="drawer-head">
        <span class="brand-mark" aria-hidden="true"><i></i><i></i><i></i><i></i></span>
        <span class="brand-text">
          <span class="brand-name">钱龙 PMS</span>
          <span class="brand-sub">项目管理系统</span>
        </span>
      </div>
      <div class="drawer-body">
        <div v-for="section in visibleSections" :key="section.key" class="drawer-section">
          <div class="drawer-label">{{ section.label }}</div>
          <button
            v-for="item in section.items"
            :key="item.path"
            type="button"
            class="drawer-item"
            :class="{ 'is-active': navActive(item.path) }"
            @click="go(item.path)"
          >
            <component :is="item.icon" :size="16" :stroke-width="1.75" />
            <span>{{ item.label }}</span>
          </button>
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<style scoped>
.app {
  height: 100%;
  display: flex;
  background: var(--pms-bg);
}

/* ---------------- 左侧导航 ---------------- */
/* 白底 + 1px 分隔线：和正文的浅灰蓝拉开层次，不用加深颜色也能分清边界 */
.app-side {
  flex: none;
  width: 224px;
  display: flex;
  flex-direction: column;
  background: var(--pms-surface);
  border-right: 1px solid var(--pms-line);
  overflow: hidden;
  transition: width 0.2s cubic-bezier(0.16, 1, 0.3, 1);
}

.app-side.is-collapsed {
  width: 68px;
}

.side-brand {
  flex: none;
  height: 56px;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 16px;
  border: 0;
  border-bottom: 1px solid var(--pms-line);
  background: var(--pms-surface);
  text-align: left;
  cursor: pointer;
}

.is-collapsed .side-brand {
  justify-content: center;
  padding: 0;
}

.brand-mark {
  flex: none;
  display: grid;
  grid-template-columns: repeat(2, 6px);
  grid-auto-rows: 6px;
  gap: 2px;
}

.brand-mark i {
  background: var(--pms-primary);
  border-radius: 1px;
  opacity: 0.9;
}

.brand-mark i:nth-child(2) {
  opacity: 0.62;
}

.brand-mark i:nth-child(3) {
  opacity: 0.42;
}

.brand-mark i:nth-child(4) {
  background: var(--pms-primary-deep);
  opacity: 1;
}

.brand-text {
  display: flex;
  flex-direction: column;
  gap: 1px;
  white-space: nowrap;
}

.brand-name {
  font-size: 14px;
  font-weight: 600;
  letter-spacing: 0.02em;
  color: var(--pms-text);
}

.brand-sub {
  font-size: 11px;
  color: var(--pms-text-3);
  letter-spacing: 0.02em;
}

.side-nav {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 10px 10px 16px;
}

.side-section + .side-section {
  margin-top: 4px;
}

.side-label {
  padding: 9px 10px 5px;
  font-size: 11px;
  letter-spacing: 0.06em;
  color: var(--pms-text-3);
}

.side-divider {
  height: 1px;
  margin: 8px 6px;
  background: var(--pms-line-soft);
}

.side-item {
  position: relative;
  width: 100%;
  height: 36px;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 10px;
  border: 0;
  border-radius: var(--pms-radius-sm);
  background: transparent;
  /* 导航文字取中间的深灰蓝：纯黑在白色侧栏上太重，原来的浅灰又显得发虚 */
  color: var(--pms-label);
  font-size: 13.5px;
  font-weight: 500;
  text-align: left;
  white-space: nowrap;
  cursor: pointer;
  transition:
    background-color 0.16s ease,
    color 0.16s ease;
}

.side-item:hover {
  background: #eff4fd;
  color: var(--pms-primary-deep);
}

.side-item.is-active {
  background: var(--pms-primary-selected);
  color: var(--pms-primary-deep);
  font-weight: 600;
}

.side-item.is-active::before {
  content: '';
  position: absolute;
  left: -10px;
  top: 8px;
  bottom: 8px;
  width: 3px;
  border-radius: 0 3px 3px 0;
  background: var(--pms-primary);
}

.is-collapsed .side-item {
  justify-content: center;
  padding: 0;
  gap: 0;
}

/* ---------------- 内容外壳 ---------------- */
.app-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.app-header {
  position: relative;
  z-index: 5;
  flex: none;
  height: 56px;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 16px;
  /* 顶栏不单独成一条蓝带：只在左上角留一点品牌蓝晕，整体从浅蓝向上过渡到纯白，
     底边与下方标签栏同色收口，避免和白色侧栏、白色标签栏之间出现色块断层 */
  background:
    radial-gradient(120% 160% at 6% -30%, rgba(53, 109, 243, 0.12) 0%, rgba(53, 109, 243, 0) 60%),
    linear-gradient(180deg, #f1f7ff 0%, #f9fcff 55%, #ffffff 100%);
  background-size:
    140% 100%,
    100% 100%;
  background-position:
    0% 0,
    0 0;
  border-bottom: 1px solid rgba(228, 236, 248, 0.9);
  box-shadow:
    0 1px 2px rgba(22, 35, 61, 0.04),
    0 16px 30px -30px rgba(22, 35, 61, 0.5);
  animation: header-breathe 26s ease-in-out infinite alternate;
}

/* 左上蓝晕极慢漂移，幅度只有 3% 左右，属于背景自身的呼吸，与主题特效无关 */
@keyframes header-breathe {
  from {
    background-position:
      0% 0,
      0 0;
  }

  to {
    background-position:
      8% 0,
      0 0;
  }
}

/* 顶栏底边加一道向左收淡的品牌色发丝线，替代整条硬边框 */
.app-header::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: -1px;
  height: 1px;
  background: linear-gradient(
    90deg,
    rgba(53, 109, 243, 0.18) 0%,
    rgba(53, 109, 243, 0.06) 34%,
    transparent 66%
  );
  pointer-events: none;
}

.icon-btn {
  flex: none;
  width: 34px;
  height: 34px;
  display: grid;
  place-items: center;
  border: 0;
  border-radius: 9px;
  background: transparent;
  color: var(--pms-text-3);
  cursor: pointer;
  transition:
    background-color 0.16s ease,
    color 0.16s ease,
    box-shadow 0.16s ease,
    transform 0.16s ease;
}

.icon-btn:hover {
  background: rgba(255, 255, 255, 0.78);
  color: var(--pms-primary-deep);
  box-shadow: inset 0 0 0 1px rgba(53, 109, 243, 0.12);
}

.icon-btn:active {
  transform: scale(0.96);
}

.icon-btn:focus-visible {
  outline: 2px solid var(--pms-primary);
  outline-offset: 2px;
}

.compact-brand {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-right: 4px;
}

.compact-brand .brand-name {
  font-size: 13.5px;
}

/* ---------------- 面包屑 ---------------- */
.crumbs {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 2px;
  overflow: hidden;
  font-size: 12.5px;
}

.crumb-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 5px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--pms-text-3);
  font-size: 12.5px;
  white-space: nowrap;
  cursor: pointer;
  transition:
    color 0.16s ease,
    background-color 0.16s ease;
}

.crumb-link:hover {
  background: #eff4fd;
  color: var(--pms-primary-deep);
}

.crumb-link svg {
  color: var(--pms-primary);
}

.crumb-sep {
  flex: none;
  color: #b9c6da;
}

.crumb-current {
  display: inline-block;
  max-width: 360px;
  padding: 0;
  overflow: hidden;
  color: var(--pms-text);
  font-weight: 600;
  white-space: nowrap;
  text-overflow: ellipsis;
  vertical-align: bottom;
}

/* 当前页用品牌色小圆点标识，标题本身保持正文色 */
.crumb-current::before {
  content: '';
  display: inline-block;
  width: 5px;
  height: 5px;
  margin-right: 6px;
  border-radius: 50%;
  background: var(--pms-primary);
  vertical-align: 2px;
}

/* ---------------- 用户 ---------------- */
.header-actions {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 6px;
}

.notice-badge {
  display: inline-flex;
}

.notice-badge :deep(.el-badge__content) {
  border: 2px solid var(--pms-surface);
  box-sizing: content-box;
}

.notice-panel {
  margin: -2px -4px;
}

.notice-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 4px 8px;
  border-bottom: 1px solid var(--pms-line-soft);
}

.notice-head b {
  font-size: 13.5px;
  color: var(--pms-text);
}

.notice-head .el-button {
  margin-left: auto;
}

/* 未读数：紧跟在标题后的小胶囊，处理完自动消失 */
.notice-unread {
  padding: 0 6px;
  border-radius: 999px;
  background: var(--pms-primary-weak);
  font-size: 11px;
  line-height: 18px;
  color: var(--pms-primary);
}

.notice-list {
  display: grid;
  gap: 2px;
  max-height: 360px;
  overflow-y: auto;
  padding: 6px 0;
  scrollbar-width: thin;
  scrollbar-color: #d5dce8 transparent;
}

/* 面板内部用细滚动条，避免原生粗滚动条压住消息卡片 */
.notice-list::-webkit-scrollbar {
  width: 6px;
}

.notice-list::-webkit-scrollbar-thumb {
  border-radius: 3px;
  background: #d5dce8;
}

.notice-list::-webkit-scrollbar-thumb:hover {
  background: #c2cbdb;
}

.notice-list::-webkit-scrollbar-track {
  background: transparent;
}

.notice-item {
  display: flex;
  gap: 8px;
  width: 100%;
  padding: 9px 8px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
}

.notice-item:hover {
  background: #f4f8ff;
}

.notice-item.is-unread {
  background: #f2f7ff;
  box-shadow: inset 2px 0 0 var(--pms-primary);
}

.notice-item.is-unread:hover {
  background: #eaf2ff;
}

.notice-dot {
  flex: none;
  width: 6px;
  height: 6px;
  margin-top: 6px;
  border-radius: 50%;
  background: var(--pms-primary);
}

.notice-dot.is-hidden {
  background: transparent;
}

.notice-main {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.notice-main b {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--pms-text-2);
}

/* 未读标题加深加粗，已读弱化，扫一眼就能区分 */
.notice-item.is-unread .notice-main b {
  font-weight: 600;
  color: var(--pms-text);
}

.notice-main p {
  display: -webkit-box;
  margin: 0;
  overflow: hidden;
  color: var(--pms-text-2);
  font-size: 12px;
  line-height: 1.5;
  word-break: break-word;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.notice-main > span {
  font-size: 11px;
  color: var(--pms-text-3);
}

.notice-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 4px 0;
  border-top: 1px solid var(--pms-line-soft);
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.user-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 34px;
  padding: 0 10px 0 5px;
  border: 1px solid transparent;
  border-radius: 999px;
  background: transparent;
  color: var(--pms-text-2);
  font-size: 13px;
  cursor: pointer;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    color 0.16s ease;
}

.user-btn:hover {
  background: rgba(255, 255, 255, 0.78);
  border-color: rgba(53, 109, 243, 0.16);
  color: var(--pms-text);
}

.user-btn:focus-visible {
  outline: 2px solid var(--pms-primary);
  outline-offset: 2px;
}

.avatar {
  width: 26px;
  height: 26px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: var(--pms-primary);
  color: #ffffff;
  font-size: 12px;
  font-weight: 600;
  box-shadow:
    inset 0 0 0 1px rgba(255, 255, 255, 0.22),
    0 2px 6px -2px rgba(53, 109, 243, 0.5);
}

.user-caret {
  color: #a8b1c1;
}

/* ---------------- 标签栏 ---------------- */
.tabs-bar {
  flex: none;
  height: 42px;
  display: flex;
  align-items: center;
  padding: 0 12px;
  background: var(--pms-surface);
  border-bottom: 1px solid var(--pms-line);
}

.tabs {
  position: relative;
  width: 100%;
  min-width: 0;
  height: 100%;
  box-sizing: border-box;
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 0;
  overflow-x: auto;
  overflow-y: hidden;
}

/* 溢出时补偿滚动条占位，让标签视觉上仍处于标签栏垂直居中 */
.tabs.has-overflow {
  padding-top: 6px;
}

/* 滚动条占位 6px 方便鼠标抓取，滑块本身只画中间 2px，保持细淡观感 */
.tabs::-webkit-scrollbar {
  height: 6px;
}

.tabs::-webkit-scrollbar-track {
  background: transparent;
}

.tabs::-webkit-scrollbar-thumb {
  border-radius: 999px;
  border: 2px solid transparent;
  background-color: rgba(148, 163, 184, 0.3);
  background-clip: content-box;
}

.tabs:hover::-webkit-scrollbar-thumb {
  background-color: rgba(100, 116, 139, 0.45);
}

.tabs::-webkit-scrollbar-thumb:hover {
  background-color: rgba(71, 85, 105, 0.62);
}

/* 仅 Firefox 走标准细滚动条；Chrome/Edge 设置 scrollbar-width 会忽略 ::-webkit-scrollbar */
@supports (-moz-appearance: none) {
  .tabs {
    scrollbar-width: thin;
    scrollbar-color: rgba(148, 163, 184, 0.3) transparent;
  }
}

.tab {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 28px;
  padding: 0 8px 0 10px;
  border: 1px solid var(--pms-line);
  border-radius: 7px;
  color: var(--pms-text-2);
  font-size: 12.5px;
  white-space: nowrap;
  cursor: pointer;
  outline: none;
  transition:
    background-color 0.16s ease,
    color 0.16s ease,
    border-color 0.16s ease,
    box-shadow 0.18s ease;
}

.tab:hover {
  background: #eff4fd;
  color: var(--pms-primary-deep);
}

.tab:focus-visible {
  border-color: var(--pms-primary);
  box-shadow: 0 0 0 2px rgba(51, 112, 255, 0.18);
}

.tab.is-active {
  background: var(--pms-primary-selected);
  border-color: var(--pms-primary);
  color: var(--pms-primary-deep);
  font-weight: 600;
  /* 选中页签边缘的轻微发光，键盘聚焦时再强化一圈 */
  box-shadow:
    0 0 0 2px rgba(53, 109, 243, 0.12),
    0 2px 8px rgba(53, 109, 243, 0.18);
}

.tab.is-active:focus-visible {
  box-shadow:
    0 0 0 3px rgba(53, 109, 243, 0.22),
    0 2px 10px rgba(53, 109, 243, 0.26);
}

.tab.is-active .tab-icon {
  opacity: 1;
}

.tab-icon {
  opacity: 0.85;
}

/* 项目名可能很长：标签内省略，悬停 title 看全名 */
.tab-label {
  max-width: 200px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.tab-close {
  display: grid;
  place-items: center;
  width: 16px;
  height: 16px;
  margin-left: 2px;
  border-radius: 4px;
  opacity: 0;
  transition:
    opacity 0.15s ease,
    background-color 0.15s ease;
}

.tab:hover .tab-close,
.tab.is-active .tab-close {
  opacity: 0.6;
}

.tab-close:hover {
  opacity: 1;
  background: rgba(22, 35, 61, 0.08);
}

.tab.is-active .tab-close {
  opacity: 0.85;
}

.tab.is-active .tab-close:hover {
  opacity: 1;
  background: rgba(51, 112, 255, 0.14);
}

/* 标签右键菜单（挂载在 body 下） */
.tab-ctx {
  position: fixed;
  z-index: 3000;
  min-width: 148px;
  padding: 6px;
  border: 1px solid var(--pms-line);
  border-radius: 10px;
  background: var(--pms-surface);
  box-shadow: 0 12px 32px -12px rgba(16, 35, 70, 0.22);
  user-select: none;
}

.tab-ctx-item {
  width: 100%;
  height: 32px;
  display: flex;
  align-items: center;
  padding: 0 10px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--pms-text-2);
  font-family: inherit;
  font-size: 12.5px;
  text-align: left;
  cursor: pointer;
  transition:
    background-color 0.15s ease,
    color 0.15s ease;
}

.tab-ctx-item:hover:not(:disabled) {
  background: #f4f7fd;
  color: var(--pms-primary-deep);
}

.tab-ctx-item:disabled {
  color: #bcc4d2;
  cursor: not-allowed;
}

.tab-ctx-item.is-danger:hover:not(:disabled) {
  background: #fff1ec;
  color: var(--el-color-danger);
}

.tab-ctx-sep {
  height: 1px;
  margin: 5px 4px;
  background: var(--pms-line-soft);
}

/* ---------------- 内容区 ---------------- */
.app-main {
  flex: 1;
  min-height: 0;
  overflow: auto;
  background: var(--pms-bg);
}

.page-enter-active,
.page-leave-active {
  transition:
    opacity 0.16s ease,
    transform 0.16s ease;
}

.page-enter-from {
  opacity: 0;
  transform: translateY(6px);
}

.page-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}

/* ---------------- 抽屉导航 ---------------- */
.profile-head {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  border: 1px solid var(--pms-line-soft);
  border-radius: 10px;
  background: var(--pms-bg-soft);
}

.profile-avatar {
  display: grid;
  width: 42px;
  height: 42px;
  place-items: center;
  border-radius: 50%;
  background: var(--pms-primary);
  color: #ffffff;
  font-size: 16px;
  font-weight: 600;
}

.profile-title {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.profile-title b {
  font-size: 15px;
  color: var(--pms-text);
}

.profile-title span {
  overflow: hidden;
  font-size: 12px;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.profile-readonly {
  margin-top: 14px;
}

.profile-roles {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.profile-form {
  margin-top: 14px;
}

.pwd-tip {
  margin: 2px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--pms-text-3);
}

.drawer-head {
  height: 56px;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 16px;
  border-bottom: 1px solid var(--pms-line);
  background: var(--pms-bg-soft);
}

.drawer-body {
  padding: 10px;
  overflow-y: auto;
}

.drawer-section + .drawer-section {
  margin-top: 4px;
}

.drawer-label {
  padding: 9px 10px 5px;
  font-size: 11px;
  letter-spacing: 0.06em;
  color: var(--pms-text-3);
}

.drawer-item {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 10px;
  border: 0;
  border-radius: var(--pms-radius-sm);
  background: transparent;
  /* 导航文字取中间的深灰蓝：纯黑在白色侧栏上太重，原来的浅灰又显得发虚 */
  color: var(--pms-label);
  font-size: 13.5px;
  font-weight: 500;
  text-align: left;
  cursor: pointer;
  transition:
    background-color 0.16s ease,
    color 0.16s ease;
}

.drawer-item:hover {
  background: #f0f5ff;
  color: var(--pms-primary-deep);
}

.drawer-item.is-active {
  background: var(--pms-primary-selected);
  color: var(--pms-primary-deep);
  font-weight: 600;
}

@media (max-width: 768px) {
  .app-header {
    height: 52px;
    padding: 0 12px;
  }

  .tabs-bar {
    height: 40px;
    padding: 0 8px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .app-side,
  .page-enter-active,
  .page-leave-active {
    transition: none;
  }

  .app-header {
    animation: none;
  }
}
</style>

<style>
/* 下拉面板需全局样式（挂载在 body 下） */
.pms-nav-popper.el-popper {
  border-radius: 10px;
  border-color: var(--pms-line);
  box-shadow: 0 12px 32px -12px rgba(16, 35, 70, 0.22);
}

.pms-nav-popper.el-popper .el-popper__arrow::before {
  border-color: var(--pms-line);
}

.pms-nav-popper .el-dropdown-menu {
  padding: 6px;
}

.pms-nav-popper .el-dropdown-menu__item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 7px;
  font-size: 13px;
  color: var(--pms-text-2);
}

.pms-nav-popper .el-dropdown-menu__item:not(.is-disabled):focus,
.pms-nav-popper .el-dropdown-menu__item:not(.is-disabled):hover {
  background: #f4f7fd;
  color: var(--pms-primary-deep);
}

/* 当前氛围主题：文字加重、图标上色，右侧点一颗小圆点 */
.pms-nav-popper .el-dropdown-menu__item.is-active {
  color: var(--pms-primary-deep);
  font-weight: 600;
}

.pms-nav-popper .el-dropdown-menu__item.is-active .dd-icon {
  color: var(--pms-primary);
}

.pms-nav-popper .el-dropdown-menu__item.is-active::after {
  content: '';
  width: 5px;
  height: 5px;
  margin-left: auto;
  border-radius: 50%;
  background: var(--pms-primary);
}

.pms-nav-popper .dd-icon {
  color: var(--pms-text-3);
}

.pms-nav-popper .el-dropdown-menu__item:hover .dd-icon {
  color: var(--pms-primary-deep);
}

.pms-nav-popper .popper-user {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px 10px;
}

.pms-nav-popper .pu-avatar {
  width: 30px;
  height: 30px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: var(--pms-primary);
  color: #ffffff;
  font-size: 13px;
  font-weight: 600;
  box-shadow: 0 2px 6px -2px rgba(53, 109, 243, 0.5);
}

.pms-nav-popper .pu-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.pms-nav-popper .pu-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
}

.pms-nav-popper .pu-sub {
  font-size: 11.5px;
  color: var(--pms-text-3);
}
</style>
