<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch, type Component } from 'vue'
import { useRouter } from 'vue-router'
import {
  Building2,
  CalendarClock,
  CirclePlay,
  Filter as FilterIcon,
  FolderKanban,
  Gauge,
  NotebookPen,
  RefreshCw,
  Search,
  ShieldAlert,
  Timer,
  TriangleAlert
} from 'lucide-vue-next'
import {
  deptBoard,
  deptMembers,
  deptRejectRecords,
  projectBoard,
  reportDepts,
  type DeptRejectItem
} from '@/api'
import ChartBox from '@/components/ChartBox.vue'
import PersonProfileDrawer from '@/components/PersonProfileDrawer.vue'
import { ISSUE_REJECT_SOURCE } from '@/utils/dict'
import { useKeepAliveRefresh } from '@/utils/keepAlive'
import { useUserStore } from '@/stores/user'

defineOptions({ name: 'ReportsPage' })

interface DeptRow {
  id: string
  parentId: string
  deptName: string
}

interface DeptNode {
  value: string
  label: string
  children?: DeptNode[]
}

interface ProjectMetric {
  projectId: string
  projectName: string
  deptId: string
  status: string
  health: string
  progress: number
  delayDays: number
  plannedHours: number
  actualHours: number
  riskOpen: number
  issueOpen: number
  changeCount: number
  logFillRate: number
}

interface BoardSummary {
  projectCount: number
  inProgressCount: number
  delayedCount: number
  avgProgress: number
  riskOpen: number
  issueOpen: number
  changeCount: number
  plannedHours: number
  actualHours: number
  avgLogFillRate: number
  byHealth: Record<string, number>
}

interface MeetingRecent {
  logDate: string
  userName: string
  hours: number
  content: string
}

/** 部门会议日志统计（近 N 天，后端按已生效日志汇总）。 */
interface MeetingStats {
  days: number
  logCount: number
  hours: number
  userCount: number
  avgHours: number
  /** 会议工时占同期全部日志工时的比例（0~100）。 */
  hourRatio: number
  recent: MeetingRecent[]
}

interface StageItem {
  id: string
  stageName: string
  progress: number
  weight: number
  planStart: string
  planEnd: string
  actualStart?: string | null
  actualEnd?: string | null
}

interface ProjectBoardData {
  metric: ProjectMetric
  stages: StageItem[]
}

interface MemberLoad {
  userId: string
  realName: string
  deptId: string
  hours: number
  projects: number
  logDays: number
  fillRate: number
}

type TagType = 'primary' | 'success' | 'info' | 'warning' | 'danger'

const ALL_DEPT = '__all__'

const store = useUserStore()
const router = useRouter()
const loading = ref(false)
const flatDepts = ref<DeptRow[]>([])
const deptId = ref('')
const summary = ref<BoardSummary>({
  projectCount: 0,
  inProgressCount: 0,
  delayedCount: 0,
  avgProgress: 0,
  riskOpen: 0,
  issueOpen: 0,
  changeCount: 0,
  plannedHours: 0,
  actualHours: 0,
  avgLogFillRate: 0,
  byHealth: {}
})
const projects = ref<ProjectMetric[]>([])
const meeting = ref<MeetingStats>({
  days: 30,
  logCount: 0,
  hours: 0,
  userCount: 0,
  avgHours: 0,
  hourRatio: 0,
  recent: []
})
/** 是否连同下级部门一起统计（部门领导看整棵子树）。 */
const includeSub = ref(false)
/** 项目明细的快捷筛选与关键字（纯前端过滤，KPI 卡片可联动）。 */
const filterKey = ref('')
const keyword = ref('')
const FILTER_TABS = [
  { key: '', label: '全部' },
  { key: 'RUNNING', label: '进行中' },
  { key: 'DELAYED', label: '延期' },
  { key: 'RISK', label: '有风险' }
]
const filteredProjects = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  return projects.value.filter((row) => {
    if (filterKey.value === 'RUNNING' && row.status !== 'IN_PROGRESS') return false
    if (filterKey.value === 'DELAYED' && Number(row.delayDays || 0) <= 0) return false
    if (filterKey.value === 'RISK' && Number(row.riskOpen || 0) <= 0) return false
    if (!kw) return true
    return String(row.projectName || '').toLowerCase().includes(kw)
  })
})
const projectListRef = ref<HTMLElement | null>(null)
const toggleFilter = (key?: string) => {
  if (!key) return
  const active = filterKey.value === key
  filterKey.value = active ? '' : key
  // 项目明细在页面下方，切到筛选后滚动过去，避免点了看起来没反应
  if (!active) {
    nextTick(() => {
      projectListRef.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    })
  }
}

/** 项目明细分页：部门下项目多时避免一屏拉太长，筛选后回到第一页。 */
const PROJECT_PAGE_SIZE = 10
const projectPage = ref(1)
const pagedProjects = computed(() => {
  const start = (projectPage.value - 1) * PROJECT_PAGE_SIZE
  return filteredProjects.value.slice(start, start + PROJECT_PAGE_SIZE)
})
watch([filterKey, keyword], () => {
  projectPage.value = 1
})
watch(filteredProjects, (rows) => {
  const maxPage = Math.max(1, Math.ceil(rows.length / PROJECT_PAGE_SIZE))
  if (projectPage.value > maxPage) projectPage.value = maxPage
})

/* ------------------------------ 成员负载 ------------------------------ */
const trendDays = ref(30)
const memberLoad = ref<MemberLoad[]>([])
const memberAllVisible = ref(false)
const visibleMemberLoad = computed(() => memberLoad.value.slice(0, 5))
const memberTotalHours = computed(() =>
  memberLoad.value.reduce((sum, item) => sum + Number(item.hours || 0), 0)
)
const memberAvgFillRate = computed(() => {
  if (!memberLoad.value.length) return 0
  return (
    memberLoad.value.reduce((sum, item) => sum + Number(item.fillRate || 0), 0) /
    memberLoad.value.length
  )
})

const loadMemberLoad = async () => {
  const ids = selectedDeptIds()
  if (!ids.length) return
  const memberData = await deptMembers(ids, includeSub.value, trendDays.value).catch(() => null)
  memberLoad.value = ((memberData?.members as unknown as MemberLoad[]) || []).slice()
}

const STATUS_META: Record<string, { label: string; tone: TagType }> = {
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
const statusLabel = (status: string) => STATUS_META[status]?.label ?? status ?? '-'
const statusTone = (status: string): TagType => STATUS_META[status]?.tone ?? 'info'

const HEALTH_META: Record<string, { label: string; tone: TagType; dot: string }> = {
  GREEN: { label: '健康', tone: 'success', dot: 'ok' },
  YELLOW: { label: '预警', tone: 'warning', dot: 'warn' },
  RED: { label: '风险', tone: 'danger', dot: 'danger' }
}
const healthMeta = (health: string) =>
  HEALTH_META[health] || { label: health || '-', tone: 'info' as TagType, dot: 'ok' }

const num = (value: unknown, digits = 0) => {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) return '0'
  return digits > 0 ? parsed.toFixed(digits) : String(Math.round(parsed))
}

