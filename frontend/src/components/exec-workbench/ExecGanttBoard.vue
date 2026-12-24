<script setup lang="ts">
/**
 * 领导工作台：项目阶段排期与问题概览（项目父行 + 阶段子行 树形甘特）。
 * 进度与状态由后端按详情页官方日历口径（stage_plan_progress / plan_stage_status）下发。
 */
import { computed, onBeforeUnmount, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Activity, ArrowRight, ChevronDown, ChevronLeft, ChevronRight, Search } from 'lucide-vue-next'
import type { ExecBoardProject, ExecBoardStage } from '@/api'

defineOptions({ name: 'ExecGanttBoard' })

const props = defineProps<{
  projects: ExecBoardProject[]
  stages: ExecBoardStage[]
}>()

const router = useRouter()
const go = (target: string) => {
  const [path, search] = target.split('?')
  if (!search) {
    void router.push(path)
    return
  }
  void router.push({ path, query: Object.fromEntries(new URLSearchParams(search)) })
}
const openProject = (id: string) => go(`/projects/${id}`)
const goRunningProjects = () => go('/projects?status=IN_PROGRESS')
const goOpenIssues = (type: 'BUG' | 'PROD', projectId: string) => {
  const base = type === 'PROD' ? '/prod-issues' : '/bugs'
  go(`${base}?scope=ALL&status=OPEN&projectId=${encodeURIComponent(projectId)}`)
}

