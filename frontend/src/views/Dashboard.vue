<script setup lang="ts">
import { computed, onMounted, ref, type Component } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowRight,
  Building2,
  CirclePlay,
  FolderKanban,
  Gauge,
  HeartPulse,
  LayoutDashboard,
  RefreshCw,
  ShieldAlert,
  TrendingUp,
  TriangleAlert,
  Users
} from 'lucide-vue-next'
import { companyBoard } from '@/api'
import ChartBox from '@/components/ChartBox.vue'
import { useKeepAliveRefresh } from '@/utils/keepAlive'

defineOptions({ name: 'DashboardPage' })

/* ------------------------------ 类型 ------------------------------ */

type TagType = 'primary' | 'success' | 'info' | 'warning' | 'danger'

interface BoardSummary {
  projectCount: number
  inProgressCount: number
  delayedCount: number
  avgProgress: number
  plannedHours: number
  actualHours: number
  riskOpen: number
  issueOpen: number
  byStatus: Record<string, number>
  byHealth: Record<string, number>
}

interface TrendPoint {
  date: string
  projectCount: number
  avgProgress: number
  redCount: number
  yellowCount: number
  avgDelayDays: number
  actualHours: number
}

interface DeptStat {
  deptId: number
  deptName: string
  projectCount: number
  inProgressCount: number
  delayedCount: number
  riskOpen: number
  avgProgress: number
  actualHours: number
}

interface ProjectRow {
  projectId: number
  projectName: string
  deptName?: string
  status: string
  health: string
  progress: number
  delayDays: number
  riskOpen: number
  issueOpen: number
}

interface CompanyBoard {
  summary?: Partial<BoardSummary>
  deptStats?: DeptStat[]
  trend?: { days: number; points: TrendPoint[] }
  topDelayed?: ProjectRow[]
  topRisk?: ProjectRow[]
}

interface KpiCard {
  key: string
  label: string
  icon: Component
  tone: TagType
  value: string
  sub: string
  /** 平均进度等百分比指标附带底部进度条 */
  bar?: number
  /** 可下钻到项目周期页（支持 `path?query`） */
  to?: string
}

/* ------------------------------ 状态 ------------------------------ */

const router = useRouter()

const board = ref<CompanyBoard>({})
const loading = ref(false)
const loadedAt = ref('')
/** 只影响趋势区间；KPI 与榜单始终是实时指标 */
const days = ref(30)

const RANGE_OPTIONS = [
  { value: 30, label: '近 30 天' },
  { value: 90, label: '近 90 天' },
  { value: 180, label: '近 180 天' }
]

const EMPTY_SUMMARY: BoardSummary = {
  projectCount: 0,
  inProgressCount: 0,
  delayedCount: 0,
  avgProgress: 0,
  plannedHours: 0,
  actualHours: 0,
  riskOpen: 0,
  issueOpen: 0,
  byStatus: {},
  byHealth: {}
}

const summary = computed<BoardSummary>(() => ({
  ...EMPTY_SUMMARY,
  ...(board.value.summary || {})
}))

/** 站内跳转：支持 `path?query` 形式（如 `/projects?status=IN_PROGRESS`）。 */
const go = (target: string) => {
  const [path, search] = target.split('?')
  if (!search) {
    router.push(path)
    return
  }
  router.push({ path, query: Object.fromEntries(new URLSearchParams(search)) })
}

const load = async () => {
  loading.value = true
  try {
    board.value = (await companyBoard(days.value)) as unknown as CompanyBoard
    const now = new Date()
    loadedAt.value = `${now.getMonth() + 1}/${now.getDate()} ${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`
    markLoaded()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    loading.value = false
  }
}

const { markLoaded } = useKeepAliveRefresh(load)

const setDays = (value: number) => {
  if (days.value === value) return
  days.value = value
  void load()
}

onMounted(load)

/* ------------------------------ 格式化 ------------------------------ */