const buildDeptTree = (list: DeptRow[]): DeptNode[] => {
  const nodes = new Map<string, DeptNode>()
  list.forEach((item) =>
    nodes.set(String(item.id), {
      value: String(item.id),
      label: item.deptName,
      children: []
    })
  )
  const roots: DeptNode[] = []
  list.forEach((item) => {
    const node = nodes.get(String(item.id))
    if (!node) return
    const parent = nodes.get(String(item.parentId))
    if (parent && parent !== node) parent.children?.push(node)
    else roots.push(node)
  })
  return roots
}

const deptOptions = computed<DeptNode[]>(() => {
  const roots = buildDeptTree(flatDepts.value)
  if (flatDepts.value.length > 1) {
    return [{ value: ALL_DEPT, label: '全部可见部门' }, ...roots]
  }
  return roots
})

const deptLabel = computed(() => {
  if (deptId.value === ALL_DEPT) return '全部可见部门'
  return flatDepts.value.find((item) => String(item.id) === deptId.value)?.deptName || '本部门'
})

const selectedDeptIds = () => {
  if (deptId.value === ALL_DEPT) return flatDepts.value.map((item) => String(item.id))
  return deptId.value ? [deptId.value] : []
}

/* ------------------------------ 驳回记录 ------------------------------ */
const REJECT_PAGE_SIZE = 10
const rejectRows = ref<DeptRejectItem[]>([])
const rejectTotal = ref(0)
const rejectPage = ref(1)
const rejectSource = ref('')
const rejectType = ref('')
const rejectKeyword = ref('')
const rejectLoading = ref(false)

const loadRejects = async () => {
  const ids = selectedDeptIds()
  if (!ids.length) {
    rejectRows.value = []
    rejectTotal.value = 0
    return
  }
  rejectLoading.value = true
  try {
    const keyword = rejectKeyword.value.trim()
    const data = await deptRejectRecords(ids, includeSub.value, {
      pageNum: rejectPage.value,
      pageSize: REJECT_PAGE_SIZE,
      ...(rejectSource.value ? { source: rejectSource.value } : {}),
      ...(rejectType.value ? { issueType: rejectType.value } : {}),
      ...(keyword ? { keyword } : {})
    })
    rejectRows.value = data.list || []
    rejectTotal.value = Number(data.total || 0)
  } catch {
    rejectRows.value = []
    rejectTotal.value = 0
  } finally {
    rejectLoading.value = false
  }
}

const searchRejects = () => {
  rejectPage.value = 1
  void loadRejects()
}

const openRejectIssue = (row: DeptRejectItem) => {
  const base = row.issueType === 'PROD' ? '/prod-issues' : '/bugs'
  router.push(`${base}/${row.issueId}`)
}

/** 驳回时间精确到分钟，列表里够用且不挤。 */
const rejectTime = (value: string) => {
  const text = String(value || '').replace('T', ' ')
  return text ? text.slice(0, 16) : '—'
}

const healthList = computed(() => {
  const total = Number(summary.value.projectCount || 0)
  return ['GREEN', 'YELLOW', 'RED'].map((key) => {
    const count = Number(summary.value.byHealth?.[key] || 0)
    return {
      key,
      ...HEALTH_META[key],
      count,
      percent: total > 0 ? Math.round((count / total) * 100) : 0
    }
  })
})

/** 项目进度分段：低进度在前，100% 单独成段，避免边界重复计数。 */
const PROGRESS_BANDS = [
  { label: '0–25%', from: 0, to: 25 },
  { label: '25–50%', from: 25, to: 50 },
  { label: '50–75%', from: 50, to: 75 },
  { label: '75–99%', from: 75, to: 100 },
  { label: '100%', from: 100, to: 101 }
] as const

const progressBuckets = computed(() => {
  const total = projects.value.length
  return PROGRESS_BANDS.map((band) => {
    const rows = projects.value.filter((row) => {
      const progress = Math.min(Math.max(Number(row.progress) || 0, 0), 100)
      return progress >= band.from && progress < band.to
    })
    const risk = rows.filter((row) => row.health === 'RED').length
    return {
      label: band.label,
      count: rows.length,
      risk,
      percent: total ? Math.round((rows.length / total) * 100) : 0
    }
  })
})

/** 横向条形图：条形长度表示项目数，右侧红色胶囊单独提示风险项目数。 */
const progressOption = computed(() => {
  const items = progressBuckets.value
  return {
    animationDuration: 360,
    grid: { left: 2, right: 100, top: 4, bottom: 2, containLabel: true },
    tooltip: {
      trigger: 'axis',
      confine: true,
      axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(51,112,255,0.06)' } },
      formatter: (params: any) => {
        const list = Array.isArray(params) ? params : [params]
        const item = items[Number(list[0]?.dataIndex ?? 0)]
        if (!item) return ''
        const rows = [`${item.label} · ${item.count} 个项目`, `占全部项目 ${item.percent}%`]
        if (item.risk) rows.push(`<span style="color:#b42318">风险项目 ${item.risk} 个</span>`)
        return rows.join('<br/>')
      }
    },
    xAxis: {
      type: 'value',
      show: false,
      min: 0,
      minInterval: 1
    },
    yAxis: {
      type: 'category',
      inverse: true,
      data: items.map((item) => item.label),
      axisTick: { show: false },
      axisLine: { show: false },
      axisLabel: { fontSize: 11, color: '#5b6b82' }
    },
    series: [
      {
        type: 'bar',
        data: items.map((item) => item.count),
        barWidth: 18,
        showBackground: true,
        backgroundStyle: { color: '#f2f5fb', borderRadius: 9 },
        itemStyle: { color: '#356df3', borderRadius: [0, 9, 9, 0] },
        label: {
          show: true,
          position: 'right',
          distance: 8,
          formatter: (params: any) => {
            const item = items[params.dataIndex]
            if (!item) return ''
            return item.risk
              ? `{count|${item.count} 个}{risk|风险 ${item.risk}}`
              : `{count|${item.count} 个}`
          },
          rich: {
            count: { color: '#5b6b82', fontSize: 11, fontWeight: 600, padding: [0, 6, 0, 0] },
            risk: {
              color: '#b42318',
              fontSize: 10,
              backgroundColor: '#fdeeef',
              borderRadius: 4,
              padding: [2, 5, 2, 5]
            }
          }
        },
        emphasis: { itemStyle: { color: '#285edb' } }
      }
    ]
  }
})