const DAY_MS = 86400000
const pad2 = (n: number) => String(n).padStart(2, '0')
const now = ref(new Date())
const localIso = (d: Date) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`
const todayIsoValue = computed(() => localIso(now.value))
const parseDay = (s: string) => {
  const [y, m, d] = String(s || '').slice(0, 10).split('-').map(Number)
  return y && m && d ? new Date(y, m - 1, d).getTime() : 0
}
const mdSlash = (ms: number) => {
  const d = new Date(ms)
  return `${d.getMonth() + 1}/${d.getDate()}`
}
const mdDash = (ms: number) => {
  const d = new Date(ms)
  return `${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`
}

type ZoomLevel = 'day' | 'week' | 'month' | 'year'
const zoom = ref<ZoomLevel>('day')
const offsetUnits = ref(0)
const todayFlash = ref(false)
let flashTimer: number | undefined
const ganttScrollRef = ref<HTMLElement | null>(null)

const mondayOf = (ms: number) => {
  const d = new Date(ms)
  const weekday = (d.getDay() + 6) % 7
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() - weekday).getTime()
}
const monthShiftMs = (baseMs: number, monthOffset: number) => {
  const d = new Date(baseMs)
  return new Date(d.getFullYear(), d.getMonth() + monthOffset, 1).getTime()
}

const windowStartMs = computed(() => {
  const todayStart = parseDay(todayIsoValue.value)
  if (zoom.value === 'day') {
    return mondayOf(todayStart) - 14 * DAY_MS + offsetUnits.value * 14 * DAY_MS
  }
  if (zoom.value === 'week') {
    return mondayOf(todayStart) - 28 * DAY_MS + offsetUnits.value * 28 * DAY_MS
  }
  if (zoom.value === 'year') {
    const y = new Date(todayStart).getFullYear() - 2 + offsetUnits.value
    return new Date(y, 0, 1).getTime()
  }
  return monthShiftMs(todayStart, offsetUnits.value - 2)
})
const windowEndMs = computed(() => {
  if (zoom.value === 'day') return windowStartMs.value + 35 * DAY_MS
  if (zoom.value === 'week') return windowStartMs.value + 84 * DAY_MS
  if (zoom.value === 'year') {
    const y = new Date(windowStartMs.value).getFullYear()
    return new Date(y + 5, 0, 1).getTime()
  }
  return monthShiftMs(windowStartMs.value, 6)
})
const spanDays = computed(() => Math.round((windowEndMs.value - windowStartMs.value) / DAY_MS))
const windowRangeText = computed(() => {
  const endLastDay = windowEndMs.value - DAY_MS
  if (zoom.value === 'year') {
    const sy = new Date(windowStartMs.value).getFullYear()
    return `${sy}年1月 ~ ${sy + 4}年12月`
  }
  if (zoom.value === 'month') {
    return `${localIso(new Date(windowStartMs.value))} ~ ${localIso(new Date(endLastDay))}`
  }
  return `${mdSlash(windowStartMs.value)} ~ ${mdSlash(endLastDay)}`
})
const rangeUnitLabel = computed(() => {
  if (zoom.value === 'day') return '5周'
  if (zoom.value === 'week') return '12周'
  if (zoom.value === 'month') return '6个月'
  return '5年'
})

const shiftWindow = (dir: number) => {
  offsetUnits.value += dir
}
const locateToday = () => {
  now.value = new Date()
  offsetUnits.value = 0
  todayFlash.value = false
  if (flashTimer) window.clearTimeout(flashTimer)
  window.requestAnimationFrame(() => {
    todayFlash.value = true
    flashTimer = window.setTimeout(() => {
      todayFlash.value = false
    }, 1500)
  })
}
const changeZoom = (val: string | number | boolean | undefined) => {
  const next: ZoomLevel =
    val === 'week' ? 'week' : val === 'month' ? 'month' : val === 'year' ? 'year' : 'day'
  if (zoom.value === next) return
  zoom.value = next
  offsetUnits.value = 0
}

const stageVisualEndMs = (s: ExecBoardStage) => {
  const planEnd = parseDay(s.planEnd) + DAY_MS
  if (s.status === 'IN_PROGRESS') {
    return Math.max(planEnd, parseDay(todayIsoValue.value) + DAY_MS)
  }
  return planEnd
}
const stagePlanStartMs = (s: ExecBoardStage) => parseDay(s.planStart)
const isOverdueStage = (s: ExecBoardStage) =>
  s.status === 'IN_PROGRESS' && parseDay(s.planEnd) < parseDay(todayIsoValue.value)

interface GanttTick {
  left: number
  width: number
  label: string
  isToday: boolean
  weekend: boolean
}
const ticks = computed<GanttTick[]>(() => {
  const total = spanDays.value
  const todayStart = parseDay(todayIsoValue.value)
  const out: GanttTick[] = []
  if (zoom.value === 'day') {
    for (let d = 0; d < total; d += 1) {
      const t = windowStartMs.value + d * DAY_MS
      const dateObj = new Date(t)
      out.push({
        left: (d / total) * 100,
        width: (1 / total) * 100,
        label: d % 2 === 0 ? mdSlash(t) : '',
        isToday: todayStart >= t && todayStart < t + DAY_MS,
        weekend: dateObj.getDay() === 0 || dateObj.getDay() === 6
      })
    }
  } else if (zoom.value === 'week') {
    for (let d = 0; d < total; d += 7) {
      const t = windowStartMs.value + d * DAY_MS
      out.push({
        left: (d / total) * 100,
        width: (7 / total) * 100,
        label: mdSlash(t),
        isToday: todayStart >= t && todayStart < t + 7 * DAY_MS,
        weekend: false
      })
    }
  } else if (zoom.value === 'year') {
    const totalMs = windowEndMs.value - windowStartMs.value
    for (let i = 0; i < 5; i += 1) {
      const y = new Date(windowStartMs.value).getFullYear() + i
      const yStart = new Date(y, 0, 1).getTime()
      const yEnd = new Date(y + 1, 0, 1).getTime()
      out.push({
        left: ((yStart - windowStartMs.value) / totalMs) * 100,
        width: ((yEnd - yStart) / totalMs) * 100,
        label: `${y}年`,
        isToday: todayStart >= yStart && todayStart < yEnd,
        weekend: false
      })
    }
  } else {
    const totalMs = windowEndMs.value - windowStartMs.value
    for (let i = 0; i < 6; i += 1) {
      const mStart = monthShiftMs(windowStartMs.value, i)
      const mEnd = monthShiftMs(windowStartMs.value, i + 1)
      const dateObj = new Date(mStart)
      const mm = dateObj.getMonth() + 1
      const label = mm === 1 || i === 0 ? `${String(dateObj.getFullYear()).slice(2)}年${mm}月` : `${mm}月`
      out.push({
        left: ((mStart - windowStartMs.value) / totalMs) * 100,
        width: ((mEnd - mStart) / totalMs) * 100,
        label,
        isToday: todayStart >= mStart && todayStart < mEnd,
        weekend: false
      })
    }
  }
  return out
})
const gridBgStyle = computed(() => {
  const lineColor = 'rgba(148, 163, 184, 0.15)'
  const stops: string[] = []
  for (const t of ticks.value.slice(1)) {
    const l = t.left.toFixed(3)
    stops.push(
      `transparent calc(${l}% - 1px)`,
      `${lineColor} calc(${l}% - 1px)`,
      `${lineColor} ${l}%`
    )
  }
  if (!stops.length) return {}
  stops.push('transparent 100%')
  return { backgroundImage: `linear-gradient(to right, ${stops.join(', ')})` }
})
const todayRatio = computed(() => {
  const t = parseDay(todayIsoValue.value)
  if (t < windowStartMs.value || t >= windowEndMs.value) return -1
  return (t + DAY_MS * 0.5 - windowStartMs.value) / (spanDays.value * DAY_MS)
})

const ownerFilter = ref('')
const searchInput = ref('')
const stageKeyword = ref('')
type ProjectScopeFilter = 'ALL' | 'MONTH_DELIVERY' | 'NEXT_MONTH_DELIVERY' | 'OVERDUE' | 'HAS_ISSUES'
const projectScopeFilter = ref<ProjectScopeFilter>('ALL')
type ProjectSortMode = 'issues' | 'due' | 'start'
const projectSortMode = ref<ProjectSortMode>('issues')

const changeProjectScope = (val: string | number | boolean | undefined) => {
  const text = String(val || 'ALL')
  projectScopeFilter.value =
    text === 'MONTH_DELIVERY' ||
    text === 'NEXT_MONTH_DELIVERY' ||
    text === 'OVERDUE' ||
    text === 'HAS_ISSUES'
      ? text
      : 'ALL'
}
const changeSortMode = (val: string | number | boolean | undefined) => {
  projectSortMode.value = val === 'due' ? 'due' : val === 'start' ? 'start' : 'issues'
}
const applySearch = () => {
  stageKeyword.value = searchInput.value.trim()
}
const resetFilters = () => {
  ownerFilter.value = ''
  searchInput.value = ''
  stageKeyword.value = ''
  projectScopeFilter.value = 'ALL'
  projectSortMode.value = 'issues'
}

const ownerOptions = computed(() => {
  const map = new Map<string, string>()
  for (const s of props.stages) {
    if (s.ownerId && s.ownerId !== '0' && s.ownerName) map.set(s.ownerId, s.ownerName)
  }
  return Array.from(map.entries())
    .map(([id, name]) => ({ id, name }))
    .sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'))
})

const collapsedMap = ref<Record<string, boolean>>({})
const isExpanded = (projectId: string) => !collapsedMap.value[projectId]
const toggleExpand = (projectId: string) => {
  collapsedMap.value = { ...collapsedMap.value, [projectId]: !collapsedMap.value[projectId] }
}
const collapseAll = () => {
  const next: Record<string, boolean> = {}
  for (const row of stageTree.value) next[row.project.id] = true
  collapsedMap.value = next
}
const expandAll = () => {
  collapsedMap.value = {}
}
const allCollapsed = computed(
  () => stageTree.value.length > 0 && stageTree.value.every((r) => !isExpanded(r.project.id))
)
const toggleAllExpand = () => {
  if (allCollapsed.value) expandAll()
  else collapseAll()
}

interface StageTreeRow {
  project: ExecBoardProject
  stages: ExecBoardStage[]
  summaryLeft: number
  summaryWidth: number
}

const stageTree = computed<StageTreeRow[]>(() => {
  const kw = stageKeyword.value.trim().toLowerCase()
  const total = spanDays.value * DAY_MS
  const out: StageTreeRow[] = []
  const todayDate = new Date(parseDay(todayIsoValue.value))
  const mStart = `${todayDate.getFullYear()}-${pad2(todayDate.getMonth() + 1)}-01`
  const nextD = new Date(todayDate.getFullYear(), todayDate.getMonth() + 1, 1)
  const mNext = `${nextD.getFullYear()}-${pad2(nextD.getMonth() + 1)}-01`
  const afterD = new Date(todayDate.getFullYear(), todayDate.getMonth() + 2, 1)
  const mAfter = `${afterD.getFullYear()}-${pad2(afterD.getMonth() + 1)}-01`

  for (const p of props.projects) {
    if (p.status !== 'IN_PROGRESS') continue
    // 按项目维度过滤：选中的项目完整展示它的全部阶段，不再按阶段状态裁剪子行
    const scope = projectScopeFilter.value
    if (scope === 'MONTH_DELIVERY' && !(p.planEnd >= mStart && p.planEnd < mNext)) continue
    if (scope === 'NEXT_MONTH_DELIVERY' && !(p.planEnd >= mNext && p.planEnd < mAfter)) continue
    if (scope === 'OVERDUE' && p.overdueDays <= 0) continue
    if (scope === 'HAS_ISSUES' && p.bugOpen + p.prodOpen <= 0) continue

    const childStages = props.stages
      .filter((s) => {
        if (s.projectId !== p.id) return false
        if (ownerFilter.value && s.ownerId !== ownerFilter.value) return false
        if (kw && !p.name.toLowerCase().includes(kw) && !s.stageName.toLowerCase().includes(kw)) {
          return false
        }
        return stagePlanStartMs(s) < windowEndMs.value && stageVisualEndMs(s) > windowStartMs.value
      })
      .sort((a, b) => stagePlanStartMs(a) - stagePlanStartMs(b) || a.stageId.localeCompare(b.stageId))
    if (!childStages.length) continue
    const minStart = Math.min(...childStages.map((s) => stagePlanStartMs(s)))
    const maxEnd = Math.max(...childStages.map((s) => stageVisualEndMs(s)))
    const lMs = Math.max(minStart, windowStartMs.value)
    const rMs = Math.min(maxEnd, windowEndMs.value)
    const leftPct = ((lMs - windowStartMs.value) / total) * 100
    const rawW = ((rMs - lMs) / total) * 100
    out.push({
      project: p,
      stages: childStages,
      summaryLeft: leftPct,
      summaryWidth: Math.min(Math.max(rawW, 6), 100 - leftPct)
    })
  }
  return out.sort((a, b) => {
    if (projectSortMode.value === 'due') {
      if (a.project.planEnd !== b.project.planEnd) {
        if (!a.project.planEnd) return 1
        if (!b.project.planEnd) return -1
        return a.project.planEnd.localeCompare(b.project.planEnd)
      }
    } else if (projectSortMode.value === 'start') {
      if (a.project.planStart !== b.project.planStart) {
        if (!a.project.planStart) return 1
        if (!b.project.planStart) return -1
        return b.project.planStart.localeCompare(a.project.planStart)
      }
    }
    return b.project.bugOpen + b.project.prodOpen - (a.project.bugOpen + a.project.prodOpen)
  })
})

const visibleStageCount = computed(() =>
  stageTree.value.reduce((sum, row) => sum + row.stages.length, 0)
)

interface BarShell {
  left: string
  width: string
  bg: string
  pending: boolean
  fillWidth: number
  showPct: boolean
  actualLeft: string
}

/** 标准甘特：胶囊外框 = 计划起止区间（超期右段接浅橙延期段），内部深蓝 = 计划进度% */
const stageBar = (s: ExecBoardStage): BarShell | null => {
  const planS = parseDay(s.planStart)
  const planE = parseDay(s.planEnd) + DAY_MS
  const lMs = Math.max(planS, windowStartMs.value)
  const rMs = Math.min(stageVisualEndMs(s), windowEndMs.value)
  if (rMs <= lMs) return null
  const total = spanDays.value * DAY_MS
  const leftPct = ((lMs - windowStartMs.value) / total) * 100
  const widthPct = Math.min(((rMs - lMs) / total) * 100, 100 - leftPct)
  const spanMs = rMs - lMs
  const planLeftMs = Math.max(planS, lMs)
  const planRightMs = Math.min(planE, rMs)
  const planPortion = planRightMs > planLeftMs ? ((planRightMs - planLeftMs) / spanMs) * 100 : 0
  const isOver = s.status === 'IN_PROGRESS' && planPortion < 99.9
  const bg = isOver
    ? `linear-gradient(to right, #eaf4ff ${planPortion}%, #fed7aa ${planPortion}%)`
    : ''
  const prog = s.status === 'IN_PROGRESS' || s.status === 'DONE' ? Math.min(100, Math.max(0, s.progress)) : 0
  const actualS = s.actualStart ? parseDay(s.actualStart) : 0
  const actualLeft =
    actualS > lMs && actualS < rMs ? `${(((actualS - lMs) / spanMs) * 100).toFixed(2)}%` : ''
  return {
    left: `${leftPct}%`,
    width: `${widthPct}%`,
    bg,
    pending: s.status === 'NOT_STARTED',
    fillWidth: (prog * planPortion) / 100,
    showPct: widthPct >= 4.5 && s.status !== 'NOT_STARTED',
    actualLeft
  }
}

/** 实际开始与计划开始不同时，在左侧「开始」列下方补一行蓝字实际启动日。 */
const hasActualStartDiff = (s: ExecBoardStage) =>
  Boolean(s.actualStart) &&
  String(s.actualStart).slice(0, 10) !== String(s.planStart || '').slice(0, 10)
const stageStartTip = (s: ExecBoardStage) =>
  `计划开始：${s.planStart || '—'}\n实际开始：${s.actualStart || '—'}（蓝字为实际启动日）`

const summaryPct = (p: ExecBoardProject) => Math.round(Number(p.progress || 0))
const stageStatusMeta = (status: string) => {
  if (status === 'IN_PROGRESS') return { label: '进行中', cls: 'is-running' }
  if (status === 'DONE') return { label: '已完成', cls: 'is-done' }
  return { label: '未开始', cls: 'is-pending' }
}
const projectStatusMeta = (status: string) => {
  if (status === 'SUSPENDED') return { label: '已暂停', cls: 'is-suspended' }
  if (status === 'APPROVED') return { label: '已立项', cls: 'is-approved' }
  return { label: '进行中', cls: 'is-running' }
}
const projectHoursText = (h: number) =>
  Number(h || 0) > 0 ? Math.round(h).toLocaleString('zh-CN') : '—'
const projectHoursTip = (p: ExecBoardProject) => {
  const h = Number(p.actualHours || 0)
  if (h <= 0) return '暂无已生效日志工时记录（工时按项目统计，不拆分到阶段）'
  const days = (h / 8).toFixed(1)
  return `累计实际投入 ${h} 小时（约 ${days} 人日，按 8h/人日折算），来自已生效工时日志；工时按项目统计，阶段不单独拆分`
}
const summaryBg = (p: ExecBoardProject) => {
  const pct = Math.min(100, Math.max(0, p.progress))
  return `linear-gradient(to right, #3b82f6 ${pct}%, #eaf3ff ${pct}%)`
}

onBeforeUnmount(() => {
  if (flashTimer) window.clearTimeout(flashTimer)
})
</script>

<template>
  <section class="pms-card">
    <div class="pms-card-head">
      <span class="title">
        <Activity :size="15" :stroke-width="1.9" />
        项目阶段排期与问题概览
      </span>
      <span class="head-sub">{{ stageTree.length }} 个项目 · {{ visibleStageCount }} 个阶段</span>
      <button type="button" class="head-link" @click="goRunningProjects">
        全部项目
        <ArrowRight :size="13" />
      </button>
    </div>

    <div class="gantt-toolbar">
      <el-select
        v-model="ownerFilter"
        clearable
        filterable
        size="small"
        placeholder="按阶段负责人"
        class="gantt-owner-select"
      >
        <el-option v-for="o in ownerOptions" :key="o.id" :label="o.name" :value="o.id" />
      </el-select>
      <el-select
        :model-value="projectScopeFilter"
        size="small"
        class="gantt-status-select"
        @change="changeProjectScope"
      >
        <el-option label="全部进行中项目" value="ALL" />
        <el-option label="本月计划交付" value="MONTH_DELIVERY" />
        <el-option label="下月计划交付" value="NEXT_MONTH_DELIVERY" />
        <el-option label="已延期项目" value="OVERDUE" />
        <el-option label="有未关闭问题" value="HAS_ISSUES" />
      </el-select>
      <el-select
        :model-value="projectSortMode"
        size="small"
        class="gantt-sort-select"
        @change="changeSortMode"
      >
        <el-option label="问题数优先" value="issues" />
        <el-option label="交付近优先" value="due" />
        <el-option label="最近开始优先" value="start" />
      </el-select>
      <el-input
        v-model="searchInput"
        clearable
        size="small"
        :prefix-icon="Search"
        placeholder="搜索项目 / 阶段"
        class="gantt-search"
        @keyup.enter="applySearch"
        @clear="applySearch"
      />
      <el-button size="small" type="primary" @click="applySearch">搜索</el-button>
      <el-button size="small" @click="resetFilters">重置</el-button>
      <div class="gantt-toolbar-right">
        <el-button size="small" @click="toggleAllExpand">
          {{ allCollapsed ? '全部展开' : '全部折叠' }}
        </el-button>
      </div>
    </div>

    <div class="gantt-window-bar">
      <div class="window-pager">
        <el-button size="small" :icon="ChevronLeft" title="查看更早时间" @click="shiftWindow(-1)" />
        <span class="range-text" :class="{ 'is-wide-range': zoom === 'month' || zoom === 'year' }">
          {{ windowRangeText }}
        </span>
        <span class="range-unit-tag">{{ rangeUnitLabel }}</span>
        <el-button size="small" :icon="ChevronRight" title="查看更晚时间" @click="shiftWindow(1)" />
        <el-button size="small" type="primary" :plain="!todayFlash" @click="locateToday">
          定位今天
        </el-button>
      </div>
      <div class="window-bar-right">
        <span class="gantt-legend">
          <i class="dot is-solid"></i>计划进度
          <i class="dot is-rest"></i>计划区间
          <i class="dot is-over"></i>已延期段
          <i class="dot is-pending"></i>未开始
          <i class="legend-actual-mark" title="实际开始时间"></i>实际开始
        </span>
        <el-radio-group :model-value="zoom" size="small" @change="changeZoom">
          <el-radio-button value="day">日</el-radio-button>
          <el-radio-button value="week">周</el-radio-button>
          <el-radio-button value="month">月</el-radio-button>
          <el-radio-button value="year">年</el-radio-button>
        </el-radio-group>
      </div>
    </div>

    <div ref="ganttScrollRef" class="gantt-scroll">
      <div class="gantt-canvas">
        <div class="gantt-head">
          <div class="gantt-left-head">
            <span class="col-name">项目 / 阶段（状态）</span>
            <span class="col-owner">负责人</span>
            <span class="col-hours">工时(h)</span>
            <span class="col-date" title="阶段计划开始；下方蓝字为实际开始（与计划不同才显示）">开始</span>
            <span class="col-date">结束</span>
          </div>
          <div class="gantt-timeline-head" :style="gridBgStyle">
            <div
              v-for="(t, idx) in ticks"
              :key="idx"
              class="gantt-tick"
              :class="{
                'is-today': t.isToday,
                'is-weekend': t.weekend,
                'is-flash': todayFlash && t.isToday
              }"
              :style="{ left: t.left + '%', width: t.width + '%' }"
            >
              {{ t.label }}
            </div>
          </div>
        </div>

        <div class="gantt-body-wrap">
          <div
            v-if="todayRatio >= 0"
            class="gantt-today-line"
            :class="{ 'is-flash': todayFlash }"
            :style="{ left: `calc(496px + (100% - 496px) * ${todayRatio})` }"
          ></div>

          <div v-if="!stageTree.length" class="gantt-empty">
            当前时间窗口与筛选条件下暂无项目阶段排期，可调整项目范围筛选或点「定位今天」
          </div>

          <template v-for="row in stageTree" :key="row.project.id">
            <div
              class="gantt-row is-project"
              title="点击整行展开/收起阶段；点击项目名进入项目详情"
              @click="toggleExpand(row.project.id)"
            >
              <div class="gantt-left-cell">
                <div class="proj-cell-main">
                  <button
                    type="button"
                    class="expand-btn"
                    :aria-label="isExpanded(row.project.id) ? '折叠阶段' : '展开阶段'"
                    @click.stop="toggleExpand(row.project.id)"
                  >
                    <ChevronDown
                      :size="14"
                      :style="{ transform: isExpanded(row.project.id) ? 'none' : 'rotate(-90deg)' }"
                    />
                  </button>
                  <span
                    class="stage-status-tag"
                    :class="projectStatusMeta(row.project.status).cls"
                    title="项目状态"
                  >
                    {{ projectStatusMeta(row.project.status).label }}
                  </span>
                  <span
                    class="proj-title"
                    :title="`进入项目详情：${row.project.name}（总进度 ${summaryPct(row.project)}%）`"
                    @click.stop="openProject(row.project.id)"
                  >
                    {{ row.project.name }}
                  </span>
                  <button
                    type="button"
                    class="mini-pill is-bug"
                    :title="`查看该项目 ${row.project.bugOpen} 个未关闭 Bug`"
                    @click.stop="goOpenIssues('BUG', row.project.id)"
                  >
                    Bug {{ row.project.bugOpen }}
                  </button>
                  <button
                    type="button"
                    class="mini-pill is-prod"
                    :title="`查看该项目 ${row.project.prodOpen} 个未关闭生产问题`"
                    @click.stop="goOpenIssues('PROD', row.project.id)"
                  >
                    生产 {{ row.project.prodOpen }}
                  </button>
                </div>
                <span class="col-owner pm-text" :title="`PM：${row.project.pmName}`">
                  {{ row.project.pmName || '—' }}
                </span>
                <span
                  class="col-hours"
                  :class="{ 'col-hours-empty': row.project.actualHours <= 0 }"
                  :title="projectHoursTip(row.project)"
                >
                  {{ projectHoursText(row.project.actualHours) }}
                </span>
                <span class="col-date" :title="`项目计划开始 ${row.project.planStart || '—'}`">
                  {{ row.project.planStart ? row.project.planStart.slice(5) : '—' }}
                </span>
                <span
                  class="col-date"
                  :class="{ 'date-overdue-pill': row.project.overdueDays > 0 }"
                  :title="`项目计划结束 ${row.project.planEnd || '未排期'}${row.project.overdueDays > 0 ? `（已延期 ${row.project.overdueDays} 天）` : ''}`"
                >
                  {{ row.project.planEnd ? row.project.planEnd.slice(5) : '—' }}
                </span>
              </div>
              <div class="gantt-lane" :style="gridBgStyle">
                <div
                  class="summary-bar-shell"
                  :style="{ left: row.summaryLeft + '%', width: row.summaryWidth + '%', background: summaryBg(row.project) }"
                  :title="`${row.project.name} · 项目总进度 ${summaryPct(row.project)}%`"
                >
                  <span class="summary-pct-label">{{ summaryPct(row.project) }}%</span>
                </div>
              </div>
            </div>

            <template v-if="isExpanded(row.project.id)">
              <div v-for="s in row.stages" :key="s.stageId" class="gantt-row is-stage">
                <div class="gantt-left-cell">
                  <div
                    class="stage-cell-main"
                    :title="`${s.projectName} · ${s.stageName}（${stageStatusMeta(s.status).label}）`"
                    @click="openProject(s.projectId)"
                  >
                    <span class="stage-status-tag" :class="stageStatusMeta(s.status).cls">
                      {{ stageStatusMeta(s.status).label }}
                    </span>
                    <span class="stage-name">{{ s.stageName }}</span>
                  </div>
                  <span class="col-owner">{{ s.ownerName || '—' }}</span>
                  <span class="col-hours col-hours-empty" title="工时按项目归集（见上方项目行），阶段不单独拆分工时">—</span>
                  <span class="col-date stage-start-cell" :title="stageStartTip(s)">
                    <span>{{ mdDash(parseDay(s.planStart)) }}</span>
                    <small v-if="hasActualStartDiff(s)" class="actual-start-text">
                      实 {{ String(s.actualStart).slice(5, 10) }}
                    </small>
                  </span>
                  <span
                    class="col-date"
                    :class="{ 'date-overdue-text': isOverdueStage(s) }"
                    :title="`计划结束：${s.planEnd || '—'}`"
                  >
                    {{ mdDash(parseDay(s.planEnd)) }}
                  </span>
                </div>
                <div class="gantt-lane" :style="gridBgStyle">
                  <div
                    v-if="stageBar(s)"
                    class="gantt-bar-shell"
                    :class="{ 'shell-blue': !stageBar(s)?.bg, 'shell-pending': stageBar(s)?.pending }"
                    :style="{ left: stageBar(s)?.left, width: stageBar(s)?.width, background: stageBar(s)?.bg || undefined }"
                    :title="`${s.projectName} · ${s.stageName}\n阶段负责人：${s.ownerName || '未指定'}  计划进度：${Math.round(s.progress)}%\n计划：${s.planStart} ~ ${s.planEnd}\n实际开始：${s.actualStart || '—'}${isOverdueStage(s) ? '\n注意：已超计划结束日，浅橙尾段为延期部分' : ''}`"
                    @click="openProject(s.projectId)"
                  >
                    <i class="gantt-bar-fill" :style="{ width: `${stageBar(s)?.fillWidth ?? 0}%` }"></i>
                    <i
                      v-if="stageBar(s)?.actualLeft"
                      class="gantt-actual-marker"
                      :style="{ left: stageBar(s)?.actualLeft }"
                    ></i>
                    <span v-if="stageBar(s)?.showPct" class="bar-pct">
                      {{ Math.round(s.progress) }}%
                    </span>
                  </div>
                </div>
              </div>
            </template>
          </template>
        </div>
      </div>
    </div>
    <p class="gantt-foot-tip">
      进度与项目详情页同口径（按日历计划计算：已过天数 ÷ 计划工期）。条长为计划周期，深色填充为进度；深蓝竖线与左侧蓝字为实际开始时间；计划结束早于今天的进行中阶段尾部接浅橙延期段。
    </p>
  </section>