const num = (value: unknown, digits = 0) => {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) return '0'
  return digits > 0 ? parsed.toFixed(digits) : String(Math.round(parsed))
}

const pct = (value: unknown, digits = 1) => `${num(value, digits)}%`

const barWidth = (value: unknown) => Math.min(Math.max(Number(value) || 0, 0), 100)

const ratio = (part: unknown, total: unknown) => {
  const base = Number(total) || 0
  return base > 0 ? Math.round((Number(part) || 0) / base * 100) : 0
}

/* ------------------------------ 字典 ------------------------------ */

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

const statusLabel = (status: unknown) => STATUS_META[String(status)]?.label ?? String(status ?? '-')

/** 健康度：圆点/环形图统一用鲜艳色，文字沿用语义色 */
const HEALTH_META: Record<string, { label: string; color: string; tone: string }> = {
  GREEN: { label: '健康', color: '#18b89a', tone: 'ok' },
  YELLOW: { label: '预警', color: '#f2a541', tone: 'warn' },
  RED: { label: '风险', color: '#e65b68', tone: 'danger' }
}
const HEALTH_ORDER = ['GREEN', 'YELLOW', 'RED']

const healthTone = (health: unknown) => HEALTH_META[String(health)]?.tone ?? 'muted'

/* ------------------------------ 派生指标 ------------------------------ */

const inProgressPercent = computed(() =>
  ratio(summary.value.inProgressCount, summary.value.projectCount)
)

const delayedPercent = computed(() =>
  ratio(summary.value.delayedCount, summary.value.projectCount)
)

const kpis = computed<KpiCard[]>(() => {
  const s = summary.value
  return [
    {
      key: 'projectCount',
      label: '项目总数',
      icon: FolderKanban,
      tone: 'primary',
      value: num(s.projectCount),
      sub: `进行中 ${num(s.inProgressCount)} 个 · 计划 ${num(s.plannedHours)}h`,
      to: '/projects'
    },
    {
      key: 'inProgressCount',
      label: '进行中',
      icon: CirclePlay,
      tone: 'success',
      value: num(s.inProgressCount),
      sub: `占全部项目 ${inProgressPercent.value}%`,
      to: '/projects?status=IN_PROGRESS'
    },
    {
      key: 'delayedCount',
      label: '延期项目',
      icon: TriangleAlert,
      tone: 'danger',
      value: num(s.delayedCount),
      sub:
        Number(s.delayedCount || 0) > 0
          ? `占全部项目 ${delayedPercent.value}%`
          : '暂无延期项目'
    },
    {
      key: 'avgProgress',
      label: '平均进度',
      icon: Gauge,
      tone: 'primary',
      value: pct(s.avgProgress, 1),
      sub: `实际投入 ${num(s.actualHours)}h / 计划 ${num(s.plannedHours)}h`,
      bar: barWidth(s.avgProgress)
    }
  ]
})

const onKpiClick = (item: KpiCard) => {
  if (item.to) go(item.to)
}

/* ------------------------------ 项目状态（保留原模块） ------------------------------ */

const STATUS_ORDER = [
  'IN_PROGRESS',
  'APPROVING',
  'APPROVED',
  'SUSPENDED',
  'COMPLETED',
  'ACCEPTED',
  'REJECTED',
  'TERMINATED',
  'CLOSED'
]

const statusRows = computed(() => {
  const byStatus = summary.value.byStatus || {}
  const total = Number(summary.value.projectCount || 0)
  return STATUS_ORDER.filter((key) => Number(byStatus[key] || 0) > 0).map((key) => {
    const count = Number(byStatus[key] || 0)
    return {
      key,
      label: statusLabel(key),
      tone: STATUS_META[key]?.tone ?? 'info',
      count,
      percent: total > 0 ? Math.round((count / total) * 100) : 0
    }
  })
})

/** 条形图按数量倒序，量大的状态排在顶部更易读。 */
const statusChartRows = computed(() => [...statusRows.value].sort((a, b) => b.count - a.count))

