<script lang="ts">
import type { ExecBoardData, TodoItem } from '@/api'

/** 会话内缓存最近一次公司工作台数据（按用户 ID 隔离）：工作台互切回来先秒显旧数据，后台静默刷新。 */
const execBoardSessionCache = new Map<
  string,
  { board: ExecBoardData; todos: TodoItem[]; loadedAt: number }
>()
</script>

<script setup lang="ts">
/** 公司工作台（EXEC 默认展示，ADMIN / PMO 可切换查看）：指标卡、布局与数据加载；各业务卡片拆分为独立子组件。 */
import { computed, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref, type Component } from 'vue'
import { useRouter } from 'vue-router'
import {
  Briefcase,
  Bug,
  CalendarClock,
  ClipboardCheck,
  ClipboardList,
  FileText,
  FolderKanban,
  GitPullRequest,
  RefreshCw,
  ShieldAlert,
  TriangleAlert,
  Users,
  Zap
} from 'lucide-vue-next'
import { execWorkbench, myTodo } from '@/api'
import { useUserStore } from '@/stores/user'
import { useKeepAliveRefresh } from '@/utils/keepAlive'
import ExecGanttBoard from '@/components/exec-workbench/ExecGanttBoard.vue'
import ExecIssueBoard from '@/components/exec-workbench/ExecIssueBoard.vue'
import ExecChartsPanel from '@/components/exec-workbench/ExecChartsPanel.vue'
import ExecFeedCard from '@/components/exec-workbench/ExecFeedCard.vue'
import WorkbenchSwitchButton from '@/components/WorkbenchSwitchButton.vue'

defineOptions({ name: 'ExecWorkbench' })

withDefaults(
  defineProps<{
    canSwitchView?: boolean
    viewMode?: 'exec' | 'personal'
  }>(),
  { canSwitchView: false, viewMode: 'exec' }
)
const emit = defineEmits<{
  switchView: [mode: 'exec' | 'personal']
}>()
const onSwitchView = (mode: 'exec' | 'personal') => emit('switchView', mode)

const router = useRouter()
const store = useUserStore()

const initialCache = execBoardSessionCache.get(store.profile?.id || '')
const data = ref<ExecBoardData | null>(initialCache?.board ?? null)
const loading = ref(false)
const todos = ref<TodoItem[]>(initialCache?.todos ?? [])

const board = computed(() => data.value)
const stats = computed(() => board.value?.stats)
const projects = computed(() => board.value?.projects ?? [])
const stages = computed(() => board.value?.stages ?? [])
const worklog = computed(() => board.value?.worklog)
const topBugs = computed(() => board.value?.topBugs ?? [])
const topProdIssues = computed(() => board.value?.topProdIssues ?? [])

const feedCardRef = ref<InstanceType<typeof ExecFeedCard> | null>(null)

const go = (target: string) => {
  const [path, search] = target.split('?')
  if (!search) {
    void router.push(path)
    return
  }
  void router.push({ path, query: Object.fromEntries(new URLSearchParams(search)) })
}
const goRunningProjects = () => go('/projects?status=IN_PROGRESS')
const goOpenIssues = (type: 'BUG' | 'PROD') => {
  go(`${type === 'PROD' ? '/prod-issues' : '/bugs'}?scope=ALL&status=OPEN`)
}
const countText = (n: number) => Number(n || 0).toLocaleString('zh-CN')