</template>

<style scoped>
.title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 14px;
  font-weight: 600;
  color: var(--pms-text, #1e293b);
}

.head-sub {
  margin-left: 8px;
  font-size: 12px;
  color: var(--pms-text-3, #94a3b8);
}

.head-link {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  margin-left: auto;
  padding: 2px 4px;
  border: none;
  background: transparent;
  color: var(--pms-primary, #3b6ef6);
  font-size: 12px;
  cursor: pointer;
}

.gantt-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.gantt-owner-select { width: 136px; }
.gantt-search { width: 148px; }
.gantt-status-select { width: 138px; }
.gantt-sort-select { width: 124px; }

.gantt-toolbar-right {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.gantt-window-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}

.window-pager {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.range-text {
  min-width: 116px;
  text-align: center;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--pms-text, #1e293b);
  font-variant-numeric: tabular-nums;
}

.range-text.is-wide-range { min-width: 166px; }

.range-unit-tag {
  margin-left: -2px;
  padding: 1px 6px;
  border-radius: 4px;
  background: #eff6ff;
  color: #2563eb;
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}

.window-bar-right {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.gantt-legend {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11.5px;
  color: var(--pms-text-3, #94a3b8);
}

.dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 2px;
}

.dot.is-solid { background: #3b82f6; }
.dot.is-rest { margin-left: 4px; background: #dbeafe; border: 1px solid #bfdbfe; }
.dot.is-over { margin-left: 4px; background: #fed7aa; border: 1px solid #fdba74; }
.dot.is-pending { margin-left: 4px; border: 1px dashed #94a3b8; background: #f8fafc; }

.gantt-scroll {
  overflow: auto;
  max-height: 480px;
  border: 1px solid var(--pms-line-soft, #e2e8f0);
  border-radius: 8px;
}

.gantt-canvas { min-width: 1120px; }

.gantt-head {
  position: sticky;
  top: 0;
  z-index: 6;
  display: flex;
  height: 34px;
  border-bottom: 1px solid var(--pms-line-soft, #e2e8f0);
  background: var(--pms-bg-soft, #f8fafc);
}

.gantt-left-head {
  position: sticky;
  left: 0;
  z-index: 7;
  display: grid;
  flex: 0 0 496px;
  grid-template-columns: minmax(0, 1fr) 52px 56px 44px 48px;
  gap: 4px;
  align-items: center;
  width: 496px;
  padding: 0 10px 0 12px;
  border-right: 1px solid var(--pms-line-soft, #e2e8f0);
  background: var(--pms-bg-soft, #f8fafc);
  font-size: 11.5px;
  font-weight: 600;
  color: var(--pms-text-2, #475569);
}

.gantt-left-head span:not(.col-name) { text-align: center; }

.gantt-timeline-head {
  position: relative;
  flex: 1;
  min-width: 0;
}

.gantt-tick {
  position: absolute;
  top: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  font-size: 10.5px;
  color: var(--pms-text-3, #94a3b8);
  white-space: nowrap;
}

.gantt-tick.is-weekend { background: rgba(148, 163, 184, 0.06); }

.gantt-tick.is-today {
  font-weight: 700;
  color: #ef4444;
  background: rgba(239, 68, 68, 0.08);
}

.gantt-body-wrap { position: relative; }

.gantt-today-line {
  position: absolute;
  top: 0;
  bottom: 0;
  z-index: 2;
  width: 1.5px;
  background: rgba(239, 68, 68, 0.55);
  pointer-events: none;
}

.gantt-today-line.is-flash { animation: today-line-pulse 0.5s ease-in-out 3; }
.gantt-tick.is-flash { animation: today-bg-pulse 0.5s ease-in-out 3; }

@keyframes today-line-pulse {
  0%, 100% { width: 1.5px; background: rgba(239, 68, 68, 0.55); }
  50% { width: 4px; background: #ef4444; box-shadow: 0 0 8px rgba(239, 68, 68, 0.6); }
}

@keyframes today-bg-pulse {
  0%, 100% { background: rgba(239, 68, 68, 0.08); }
  50% { background: rgba(239, 68, 68, 0.32); color: #dc2626; }
}

.gantt-row {
  display: flex;
  border-bottom: 1px solid rgba(226, 232, 240, 0.55);
}

.gantt-left-cell {
  position: sticky;
  left: 0;
  z-index: 3;
  display: grid;
  flex: 0 0 496px;
  grid-template-columns: minmax(0, 1fr) 52px 56px 44px 48px;
  gap: 4px;
  align-items: center;
  width: 496px;
  padding: 0 10px 0 12px;
  border-right: 1px solid var(--pms-line-soft, #e2e8f0);
  background: var(--pms-surface, #ffffff);
}

.gantt-row.is-project {
  height: 38px;
  cursor: pointer;
}
.gantt-row.is-project .gantt-left-cell { background: #f2f6fc; }
.gantt-row.is-project:hover .gantt-left-cell { background: #eaf2fd; }

.proj-cell-main {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  overflow: hidden;
}

.expand-btn {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 20px;
  padding: 0;
  border: none;
  background: transparent;
  color: var(--pms-text-2, #475569);
  cursor: pointer;
}

.expand-btn svg { transition: transform 0.15s ease; }

.proj-title {
  overflow: hidden;
  min-width: 0;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--pms-text, #1e293b);
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: pointer;
}

.proj-title:hover { color: var(--pms-primary, #3b6ef6); }

.mini-pill {
  flex: none;
  padding: 1px 5px;
  border: none;
  border-radius: 9px;
  font-size: 10.5px;
  line-height: 1.4;
  cursor: pointer;
}

.mini-pill.is-bug { background: #fee2e2; color: #dc2626; }
.mini-pill.is-prod { background: #ffedd5; color: #ea580c; }

.gantt-row.is-stage { height: 34px; }
.gantt-row.is-stage:hover .gantt-left-cell { background: #f8fbff; }

.stage-cell-main {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  padding-left: 22px;
  overflow: hidden;
  cursor: pointer;
}

.stage-status-tag {
  flex: none;
  padding: 1px 5px;
  border-radius: 4px;
  font-size: 10px;
  font-weight: 600;
  line-height: 1.45;
  white-space: nowrap;
}

.stage-status-tag.is-running {
  background: #dbeafe;
  color: #1d4ed8;
}

.stage-status-tag.is-pending {
  background: #f1f5f9;
  color: #64748b;
}

.stage-status-tag.is-done {
  background: #dcfce7;
  color: #16a34a;
}

.stage-status-tag.is-suspended {
  background: #ffedd5;
  color: #ea580c;
}

.stage-status-tag.is-approved {
  background: #ede9fe;
  color: #7c3aed;
}

.col-hours {
  text-align: center;
  font-size: 11px;
  font-weight: 600;
  color: var(--pms-text-2, #475569);
  font-variant-numeric: tabular-nums;
}

.col-hours-empty {
  font-weight: 400;
  color: var(--pms-text-3, #94a3b8);
}

.stage-name {
  overflow: hidden;
  font-size: 12px;
  color: var(--pms-text-2, #475569);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stage-cell-main:hover .stage-name { color: var(--pms-primary, #3b6ef6); }

.col-owner {
  overflow: hidden;
  text-align: center;
  font-size: 11.5px;
  color: var(--pms-text-2, #475569);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pm-text { font-weight: 600; color: var(--pms-text, #1e293b); }

.col-date {
  text-align: center;
  font-size: 11px;
  color: var(--pms-text-3, #94a3b8);
  font-variant-numeric: tabular-nums;
}

.date-overdue-pill {
  padding: 1px 2px;
  border-radius: 4px;
  background: #fee2e2;
  color: #dc2626;
  font-weight: 600;
}

.date-overdue-text { color: #dc2626; font-weight: 600; }

.gantt-lane {
  position: relative;
  flex: 1;
  min-width: 0;
}

.summary-bar-shell {
  position: absolute;
  top: 9px;
  height: 20px;
  border: 1px solid #bfdbfe;
  border-radius: 10px;
  cursor: pointer;
}

.summary-pct-label {
  position: absolute;
  top: 50%;
  left: calc(100% + 6px);
  font-size: 11.5px;
  font-weight: 600;
  color: #1d4ed8;
  white-space: nowrap;
  transform: translateY(-50%);
  pointer-events: none;
}

/* 阶段条：浅蓝底 + 标准蓝填充 */
.gantt-bar-shell {
  position: absolute;
  top: 8px;
  display: flex;
  align-items: center;
  height: 18px;
  overflow: hidden;
  border-radius: 9px;
  cursor: pointer;
  transition: filter 0.12s ease, box-shadow 0.12s ease;
}

.gantt-bar-shell:hover {
  filter: brightness(0.98);
  box-shadow: 0 0 0 2px rgba(59, 110, 246, 0.2);
}

.gantt-bar-shell.shell-blue {
  border: 1px solid #d6e8ff;
  background: #eaf4ff;
}

.gantt-bar-shell.shell-pending {
  border: 1px dashed #94a3b8;
  background: #f8fafc;
}

.gantt-bar-fill {
  display: block;
  height: 100%;
  flex: none;
  background: #93c5fd;
}

.bar-pct {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 10px;
  font-weight: 600;
  color: #1e40af;
  pointer-events: none;
}

.gantt-empty {
  padding: 44px 16px;
  text-align: center;
  font-size: 12.5px;
  color: var(--pms-text-3, #94a3b8);
}

.gantt-foot-tip {
  margin: 8px 2px 0;
  font-size: 11.5px;
  line-height: 1.45;
  color: var(--pms-text-3, #94a3b8);
}

.stage-start-cell {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  line-height: 12px;
}

.actual-start-text {
  font-size: 10px;
  font-weight: 600;
  line-height: 12px;
  color: #1d4ed8;
  white-space: nowrap;
}

.gantt-actual-marker {
  position: absolute;
  top: 0;
  bottom: 0;
  z-index: 2;
  width: 3px;
  background: #1e3a8a;
  box-shadow: 0 0 0 1px rgba(255, 255, 255, 0.9);
  transform: translateX(-50%);
  pointer-events: none;
}

.legend-actual-mark {
  display: inline-block;
  width: 3px;
  height: 11px;
  margin-left: 4px;
  border-radius: 1px;
  background: #1e3a8a;
  box-shadow: 0 0 0 1px #bfdbfe;
}
</style>