/** 条高随条目数自适应，避免少条目时留白、多条目时挤压。 */
const statusChartHeight = computed(() => `${Math.max(statusChartRows.value.length * 30, 96)}px`)

const COLORS = {
  primary: '#356df3',
  ok: '#18b89a',
  warn: '#f2a541',
  danger: '#e65b68'
}

/** 状态条颜色跟状态标签一致，避免同一状态两种色系。 */
const STATUS_BAR_COLOR: Record<TagType, string> = {
  primary: COLORS.primary,
  success: COLORS.ok,
  warning: COLORS.warn,
  danger: COLORS.danger,
  info: '#7c8da6'
}

const TOOLTIP = {
  confine: true,
  backgroundColor: 'rgba(29, 43, 69, 0.92)',
  borderWidth: 0,
  padding: [8, 10],
  textStyle: { color: '#fff', fontSize: 12 }
}

const statusOption = computed(() => {
  const rows = statusChartRows.value
  const max = rows.reduce((acc, row) => Math.max(acc, row.count), 1)
  return {
    grid: { left: 4, right: 76, top: 4, bottom: 2, containLabel: true },
    tooltip: {
      ...TOOLTIP,
      trigger: 'item',
      formatter: (params: unknown) => {
        const item = params as { name?: string; data?: { value?: number; percent?: number } }
        return `${item.name}：<b>${Number(item.data?.value || 0)}</b> 个（${Number(item.data?.percent || 0)}%）`
      }
    },
    xAxis: { type: 'value', show: false, max },
    yAxis: {
      type: 'category',
      data: rows.map((row) => row.label),
      axisTick: { show: false },
      axisLine: { show: false },
      axisLabel: { fontSize: 12, color: '#5b6779' }
    },
    series: [
      {
        type: 'bar',
        barWidth: 12,
        cursor: 'pointer',
        data: rows.map((row) => ({
          value: row.count,
          code: row.key,
          percent: row.percent,
          itemStyle: { color: STATUS_BAR_COLOR[row.tone], borderRadius: [0, 6, 6, 0] }
        })),
        label: {
          show: true,
          position: 'right',
          fontSize: 12,
          color: '#5b6779',
          formatter: (params: unknown) => {
            const item = params as { data?: { value?: number; percent?: number } }
            return `${Number(item.data?.value || 0)} 个（${Number(item.data?.percent || 0)}%）`
          }
        },
        emphasis: { itemStyle: { opacity: 0.82 } }
      }
    ]
  }
})

/** 点击状态条 → 项目周期页按该状态精确筛选。 */
const onStatusClick = (params: unknown) => {
  const code = (params as { data?: { code?: string } })?.data?.code
  if (!code) return
  go(`/projects?status=${code}`)
}

/* ------------------------------ 趋势 ------------------------------ */

const trendPoints = computed(() => board.value.trend?.points || [])

const trendNote = computed(() => {
  const points = trendPoints.value
  if (!points.length) return '暂无日快照'
  return `近 ${days.value} 天 · 截至 ${points[points.length - 1].date}`
})

