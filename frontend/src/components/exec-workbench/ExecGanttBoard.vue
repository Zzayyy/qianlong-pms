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
const leftScrollRef = ref<HTMLElement | null>(null)

const syncVerticalScroll = (from: HTMLElement | null, to: HTMLElement | null) => {
  if (from && to && to.scrollTop !== from.scrollTop) to.scrollTop = from.scrollTop
}
const onLeftScroll = () => syncVerticalScroll(leftScrollRef.value, ganttScrollRef.value)
const onTimelineScroll = () => syncVerticalScroll(ganttScrollRef.value, leftScrollRef.value)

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
    // 当前周之前展示 8 周（原 4 周），配合右侧终点保持不动
    return mondayOf(todayStart) - 56 * DAY_MS + offsetUnits.value * 28 * DAY_MS
  }
  if (zoom.value === 'year') {
    const y = new Date(todayStart).getFullYear() - 2 + offsetUnits.value
    return new Date(y, 0, 1).getTime()
  }
  // 当前月之前展示 6 个月（原 2 个月），配合右侧终点保持不动
  return monthShiftMs(todayStart, offsetUnits.value - 6)
})
const windowEndMs = computed(() => {
  if (zoom.value === 'day') return windowStartMs.value + 35 * DAY_MS
  // 周视图共 16 周（前 8 周 + 当周 + 后 7 周），偏移时窗口长度不变
  if (zoom.value === 'week') return windowStartMs.value + 112 * DAY_MS
  if (zoom.value === 'year') {
    const y = new Date(windowStartMs.value).getFullYear()
    return new Date(y + 5, 0, 1).getTime()
  }
  // 月视图共 10 个月（前 6 个月 + 当月 + 后 3 个月），偏移时窗口长度不变
  return monthShiftMs(windowStartMs.value, 10)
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
    const startDate = new Date(windowStartMs.value)
    const endDate = new Date(windowEndMs.value)
    const monthCount =
      (endDate.getFullYear() - startDate.getFullYear()) * 12 +
      (endDate.getMonth() - startDate.getMonth())
    for (let i = 0; i < monthCount; i += 1) {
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

interface SummaryBar {
  left: number
  width: number
  bg: string
  overdue: boolean
  clippedLeft: boolean
  clippedRight: boolean
}

interface StageTreeRow {
  project: ExecBoardProject
  stages: ExecBoardStage[]
  summaryBar: SummaryBar | null
}

/** 项目父行总进度条：计划段内画蓝色进度，超期项目把「计划结束 → 今天」延出为浅橙段（与图例「已延期」同色） */
const buildSummaryBar = (p: ExecBoardProject, childMinStart: number, childMaxEnd: number): SummaryBar | null => {
  const todayEnd = parseDay(todayIsoValue.value) + DAY_MS
  const startMs = p.planStart ? parseDay(p.planStart) : childMinStart
  const planEndExcl = p.planEnd ? parseDay(p.planEnd) + DAY_MS : 0
  const overdue = Boolean(planEndExcl) && p.overdueDays > 0 && p.status === 'IN_PROGRESS'
  // 未超期条只画到计划结束日（与左侧「结束」列一致），超期则向右延伸到「今天」并着橙色
  const barEndUnclipped = planEndExcl
    ? overdue ? Math.max(planEndExcl, todayEnd) : planEndExcl
    : childMaxEnd

  let rawStartMs = startMs
  let rawEndMs = barEndUnclipped
  let lMs = Math.max(rawStartMs, windowStartMs.value)
  let rMs = Math.min(rawEndMs, windowEndMs.value)
  if (rMs <= lMs) {
    // 兜底：若项目计划日期与可见子阶段窗口不重叠，退回原可见子阶段范围
    rawStartMs = childMinStart
    rawEndMs = childMaxEnd
    lMs = Math.max(rawStartMs, windowStartMs.value)
    rMs = Math.min(rawEndMs, windowEndMs.value)
    if (rMs <= lMs) return null
  }
  const spanMs = rMs - lMs
  const windowMs = spanDays.value * DAY_MS
  const leftPct = ((lMs - windowStartMs.value) / windowMs) * 100
  const widthPct = Math.min(((rMs - lMs) / windowMs) * 100, 100 - leftPct)

  // 计划段在可视条内的右边界占比（窗口整体晚于计划结束时为 0，整条即延期段）
  const planRightMs = planEndExcl ? Math.min(Math.max(planEndExcl, lMs), rMs) : rMs
  const planPortion = ((planRightMs - lMs) / spanMs) * 100
  // 蓝色进度填充不越过计划结束线进入橙色延期段
  const pct = Math.min(100, Math.max(0, p.progress))
  const planFullMs = Math.max((planEndExcl || rMs) - startMs, DAY_MS)
  const fillEndMs = startMs + (pct / 100) * planFullMs
  const fillRightMs = Math.min(Math.max(fillEndMs, lMs), planRightMs)
  const fillPortion = fillRightMs > lMs ? ((fillRightMs - lMs) / spanMs) * 100 : 0

  const bg = overdue
    ? `linear-gradient(to right, #3b82f6 ${fillPortion}%, #eaf3ff ${fillPortion}%, #eaf3ff ${planPortion}%, #fed7aa ${planPortion}%)`
    : `linear-gradient(to right, #3b82f6 ${fillPortion}%, #eaf3ff ${fillPortion}%)`
  return {
    left: leftPct,
    width: Math.max(widthPct, 0.8),
    bg,
    overdue,
    clippedLeft: rawStartMs < windowStartMs.value,
    clippedRight: rawEndMs > windowEndMs.value
  }
}

const stageTree = computed<StageTreeRow[]>(() => {
  const kw = stageKeyword.value.trim().toLowerCase()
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
    out.push({
      project: p,
      stages: childStages,
      summaryBar: buildSummaryBar(p, minStart, maxEnd)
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
  clippedLeft: boolean
  clippedRight: boolean
  fillWidth: number
  showPct: boolean
  actualLeft: string
  actualSpanLeft: string
  actualSpanWidth: string
}

/** 标准甘特：胶囊外框 = 计划起止区间（超期右段接浅橙延期段），蓝色填充 = 计划进度%，青色段 = 实际开始~今天 */
const stageBar = (s: ExecBoardStage): BarShell | null => {
  const planS = parseDay(s.planStart)
  const planE = parseDay(s.planEnd) + DAY_MS
  const visualEnd = stageVisualEndMs(s)
  const lMs = Math.max(planS, windowStartMs.value)
  const rMs = Math.min(visualEnd, windowEndMs.value)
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
  // 计划进度填充右端按计划全周期折算（进行中时落在今天附近），再按当前窗口左右边界裁剪
  const planFullMs = Math.max(planE - planS, DAY_MS)
  const fillEndMs = planS + (prog / 100) * planFullMs
  const fillRightMs = Math.min(Math.max(fillEndMs, lMs), rMs)
  const fillWidth = fillRightMs > lMs ? ((fillRightMs - lMs) / spanMs) * 100 : 0

  const actualS = s.actualStart ? parseDay(s.actualStart) : 0
  const actualLeft =
    actualS > lMs && actualS < rMs ? `${(((actualS - lMs) / spanMs) * 100).toFixed(2)}%` : ''
  // 仅做时间区间标注，不参与进度计算（禅道 realBegan 多为补录点击日，直接算进度会失真）
  let actualSpanLeft = ''
  let actualSpanWidth = ''
  if (s.status === 'IN_PROGRESS' && actualS > 0) {
    const segL = Math.max(actualS, lMs)
    const segR = Math.min(parseDay(todayIsoValue.value) + DAY_MS, rMs)
    if (segR > segL) {
      actualSpanLeft = `${(((segL - lMs) / spanMs) * 100).toFixed(2)}%`
      actualSpanWidth = `${(((segR - segL) / spanMs) * 100).toFixed(2)}%`
    }
  }
  return {
    left: `${leftPct}%`,
    width: `${widthPct}%`,
    bg,
    pending: s.status === 'NOT_STARTED',
    clippedLeft: planS < windowStartMs.value,
    clippedRight: visualEnd > windowEndMs.value,
    fillWidth,
    showPct: widthPct >= 4.5 && s.status !== 'NOT_STARTED',
    actualLeft,
    actualSpanLeft,
    actualSpanWidth
  }
}

const stageBarTip = (s: ExecBoardStage) => {
  const lines = [
    `${s.projectName} · ${s.stageName}`,
    `阶段负责人：${s.ownerName || '未指定'}  计划进度：${Math.round(s.progress)}%`,
    `计划：${s.planStart || '—'} ~ ${s.planEnd || '—'}`,
    `实际开始：${s.actualStart || '—'}`
  ]
  if (parseDay(s.planStart) < windowStartMs.value) {
    lines.push(`左端为窗口截断（计划开始 ${s.planStart} 早于当前窗口起点），平切处不是实际起点`)
  }
  if (stageVisualEndMs(s) > windowEndMs.value) {
    lines.push('右端为窗口截断（排期超出当前窗口右边界），平切处不是实际终点')
  }
  if (s.status === 'IN_PROGRESS' && s.actualStart) {
    if (parseDay(s.actualStart) < windowStartMs.value) {
      lines.push(
        `青色段：实际开始早于当前窗口起点（${mdDash(windowStartMs.value)}），窗口内已整段标注（仅作时间参考）`
      )
    } else {
      lines.push('青色段：记录的实际开始 → 今天（仅作时间标记，不改变计划进度）')
    }
  }
  if (isOverdueStage(s)) lines.push('注意：已超计划结束日，浅橙尾段为延期部分')
  return lines.join('\n')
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
const summaryBarTip = (p: ExecBoardProject, bar?: SummaryBar | null) => {
  const lines = [
    `${p.name} · 项目总进度 ${summaryPct(p)}%`,
    `计划：${p.planStart || '—'} ~ ${p.planEnd || '—'}`
  ]
  if (bar?.clippedLeft) {
    lines.push('左端为窗口截断（排期早于当前窗口起点），平切处不是实际起点')
  }
  if (bar?.clippedRight) {
    lines.push('右端为窗口截断（排期超出当前窗口右边界），平切处不是实际终点')
  }
  if (p.overdueDays > 0 && p.planEnd) {
    lines.push(`已超计划结束日 ${p.overdueDays} 天，浅橙段为「计划结束 → 今天」的延期区间（与左侧红色结束日同口径）`)
  }
  return lines.join('\n')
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
      <div class="gantt-filters">
        <el-select
          v-model="ownerFilter"
          clearable
          filterable
          size="small"
          placeholder="阶段负责人"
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
      </div>
      <el-button size="small" class="gantt-collapse-btn" @click="toggleAllExpand">
        {{ allCollapsed ? '全部展开' : '全部折叠' }}
      </el-button>
    </div>

    <div class="gantt-window-bar">
      <div class="window-pager">
        <div class="pager-group">
          <button type="button" class="pager-btn" title="查看更早时间" @click="shiftWindow(-1)">
            <ChevronLeft :size="14" />
          </button>
          <span class="range-text" :class="{ 'is-wide-range': zoom === 'month' || zoom === 'year' }">
            {{ windowRangeText }}
          </span>
          <button type="button" class="pager-btn" title="查看更晚时间" @click="shiftWindow(1)">
            <ChevronRight :size="14" />
          </button>
        </div>
        <el-button size="small" type="primary" :plain="!todayFlash" @click="locateToday">
          定位今天
        </el-button>
      </div>
      <div class="window-bar-right">
        <div class="gantt-legend">
          <span class="legend-item" title="中蓝填充：计划已推进的时间（按日历计算）">
            <i class="dot is-solid"></i>计划进度
          </span>
          <span class="legend-item" title="浅蓝底：今天之后到计划结束的时间区间">
            <i class="dot is-rest"></i>计划剩余
          </span>
          <span
            class="legend-item"
            title="青绿段：记录的实际开始 → 今天（仅作时间标记；深蓝竖线与左侧蓝字为实际开始日）"
          >
            <i class="dot is-actual-span"></i>实际开始至今
          </span>
          <span class="legend-item" title="浅橙尾段：计划结束早于今天的进行中阶段超期部分">
            <i class="dot is-over"></i>已延期
          </span>
          <span class="legend-item" title="虚线框：尚未进入进行中的阶段">
            <i class="dot is-pending"></i>未开始
          </span>
        </div>
        <i class="legend-divider"></i>
        <el-radio-group :model-value="zoom" size="small" @change="changeZoom">
          <el-radio-button value="day">日</el-radio-button>
          <el-radio-button value="week">周</el-radio-button>
          <el-radio-button value="month">月</el-radio-button>
          <el-radio-button value="year">年</el-radio-button>
        </el-radio-group>
      </div>
    </div>

    <div class="gantt-frame">
      <div ref="leftScrollRef" class="gantt-left-pane" @scroll="onLeftScroll">
        <div class="gantt-left-head">
          <span class="col-name">项目 / 阶段（状态）</span>
          <span class="col-owner">负责人</span>
          <span class="col-hours">工时(h)</span>
          <span class="col-date" title="阶段计划开始；下方蓝字为实际开始（与计划不同才显示）">开始</span>
          <span class="col-date">结束</span>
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
            </div>
          </template>
        </template>
      </div>

      <div ref="ganttScrollRef" class="gantt-timeline-body" @scroll="onTimelineScroll">
        <div class="gantt-timeline-canvas">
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

          <div class="gantt-timeline-rows">
            <div
              v-if="todayRatio >= 0"
              class="gantt-today-line"
              :class="{ 'is-flash': todayFlash }"
              :style="{ left: `${todayRatio * 100}%` }"
            ></div>

            <div v-if="!stageTree.length" class="gantt-empty">
              当前时间窗口与筛选条件下暂无项目阶段排期，可调整项目范围筛选或点「定位今天」
            </div>

            <template v-for="row in stageTree" :key="row.project.id">
              <div
                class="gantt-row is-project"
                title="点击整行展开/收起阶段"
                @click="toggleExpand(row.project.id)"
              >
                <div class="gantt-lane" :style="gridBgStyle">
                  <div
                    v-if="row.summaryBar"
                    class="summary-bar-shell"
                    :class="{
                      'is-overdue': row.summaryBar.overdue,
                      'is-clipped-left': row.summaryBar.clippedLeft,
                      'is-clipped-right': row.summaryBar.clippedRight
                    }"
                    :style="{
                      left: row.summaryBar.left + '%',
                      width: row.summaryBar.width + '%',
                      background: row.summaryBar.bg
                    }"
                    :title="summaryBarTip(row.project, row.summaryBar)"
                    @click.stop="openProject(row.project.id)"
                  >
                    <span class="summary-pct-label">{{ summaryPct(row.project) }}%</span>
                  </div>
                </div>
              </div>

              <template v-if="isExpanded(row.project.id)">
                <div v-for="s in row.stages" :key="s.stageId" class="gantt-row is-stage">
                  <div class="gantt-lane" :style="gridBgStyle">
                    <div
                      v-if="stageBar(s)"
                      class="gantt-bar-shell"
                      :class="{
                        'shell-blue': !stageBar(s)?.bg,
                        'shell-pending': stageBar(s)?.pending,
                        'is-clipped-left': stageBar(s)?.clippedLeft,
                        'is-clipped-right': stageBar(s)?.clippedRight
                      }"
                      :style="{ left: stageBar(s)?.left, width: stageBar(s)?.width, background: stageBar(s)?.bg || undefined }"
                      :title="stageBarTip(s)"
                      @click="openProject(s.projectId)"
                    >
                      <i class="gantt-bar-fill" :style="{ width: `${stageBar(s)?.fillWidth ?? 0}%` }"></i>
                      <i
                        v-if="stageBar(s)?.actualSpanWidth"
                        class="gantt-actual-span"
                        :style="{
                          left: stageBar(s)?.actualSpanLeft,
                          width: stageBar(s)?.actualSpanWidth
                        }"
                      ></i>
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
    </div>
    <p class="gantt-foot-tip">
      进度按计划日历计算（已过天数 ÷ 计划工期），与项目详情页同口径；青绿段与深蓝竖线仅标示记录的实际开始时间，不改变进度数值；条形平切边缘表示排期超出当前时间窗口，非实际起止日。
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
  justify-content: space-between;
  gap: 8px 12px;
  margin-bottom: 8px;
}

.gantt-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.gantt-filters :deep(.el-button + .el-button) { margin-left: 0; }

.gantt-owner-select { width: 132px; }
.gantt-status-select { width: 140px; }
.gantt-sort-select { width: 124px; }
.gantt-search { width: 176px; }

.gantt-window-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 16px;
  margin-bottom: 8px;
  padding: 6px 10px;
  border: 1px solid #eef2f7;
  border-radius: 6px;
  background: #f8fafc;
}

.window-pager {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.pager-group {
  display: inline-flex;
  align-items: center;
  height: 24px;
  overflow: hidden;
  border: 1px solid #dcdfe6;
  border-radius: 6px;
  background: var(--pms-surface, #ffffff);
}

.pager-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 100%;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--pms-text-2, #475569);
  cursor: pointer;
}

.pager-btn:hover { background: #eff6ff; color: #2563eb; }

.range-text {
  min-width: 112px;
  padding: 0 8px;
  border-left: 1px solid #f1f5f9;
  border-right: 1px solid #f1f5f9;
  text-align: center;
  font-size: 12px;
  font-weight: 600;
  color: var(--pms-text, #1e293b);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.range-text.is-wide-range { min-width: 164px; }

.window-bar-right {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}

.gantt-legend {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 12px;
  font-size: 11.5px;
  color: var(--pms-text-2, #64748b);
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  white-space: nowrap;
}

.legend-divider {
  width: 1px;
  height: 14px;
  background: #e2e8f0;
}

.dot {
  display: inline-block;
  flex: none;
  width: 9px;
  height: 9px;
  box-sizing: border-box;
  border-radius: 2px;
}

.dot.is-solid { background: #93c5fd; }
.dot.is-rest { background: #eaf4ff; border: 1px solid #bfdbfe; }
.dot.is-actual-span { background: #2dd4bf; }
.dot.is-over { background: #fed7aa; border: 1px solid #fdba74; }
.dot.is-pending { border: 1px dashed #94a3b8; background: #f8fafc; }

.gantt-frame {
  display: flex;
  align-items: stretch;
  max-height: 480px;
  overflow: hidden;
  border: 1px solid var(--pms-line-soft, #e2e8f0);
  border-radius: 8px;
  background: var(--pms-surface, #ffffff);
}

.gantt-left-pane {
  flex: 0 0 496px;
  width: 496px;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: auto;
  scrollbar-width: none;
  border-right: 1px solid var(--pms-line-soft, #e2e8f0);
  background: var(--pms-surface, #ffffff);
}

.gantt-left-pane::-webkit-scrollbar { display: none; width: 0; height: 0; }

/* 横向与纵向滚动都收敛在右侧日期时间轴区域 */
.gantt-timeline-body {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow: auto;
  background: var(--pms-surface, #ffffff);
}

.gantt-timeline-canvas {
  position: relative;
  width: 100%;
  min-width: 624px;
}

.gantt-left-head {
  position: sticky;
  top: 0;
  z-index: 7;
  display: grid;
  box-sizing: border-box;
  grid-template-columns: minmax(0, 1fr) 52px 56px 44px 48px;
  gap: 4px;
  align-items: center;
  width: 100%;
  height: 34px;
  padding: 0 10px 0 12px;
  border-bottom: 1px solid var(--pms-line-soft, #e2e8f0);
  background: var(--pms-bg-soft, #f8fafc);
  font-size: 11.5px;
  font-weight: 600;
  color: var(--pms-text-2, #475569);
}

.gantt-left-head span:not(.col-name) { text-align: center; }

.gantt-timeline-head {
  position: sticky;
  top: 0;
  z-index: 6;
  box-sizing: border-box;
  width: 100%;
  min-width: 624px;
  height: 34px;
  border-bottom: 1px solid var(--pms-line-soft, #e2e8f0);
  background-color: var(--pms-bg-soft, #f8fafc);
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

.gantt-timeline-rows { position: relative; }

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
  box-sizing: border-box;
  flex: none;
  border-bottom: 1px solid rgba(226, 232, 240, 0.55);
}

.gantt-left-cell {
  position: relative;
  display: grid;
  flex: 1;
  min-width: 0;
  box-sizing: border-box;
  grid-template-columns: minmax(0, 1fr) 52px 56px 44px 48px;
  gap: 4px;
  align-items: center;
  padding: 0 10px 0 12px;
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
  min-width: 4px;
  height: 20px;
  border: 1px solid #bfdbfe;
  border-radius: 10px;
  cursor: pointer;
}

.summary-bar-shell.is-overdue { border-color: #fdba74; }
.summary-bar-shell.is-overdue .summary-pct-label { color: #ea580c; }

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

/* 超出可视窗口的一侧做平切而非圆头，表示排期仍在窗口外延续，而非在该日真正开始/结束 */
.summary-bar-shell.is-clipped-left,
.gantt-bar-shell.is-clipped-left {
  border-top-left-radius: 0;
  border-bottom-left-radius: 0;
  border-left: 0;
}

.summary-bar-shell.is-clipped-right,
.gantt-bar-shell.is-clipped-right {
  border-top-right-radius: 0;
  border-bottom-right-radius: 0;
  border-right: 0;
}

.summary-bar-shell.is-clipped-right .summary-pct-label {
  right: 6px;
  left: auto;
}

.gantt-bar-fill {
  display: block;
  height: 100%;
  flex: none;
  background: #93c5fd;
}

.gantt-actual-span {
  position: absolute;
  top: 0;
  bottom: 0;
  background: #2dd4bf;
  pointer-events: none;
}

.bar-pct {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 10px;
  font-weight: 600;
  z-index: 3;
  color: #1e40af;
  text-shadow: 0 0 2px rgba(255, 255, 255, 0.95), 0 0 4px rgba(255, 255, 255, 0.85);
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
</style>