const plannedHours = computed(() => Number(summary.value.plannedHours || 0))
const actualHours = computed(() => Number(summary.value.actualHours || 0))
/** 实际 / 计划 的真实比例（不截断，超支时大于 100）。 */
const execRatio = computed(() =>
  plannedHours.value > 0 ? (actualHours.value / plannedHours.value) * 100 : 0
)
/** 两条对比条按同一基准缩放，超支时计划条会明显短于实际条。 */
const execScale = computed(() => Math.max(actualHours.value, plannedHours.value, 1))
const actualBarWidth = computed(() => (actualHours.value / execScale.value) * 100)
const plannedBarWidth = computed(() => (plannedHours.value / execScale.value) * 100)
const execOver = computed(() => plannedHours.value > 0 && actualHours.value > plannedHours.value)
const execDelta = computed(() => Math.abs(plannedHours.value - actualHours.value))
const execTone = computed(() => (execOver.value ? 'is-over' : ''))

interface KpiItem {
  key: string
  label: string
  icon: Component
  tone?: string
  value: string
  /** 可点击的 KPI 会带上对应筛选键，点击联动下方项目明细。 */
  filter?: string
}

const kpis = computed<KpiItem[]>(() => [
  {
    key: 'projectCount',
    label: '项目总数',
    icon: FolderKanban,
    value: num(summary.value.projectCount)
  },
  {
    key: 'inProgressCount',
    label: '进行中',
    icon: CirclePlay,
    tone: 'primary',
    value: num(summary.value.inProgressCount),
    filter: 'RUNNING'
  },
  {
    key: 'delayedCount',
    label: '延期项目',
    icon: TriangleAlert,
    tone: 'warning',
    value: num(summary.value.delayedCount),
    filter: 'DELAYED'
  },
  {
    key: 'riskOpen',
    label: '开放风险',
    icon: ShieldAlert,
    tone: 'danger',
    value: num(summary.value.riskOpen),
    filter: 'RISK'
  },
  {
    key: 'avgProgress',
    label: '平均进度',
    icon: Gauge,
    value: `${num(summary.value.avgProgress, 1)}%`
  },
  {
    key: 'avgLogFillRate',
    label: '日志填写率',
    icon: NotebookPen,
    value: `${num(summary.value.avgLogFillRate, 1)}%`
  },
  {
    key: 'meetingLogCount',
    label: '会议日志',
    icon: CalendarClock,
    tone: 'primary',
    value: `${num(meeting.value.logCount)} 条`
  },
  {
    key: 'meetingHours',
    label: '会议工时',
    icon: Timer,
    value: `${num(meeting.value.hours, 1)}h`
  }
])

const loadDepts = async () => {
  try {
    flatDepts.value = (await reportDepts()) as unknown as DeptRow[]
  } catch {
    flatDepts.value = []
  }
  // 全公司数据范围（管理员 / 公司领导 / PMO / 产品总监）默认看全部可见部门；
  // 部门领导等受限账号默认看本部门。
  if (flatDepts.value.length > 1 && store.profile?.allScope) {
    deptId.value = ALL_DEPT
    return
  }
  const own = String(store.profile?.deptId || '')
  if (flatDepts.value.some((item) => String(item.id) === own)) {
    deptId.value = own
  } else {
    const roots = buildDeptTree(flatDepts.value)
    deptId.value = roots[0]?.value || ALL_DEPT
  }
  // 默认选中的部门如果还有下级，自动带上下级部门一起统计
  if (deptId.value !== ALL_DEPT) syncIncludeSubForDept()
}

const loadBoard = async (silent = false) => {
  if (!deptId.value) return
  // 静默刷新（keep-alive 过期补刷）不弹全屏 loading，数据回来后原地替换
  if (!silent) loading.value = true
  try {
    // 部门项目指标、成员负载、驳回记录三块互不依赖，并行请求，避免串行等待
    const [data] = await Promise.all([
      deptBoard(selectedDeptIds(), includeSub.value),
      loadMemberLoad(),
      loadRejects()
    ])
    summary.value = (data.summary as unknown as BoardSummary) || summary.value
    const meetingData = data.meeting as unknown as MeetingStats | undefined
    if (meetingData) meeting.value = meetingData
    const rows = ((data.projects as unknown as ProjectMetric[]) || []).slice()
    const healthOrder: Record<string, number> = { RED: 0, YELLOW: 1, GREEN: 2 }
    rows.sort(
      (a, b) =>
        (healthOrder[a.health] ?? 3) - (healthOrder[b.health] ?? 3) ||
        Number(b.delayDays || 0) - Number(a.delayDays || 0)
    )
    projects.value = rows
  } catch {
    if (!silent) projects.value = []
  } finally {
    if (!silent) loading.value = false
    markLoaded()
  }
}

const { markLoaded } = useKeepAliveRefresh(() => loadBoard(true))

/** 部门或范围变化：看板与驳回记录都重查，驳回分页回到第一页。 */
const onScopeChange = () => {
  rejectPage.value = 1
  void loadBoard()
}

/** 有下级部门的节点（如总公司、上海技术）：默认勾上「含下级部门」避免直属项目为空时看板全是 0。 */
const hasChildDept = (id: string) =>
  Boolean(id) &&
  id !== ALL_DEPT &&
  flatDepts.value.some((item) => String(item.parentId) === String(id))

const syncIncludeSubForDept = () => {
  if (hasChildDept(String(deptId.value || ''))) includeSub.value = true
}
const onDeptChange = () => {
  // 任意有下级部门的非叶子节点：默认连同下级一起统计，避免只看直属项目时为 0
  syncIncludeSubForDept()
  onScopeChange()
}

/* ------------------------------ 项目下钻 ------------------------------ */
const projectVisible = ref(false)
const projectLoading = ref(false)
const projectData = ref<ProjectBoardData | null>(null)
const projectMetric = computed(() => projectData.value?.metric || null)

const openProject = async (row: any) => {
  projectVisible.value = true
  projectLoading.value = true
  projectData.value = null
  try {
    projectData.value = (await projectBoard(row.projectId)) as unknown as ProjectBoardData
  } catch {
    projectVisible.value = false
  } finally {
    projectLoading.value = false
  }
}

/* ------------------------------ 人员画像 ------------------------------ */
const canViewPerson = computed(() => store.has('report:person:view'))
const personVisible = ref(false)
const personUserId = ref('')
const personDateFrom = ref('')
const personDateTo = ref('')

const isoDate = (value: Date) =>
  `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, '0')}-${String(
    value.getDate()
  ).padStart(2, '0')}`

const openPerson = (row: any) => {
  const userId = String(row?.userId || '')
  if (!userId || !canViewPerson.value) return
  const end = new Date()
  const start = new Date(end)
  start.setDate(end.getDate() - Math.max(trendDays.value, 1) + 1)
  personUserId.value = userId
  personDateFrom.value = isoDate(start)
  personDateTo.value = isoDate(end)
  personVisible.value = true
}