const trendOption = computed(() => {
  const points = trendPoints.value
  const maxRisk = points.reduce((acc, item) => Math.max(acc, item.redCount + item.yellowCount), 1)
  return {
    color: [COLORS.primary, COLORS.danger, COLORS.warn],
    grid: { left: 6, right: 8, top: 34, bottom: 2, containLabel: true },
    legend: {
      top: 0,
      right: 0,
      icon: 'circle',
      itemWidth: 8,
      itemHeight: 8,
      itemGap: 12,
      textStyle: { fontSize: 11.5, color: '#5b6779' }
    },
    tooltip: {
      ...TOOLTIP,
      trigger: 'axis',
      axisPointer: { type: 'line', lineStyle: { color: '#c9d6ea', width: 1 } },
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : [params]
        const first = list[0] as { dataIndex?: number } | undefined
        const point = trendPoints.value[Number(first?.dataIndex ?? 0)]
        if (!point) return ''
        return [
          `<b>${point.date}</b>`,
          `平均进度：${num(point.avgProgress, 1)}%`,
          `风险 / 预警：${num(point.redCount)} / ${num(point.yellowCount)} 个`,
          `平均延期：${num(point.avgDelayDays, 1)} 天`,
          `累计工时：${num(point.actualHours)}h`
        ].join('<br/>')
      }
    },
    xAxis: {
      type: 'category',
      data: points.map((item) => item.date.slice(5)),
      axisTick: { show: false },
      axisLine: { lineStyle: { color: '#e5eaf3' } },
      axisLabel: { fontSize: 11, color: '#6c7d95', hideOverlap: true }
    },
    yAxis: [
      {
        type: 'value',
        min: 0,
        max: 100,
        splitLine: { lineStyle: { color: '#eef2f8' } },
        axisLabel: { fontSize: 11, color: '#6c7d95', formatter: '{value}%' }
      },
      {
        type: 'value',
        min: 0,
        max: maxRisk,
        splitLine: { show: false },
        axisLabel: { fontSize: 11, color: '#6c7d95' }
      }
    ],
    series: [
      {
        name: '平均进度',
        type: 'line',
        smooth: true,
        symbol: 'none',
        yAxisIndex: 0,
        data: points.map((item) => item.avgProgress),
        lineStyle: { width: 2.2 },
        areaStyle: {
          color: {
            type: 'linear',
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: 'rgba(53, 109, 243, 0.22)' },
              { offset: 1, color: 'rgba(53, 109, 243, 0.02)' }
            ]
          }
        }
      },
      {
        name: '风险',
        type: 'bar',
        stack: 'risk',
        yAxisIndex: 1,
        barWidth: 9,
        data: points.map((item) => item.redCount),
        itemStyle: { color: 'rgba(230, 91, 104, 0.6)' }
      },
      {
        name: '预警',
        type: 'bar',
        stack: 'risk',
        yAxisIndex: 1,
        barWidth: 9,
        data: points.map((item) => item.yellowCount),
        itemStyle: { color: 'rgba(242, 165, 65, 0.55)', borderRadius: [3, 3, 0, 0] }
      }
    ]
  }
})

/* ------------------------------ 健康度 ------------------------------ */

const healthRows = computed(() =>
  HEALTH_ORDER.map((key) => ({
    key,
    label: HEALTH_META[key].label,
    color: HEALTH_META[key].color,
    count: Number(summary.value.byHealth?.[key] || 0)
  }))
)

const healthTotal = computed(() => healthRows.value.reduce((acc, row) => acc + row.count, 0))

const healthOption = computed(() => {
  const rows = healthRows.value.filter((row) => row.count > 0)
  return {
    tooltip: {
      ...TOOLTIP,
      trigger: 'item',
      formatter: (params: unknown) => {
        const item = params as { name?: string; value?: number; percent?: number }
        return `${item.name}：<b>${Number(item.value || 0)}</b> 个（${Number(item.percent || 0)}%）`
      }
    },
    series: [
      {
        type: 'pie',
        radius: ['58%', '78%'],
        center: ['50%', '50%'],
        avoidLabelOverlap: true,
        label: { show: false },
        labelLine: { show: false },
        itemStyle: { borderColor: '#fff', borderWidth: 2 },
        emphasis: { scale: true, scaleSize: 4 },
        data: rows.map((row) => ({
          name: row.label,
          value: row.count,
          itemStyle: { color: row.color }
        }))
      }
    ]
  }
})

/* ------------------------------ 部门投入 ------------------------------ */

const deptRows = computed(() => (board.value.deptStats || []).slice(0, 8))

const deptChartHeight = computed(() => `${Math.max(deptRows.value.length * 30, 96)}px`)