/* ------------------------------ 问候与日期 ------------------------------ */
const now = ref(new Date())
const greeting = computed(() => {
  const h = now.value.getHours()
  if (h < 6) return '凌晨好'
  if (h < 12) return '早上好'
  if (h < 18) return '下午好'
  return '晚上好'
})
const WEEK_CN = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']
const pad2 = (n: number) => String(n).padStart(2, '0')
const dateText = computed(() => {
  const d = now.value
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${WEEK_CN[d.getDay()]}`
})

/* ------------------------------ 待你确认 ------------------------------ */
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

/* ------------------------------ 交付明细抽屉（本月 / 下月 / 逾期未交付专属清单） ------------------------------ */
type ProjDrawerKind = 'month' | 'nextMonth' | 'overdue'
const projDrawerVisible = ref(false)
const projDrawerKind = ref<ProjDrawerKind>('month')
const drawerOnlyOverdue = ref(false)
const drawerKeyword = ref('')

const localIso = (d: Date) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`
const monthStartIso = computed(() => {
  const d = now.value
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-01`
})
const nextMonthStartIso = computed(() => {
  const d = new Date(now.value.getFullYear(), now.value.getMonth() + 1, 1)
  return localIso(d)
})
const afterNextMonthStartIso = computed(() => {
  const d = new Date(now.value.getFullYear(), now.value.getMonth() + 2, 1)
  return localIso(d)
})
const projDrawerTitle = computed(() => {
  if (projDrawerKind.value === 'month') return '本月计划交付'
  if (projDrawerKind.value === 'overdue') return '逾期未交付项目'
  return '下月计划交付'
})

const drawerBaseItems = computed(() => {
  if (projDrawerKind.value === 'overdue') {
    return projects.value
      .filter((p) => p.overdueDays > 0)
      .sort((a, b) => b.overdueDays - a.overdueDays)
  }
  if (projDrawerKind.value === 'month') {
    return projects.value
      .filter((p) => p.planEnd >= monthStartIso.value && p.planEnd < nextMonthStartIso.value)
      .sort((a, b) => a.planEnd.localeCompare(b.planEnd))
  }
  return projects.value
    .filter((p) => p.planEnd >= nextMonthStartIso.value && p.planEnd < afterNextMonthStartIso.value)
    .sort((a, b) => a.planEnd.localeCompare(b.planEnd))
})
const drawerOverdueCount = computed(
  () => drawerBaseItems.value.filter((p) => p.overdueDays > 0).length
)
const drawerItems = computed(() => {
  const kw = drawerKeyword.value.trim().toLowerCase()
  return drawerBaseItems.value.filter((p) => {
    if (drawerOnlyOverdue.value && p.overdueDays <= 0) return false
    if (!kw) return true
    return p.name.toLowerCase().includes(kw) || (p.pmName || '').toLowerCase().includes(kw)
  })
})
const HEALTH_META: Record<string, { color: string }> = {
  GREEN: { color: '#18b89a' },
  YELLOW: { color: '#f2a541' },
  RED: { color: '#e65b68' }
}
const healthColor = (health: string) => (HEALTH_META[health] || HEALTH_META.GREEN).color

const openDeliveryDrawer = (kind: ProjDrawerKind) => {
  projDrawerKind.value = kind
  drawerOnlyOverdue.value = false
  drawerKeyword.value = ''
  projDrawerVisible.value = true
}
const openProject = (id: string) => {
  projDrawerVisible.value = false
  go(`/projects/${id}`)
}

/* ------------------------------ 加载与 keep-alive 生命周期 ------------------------------ */
let inFlight = false
let lastLoadedAt = initialCache?.loadedAt ?? Date.now()
const BACKGROUND_REFRESH_MS = 5 * 60 * 1000

/** 与项目其它缓存页一致的策略：切回工作台不闪 loading，超过 60 秒后台静默刷新数据 */
const { markLoaded } = useKeepAliveRefresh(() => loadAll(true), 60_000)

const loadAll = async (silent = false) => {
  if (inFlight) return
  inFlight = true
  if (!silent) loading.value = true
  try {
    const [wb, todoList] = await Promise.allSettled([
      execWorkbench(silent ? { silent: true } : undefined),
      store.has('report:view')
        ? myTodo(silent ? { silent: true } : undefined)
        : Promise.resolve([] as TodoItem[])
    ])
    if (wb.status === 'fulfilled') data.value = wb.value
    if (todoList.status === 'fulfilled') todos.value = todoList.value || []
    lastLoadedAt = Date.now()
    if (data.value) {
      execBoardSessionCache.clear()
      execBoardSessionCache.set(store.profile?.id || '', {
        board: data.value,
        todos: todos.value,
        loadedAt: lastLoadedAt,
      })
    }
    markLoaded()
  } finally {
    inFlight = false
    if (!silent) loading.value = false
  }
}

const refresh = () => {
  now.value = new Date()
  void loadAll(false)
  void feedCardRef.value?.reload()
}

let refreshTimer: number | undefined
const onVisibilityChange = () => {
  if (document.visibilityState !== 'visible') return
  now.value = new Date()
  if (Date.now() - lastLoadedAt >= BACKGROUND_REFRESH_MS) void loadAll(true)
}
const startTimers = () => {
  stopTimers()
  refreshTimer = window.setInterval(() => void loadAll(true), BACKGROUND_REFRESH_MS)
  document.addEventListener('visibilitychange', onVisibilityChange)
}
const stopTimers = () => {
  if (refreshTimer) window.clearInterval(refreshTimer)
  refreshTimer = undefined
  document.removeEventListener('visibilitychange', onVisibilityChange)
}

onMounted(() => {
  // 有缓存说明是工作台互切回来：直接展示缓存数据，后台静默刷新，不闪转圈
  void loadAll(!data.value)
})
onActivated(() => {
  now.value = new Date()
  startTimers()
})
onDeactivated(() => {
  stopTimers()
})
onBeforeUnmount(() => {
  stopTimers()
})
</script>

<template>
  <div v-loading="loading" class="pms-page exec-workbench">
    <section class="pms-card exec-hero">
      <div class="hero-copy">
        <h1>{{ greeting }}，{{ store.profile?.realName || '同事' }}</h1>
        <p>{{ dateText }} · 公司整体项目、交付与人力投入概览</p>
      </div>
      <div class="hero-ops">
        <WorkbenchSwitchButton
          v-if="canSwitchView"
          :model-value="viewMode"
          @update:model-value="onSwitchView"
        />
        <el-button circle :icon="RefreshCw" :loading="loading" title="刷新" @click="refresh" />
      </div>
    </section>

    <!-- 6 张等高可点击指标卡 -->
    <section class="kpi-grid">
      <button type="button" class="kpi-card pms-card" @click="goRunningProjects">
        <div class="kpi-top">
          <span class="kpi-label">进行中项目</span>
          <span class="kpi-icon is-blue"><FolderKanban :size="16" /></span>
        </div>
        <div class="kpi-value">{{ stats?.projectRunning ?? 0 }}</div>
        <div class="kpi-foot">去项目周期查看 ›</div>
      </button>

      <button type="button" class="kpi-card pms-card" @click="openDeliveryDrawer('month')">
        <div class="kpi-top">
          <span class="kpi-label">本月计划交付</span>
          <span class="kpi-icon is-cyan"><CalendarClock :size="16" /></span>
        </div>
        <div class="kpi-value">{{ stats?.monthDelivery ?? 0 }}</div>
        <div class="kpi-foot" :class="{ 'is-warn': (stats?.monthOverdue ?? 0) > 0 }">
          {{ (stats?.monthOverdue ?? 0) > 0 ? `逾期 ${stats?.monthOverdue} 个 · 看明细 ›` : '查看交付明细 ›' }}
        </div>
      </button>

      <button type="button" class="kpi-card pms-card" @click="openDeliveryDrawer('nextMonth')">
        <div class="kpi-top">
          <span class="kpi-label">下月计划交付</span>
          <span class="kpi-icon is-purple"><Briefcase :size="16" /></span>
        </div>
        <div class="kpi-value">{{ stats?.nextMonthDelivery ?? 0 }}</div>
        <div class="kpi-foot">查看下月明细 ›</div>
      </button>

      <button type="button" class="kpi-card pms-card" @click="openDeliveryDrawer('overdue')">
        <div class="kpi-top">
          <span class="kpi-label">逾期未交付</span>
          <span class="kpi-icon is-rose"><TriangleAlert :size="16" /></span>
        </div>
        <div class="kpi-value" :class="{ 'is-warn-num': (stats?.overdueTotal ?? 0) > 0 }">
          {{ stats?.overdueTotal ?? 0 }}
        </div>
        <div class="kpi-foot" :class="{ 'is-warn': (stats?.overdueTotal ?? 0) > 0 }">
          计划结束已过未结项 · 看明细 ›
        </div>
      </button>

      <button type="button" class="kpi-card pms-card" @click="goOpenIssues('BUG')">
        <div class="kpi-top">
          <span class="kpi-label">进行中 Bug</span>
          <span class="kpi-icon is-red"><Bug :size="16" /></span>
        </div>
        <div class="kpi-value">{{ countText(stats?.bugOpen ?? 0) }}</div>
        <div class="kpi-foot">累计关闭 {{ countText(stats?.bugClosedTotal ?? 0) }}</div>
      </button>

      <button type="button" class="kpi-card pms-card" @click="goOpenIssues('PROD')">
        <div class="kpi-top">
          <span class="kpi-label">进行中生产问题</span>
          <span class="kpi-icon is-orange"><ShieldAlert :size="16" /></span>
        </div>
        <div class="kpi-value">{{ countText(stats?.prodOpen ?? 0) }}</div>
        <div class="kpi-foot">累计关闭 {{ countText(stats?.prodClosedTotal ?? 0) }}</div>
      </button>
    </section>

    <div class="exec-grid">
      <!-- 左栏：甘特大图 + 宽版问题进行中 -->
      <div class="exec-col">
        <ExecGanttBoard :projects="projects" :stages="stages" />
        <ExecIssueBoard
          :bug-open="stats?.bugOpen ?? 0"
          :prod-open="stats?.prodOpen ?? 0"
          :top-bugs="topBugs"
          :top-prod-issues="topProdIssues"
        />
      </div>

      <!-- 右栏：待确认 + 两张图表 + 原版最新动态 -->
      <div class="exec-col">
        <section class="pms-card">
          <div class="pms-card-head">
            <span class="title">
              <ClipboardList :size="15" :stroke-width="1.9" />
              待你确认
            </span>
            <span class="pms-note">{{ pendingTodos.length }} 项</span>
          </div>
          <div v-if="pendingTodos.length" class="todo-list">
            <button
              v-for="item in pendingTodos"
              :key="item.key"
              type="button"
              class="todo-row"
              @click="go(item.path)"
            >
              <span class="todo-icon" :class="`is-${item.tone}`">
                <component :is="todoIcon(item.key)" :size="14" :stroke-width="1.8" />
              </span>
              <span class="todo-copy">
                <b>{{ item.label }}</b>
                <small>{{ item.desc }}</small>
              </span>
              <span class="todo-count" :class="`is-${item.tone}`">{{ item.count }}</span>
            </button>
          </div>
          <div v-else class="mini-empty">当前没有需要确认的事项</div>
        </section>

        <ExecChartsPanel :projects="projects" :worklog="worklog" />

        <ExecFeedCard ref="feedCardRef" />
      </div>
    </div>

    <!-- 交付明细抽屉 -->
    <el-drawer
      v-model="projDrawerVisible"
      :title="projDrawerTitle"
      class="exec-delivery-drawer"
      size="min(540px, 94vw)"
    >
      <div class="drawer-toolbar">
        <el-input
          v-model="drawerKeyword"
          clearable
          size="small"
          placeholder="搜索项目或负责人"
          class="drawer-search"
        />
        <el-checkbox v-if="projDrawerKind !== 'overdue'" v-model="drawerOnlyOverdue">
          只看逾期（{{ drawerOverdueCount }}）
        </el-checkbox>
      </div>
      <div class="drawer-summary">
        共 {{ drawerItems.length }} 个项目{{
          projDrawerKind === 'overdue'
            ? '（按计划结束日已过未结项统计，按逾期天数排序）'
            : '（按计划结束日期统计）'
        }}
      </div>

      <div class="dt-table">
        <div class="dt-head">
          <span class="dt-name">项目名称</span>
          <span class="dt-pm">负责人</span>
          <span class="dt-prog">进度</span>
          <span class="dt-date">计划交付</span>
        </div>
        <div v-if="drawerItems.length">
          <div v-for="p in drawerItems" :key="p.id" class="dt-row" @click="openProject(p.id)">
            <span class="dt-name" :title="p.name">
              <i class="health-dot" :style="{ background: healthColor(p.health) }"></i>
              {{ p.name }}
            </span>
            <span class="dt-pm">{{ p.pmName || '—' }}</span>
            <span class="dt-prog">{{ Math.round(p.progress) }}%</span>
            <span class="dt-date" :class="{ 'is-overdue': p.overdueDays > 0 }">
              <span>{{ p.planEnd || '—' }}</span>
              <small v-if="p.overdueDays > 0">逾期 {{ p.overdueDays }} 天</small>
            </span>
          </div>
        </div>
        <div v-else class="mini-empty drawer-empty">当前筛选条件下没有匹配的项目</div>
      </div>
    </el-drawer>
  </div>
</template>

<style scoped>
.exec-workbench {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.exec-hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 16px;
  padding: 16px 18px;
}

.hero-ops {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-left: auto;
}

.hero-copy h1 {
  margin: 0 0 6px;
  font-size: 20px;
  font-weight: 700;
  color: var(--pms-text, #1e293b);
}

.hero-copy p {
  margin: 0;
  font-size: 12.5px;
  color: var(--pms-text-3, #94a3b8);
}

.kpi-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 12px;
}

.kpi-card {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: space-between;
  height: 116px;
  padding: 14px 16px;
  text-align: left;
  font-family: inherit;
  cursor: pointer;
  transition: transform 0.15s ease, box-shadow 0.15s ease, border-color 0.15s ease;
}

.kpi-card:hover {
  border-color: var(--pms-primary, #3b6ef6);
  box-shadow: 0 6px 18px rgba(59, 110, 246, 0.1);
  transform: translateY(-1px);
}

.kpi-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}

.kpi-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text-2, #475569);
}

.kpi-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 8px;
}

.kpi-icon.is-blue { background: #eff6ff; color: #3b82f6; }
.kpi-icon.is-cyan { background: #ecfeff; color: #0891b2; }
.kpi-icon.is-purple { background: #f5f3ff; color: #7c3aed; }
.kpi-icon.is-orange { background: #ffedd5; color: #ea580c; }
.kpi-icon.is-red { background: #fee2e2; color: #dc2626; }
.kpi-icon.is-green { background: #f0fdf4; color: #16a34a; }
.kpi-icon.is-rose { background: #ffe4e6; color: #e11d48; }

.kpi-value.is-warn-num {
  color: #e11d48;
}

.kpi-value {
  font-size: 28px;
  font-weight: 700;
  line-height: 1.1;
  color: var(--pms-text, #0f172a);
  font-variant-numeric: tabular-nums;
}

.kpi-foot {
  width: 100%;
  overflow: hidden;
  font-size: 11.5px;
  line-height: 1.3;
  color: var(--pms-text-3, #94a3b8);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.kpi-foot.is-warn { color: #d97706; }

.exec-grid {
  display: grid;
  grid-template-columns: minmax(0, 8fr) minmax(0, 4fr);
  gap: 16px;
  align-items: start;
}

.exec-col {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 14px;
  font-weight: 600;
  color: var(--pms-text, #1e293b);
}

.mini-empty {
  padding: 22px 12px;
  text-align: center;
  font-size: 12.5px;
  color: var(--pms-text-3, #94a3b8);
}

.todo-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.todo-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--pms-line-soft, #e2e8f0);
  border-radius: 8px;
  background: var(--pms-bg-soft, #f8fafc);
  text-align: left;
  cursor: pointer;
}

.todo-row:hover { border-color: var(--pms-primary, #3b6ef6); }

.todo-icon {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 8px;
}

.todo-icon.is-warning { background: #fef3c7; color: #d97706; }
.todo-icon.is-primary { background: #dbeafe; color: #2563eb; }
.todo-icon.is-danger { background: #fee2e2; color: #dc2626; }

.todo-copy {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.todo-copy b { font-size: 13px; color: var(--pms-text, #1e293b); }

.todo-copy small {
  overflow: hidden;
  font-size: 11.5px;
  color: var(--pms-text-3, #94a3b8);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.todo-count { flex: none; font-size: 15px; font-weight: 700; }
.todo-count.is-warning { color: #d97706; }
.todo-count.is-primary { color: #2563eb; }
.todo-count.is-danger { color: #dc2626; }

/* 全局 styles.css 将 .el-drawer__body padding 设为 0，此处按项目抽屉规范补回留白并禁止横向溢出 */
:global(.exec-delivery-drawer .el-drawer__body) {
  padding: 16px 20px 20px;
  overflow-x: hidden;
  box-sizing: border-box;
}

:global(.exec-delivery-drawer .el-drawer__header) {
  margin-bottom: 0;
  padding: 14px 20px;
  border-bottom: 1px solid var(--pms-line-soft, #e8edf6);
  font-size: 15px;
  font-weight: 600;
}

.drawer-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  width: 100%;
  box-sizing: border-box;
}

.drawer-search {
  flex: 1;
  min-width: 0;
  max-width: 240px;
}

.drawer-toolbar :deep(.el-checkbox) {
  flex: none;
  margin-right: 0;
}

.drawer-toolbar :deep(.el-checkbox__label) {
  white-space: nowrap;
}

.drawer-summary {
  margin: 10px 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--pms-text-3, #94a3b8);
  word-break: break-word;
}

.dt-table {
  width: 100%;
  max-width: 100%;
  box-sizing: border-box;
  border: 1px solid var(--pms-line-soft, #e2e8f0);
  border-radius: 8px;
  overflow: hidden;
}

.dt-head,
.dt-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 64px 44px 104px;
  gap: 8px;
  align-items: center;
  padding: 0 10px;
}

.dt-head {
  height: 34px;
  background: var(--pms-bg-soft, #f8fafc);
  border-bottom: 1px solid var(--pms-line-soft, #e2e8f0);
  font-size: 12px;
  font-weight: 600;
  color: var(--pms-text-2, #475569);
}

.dt-row {
  min-height: 46px;
  padding-top: 7px;
  padding-bottom: 7px;
  border-bottom: 1px solid rgba(226, 232, 240, 0.6);
  cursor: pointer;
}

.dt-row:last-child { border-bottom: none; }
.dt-row:hover { background: #f8fbff; }

.dt-name {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  overflow: hidden;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--pms-text, #1e293b);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.health-dot {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.dt-pm {
  overflow: hidden;
  font-size: 12px;
  color: var(--pms-text-2, #475569);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dt-prog {
  font-size: 12px;
  text-align: center;
  color: var(--pms-text-2, #475569);
}

.dt-date {
  display: flex;
  flex-direction: column;
  gap: 1px;
  font-size: 12px;
  color: var(--pms-text, #1e293b);
  font-variant-numeric: tabular-nums;
}

.dt-date small { font-size: 11px; color: #ef4444; }
.dt-date.is-overdue { color: #ef4444; }
.drawer-empty { padding-top: 60px; }

@media (max-width: 1440px) {
  .kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}

@media (max-width: 1200px) {
  .exec-grid { grid-template-columns: minmax(0, 1fr); }
}

@media (max-width: 720px) {
  .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