/** 从「查看全部」抽屉进入画像时，先收起成员列表抽屉，避免两层抽屉叠加。 */
const openMemberProfile = (member: MemberLoad) => {
  if (!canViewPerson.value) return
  memberAllVisible.value = false
  openPerson(member)
}

const formatDate = (value: string) => (value ? String(value).slice(0, 10) : '—')

onMounted(async () => {
  await loadDepts()
  await loadBoard()
})
</script>

<template>
  <div class="pms-page">
    <div class="pms-card board-head">
      <div class="head-copy">
        <h2>
          <Building2 :size="18" :stroke-width="1.9" />
          部门看板
        </h2>
        <p>按部门查看项目健康度、进度、成本与日志填写情况，点击项目可下钻阶段进度。</p>
      </div>
      <div class="head-ops">
        <div class="ops-main">
          <el-tree-select
            v-model="deptId"
            class="dept-select"
            :data="deptOptions"
            default-expand-all
            filterable
            check-strictly
            placeholder="选择部门"
            @change="onDeptChange"
          />
        </div>
        <div class="ops-actions">
          <el-checkbox
            v-model="includeSub"
            size="small"
            :disabled="deptId === ALL_DEPT"
            @change="onScopeChange"
          >
            含下级部门
          </el-checkbox>
          <el-button circle :icon="RefreshCw" :loading="loading" title="刷新" @click="loadBoard()" />
        </div>
      </div>
    </div>

    <section class="kpi-board" v-loading="loading">
      <article
        v-for="item in kpis"
        :key="item.key"
        class="kpi"
        :class="[
          `tone-${item.tone || 'default'}`,
          { 'is-clickable': Boolean(item.filter), 'is-active': item.filter && filterKey === item.filter }
        ]"
        :title="
          item.filter
            ? filterKey === item.filter
              ? '点击取消筛选'
              : '点击筛选下方项目明细'
            : undefined
        "
        @click="toggleFilter(item.filter)"
      >
        <span v-if="item.filter" class="kpi-hint">
          <FilterIcon :size="11" :stroke-width="2" />
          {{ filterKey === item.filter ? '已筛选' : '筛选' }}
        </span>
        <span class="kpi-icon">
          <component :is="item.icon" :size="16" :stroke-width="1.75" />
        </span>
        <span class="kpi-value">{{ item.value }}</span>
        <span class="kpi-label">{{ item.label }}</span>
      </article>
    </section>

    <div class="insight-grid">
      <article class="pms-card insight-card health-card">
        <h3>
          健康度分布
          <span class="card-note">{{ deptLabel }} · {{ summary.projectCount ?? 0 }} 个项目</span>
        </h3>
        <div class="health-bar">
          <span
            v-for="item in healthList"
            :key="item.key"
            :class="`bg-${item.dot}`"
            :style="{ width: `${item.percent}%` }"
          ></span>
        </div>
        <div class="health-grid">
          <div v-for="item in healthList" :key="item.key" class="metric-tile health-item">
            <span class="metric-label">
              <span class="health-dot" :class="`dot-${item.dot}`"></span>
              {{ item.label }}
            </span>
            <span class="metric-value">
              {{ item.count }}<small>{{ item.percent }}%</small>
            </span>
          </div>
        </div>
        <div class="health-foot">
          <span>预警 + 风险</span>
          <b>{{ healthList[1].count + healthList[2].count }} 个</b>
          <span class="health-foot-pct">
            占 {{ healthList[1].percent + healthList[2].percent }}%
          </span>
        </div>
      </article>

      <article class="pms-card insight-card exec-card">
        <h3>
          工时与执行
          <span class="card-note">计划 / 实际对比</span>
        </h3>
        <div class="exec-head">
          <div class="exec-figure">
            <b class="exec-percent" :class="execTone">{{ num(execRatio, 0) }}%</b>
            <span class="exec-caption">工时执行率</span>
          </div>
          <span class="exec-delta" :class="execTone">
            {{ execOver ? `超支 ${num(execDelta, 1)}h` : `剩余 ${num(execDelta, 1)}h` }}
          </span>
        </div>
        <div class="exec-bars">
          <div class="exec-row">
            <span class="exec-name">实际</span>
            <div class="exec-track">
              <i
                class="exec-fill"
                :class="execTone"
                :style="{ width: `${actualBarWidth}%` }"
              ></i>
            </div>
            <b class="exec-hours">{{ num(actualHours, 1) }}h</b>
          </div>
          <div class="exec-row">
            <span class="exec-name">计划</span>
            <div class="exec-track">
              <i class="exec-fill is-plan" :style="{ width: `${plannedBarWidth}%` }"></i>
            </div>
            <b class="exec-hours">{{ num(plannedHours, 1) }}h</b>
          </div>
        </div>
        <div class="mini-stats exec-stats">
          <div class="metric-tile">
            <span class="metric-label">变更数量</span>
            <span class="metric-value">{{ num(summary.changeCount) }}</span>
          </div>
          <div class="metric-tile">
            <span class="metric-label">未关闭问题</span>
            <span class="metric-value">{{ num(summary.issueOpen) }}</span>
          </div>
        </div>
      </article>

      <article class="pms-card insight-card progress-card">
        <h3>
          项目进度分布
          <span class="card-note">按当前进度分段 · 红色为风险项目</span>
        </h3>
        <template v-if="projects.length">
          <ChartBox :option="progressOption" height="190px" />
          <div class="progress-legend">
            <span><i class="progress-dot is-primary"></i>项目数</span>
            <span><i class="progress-dot is-danger"></i>风险项目数</span>
            <span class="progress-total">共 {{ projects.length }} 个项目</span>
          </div>
        </template>
        <el-empty v-else description="当前部门暂无可统计项目" :image-size="60" />
      </article>

      <article class="pms-card insight-card member-card">
        <div class="card-head">
          <h3>
            成员负载
            <span class="card-note">
              {{ memberLoad.length }} 人 · {{ canViewPerson ? '点击查看画像' : '按工时排序' }}
            </span>
          </h3>
          <el-select
            v-model="trendDays"
            size="small"
            class="days-select"
            @change="loadMemberLoad"
          >
            <el-option :value="7" label="近 7 天" />
            <el-option :value="30" label="近 30 天" />
            <el-option :value="90" label="近 90 天" />
          </el-select>
        </div>
        <div
          v-if="memberLoad.length"
          class="member-list"
          :class="{ 'is-sparse': visibleMemberLoad.length < 5 }"
        >
          <div
            v-for="member in visibleMemberLoad"
            :key="member.userId"
            class="member-row"
            :class="{ 'is-clickable': canViewPerson }"
            @click="openPerson(member)"
          >
            <span class="member-avatar">
              {{ (member.realName || member.userId || '?').slice(0, 1) }}
            </span>
            <div class="member-main">
              <span class="member-name">{{ member.realName || member.userId }}</span>
              <span class="member-meta">
                {{ member.projects }} 个项目 · {{ member.logDays }} 天日志
              </span>
            </div>
            <div class="member-hours" title="工时">
              <b>{{ num(member.hours, 1) }}<small>h</small></b>
            </div>
            <div class="member-fill">
              <div class="member-fill-head">
                <span>填写率</span>
                <b :class="{ 'danger-text': Number(member.fillRate) < 60 }">
                  {{ num(member.fillRate, 0) }}%
                </b>
              </div>
              <el-progress
                :percentage="Math.min(Math.max(Number(member.fillRate) || 0, 0), 100)"
                :stroke-width="6"
                :show-text="false"
              />
            </div>
          </div>
        </div>
        <el-empty
          v-else
          description="该范围内暂无在职成员，或还没有已确认的工时"
          :image-size="60"
        />
        <div v-if="memberLoad.length" class="member-footer">
          <span>总工时 <b>{{ num(memberTotalHours, 1) }}h</b></span>
          <span>平均填写率 <b>{{ num(memberAvgFillRate, 0) }}%</b></span>
          <el-button
            v-if="memberLoad.length > 5"
            link
            type="primary"
            size="small"
            class="member-more"
            @click="memberAllVisible = true"
          >
            查看全部 {{ memberLoad.length }} 人
          </el-button>
        </div>
      </article>
    </div>

    <div ref="projectListRef" class="pms-card project-detail-card">
      <h3>
        项目明细
        <span class="card-note">风险优先排序，点击查看项目看板</span>
      </h3>
      <div class="table-toolbar">
        <div class="filter-tabs">
          <button
            v-for="item in FILTER_TABS"
            :key="item.key"
            type="button"
            :class="{ 'is-active': filterKey === item.key }"
            @click="filterKey = item.key"
          >
            {{ item.label }}
          </button>
        </div>
        <span class="card-note">{{ filteredProjects.length }} / {{ projects.length }} 个项目</span>
        <el-input
          v-model="keyword"
          class="table-search"
          size="small"
          placeholder="搜索项目名称"
          :prefix-icon="Search"
          clearable
        />
      </div>
      <el-table :data="pagedProjects" size="small">
        <template #empty>
          <el-empty
            :description="filterKey || keyword ? '没有匹配的项目' : '当前部门暂无可查看项目'"
            :image-size="64"
          />
        </template>
        <el-table-column prop="projectName" label="项目" min-width="170" show-overflow-tooltip />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusTone(row.status)" size="small">
              {{ statusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="健康度" width="84">
          <template #default="{ row }">
            <el-tag :type="healthMeta(row.health).tone" size="small">
              {{ healthMeta(row.health).label }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="进度" width="150">
          <template #default="{ row }">
            <div class="progress-cell">
              <el-progress
                :percentage="Math.min(Math.max(Number(row.progress) || 0, 0), 100)"
                :stroke-width="6"
                :show-text="false"
              />
              <span class="progress-text">{{ num(row.progress, 1) }}%</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="延期(天)" width="90">
          <template #default="{ row }">
            <span :class="{ 'delay-bad': Number(row.delayDays) > 0 }">{{ row.delayDays }}</span>
          </template>
        </el-table-column>
        <el-table-column label="风险" width="72">
          <template #default="{ row }">
            <span :class="{ 'danger-text': Number(row.riskOpen) > 0 }">{{ row.riskOpen }}</span>
          </template>
        </el-table-column>
        <el-table-column label="日志填写率" width="110" class-name="pms-mobile-hide">
          <template #default="{ row }">
            <span :class="{ 'danger-text': Number(row.logFillRate) < 60 }">
              {{ num(row.logFillRate, 0) }}%
            </span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="72">
          <template #default="{ row }">
            <el-button link type="primary" @click="openProject(row)">查看</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="filteredProjects.length > PROJECT_PAGE_SIZE" class="project-pager">
        <el-pagination
          v-model:current-page="projectPage"
          :page-size="PROJECT_PAGE_SIZE"
          :total="filteredProjects.length"
          layout="prev, pager, next"
          size="small"
          background
        />
      </div>
    </div>

    <div class="pms-card reject-card">
      <h3>
        驳回记录
        <span class="card-note">按项目 / 负责人所属部门归口 · {{ rejectTotal }} 条</span>
      </h3>
      <div class="table-toolbar">
        <el-select
          v-model="rejectSource"
          class="reject-filter"
          size="small"
          clearable
          placeholder="全部驳回方"
          @change="searchRejects"
        >
          <el-option
            v-for="(meta, key) in ISSUE_REJECT_SOURCE"
            :key="key"
            :label="meta.label"
            :value="key"
          />
        </el-select>
        <el-select
          v-model="rejectType"
          class="reject-filter"
          size="small"
          clearable
          placeholder="全部类型"
          @change="searchRejects"
        >
          <el-option label="Bug" value="BUG" />
          <el-option label="生产问题" value="PROD" />
        </el-select>
        <el-input
          v-model="rejectKeyword"
          class="table-search"
          size="small"
          placeholder="搜索问题编号 / 标题"
          :prefix-icon="Search"
          clearable
          @keyup.enter="searchRejects"
          @clear="searchRejects"
        />
      </div>
      <el-table v-loading="rejectLoading" :data="rejectRows" size="small">
        <template #empty>
          <el-empty description="当前部门暂无驳回记录" :image-size="64" />
        </template>
        <el-table-column label="驳回时间" width="140">
          <template #default="{ row }">{{ rejectTime(row.rejectAt) }}</template>
        </el-table-column>
        <el-table-column label="问题" min-width="200" show-overflow-tooltip>
          <template #default="{ row }">
            <el-button link type="primary" @click="openRejectIssue(row as DeptRejectItem)">
              {{ row.issueNo }}
            </el-button>
            <span class="reject-title">{{ row.title }}</span>
          </template>
        </el-table-column>
        <el-table-column label="类型" width="86">
          <template #default="{ row }">
            <el-tag size="small" :type="row.issueType === 'PROD' ? 'warning' : 'info'">
              {{ row.issueType === 'PROD' ? '生产问题' : 'Bug' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="驳回方" width="96">
          <template #default="{ row }">
            <el-tag size="small" type="danger" effect="plain">
              {{ ISSUE_REJECT_SOURCE[row.source]?.label || row.source || '驳回' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="项目 / 产品" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">{{ row.projectName || row.productName || '—' }}</template>
        </el-table-column>
        <el-table-column label="部门" width="110" show-overflow-tooltip>
          <template #default="{ row }">{{ row.deptName || '未归口' }}</template>
        </el-table-column>
        <el-table-column prop="ownerName" label="负责人" width="100" />
        <el-table-column prop="operatorName" label="驳回人" width="100" />
        <el-table-column prop="reason" label="驳回原因" min-width="220" show-overflow-tooltip />
      </el-table>
      <div v-if="rejectTotal > REJECT_PAGE_SIZE" class="project-pager">
        <el-pagination
          v-model:current-page="rejectPage"
          :page-size="REJECT_PAGE_SIZE"
          :total="rejectTotal"
          layout="prev, pager, next"
          size="small"
          background
          @current-change="loadRejects"
        />
      </div>
    </div>

    <el-drawer v-model="projectVisible" title="项目看板" size="min(720px, 94vw)" class="pms-drawer-flush">
      <div v-loading="projectLoading" class="project-detail">
        <template v-if="projectMetric && projectData">
          <div class="pd-head">
            <div>
              <h3>{{ projectMetric.projectName }}</h3>
              <p class="pd-meta">项目指标来自最新进度、工时与风险数据</p>
            </div>
            <div class="pd-tags">
              <el-tag :type="statusTone(projectMetric.status)" size="small">
                {{ statusLabel(projectMetric.status) }}
              </el-tag>
              <el-tag :type="healthMeta(projectMetric.health).tone" size="small">
                {{ healthMeta(projectMetric.health).label }}
              </el-tag>
            </div>
          </div>

          <div class="pd-metrics">
            <div class="pd-metric">
              <span>进度</span>
              <b>{{ num(projectMetric.progress, 1) }}%</b>
            </div>
            <div class="pd-metric">
              <span>延期</span>
              <b :class="{ 'delay-bad': Number(projectMetric.delayDays) > 0 }">
                {{ projectMetric.delayDays }} 天
              </b>
            </div>
            <div class="pd-metric">
              <span>计划工时</span>
              <b>{{ num(projectMetric.plannedHours, 1) }}h</b>
            </div>
            <div class="pd-metric">
              <span>实际工时</span>
              <b>{{ num(projectMetric.actualHours, 1) }}h</b>
            </div>
            <div class="pd-metric">
              <span>开放风险</span>
              <b :class="{ 'danger-text': Number(projectMetric.riskOpen) > 0 }">
                {{ projectMetric.riskOpen }}
              </b>
            </div>
            <div class="pd-metric">
              <span>日志填写率</span>
              <b>{{ num(projectMetric.logFillRate, 1) }}%</b>
            </div>
          </div>

          <section class="pd-section">
            <h4>阶段进度</h4>
            <div v-if="projectData.stages.length" class="stage-list">
              <div v-for="item in projectData.stages" :key="String(item.id)" class="stage-item">
                <div class="stage-top">
                  <b>{{ item.stageName }}</b>
                  <span>{{ num(item.progress, 1) }}%</span>
                </div>
                <el-progress
                  :percentage="Math.min(Math.max(Number(item.progress) || 0, 0), 100)"
                  :stroke-width="6"
                  :show-text="false"
                  class="stage-progress"
                />
                <p class="stage-date">
                  <span>计划 {{ formatDate(item.planStart) }} ~ {{ formatDate(item.planEnd) }}</span>
                  <span v-if="item.actualStart" class="stage-actual-date">
                    实际开始 {{ formatDate(item.actualStart) }}
                  </span>
                </p>
              </div>
            </div>
            <el-empty v-else description="暂无阶段" :image-size="60" />
          </section>
        </template>
      </div>
      <template #footer>
        <el-button @click="projectVisible = false">关闭</el-button>
      </template>
    </el-drawer>

    <el-drawer v-model="memberAllVisible" title="成员负载" size="min(560px, 94vw)" class="pms-drawer-flush">
      <div class="member-drawer">
        <div class="member-drawer-head">
          <span>近 {{ trendDays }} 天 · 共 {{ memberLoad.length }} 人</span>
          <span>{{ canViewPerson ? '点击成员查看画像' : '按工时排序' }}</span>
        </div>
        <div class="member-list is-all">
          <div
            v-for="member in memberLoad"
            :key="member.userId"
            class="member-row"
            :class="{ 'is-clickable': canViewPerson }"
            @click="openMemberProfile(member)"
          >
            <span class="member-avatar">
              {{ (member.realName || member.userId || '?').slice(0, 1) }}
            </span>
            <div class="member-main">
              <span class="member-name">{{ member.realName || member.userId }}</span>
              <span class="member-meta">
                {{ member.projects }} 个项目 · {{ member.logDays }} 天日志
              </span>
            </div>
            <div class="member-hours" title="工时">
              <b>{{ num(member.hours, 1) }}<small>h</small></b>
            </div>
            <div class="member-fill">
              <div class="member-fill-head">
                <span>填写率</span>
                <b :class="{ 'danger-text': Number(member.fillRate) < 60 }">
                  {{ num(member.fillRate, 0) }}%
                </b>
              </div>
              <el-progress
                :percentage="Math.min(Math.max(Number(member.fillRate) || 0, 0), 100)"
                :stroke-width="6"
                :show-text="false"
              />
            </div>
          </div>
        </div>
      </div>
      <template #footer>
        <el-button @click="memberAllVisible = false">关闭</el-button>
      </template>
    </el-drawer>

    <PersonProfileDrawer
      v-model="personVisible"
      :user-id="personUserId"
      :date-from="personDateFrom"
      :date-to="personDateTo"
    />
  </div>
</template>

<style scoped>
.board-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px 16px;
}

.head-copy {
  flex: 1 1 360px;
  min-width: 0;
}

.head-copy h2 {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  color: var(--pms-text);
}

.head-copy p {
  margin: 6px 0 0;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--pms-text-3);
}

/* 操作区：主控（部门选择）靠左、动作（含下级/刷新）靠右，窄屏铺满整行 */
.head-ops {
  flex: 0 1 auto;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-left: auto;
  min-width: 0;
}

.ops-main {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.ops-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.dept-select {
  width: 230px;
}

/* ---------------- KPI ---------------- */
.kpi-board {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}

.kpi {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 15px 18px 16px;
  background: var(--pms-surface);
  border: 1px solid var(--pms-line);
  border-radius: var(--pms-radius);
  box-shadow: 0 1px 2px rgba(16, 35, 70, 0.03);
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease,
    background-color 0.18s ease,
    transform 0.18s ease;
}

.kpi:hover {
  border-color: #d6e0f1;
  box-shadow: 0 4px 12px rgba(16, 35, 70, 0.06);
}

/* 可点击的 KPI（进行中 / 延期 / 开放风险）→ 联动下方项目明细 */
.kpi.is-clickable {
  position: relative;
  cursor: pointer;
  border-color: #d8e4fb;
  background: linear-gradient(180deg, #f7faff 0%, #ffffff 72%);
}

.kpi.is-clickable:hover {
  border-color: #a9c2fb;
  background: #f5f9ff;
  box-shadow: 0 6px 16px rgba(53, 109, 243, 0.1);
  transform: translateY(-1px);
}

.kpi-hint {
  position: absolute;
  top: 12px;
  right: 12px;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 6px;
  border-radius: 999px;
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
  font-size: 11px;
  line-height: 1.4;
  pointer-events: none;
  transition:
    background-color 0.18s ease,
    color 0.18s ease;
}

.kpi.is-active {
  background: #f2f7ff;
  border-color: var(--pms-primary);
  box-shadow: inset 0 0 0 1px var(--pms-primary);
}

.kpi.is-clickable.is-active:hover {
  border-color: var(--pms-primary);
  background: #f2f7ff;
  box-shadow: inset 0 0 0 1px var(--pms-primary);
  transform: none;
}

.kpi.is-active .kpi-hint {
  background: var(--pms-primary);
  color: #fff;
}

/* ---------------- 项目明细工具栏 ---------------- */
.project-detail-card {
  scroll-margin-top: 72px;
}

.table-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 10px;
}

.filter-tabs {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 2px;
  padding: 3px;
  border: 1px solid #e3e9f4;
  border-radius: 9px;
  background: #eef2f8;
}

.filter-tabs button {
  height: 26px;
  padding: 0 12px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--pms-text-2);
  font-size: 12.5px;
  cursor: pointer;
  transition:
    background-color 0.16s ease,
    color 0.16s ease;
}

.filter-tabs button:hover {
  color: var(--pms-text);
}

.filter-tabs button.is-active {
  background: var(--pms-surface);
  color: var(--pms-primary-deep);
  box-shadow: 0 1px 2px rgba(16, 35, 70, 0.08);
}

.table-search {
  width: 200px;
  margin-left: auto;
}

/* 项目明细分页：靠右，与表格留一点间距 */
.project-pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}

/* 驳回记录：来源 / 类型筛选与问题标题 */
.reject-filter {
  width: 132px;
}

.reject-title {
  margin-left: 6px;
  color: var(--pms-text-2);
}

.kpi-icon {
  width: 28px;
  height: 28px;
  margin-bottom: 3px;
  display: grid;
  place-items: center;
  border-radius: 8px;
  background: #f2f5fb;
  color: var(--pms-text-2);
}

.kpi-value {
  font-size: 23px;
  font-weight: 600;
  line-height: 1.25;
  letter-spacing: -0.01em;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.kpi-label {
  font-size: 12.5px;
  color: var(--pms-text-3);
}

.tone-primary .kpi-icon {
  background: var(--pms-primary-weak);
  color: var(--pms-primary);
}

.tone-warning .kpi-icon {
        background: var(--pms-warn-weak);
        color: var(--pms-warn);
}

.tone-danger .kpi-icon {
  background: #fdeeee;
  color: #bf3b32;
}

/* ---------------- 概览卡 ---------------- */
.insight-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 14px;
}

.insight-grid .pms-card {
  margin-bottom: 0;
}

.insight-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 216px;
}

.insight-grid h3 {
  margin-bottom: 14px;
}

/* 四个卡片共用的内层指标块 */
.metric-tile {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
  padding: 10px 12px;
  border: 1px solid var(--pms-line);
  border-radius: var(--pms-radius-sm);
  background: #fafbfe;
}

.metric-label {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  font-size: 11.5px;
  line-height: 1.35;
  color: var(--pms-text-3);
}

.metric-value {
  font-size: 18px;
  font-weight: 600;
  line-height: 1.2;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.metric-value small {
  margin-left: 5px;
  font-size: 11px;
  font-weight: 400;
  color: var(--pms-text-3);
}

.card-note {
  margin-left: auto;
  font-size: 12px;
  font-weight: 400;
  color: var(--pms-text-3);
}

/* ---------------- 卡片头（带周期选择器的成员负载） ---------------- */
.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 14px;
}

/* 卡片头里的 h3 不是 .pms-card 的直接子元素，需补回与其它卡片一致的标题字号 */
.card-head h3 {
  display: flex;
  flex: 1 1 auto;
  align-items: center;
  gap: 8px;
  min-width: 0;
  margin: 0;
  font-size: 14.5px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--pms-text);
}

.days-select {
  flex: none;
  width: 112px;
}

.health-bar {
  display: flex;
  gap: 2px;
  height: 10px;
  margin-bottom: 14px;
  overflow: hidden;
  border-radius: 5px;
  background: #eef2f8;
}

.health-bar span {
  height: 100%;
  min-width: 0;
  transition: width 0.2s ease;
}

.bg-ok {
  background: var(--pms-teal);
}

.bg-warn {
  background: var(--pms-orange);
}

.bg-danger {
  background: var(--pms-red);
}

.health-card {
  min-height: 216px;
}

.health-card > h3 {
  margin-bottom: 14px;
}

.health-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.health-item {
  justify-content: center;
  min-height: 62px;
}

.health-dot {
  flex: none;
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.dot-ok {
  background: var(--pms-teal);
}

.dot-warn {
  background: var(--pms-orange);
}

.dot-danger {
  background: var(--pms-red);
}

.health-foot {
  display: flex;
  align-items: baseline;
  gap: 5px;
  margin-top: auto;
  padding-top: 12px;
  border-top: 1px solid var(--pms-line-soft);
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.health-foot b {
  font-size: 15px;
  font-weight: 600;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.health-foot-pct {
  margin-left: auto;
  font-variant-numeric: tabular-nums;
}

/* ---------------- 工时与执行 ---------------- */
.exec-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.exec-figure {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
}

.exec-percent {
  font-size: 28px;
  font-weight: 600;
  line-height: 1.15;
  letter-spacing: -0.02em;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.exec-percent.is-over {
  color: var(--pms-warn);
}

.exec-caption {
  font-size: 12px;
  color: var(--pms-text-3);
}

.exec-delta {
  flex: none;
  padding: 3px 8px;
  border: 1px solid var(--pms-line);
  border-radius: 999px;
  background: #f5f7fb;
  font-size: 11.5px;
  line-height: 1.4;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.exec-delta.is-over {
  border-color: var(--pms-warn-line);
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.exec-bars {
  display: grid;
  gap: 8px;
  margin-bottom: 14px;
}

.exec-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.exec-name {
  flex: none;
  width: 28px;
  font-size: 12px;
  color: var(--pms-text-3);
}

.exec-track {
  flex: 1 1 auto;
  height: 8px;
  overflow: hidden;
  border-radius: 4px;
  background: #eef2f8;
}

.exec-fill {
  display: block;
  height: 100%;
  border-radius: 4px;
  background: var(--pms-primary);
  transition: width 0.24s ease;
}

.exec-fill.is-plan {
  background: #cfd9ea;
}

.exec-fill.is-over {
  background: var(--pms-orange);
}

.exec-hours {
  flex: none;
  width: 64px;
  font-size: 12.5px;
  font-weight: 600;
  text-align: right;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.exec-stats {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.mini-stats {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.mini-stats .metric-value {
  font-size: 16px;
}

/* ---------------- 项目进度分布 ---------------- */
.progress-card {
  min-height: 292px;
}

.progress-legend {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 14px;
  margin-top: auto;
  padding-top: 8px;
  border-top: 1px solid var(--pms-line-soft);
  font-size: 12px;
  color: var(--pms-text-3);
}

.progress-legend span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.progress-dot {
  width: 7px;
  height: 7px;
  border-radius: 2px;
}

.progress-dot.is-primary {
  background: var(--pms-primary);
}

.progress-dot.is-danger {
  background: var(--pms-danger);
}

.progress-total {
  margin-left: auto;
  font-variant-numeric: tabular-nums;
}

/* ---------------- 成员负载 ---------------- */
.member-card {
  min-height: 292px;
}

.member-list {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  max-height: 190px;
  margin: 0 -4px;
  padding: 0 4px;
  overflow-y: auto;
}

.member-list.is-sparse {
  justify-content: center;
}

.member-row {
  display: grid;
  grid-template-columns: 28px minmax(0, 1fr) 50px 124px;
  align-items: center;
  gap: 10px;
  padding: 4px;
  border-bottom: 1px solid var(--pms-line-soft);
}

.member-row:last-child {
  border-bottom: 0;
}

.member-row.is-clickable {
  border-radius: var(--pms-radius-sm);
  cursor: pointer;
}

.member-row.is-clickable:hover {
  background: #f8faff;
}

.member-avatar {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
  font-size: 12px;
  font-weight: 600;
}

.member-main {
  display: flex;
  align-items: baseline;
  gap: 6px;
  min-width: 0;
}

.member-name {
  flex: 0 1 auto;
  min-width: 0;
  overflow: hidden;
  font-size: 13.5px;
  font-weight: 500;
  line-height: 1.4;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.member-meta {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  font-size: 11px;
  line-height: 1.4;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.member-hours {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  font-variant-numeric: tabular-nums;
}

.member-hours b {
  font-size: 14.5px;
  font-weight: 600;
  line-height: 1.3;
  color: var(--pms-text);
}

.member-hours b small {
  margin-left: 1px;
  font-size: 11px;
  font-weight: 500;
  color: var(--pms-text-3);
}

.member-fill {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.member-fill-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 6px;
  font-size: 11px;
  color: var(--pms-text-3);
}

.member-fill-head b {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--pms-text-2);
  font-variant-numeric: tabular-nums;
}

.member-fill :deep(.el-progress-bar__outer) {
  background: #eef2f8;
}

.member-footer {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 12px;
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--pms-line-soft);
  font-size: 12px;
  color: var(--pms-text-3);
}

.member-footer b {
  margin-left: 3px;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--pms-text-2);
  font-variant-numeric: tabular-nums;
}

.member-more {
  height: 20px;
  margin-left: auto;
  padding: 0;
  line-height: 20px;
  font-variant-numeric: tabular-nums;
}

/* ---------------- 成员负载抽屉 ---------------- */
.member-drawer {
  padding: 0 20px 24px;
}

.member-drawer-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 12px;
  margin-bottom: 8px;
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.member-list.is-all {
  max-height: none;
  margin: 0;
  padding: 0;
  overflow: visible;
}

.member-list.is-all .member-row {
  padding-top: 10px;
  padding-bottom: 10px;
}

/* ---------------- 项目表 ---------------- */
.progress-cell {
  display: flex;
  align-items: center;
  gap: 8px;
}

.progress-cell :deep(.el-progress) {
  flex: 1;
  min-width: 0;
}

.progress-text {
  flex: none;
  width: 42px;
  font-size: 12px;
  color: var(--pms-text-2);
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.delay-bad,
.danger-text {
  color: var(--pms-danger);
  font-weight: 500;
}

/* ---------------- 项目抽屉 ---------------- */
.project-detail {
  padding: 4px 20px 24px;
}

.pd-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.pd-head h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}

.pd-meta {
  margin: 5px 0 0;
  font-size: 12px;
  color: var(--pms-text-3);
}

.pd-tags {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: none;
}

.pd-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin: 16px 0;
}

.pd-metric {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 10px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
}

.pd-metric span {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.pd-metric b {
  font-size: 15px;
  font-weight: 600;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.pd-section {
  margin-top: 18px;
}

.pd-section h4 {
  margin: 0 0 10px;
  font-size: 13px;
  font-weight: 600;
}

.stage-list {
  display: grid;
  gap: 10px;
}

.stage-item {
  padding: 10px 12px 8px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
}

.stage-top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  font-size: 13px;
  color: var(--pms-text);
}

.stage-top span {
  font-size: 12px;
  color: var(--pms-text-2);
  font-variant-numeric: tabular-nums;
}

.stage-progress {
  margin-top: 6px;
}

.stage-date {
  margin: 6px 0 0;
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.stage-actual-date {
  margin-left: 10px;
  color: #2563eb;
}

/* ---------------- 人员画像入口 ---------------- */

@media (max-width: 1024px) {
  .kpi-board {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 900px) {
  .insight-grid {
    grid-template-columns: 1fr;
  }

  .insight-card {
    min-height: 0;
  }
}

@media (max-width: 768px) {
  .head-ops {
    width: 100%;
    margin-left: 0;
  }

  .ops-main {
    flex: 1 1 auto;
  }

  .dept-select {
    flex: 1;
    width: auto;
  }

  .kpi {
    padding: 13px 14px;
  }

  .kpi-value {
    font-size: 20px;
  }

  .card-note {
    display: none;
  }

  .insight-card {
    padding: 16px;
  }

  .project-detail {
    padding: 4px 14px 20px;
  }

  .pd-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .table-search {
    width: 100%;
    margin-left: 0;
  }

  .days-select {
    width: 108px;
  }

  .card-head {
    align-items: flex-start;
  }

  .card-head h3 {
    font-size: 14px;
  }

  .member-list {
    max-height: 260px;
  }
}

@media (max-width: 600px) {
  .health-grid {
    gap: 6px;
  }

  .health-item {
    min-height: 58px;
    padding: 8px 10px;
  }

  .metric-value {
    font-size: 16px;
  }

  .member-row {
    grid-template-columns: 28px minmax(0, 1fr) auto;
    gap: 6px 8px;
  }

  .member-fill {
    grid-column: 1 / -1;
    padding-left: 36px;
  }
}
</style>