const deptOption = computed(() => {
  const rows = deptRows.value
  const max = rows.reduce((acc, row) => Math.max(acc, row.projectCount), 1)
  return {
    grid: { left: 4, right: 44, top: 4, bottom: 2, containLabel: true },
    tooltip: {
      ...TOOLTIP,
      trigger: 'item',
      formatter: (params: unknown) => {
        const item = params as { dataIndex?: number }
        const row = deptRows.value[Number(item?.dataIndex ?? 0)]
        if (!row) return ''
        return [
          `<b>${row.deptName}</b>`,
          `项目：${num(row.projectCount)} 个（进行中 ${num(row.inProgressCount)}）`,
          `平均进度：${num(row.avgProgress, 1)}%`,
          `累计工时：${num(row.actualHours)}h`,
          `延期 ${num(row.delayedCount)} 个 · 风险 ${num(row.riskOpen)} 项`
        ].join('<br/>')
      }
    },
    xAxis: { type: 'value', show: false, max },
    yAxis: {
      type: 'category',
      data: rows.map((row) => row.deptName),
      axisTick: { show: false },
      axisLine: { show: false },
      axisLabel: { fontSize: 12, color: '#5b6779', width: 96, overflow: 'truncate' }
    },
    series: [
      {
        type: 'bar',
        barWidth: 12,
        data: rows.map((row) => ({
          value: row.projectCount,
          itemStyle: { color: COLORS.primary, borderRadius: [0, 6, 6, 0] }
        })),
        label: {
          show: true,
          position: 'right',
          fontSize: 12,
          color: '#5b6779',
          formatter: (params: unknown) => `${num((params as { value?: number }).value)} 个`
        },
        emphasis: { itemStyle: { opacity: 0.82 } }
      }
    ]
  }
})

/* ------------------------------ 延期 / 风险 Top ------------------------------ */

const delayedRows = computed(() => (board.value.topDelayed || []).slice(0, 5))
const riskRows = computed(() => (board.value.topRisk || []).slice(0, 5))

const openProject = (id: number) => {
  if (id) go(`/projects/${id}`)
}
</script>

<template>
  <div v-loading="loading" class="pms-page dashboard">
    <!-- 页头：标题 + 趋势区间 + 刷新 -->
    <section class="pms-card board-head">
      <div class="head-copy">
        <h1>
          <LayoutDashboard :size="18" :stroke-width="1.9" />
          公司项目总览
        </h1>
        <p>
          全公司项目状态、进度趋势与组织投入
          <template v-if="loadedAt"> · 更新于 {{ loadedAt }}</template>
        </p>
      </div>
      <div class="head-ops">
        <div class="range-seg" role="group" aria-label="趋势区间">
          <button
            v-for="opt in RANGE_OPTIONS"
            :key="opt.value"
            type="button"
            :class="{ 'is-active': days === opt.value }"
            @click="setDays(opt.value)"
          >
            {{ opt.label }}
          </button>
        </div>
        <el-button circle :icon="RefreshCw" :loading="loading" title="刷新" @click="load" />
      </div>
    </section>

    <!-- 关键指标 -->
    <section class="kpi-board" aria-label="关键指标">
      <article
        v-for="item in kpis"
        :key="item.key"
        class="kpi"
        :class="{ 'is-clickable': Boolean(item.to) }"
        @click="onKpiClick(item)"
      >
        <div class="kpi-top">
          <span class="kpi-icon" :class="`tone-${item.tone}`">
            <component :is="item.icon" :size="16" :stroke-width="1.75" />
          </span>
          <span v-if="item.to" class="kpi-hint">
            查看
            <ArrowRight :size="11" :stroke-width="2" />
          </span>
        </div>
        <span class="kpi-value">{{ item.value }}</span>
        <span class="kpi-label">{{ item.label }}</span>
        <span class="kpi-sub">{{ item.sub }}</span>
        <span v-if="item.bar !== undefined" class="kpi-track" aria-hidden="true">
          <i :style="{ width: `${item.bar}%` }"></i>
        </span>
      </article>
    </section>

    <!-- 趋势 + 健康度 -->
    <div class="board-row row-main">
      <section class="pms-card chart-card">
        <div class="pms-card-head">
          <span class="title">
            <TrendingUp :size="15" :stroke-width="1.9" />
            进度与风险趋势
          </span>
          <span class="pms-note">{{ trendNote }}</span>
        </div>
        <ChartBox v-if="trendPoints.length" :option="trendOption" height="236px" />
        <el-empty v-else description="暂无日快照数据（定时聚合后生成）" :image-size="56" />
      </section>

      <section class="pms-card chart-card">
        <div class="pms-card-head">
          <span class="title">
            <HeartPulse :size="15" :stroke-width="1.9" />
            健康度分布
          </span>
          <span class="pms-note">按项目当前健康度</span>
        </div>
        <template v-if="healthTotal">
          <div class="health-body">
            <div class="health-chart">
              <ChartBox :option="healthOption" height="188px" />
              <div class="health-center" aria-hidden="true">
                <b>{{ healthTotal }}</b>
                <span>项目总数</span>
              </div>
            </div>
            <div class="health-legend">
              <span v-for="row in healthRows" :key="row.key" class="health-item">
                <i class="health-dot" :class="`is-${HEALTH_META[row.key].tone}`"></i>
                {{ row.label }}
                <b>{{ row.count }}</b>
              </span>
            </div>
          </div>
        </template>
        <el-empty v-else description="暂无项目" :image-size="56" />
      </section>
    </div>

    <!-- 状态分布（原模块）+ 延期 Top -->
    <div class="board-row row-pair">
      <section class="pms-card chart-card">
        <div class="pms-card-head">
          <span class="title">
            <Building2 :size="15" :stroke-width="1.9" />
            项目状态
          </span>
          <span class="pms-note">{{ statusChartRows.length }} 种状态 · 点击条形查看项目</span>
        </div>
        <template v-if="statusChartRows.length">
          <ChartBox
            :option="statusOption"
            :height="statusChartHeight"
            @chart-click="onStatusClick"
          />
        </template>
        <el-empty v-else description="暂无项目" :image-size="56" />
        <p class="top-foot">
          共 {{ num(summary.projectCount) }} 个项目 · 进行中
          {{ num(summary.inProgressCount) }} 个
        </p>
      </section>

      <section class="pms-card">
        <div class="pms-card-head">
          <span class="title">
            <TriangleAlert :size="15" :stroke-width="1.9" />
            延期项目 Top
          </span>
          <span class="pms-note">按延期天数排序</span>
        </div>
        <div v-if="delayedRows.length" class="top-list">
          <button
            v-for="row in delayedRows"
            :key="row.projectId"
            type="button"
            class="top-item"
            @click="openProject(row.projectId)"
          >
            <span class="health-dot" :class="`is-${healthTone(row.health)}`"></span>
            <span class="top-main">
              <b>{{ row.projectName }}</b>
              <span class="top-sub">
                {{ row.deptName || '未分配部门' }} · 进度 {{ num(row.progress) }}% · 风险
                {{ num(row.riskOpen) }}
              </span>
            </span>
            <span class="top-badge is-danger">延期 {{ num(row.delayDays) }} 天</span>
          </button>
        </div>
        <p v-else class="top-empty">暂无延期项目</p>
        <p class="top-foot">全公司共 {{ num(summary.delayedCount) }} 个项目延期</p>
      </section>
    </div>

    <!-- 部门投入 + 风险 Top -->
    <div class="board-row row-pair">
      <section class="pms-card chart-card">
        <div class="pms-card-head">
          <span class="title">
            <Users :size="15" :stroke-width="1.9" />
            部门项目投入
          </span>
          <span class="pms-note">悬停查看工时与延期</span>
        </div>
        <ChartBox v-if="deptRows.length" :option="deptOption" :height="deptChartHeight" />
        <el-empty v-else description="暂无部门数据" :image-size="56" />
        <p class="top-foot">
          共 {{ deptRows.length }} 个部门有在办项目 · 合计
          {{ num(summary.projectCount) }} 个项目
        </p>
      </section>

      <section class="pms-card">
        <div class="pms-card-head">
          <span class="title">
            <ShieldAlert :size="15" :stroke-width="1.9" />
            风险项目 Top
          </span>
          <span class="pms-note">按未关闭风险数排序</span>
        </div>
        <div v-if="riskRows.length" class="top-list">
          <button
            v-for="row in riskRows"
            :key="row.projectId"
            type="button"
            class="top-item"
            @click="openProject(row.projectId)"
          >
            <span class="health-dot" :class="`is-${healthTone(row.health)}`"></span>
            <span class="top-main">
              <b>{{ row.projectName }}</b>
              <span class="top-sub">
                {{ row.deptName || '未分配部门' }} · 进度 {{ num(row.progress) }}% · 问题
                {{ num(row.issueOpen) }}
              </span>
            </span>
            <span class="top-badge is-warn">风险 {{ num(row.riskOpen) }}</span>
          </button>
        </div>
        <p v-else class="top-empty">暂无未关闭风险</p>
        <p class="top-foot">
          未关闭风险 {{ num(summary.riskOpen) }} 项 · 未关闭问题 {{ num(summary.issueOpen) }} 项
        </p>
      </section>
    </div>
  </div>
</template>

<style scoped>
/* ------------------------------ 页头 ------------------------------ */
.board-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px 16px;
}

.head-copy {
  flex: 1 1 320px;
  min-width: 0;
}

.head-copy h1 {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  letter-spacing: -0.01em;
  color: var(--pms-text);
}

.head-copy h1 svg {
  color: var(--pms-primary);
}

.head-copy p {
  margin: 6px 0 0;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--pms-text-3);
}

.head-ops {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-left: auto;
}

/* 趋势区间：轻量分段控件，和系统里其它 segmented 保持一致的手感 */
.range-seg {
  display: inline-flex;
  gap: 2px;
  padding: 3px;
  border: 1px solid var(--pms-line-soft);
  border-radius: 9px;
  background: var(--pms-bg-soft);
}

.range-seg button {
  padding: 5px 10px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  font-family: inherit;
  font-size: 12px;
  color: var(--pms-text-3);
  cursor: pointer;
  transition:
    background 0.16s ease,
    color 0.16s ease;
}

.range-seg button:hover {
  color: var(--pms-text);
}

.range-seg button.is-active {
  background: var(--pms-surface);
  color: var(--pms-primary-deep);
  font-weight: 600;
  box-shadow: 0 1px 3px rgba(16, 35, 70, 0.12);
}

/* ------------------------------ KPI ------------------------------ */
.kpi-board {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}

.kpi {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-height: 118px;
  padding: 15px 18px 16px;
  background: var(--pms-surface);
  border: 1px solid var(--pms-line);
  border-radius: var(--pms-radius);
  box-shadow: 0 1px 2px rgba(16, 35, 70, 0.03);
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease;
}

.kpi:hover {
  border-color: #d6e0f1;
  box-shadow: 0 4px 12px rgba(16, 35, 70, 0.06);
}

.kpi.is-clickable {
  cursor: pointer;
}

.kpi-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 4px;
}

.kpi-icon {
  width: 28px;
  height: 28px;
  display: grid;
  place-items: center;
  border-radius: 8px;
  background: #f2f5fb;
  color: var(--pms-text-2);
}

.kpi-icon.tone-primary {
  background: var(--pms-primary-weak);
  color: var(--pms-primary);
}

.kpi-icon.tone-success {
  background: var(--pms-ok-weak);
  color: var(--pms-ok);
}

.kpi-icon.tone-danger {
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
}

.kpi-hint {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  font-size: 11px;
  color: var(--pms-text-3);
  opacity: 0;
  transition: opacity 0.16s ease;
}

.kpi.is-clickable:hover .kpi-hint {
  opacity: 1;
}

.kpi-value {
  font-size: 22px;
  font-weight: 600;
  line-height: 1.2;
  letter-spacing: -0.01em;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.kpi-label {
  font-size: 12px;
  color: var(--pms-text-3);
}

.kpi-sub {
  margin-top: auto;
  overflow: hidden;
  font-size: 11.5px;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.kpi-track {
  height: 4px;
  margin-top: 6px;
  overflow: hidden;
  border-radius: 2px;
  background: var(--pms-line-soft);
}

.kpi-track i {
  display: block;
  height: 100%;
  border-radius: 2px;
  background: var(--pms-primary);
  transition: width 0.24s ease;
}

/* ------------------------------ 布局 ------------------------------ */
.board-row {
  display: grid;
  gap: 14px;
  margin-bottom: 14px;
  align-items: stretch;
}

.board-row > .pms-card {
  display: flex;
  flex-direction: column;
  margin-bottom: 0;
}

.row-main {
  grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr);
}

.row-pair {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.chart-card :deep(.chart-box) {
  margin-top: 2px;
}

/* 环形图的中心数字用绝对定位叠在图表上，不能再加外边距，否则和圆环错位 */
.health-chart :deep(.chart-box) {
  margin-top: 0;
}

/* 健康度：环形 + 图例作为一组在卡片内垂直居中，避免卡片拉高后上下留白不均 */
.health-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: center;
}

.health-chart {
  position: relative;
}

.health-center {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  pointer-events: none;
}

.health-center b {
  font-size: 24px;
  font-weight: 600;
  line-height: 1.1;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.health-center span {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

/* 健康度自定义图例：带数量，比 ECharts 默认图例信息量更大 */
.health-legend {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-wrap: wrap;
  gap: 6px 18px;
  padding-top: 8px;
}

.health-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--pms-text-3);
}

.health-item b {
  font-weight: 600;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

/* ------------------------------ 延期 / 风险榜单 ------------------------------ */
.top-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-top: -4px;
}

.top-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 6px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: background 0.15s ease;
}

.top-item:hover {
  background: var(--pms-bg-soft);
}

.health-dot {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #c3cedd;
}

.health-dot.is-ok {
  background: var(--pms-teal);
}

.health-dot.is-warn {
  background: var(--pms-orange);
}

.health-dot.is-danger {
  background: var(--pms-red);
}

.top-main {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.top-main b {
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.top-sub {
  overflow: hidden;
  font-size: 11.5px;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.top-badge {
  flex: none;
  margin-left: auto;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.top-badge.is-danger {
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
}

.top-badge.is-warn {
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.top-empty {
  margin: 18px 0;
  text-align: center;
  font-size: 12px;
  color: var(--pms-text-3);
}

/* 榜单脚注：卡片等高时把汇总信息压到底部，避免右侧留白 */
.top-foot {
  margin: auto 0 0;
  padding-top: 10px;
  border-top: 1px dashed var(--pms-line-soft);
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.dashboard :deep(.el-empty) {
  padding: 16px 0;
}

/* ------------------------------ 响应式 ------------------------------ */
@media (max-width: 1180px) {
  .row-main,
  .row-pair {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 1024px) {
  .kpi-board {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 768px) {
  .kpi {
    min-height: 108px;
    padding: 12px 13px 13px;
  }

  .kpi-value {
    font-size: 21px;
  }

  .kpi-sub {
    white-space: normal;
  }

  .head-ops {
    width: 100%;
    margin-left: 0;
  }

  .range-seg {
    flex: 1;
    justify-content: space-between;
  }

  .dashboard :deep(.pms-card-head .pms-note) {
    display: none;
  }
}

@media (prefers-reduced-motion: reduce) {
  .kpi,
  .kpi-track i,
  .range-seg button,
  .top-item {
    transition: none;
  }
}
</style>
