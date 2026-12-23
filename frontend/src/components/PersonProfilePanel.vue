<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { personProfile } from '@/api'
import ChartBox from '@/components/ChartBox.vue'
import { HEALTH_STATUS, PROJECT_STATUS, dictOf } from '@/utils/dict'

interface PersonUser {
  id: number
  username: string
  realName: string
  deptId: number
  deptName: string
  postName: string
  employeeNo: string
  status: string
  managerName: string
}

interface PersonProject {
  projectId: number
  projectName: string
  projectCode: string
  role: string[]
  roleText: string
  allocation: number
  joinDate: string
  leaveDate: string
  status: string
  health: string
  progress: number
  isPm: boolean
  /** 已移出项目（履历行）：仅在「含已退出」开启时返回 */
  isHistory?: boolean
  hours: number
  ratio: number
}

interface PersonIssue {
  id: number
  issueNo: string
  title: string
  projectId: number
  projectName: string
  severity: string
  priority: string
  status: string
  foundDate: string
  closeDate: string
  resolvedAt: string
  hours: number
}

interface PersonIssueBlock {
  owned: number
  open: number
  closed: number
  resolved: number
  resolvedInRange: number
  hours: number
  resolvedHours: number
  items: PersonIssue[]
  resolvedItems: PersonIssue[]
}

interface PersonWorklog {
  id: number | string
  logDate: string
  logType: string
  content: string
  totalHours: number
  status: string
  projectNames: string[]
}

interface PersonWorklogBlock {
  total: number
  items: PersonWorklog[]
  effectiveOnly: boolean
}

interface PersonProfile {
  user: PersonUser
  range: { dateFrom: string; dateTo: string; days: number; workdays: number }
  summary: {
    projectCount: number
    inProgressProjects: number
    bugOwned: number
    bugOpen: number
    bugClosed: number
    bugResolved: number
    bugResolvedInRange: number
    prodOwned: number
    prodOpen: number
    prodClosed: number
    prodResolved: number
    prodResolvedInRange: number
    hours: number
    issueHours: number
    fillRate: number
    onTimeRate: number
  }
  projects: PersonProject[]
  bugs: PersonIssueBlock
  prodIssues: PersonIssueBlock
  logQuality: {
    requiredDays: number
    submittedDays: number
    confirmedDays: number
    fillRate: number
    onTimeRate: number
    confirmedRatio: number
  }
  worklogs?: PersonWorklogBlock | null
  trend: {
    month: string
    bugNew: number
    prodNew: number
    bugResolved: number
    prodResolved: number
    bugOpenEnd: number
    prodOpenEnd: number
  }[]
  trendRange: { dateFrom: string; dateTo: string; months: number }
}

type IssueSection = { key: string; label: string; block: PersonIssueBlock }
type RecentIssue = PersonIssue & { type: 'BUG' | 'PROD' }

const props = withDefaults(
  defineProps<{
    userId: string
    dateFrom: string
    dateTo: string
    /** 抽屉摘要模式：只保留指标卡与最近问题 */
    compact?: boolean
    /** 外部刷新令牌：变化时重新拉取，但保留图表口径选择 */
    refreshToken?: number
  }>(),
  { compact: false, refreshToken: 0 }
)

const router = useRouter()

const emit = defineEmits<{ loaded: [name: string] }>()

const loading = ref(false)
const data = ref<PersonProfile | null>(null)
const trendScope = ref<'ALL' | 'BUG' | 'PROD'>('ALL')
const trendMonths = ref(6)
/** 项目块是否带上已移出的参与履历（工时仍只算所选区间） */
const includeHistory = ref(false)
let requestSeq = 0

const ISSUE_STATUS_META: Record<
  string,
  { label: string; type: 'primary' | 'success' | 'warning' | 'info' | 'danger' }
> = {
  OPEN: { label: '待处理', type: 'primary' },
  CLOSED: { label: '已关闭', type: 'info' }
}
const SEVERITY_META: Record<
  string,
  { label: string; type: 'primary' | 'success' | 'warning' | 'info' | 'danger' }
> = {
  LOW: { label: '低', type: 'info' },
  MEDIUM: { label: '中', type: 'primary' },
  HIGH: { label: '高', type: 'warning' },
  URGENT: { label: '紧急', type: 'danger' }
}

const issueStatusMeta = (status: string) =>
  ISSUE_STATUS_META[status] || { label: status || '-', type: 'info' as const }
const severityMeta = (severity: string) =>
  SEVERITY_META[severity] || { label: severity || '-', type: 'info' as const }

const WORKLOG_STATUS_META: Record<string, { label: string; tone: string }> = {
  DRAFT: { label: '草稿', tone: 'is-draft' },
  SUBMITTED: { label: '已提交', tone: 'is-submitted' },
  PENDING_APPROVE: { label: '补填待审批', tone: 'is-pending' },
  CONFIRMED: { label: '已生效', tone: 'is-confirmed' },
  REJECTED: { label: '已驳回', tone: 'is-rejected' }
}
const worklogStatusMeta = (status: string) =>
  WORKLOG_STATUS_META[String(status || 'DRAFT').toUpperCase()] || {
    label: status || '-',
    tone: 'is-draft'
  }

const WORKLOG_TYPE_LABELS: Record<string, string> = {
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
const logProjectText = (item: PersonWorklog) => {
  const names = item.projectNames || []
  if (names.length) return names.join('、')
  const type = String(item.logType || 'PROJECT').toUpperCase()
  return type === 'PROJECT' ? '非项目' : WORKLOG_TYPE_LABELS[type] || type
}

const num = (value: unknown, digits = 0) => {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) return '0'
  return digits > 0 ? parsed.toFixed(digits) : String(Math.round(parsed))
}

const shortDate = (value: string) => {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value || ''))
  if (!match) return ''
  const [, year, month, day] = match
  return year === String(new Date().getFullYear())
    ? `${month}-${day}`
    : `${year}-${month}-${day}`
}
const fullDate = (value: string) => {
  const match = /^(\d{4}-\d{2}-\d{2})/.exec(String(value || ''))
  return match ? match[1] : ''
}

/** 项目已结束状态：成员仍在组里时，参与时间不能显示“至今”。 */
const TERMINAL_PROJECT_STATUSES = new Set([
  'COMPLETED',
  'ACCEPTED',
  'CLOSED',
  'TERMINATED',
  'REJECTED'
])

/** 项目行时间：仅展示本人参与周期；已退出用退出日，已结束项目用“已结束”。 */
const projectPeriodText = (project: PersonProject) => {
  const join = shortDate(project.joinDate)
  const joinText = join || '—'
  if (project.isHistory) {
    return `参与 ${joinText} ~ ${shortDate(project.leaveDate) || '已退出'}`
  }
  if (TERMINAL_PROJECT_STATUSES.has(String(project.status || ''))) {
    return `参与 ${joinText} ~ 已结束`
  }
  return `参与 ${joinText} ~ 至今`
}
const projectPeriodTitle = (project: PersonProject) => {
  const join = fullDate(project.joinDate) || '—'
  if (project.isHistory) {
    return `参与周期：${join} ~ ${fullDate(project.leaveDate) || '已退出'}`
  }
  if (TERMINAL_PROJECT_STATUSES.has(String(project.status || ''))) {
    return `参与周期：${join} ~ 项目已结束`
  }
  return `参与周期：${join} ~ 至今`
}

/** 问题行时间：展示发现到解决/关闭的区间，未关闭显示起始日。 */
const issuePeriodText = (issue: PersonIssue) => {
  const found = shortDate(issue.foundDate)
  const end = shortDate(issue.resolvedAt || issue.closeDate || '')
  if (found && end) return `${found} ~ ${end}`
  if (found) return issue.status === 'CLOSED' ? found : `${found} 起`
  if (end) return end
  return '—'
}
const issuePeriodTitle = (issue: PersonIssue) => {
  const found = fullDate(issue.foundDate)
  const resolved = fullDate(issue.resolvedAt)
  const closed = fullDate(issue.closeDate)
  const parts: string[] = []
  if (found) parts.push(`发现 ${found}`)
  if (resolved) parts.push(`解决 ${resolved}`)
  else if (closed) parts.push(`关闭 ${closed}`)
  if (!resolved && !closed) parts.push(issue.status === 'CLOSED' ? '已关闭' : '未关闭')
  return parts.join(' · ') || '暂无时间记录'
}

const load = async () => {
  if (!props.userId) return
  const current = ++requestSeq
  loading.value = true
  try {
    const result = (await personProfile(props.userId, {
      dateFrom: props.dateFrom,
      dateTo: props.dateTo,
      trendMonths: trendMonths.value,
      includeHistory: includeHistory.value ? 1 : undefined
    })) as unknown as PersonProfile
    if (current === requestSeq) {
      data.value = result
      emit('loaded', result.user.realName || result.user.username)
    }
  } catch {
    if (current === requestSeq) data.value = null
  } finally {
    if (current === requestSeq) loading.value = false
  }
}

watch(
  () => [props.userId, props.dateFrom, props.dateTo] as const,
  () => {
    if (props.userId) load()
  },
  { immediate: true }
)

watch(
  () => props.refreshToken,
  () => {
    if (props.userId) load()
  }
)

watch(includeHistory, () => {
  if (props.userId) load()
})

const onTrendMonthsChange = () => {
  if (props.userId) load()
}

const metrics = computed(() => {
  const current = data.value
  if (!current) return []
  const summary = current.summary
  const items = [
    {
      key: 'project',
      label: '参与项目',
      value: num(summary.projectCount),
      note: `进行中 ${summary.inProgressProjects}`
    },
    {
      key: 'bug',
      label: '负责 Bug',
      value: num(summary.bugOwned),
      note: `未闭 ${summary.bugOpen} · 解决 ${summary.bugResolved}`
    },
    {
      key: 'prod',
      label: '生产问题',
      value: num(summary.prodOwned),
      note: `未闭 ${summary.prodOpen} · 解决 ${summary.prodResolved}`
    },
    {
      key: 'hours',
      label: '已确认工时',
      value: `${num(summary.hours, 1)}h`,
      note: `问题投入 ${num(summary.issueHours, 1)}h`
    },
    {
      key: 'fill',
      label: '日志填写率',
      value: `${num(summary.fillRate, 1)}%`,
      note: `及时率 ${num(summary.onTimeRate, 1)}%`
    }
  ]
  if (!props.compact) return items
  const compactKeys = new Set(['project', 'bug', 'prod', 'hours'])
  return items.filter((item) => compactKeys.has(item.key))
})

const issueSections = computed(() => {
  const current = data.value
  if (!current) return [] as IssueSection[]
  return [
    { key: 'bug', label: 'Bug', block: current.bugs },
    { key: 'prod', label: '生产问题', block: current.prodIssues }
  ]
})

/** 项目块里已移出的履历数量（仅「含已退出」开启时有值） */
const historyProjectCount = computed(
  () => (data.value?.projects ?? []).filter((item) => item.isHistory).length
)

const projectCountText = computed(() => {
  const total = data.value?.projects.length ?? 0
  const history = historyProjectCount.value
  return history ? `${total} 个（含已退出 ${history}）` : `${total} 个`
})

const issueView = ref<Record<string, 'owned' | 'resolved'>>({
  bug: 'owned',
  prod: 'owned'
})

const issueRows = (section: IssueSection) =>
  issueView.value[section.key] === 'resolved'
    ? section.block.resolvedItems
    : section.block.items

const issueEmptyText = (section: IssueSection) =>
  issueView.value[section.key] === 'resolved'
    ? '该区间内没有由我解决的问题'
    : '该区间内没有负责的问题'

/** 画像列表只回最近 20 条；「查看全部」带人员条件跳到问题列表。 */
const openAllIssues = (section: IssueSection) => {
  const resolved = issueView.value[section.key] === 'resolved'
  router.push({
    path: section.key === 'prod' ? '/prod-issues' : '/bugs',
    query: {
      personId: props.userId,
      personName: data.value?.user.realName || '',
      personMode: resolved ? 'resolved' : 'owner'
    }
  })
}

/** 点击日志行：跳到工作日志页并直接打开该条详情（复用 worklogId 查询参数）。 */
const openWorklog = (item: PersonWorklog) => {
  router.push({ path: '/worklogs', query: { worklogId: String(item.id) } })
}

/** 「查看全部」：带当前人员跳到工作日志页，不限制日期（看该成员全部日志）。 */
const openAllWorklogs = () => {
  const user = data.value?.user
  router.push({
    path: '/worklogs',
    query: {
      userId: props.userId,
      userName: user?.realName || user?.username || ''
    }
  })
}

/** 抽屉摘要：把 Bug 与生产问题合并，按发现日期取最近 5 条。 */
const recentIssues = computed<RecentIssue[]>(() => {
  const current = data.value
  if (!current) return []
  return [
    ...current.bugs.items.map((item) => ({ ...item, type: 'BUG' as const })),
    ...current.prodIssues.items.map((item) => ({ ...item, type: 'PROD' as const }))
  ]
    .sort((a, b) =>
      String(b.foundDate || '').localeCompare(String(a.foundDate || ''))
    )
    .slice(0, 5)
})

/** 抽屉摘要：最近 5 条可见工作日志。 */
const recentWorklogs = computed<PersonWorklog[]>(() =>
  (data.value?.worklogs?.items ?? []).slice(0, 5)
)

type TrendRow = PersonProfile['trend'][number]

const trendSeries = computed(() => {
  const items = data.value?.trend ?? []
  const labels = items.map((item) => `${Number(item.month.slice(5))}月`)
  const pick = (item: TrendRow, bug: number, prod: number) =>
    trendScope.value === 'BUG'
      ? bug
      : trendScope.value === 'PROD'
        ? prod
        : bug + prod
  return {
    items,
    labels,
    created: items.map((item) => pick(item, item.bugNew, item.prodNew)),
    resolved: items.map((item) =>
      pick(item, item.bugResolved, item.prodResolved)
    ),
    openEnd: items.map((item) =>
      pick(item, item.bugOpenEnd, item.prodOpenEnd)
    )
  }
})

const trendHasData = computed(() => {
  const { created, resolved, openEnd } = trendSeries.value
  return [...created, ...resolved, ...openEnd].some((value) => value > 0)
})

/** 工作趋势：柱＝新增 / 解决，线＝期末未完成。 */
const trendOption = computed(() => {
  const { items, labels, created, resolved, openEnd } = trendSeries.value
  return {
    grid: { left: 4, right: 8, top: 34, bottom: 2, containLabel: true },
    tooltip: {
      trigger: 'axis',
      confine: true,
      axisPointer: {
        type: 'shadow',
        shadowStyle: { color: 'rgba(51,112,255,0.05)' }
      },
      formatter: (params: any) => {
        const list = Array.isArray(params) ? params : [params]
        const index = list[0]?.dataIndex ?? 0
        const item = items[index]
        const rows = list.map(
          (entry: any) =>
            `${entry.marker}${entry.seriesName}　<b>${Number(entry.value || 0)} 个</b>`
        )
        const breakdown =
          trendScope.value === 'ALL' && item
            ? `Bug 新增 ${item.bugNew} · 解决 ${item.bugResolved} · 未完成 ${item.bugOpenEnd}<br/>` +
              `生产 新增 ${item.prodNew} · 解决 ${item.prodResolved} · 未完成 ${item.prodOpenEnd}`
            : ''
        return [labels[index], ...rows, breakdown].filter(Boolean).join('<br/>')
      }
    },
    legend: {
      top: 0,
      right: 0,
      itemWidth: 10,
      itemHeight: 10,
      itemGap: 12,
      textStyle: { fontSize: 11, color: '#64748b' }
    },
    xAxis: {
      type: 'category',
      data: labels,
      axisTick: { show: false },
      axisLine: { lineStyle: { color: '#e5eaf3' } },
      axisLabel: { fontSize: 10, color: '#7c8da6' }
    },
    yAxis: [
      {
        type: 'value',
        minInterval: 1,
        axisLabel: { fontSize: 10, color: '#7c8da6' },
        splitLine: { lineStyle: { color: '#eef2f8' } }
      },
      {
        type: 'value',
        minInterval: 1,
        axisLabel: { fontSize: 10, color: '#7c8da6' },
        splitLine: { show: false }
      }
    ],
    series: [
      {
        name: '新增',
        type: 'bar',
        barWidth: '24%',
        data: created,
        itemStyle: {
          borderRadius: [4, 4, 0, 0],
          color: {
            type: 'linear',
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: '#6f96ff' },
              { offset: 1, color: '#c8d8ff' }
            ]
          }
        },
        emphasis: { itemStyle: { color: '#356df3' } }
      },
      {
        name: '解决',
        type: 'bar',
        barWidth: '24%',
        data: resolved,
        itemStyle: {
          borderRadius: [4, 4, 0, 0],
          color: {
            type: 'linear',
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: '#57c99b' },
              { offset: 1, color: '#c9f0df' }
            ]
          }
        },
        emphasis: { itemStyle: { color: '#2bb673' } }
      },
      {
        name: '未完成',
        type: 'line',
        yAxisIndex: 1,
        smooth: true,
        symbol: 'circle',
        symbolSize: 6,
        data: openEnd,
        lineStyle: { width: 2, color: '#f59e0b' },
        itemStyle: {
          color: '#f59e0b',
          borderColor: '#fff',
          borderWidth: 1.5
        }
      }
    ]
  }
})

type ProjectChartRow = { name: string; hours: number; ratio: number }

/** 项目投入：按工时取 Top 5，剩余合并为「其他」。 */
const projectChartRows = computed<ProjectChartRow[]>(() => {
  const source = (data.value?.projects ?? [])
    .filter((project) => Number(project.hours) > 0)
    .sort((a, b) => Number(b.hours) - Number(a.hours))
  const rows = source.slice(0, 5).map((project) => ({
    name: project.projectName,
    hours: Number(project.hours),
    ratio: Number(project.ratio)
  }))
  const rest = source.slice(5)
  if (rest.length) {
    rows.push({
      name: '其他',
      hours: rest.reduce((sum, project) => sum + Number(project.hours), 0),
      ratio: rest.reduce((sum, project) => sum + Number(project.ratio), 0)
    })
  }
  return rows
})

const projectOption = computed(() => {
  const rows = projectChartRows.value
  const max = Math.max(...rows.map((row) => row.hours), 1)
  return {
    grid: { left: 0, right: 44, top: 6, bottom: 0, containLabel: true },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      confine: true,
      formatter: (params: any) => {
        const list = Array.isArray(params) ? params : [params]
        const row = rows[list[0]?.dataIndex ?? 0]
        if (!row) return ''
        return `${row.name}<br/>已确认工时 <b>${row.hours.toFixed(1)}h</b> · 占比 ${row.ratio}%`
      }
    },
    xAxis: { type: 'value', show: false, max: max * 1.18 },
    yAxis: {
      type: 'category',
      inverse: true,
      data: rows.map((row) => row.name),
      axisTick: { show: false },
      axisLine: { show: false },
      axisLabel: {
        fontSize: 11,
        color: '#5b6b80',
        width: 96,
        overflow: 'truncate'
      }
    },
    series: [
      {
        type: 'bar',
        data: rows.map((row) => row.hours),
        barWidth: 14,
        itemStyle: {
          borderRadius: [0, 7, 7, 0],
          color: {
            type: 'linear',
            x: 0,
            y: 0,
            x2: 1,
            y2: 0,
            colorStops: [
              { offset: 0, color: '#a8c1ff' },
              { offset: 1, color: '#356df3' }
            ]
          }
        },
        label: {
          show: true,
          position: 'right',
          formatter: (params: any) =>
            `${Number(params.value || 0).toFixed(1)}h`,
          fontSize: 10,
          color: '#7c8da6'
        }
      }
    ]
  }
})
</script>

<template>
  <div
    v-loading="loading"
    class="profile-panel"
    :class="{ 'is-compact': compact }"
  >
    <template v-if="data">
      <div class="pd-head">
        <div>
          <h3>{{ data.user.realName || data.user.username }}</h3>
          <p class="pd-meta">
            {{ data.user.deptName || '未分配部门' }}
            <template v-if="data.user.postName"> · {{ data.user.postName }}</template>
            <template v-if="data.user.managerName">
              · 直属上级 {{ data.user.managerName }}
            </template>
          </p>
        </div>
        <div class="pd-tags">
          <el-tag type="primary" size="small">
            {{ data.user.status === 'ENABLED' ? '在职' : '停用' }}
          </el-tag>
        </div>
      </div>

      <p class="profile-range">
        {{ data.range.dateFrom }} ~ {{ data.range.dateTo }} · 工作日
        {{ data.range.workdays }} 天 · 已确认日志
        {{ data.logQuality.confirmedDays }}/{{ data.logQuality.submittedDays }} 天
      </p>

      <div class="pd-metrics">
        <div
          v-for="item in metrics"
          :key="item.key"
          class="pd-metric"
          :class="`metric-${item.key}`"
        >
          <span>{{ item.label }}</span>
          <b>{{ item.value }}</b>
          <small>{{ item.note }}</small>
        </div>
      </div>

      <template v-if="compact">
        <section class="pd-section">
          <h4>
            最近问题
            <span class="card-note">负责的 Bug / 生产问题</span>
          </h4>
          <el-table
            v-if="recentIssues.length"
            :data="recentIssues"
            size="small"
            max-height="230"
          >
            <el-table-column label="类型" width="66">
              <template #default="{ row }">
                <el-tag
                  :type="row.type === 'BUG' ? 'warning' : 'danger'"
                  size="small"
                  effect="plain"
                >
                  {{ row.type === 'BUG' ? 'Bug' : '生产' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="问题" min-width="170" show-overflow-tooltip>
              <template #default="{ row }">{{ row.title }}</template>
            </el-table-column>
            <el-table-column prop="issueNo" label="编号" width="112" />
            <el-table-column label="状态" width="82">
              <template #default="{ row }">
                <el-tag :type="issueStatusMeta(row.status).type" size="small">
                  {{ issueStatusMeta(row.status).label }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="投入" width="64" align="right">
              <template #default="{ row }">{{ num(row.hours, 1) }}h</template>
            </el-table-column>
          </el-table>
          <el-empty v-else description="区间内没有负责的问题" :image-size="50" />
        </section>

        <section v-if="data.worklogs" class="pd-section">
          <h4>
            最近日志
            <span class="card-note">
              区间内共 {{ data.worklogs.total }} 条{{
                data.worklogs.effectiveOnly ? ' · 仅展示已生效' : ''
              }}
            </span>
          </h4>
          <el-table
            v-if="recentWorklogs.length"
            :data="recentWorklogs"
            size="small"
            max-height="230"
          >
            <el-table-column label="日期" width="78">
              <template #default="{ row }">{{ shortDate(row.logDate) }}</template>
            </el-table-column>
            <el-table-column label="项目 / 类型" min-width="96" show-overflow-tooltip>
              <template #default="{ row }">{{ logProjectText(row as PersonWorklog) }}</template>
            </el-table-column>
            <el-table-column label="工作内容" min-width="150" show-overflow-tooltip>
              <template #default="{ row }">{{ row.content || '—' }}</template>
            </el-table-column>
            <el-table-column label="工时" width="60" align="right">
              <template #default="{ row }">{{ num(row.totalHours, 1) }}h</template>
            </el-table-column>
            <el-table-column label="状态" width="92">
              <template #default="{ row }">
                <span class="log-badge" :class="worklogStatusMeta(row.status).tone">
                  <i aria-hidden="true"></i>{{ worklogStatusMeta(row.status).label }}
                </span>
              </template>
            </el-table-column>
          </el-table>
          <el-empty v-else description="区间内没有可见的工作日志" :image-size="50" />
        </section>

        <p class="profile-note">
          完整项目、问题与日志明细请在独立画像页查看。
        </p>
      </template>

      <template v-else>
        <div class="profile-charts">
          <section class="chart-card">
            <header class="chart-head">
              <div>
                <h4>工作趋势</h4>
                <p>按自然月 · 新增 / 解决 / 期末未完成</p>
              </div>
              <div class="chart-controls">
                <el-radio-group
                  v-model="trendScope"
                  size="small"
                  class="chart-scope"
                >
                  <el-radio-button value="ALL">全部</el-radio-button>
                  <el-radio-button value="BUG">Bug</el-radio-button>
                  <el-radio-button value="PROD">生产</el-radio-button>
                </el-radio-group>
                <el-select
                  v-model="trendMonths"
                  size="small"
                  class="trend-months"
                  @change="onTrendMonthsChange"
                >
                  <el-option :value="6" label="近 6 个月" />
                  <el-option :value="12" label="近 12 个月" />
                </el-select>
              </div>
            </header>
            <div class="chart-body">
              <ChartBox v-if="trendHasData" :option="trendOption" height="220px" />
              <el-empty
                v-else
                description="当前口径暂无趋势数据"
                :image-size="50"
              />
            </div>
          </section>
          <section class="chart-card">
            <header class="chart-head">
              <div>
                <h4>项目投入分布</h4>
                <p>按已确认工时 · Top 5</p>
              </div>
            </header>
            <div class="chart-body">
              <ChartBox
                v-if="projectChartRows.length"
                :option="projectOption"
                height="220px"
              />
              <el-empty v-else description="区间内暂无已确认工时" :image-size="50" />
            </div>
          </section>
        </div>

        <div class="profile-split">
          <section class="profile-block block-project">
            <header class="block-head">
              <h4>项目投入</h4>
              <div class="block-tools">
                <span class="block-count">{{ projectCountText }}</span>
                <el-checkbox v-model="includeHistory" size="small" class="block-check">
                  含已退出
                </el-checkbox>
              </div>
            </header>
            <div v-if="data.projects.length" class="block-list">
              <div
                v-for="project in data.projects"
                :key="project.projectId"
                class="list-row"
                :class="{ 'is-history': project.isHistory }"
              >
                <div class="row-top">
                  <span class="row-title" :title="project.projectName">
                    {{ project.projectName }}
                  </span>
                  <span class="row-hours">{{ num(project.hours, 1) }}h</span>
                </div>
                <div class="row-bottom">
                  <span class="row-tags">
                    <el-tag v-if="project.isHistory" type="info" size="small" effect="plain">
                      已退出
                    </el-tag>
                    <el-tag :type="dictOf(PROJECT_STATUS, project.status).type" size="small">
                      {{ dictOf(PROJECT_STATUS, project.status).label }}
                    </el-tag>
                    <el-tag :type="dictOf(HEALTH_STATUS, project.health).type" size="small">
                      {{ dictOf(HEALTH_STATUS, project.health).label }}
                    </el-tag>
                  </span>
                  <span class="row-sub">
                    {{ project.roleText || '成员' }}
                    <template v-if="project.isPm"> · PM</template>
                  </span>
                  <span class="row-side">{{ num(project.ratio, 0) }}%</span>
                </div>
                <div class="row-period" :title="projectPeriodTitle(project)">
                  {{ projectPeriodText(project) }}
                </div>
              </div>
            </div>
            <el-empty v-else :description="includeHistory ? '暂无参与过的项目' : '区间内没有参与项目'" :image-size="46" />
          </section>

          <section
            v-for="section in issueSections"
            :key="section.key"
            class="profile-block"
            :class="`block-${section.key}`"
          >
            <header class="block-head">
              <h4>{{ section.label }}</h4>
              <div class="block-tools">
                <span class="block-count">
                  负责 {{ section.block.owned }} · 解决 {{ section.block.resolved }}
                </span>
                <el-button
                  link
                  type="primary"
                  size="small"
                  title="列表只显示最近 20 条，点此查看全部"
                  @click="openAllIssues(section)"
                >
                  查看全部
                </el-button>
              </div>
            </header>
            <el-radio-group
              v-model="issueView[section.key]"
              size="small"
              class="block-switch"
            >
              <el-radio-button value="owned">负责</el-radio-button>
              <el-radio-button value="resolved">解决</el-radio-button>
            </el-radio-group>
            <div v-if="issueRows(section).length" class="block-list">
              <div v-for="issue in issueRows(section)" :key="issue.id" class="list-row">
                <div class="row-top">
                  <span class="row-title" :title="issue.title">{{ issue.title }}</span>
                  <span class="row-hours">{{ num(issue.hours, 1) }}h</span>
                </div>
                <div class="row-bottom">
                  <span class="row-tags">
                    <el-tag
                      :type="severityMeta(issue.severity).type"
                      size="small"
                      effect="plain"
                    >
                      {{ severityMeta(issue.severity).label }}
                    </el-tag>
                    <el-tag :type="issueStatusMeta(issue.status).type" size="small">
                      {{ issueStatusMeta(issue.status).label }}
                    </el-tag>
                  </span>
                  <span class="row-sub">
                    {{ issue.issueNo }}
                    <template v-if="issue.projectName"> · {{ issue.projectName }}</template>
                  </span>
                  <span class="row-side" :title="issuePeriodTitle(issue)">
                    {{ issuePeriodText(issue) }}
                  </span>
                </div>
              </div>
            </div>
            <el-empty v-else :description="issueEmptyText(section)" :image-size="46" />
          </section>
        </div>

        <section v-if="data.worklogs" class="profile-block block-logs">
          <header class="block-head">
            <h4>
              工作日志
              <span class="card-note">
                共 {{ data.worklogs.total }} 条 ·
                {{
                  data.worklogs.effectiveOnly
                    ? '仅展示可见的已生效日志'
                    : '含草稿与驳回日志'
                }}
                <template v-if="data.worklogs.total > data.worklogs.items.length">
                  · 先显示最近 {{ data.worklogs.items.length }} 条
                </template>
              </span>
            </h4>
            <div class="block-tools">
              <el-button
                link
                type="primary"
                size="small"
                title="带当前人员跳到工作日志页查看全部日志"
                @click="openAllWorklogs"
              >
                查看全部
              </el-button>
            </div>
          </header>
          <div v-if="data.worklogs.items.length" class="log-list">
            <div class="log-row log-head">
              <span>日期</span>
              <span class="log-project">项目 / 类型</span>
              <span>工作内容</span>
              <span class="log-right">工时</span>
              <span>状态</span>
            </div>
            <div
              v-for="item in data.worklogs.items"
              :key="item.id"
              class="log-row is-clickable"
              role="button"
              tabindex="0"
              title="点击查看日志详情"
              @click="openWorklog(item)"
              @keyup.enter="openWorklog(item)"
            >
              <span class="log-date">{{ item.logDate }}</span>
              <span class="log-project" :title="logProjectText(item)">
                {{ logProjectText(item) }}
              </span>
              <span class="log-content" :title="item.content">{{ item.content || '—' }}</span>
              <span class="log-hours">{{ num(item.totalHours, 1) }}h</span>
              <span class="log-state">
                <span class="log-badge" :class="worklogStatusMeta(item.status).tone">
                  <i aria-hidden="true"></i>{{ worklogStatusMeta(item.status).label }}
                </span>
              </span>
            </div>
          </div>
          <el-empty v-else description="区间内没有可见的工作日志" :image-size="46" />
        </section>

        <p class="profile-note">
          提示：工时仅统计已确认日志；负责 / 未关闭为当前快照；解决按关闭时负责人归集
          （历史取关闭操作人），重开清除；趋势未完成按期末近似；填写率不含请假。
        </p>
      </template>
    </template>
    <el-empty
      v-else-if="!loading"
      description="暂无画像数据或无权查看"
      :image-size="60"
    />
  </div>
</template>

<style scoped>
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
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 10px;
  margin: 16px 0;
}

.profile-panel.is-compact .pd-metrics {
  grid-template-columns: repeat(2, minmax(0, 1fr));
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

.pd-metric small {
  font-size: 11px;
  color: var(--pms-text-3);
}

/* 指标卡淡色底：按语义区分，避免整页都是同一种灰白 */
.pd-metric.metric-project {
  background: #f4f8ff;
  border-color: #e2ebfb;
}

.pd-metric.metric-bug {
  background: #fffaf4;
  border-color: #f7ead9;
}

.pd-metric.metric-prod {
  background: #fff7f7;
  border-color: #f6e3e3;
}

.pd-metric.metric-hours {
  background: #f4fbf8;
  border-color: #dcefe6;
}

.pd-metric.metric-fill {
  background: #f8f7ff;
  border-color: #e8e4fa;
}

.pd-section {
  margin-top: 18px;
}

.pd-section h4 {
  margin: 0 0 10px;
  font-size: 13px;
  font-weight: 600;
}

.profile-range {
  margin: 10px 0 0;
  font-size: 12px;
  color: var(--pms-text-3);
}

.profile-issue-title {
  font-size: 12.5px;
  line-height: 1.45;
  color: var(--pms-text);
}

.profile-project-meta {
  margin-top: 2px;
  font-size: 11px;
  color: var(--pms-text-3);
}

/* ---------------- 概览图表 ---------------- */
.profile-charts {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 18px;
}

.chart-card {
  min-width: 0;
  padding: 13px 14px 4px;
  border: 1px solid #e8eef8;
  border-radius: 12px;
  background: linear-gradient(180deg, #fbfdff 0%, #ffffff 72%);
}

.chart-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 2px;
}

.chart-head h4 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
}

.chart-head p {
  margin: 3px 0 0;
  font-size: 11px;
  color: var(--pms-text-3);
}

.chart-controls {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 6px;
  margin-left: auto;
}

.chart-scope :deep(.el-radio-button__inner) {
  padding: 4px 7px;
  font-size: 11px;
}

.trend-months {
  width: 108px;
}

.chart-body {
  height: 220px;
}

.chart-body :deep(.el-empty) {
  height: 100%;
  padding: 0;
}

/* ---------------- 三栏：项目投入 / Bug / 生产问题 ---------------- */
.profile-split {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin-top: 18px;
}

.profile-block {
  display: flex;
  flex-direction: column;
  height: 410px;
  padding: 13px 14px 8px;
  border: 1px solid var(--pms-line);
  border-radius: 10px;
  background: #fbfcff;
}

.block-project {
  background: #f8fbff;
  border-color: #e6eefc;
}

.block-bug {
  background: #fffaf5;
  border-color: #f7ead9;
}

.block-prod {
  background: #fff8f8;
  border-color: #f6e1e1;
}

.block-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.block-head h4 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
}

.block-count {
  flex: none;
  font-size: 11px;
  color: var(--pms-text-3);
  white-space: nowrap;
}

.block-tools {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.block-tools :deep(.el-button.is-link) {
  height: auto;
  padding: 0;
  font-size: 11.5px;
}

.block-check {
  height: auto;
}

.block-check :deep(.el-checkbox__label) {
  padding-left: 4px;
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.block-check :deep(.el-checkbox__inner) {
  transform: scale(0.9);
}

/* 已退出的履历行整体弱化，避免和当前在组项目抢注意力 */
.list-row.is-history {
  opacity: 0.88;
}

.block-switch {
  margin: 9px 0 4px;
}

.block-switch :deep(.el-radio-button__inner) {
  padding: 4px 10px;
  font-size: 11.5px;
}

.block-list {
  flex: 1;
  overflow: auto;
  margin-top: 2px;
  padding-right: 2px;
}

.list-row {
  padding: 5px 0;
  border-bottom: 1px dashed var(--pms-line);
}

.list-row:last-child {
  border-bottom: 0;
}

.row-top {
  display: flex;
  align-items: center;
  gap: 5px;
}

.row-title {
  flex: 0 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--pms-text);
}

.row-tags {
  display: flex;
  align-items: center;
  gap: 3px;
  flex: none;
}

.row-hours {
  margin-left: auto;
  flex: none;
  padding-left: 4px;
  font-size: 12px;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.row-bottom {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 3px;
  min-width: 0;
}

.row-sub {
  flex: 0 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 11px;
  color: var(--pms-text-3);
}

.row-side {
  flex: none;
  margin-left: auto;
  padding-left: 6px;
  font-size: 11px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.row-period {
  margin-top: 2px;
  font-size: 11px;
  line-height: 1.45;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
  word-break: break-word;
}

.profile-block :deep(.el-tag) {
  flex: none;
  height: 19px;
  padding: 0 5px;
  font-size: 11px;
  line-height: 17px;
}

.profile-block :deep(.el-empty) {
  flex: 1;
  padding: 0;
}

/* ---------------- 通栏：工作日志（三栏下方，避免挤压三张卡片） ---------------- */
.block-logs {
  height: auto;
  max-height: none;
  margin-top: 12px;
  padding-bottom: 10px;
}

.block-logs :deep(.el-empty) {
  padding: 10px 0;
}

.log-list {
  margin-top: 8px;
  max-height: 356px;
  overflow-y: auto;
}

.log-row {
  display: grid;
  grid-template-columns: 88px minmax(96px, 180px) minmax(0, 1fr) 58px 96px;
  align-items: center;
  gap: 10px;
  padding: 7px 8px;
  border-bottom: 1px dashed var(--pms-line);
  font-size: 12.5px;
  color: var(--pms-text-2);
}

.log-row:last-child {
  border-bottom: 0;
}

.log-head {
  position: sticky;
  top: 0;
  z-index: 1;
  padding-top: 0;
  padding-bottom: 6px;
  background: #fbfcff;
  font-size: 11px;
  color: var(--pms-text-3);
}

.log-row.is-clickable {
  cursor: pointer;
  border-radius: 6px;
  transition: background-color 0.16s ease;
}

.log-row.is-clickable:hover {
  background: #eef4ff;
}

.log-row.is-clickable:focus-visible {
  outline: 2px solid var(--el-color-primary-light-5);
  outline-offset: -2px;
}

.log-date {
  white-space: nowrap;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.log-project {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 500;
  color: var(--pms-text);
}

.log-content {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.log-right,
.log-hours {
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.log-hours {
  font-weight: 500;
  color: var(--pms-text);
  white-space: nowrap;
}

.log-state {
  display: flex;
  align-items: center;
}

.log-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 20px;
  padding: 0 8px;
  border: 1px solid transparent;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}

.log-badge i {
  flex: none;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: currentColor;
  opacity: 0.85;
}

.log-badge.is-draft {
  border-color: #e4e9f1;
  background: #f3f5f9;
  color: #5b6b80;
}

.log-badge.is-submitted {
  border-color: var(--pms-warn-line);
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.log-badge.is-pending {
  border-color: var(--pms-purple-line);
  background: var(--pms-purple-weak);
  color: var(--pms-purple-text);
}

.log-badge.is-confirmed {
  border-color: var(--pms-teal-line);
  background: var(--pms-ok-weak);
  color: var(--pms-ok);
}

.log-badge.is-rejected {
  border-color: var(--pms-danger-line);
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
}

/* 蓝底标签统一加深描边：在职 / 进行中 / 负责 等 */
:deep(.el-tag.el-tag--primary) {
  border-color: var(--pms-primary);
  color: var(--pms-primary-deep);
  background-color: #f2f6ff;
}

.profile-note {
  margin: 18px 0 0;
  padding-top: 12px;
  border-top: 1px dashed var(--pms-line);
  font-size: 11.5px;
  line-height: 1.7;
  color: var(--pms-text-3);
}

.card-note {
  margin-left: 8px;
  font-size: 11.5px;
  font-weight: 400;
  color: var(--pms-text-3);
}

.danger-text {
  color: var(--pms-danger);
  font-weight: 500;
}

@media (max-width: 900px) {
  .profile-charts,
  .profile-split {
    grid-template-columns: 1fr;
  }

  .profile-block {
    height: auto;
    min-height: 300px;
    max-height: 420px;
  }

  .profile-block.block-logs {
    height: auto;
    min-height: 0;
    max-height: none;
  }
}

@media (max-width: 768px) {
  .pd-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .log-row {
    grid-template-columns: 82px minmax(0, 1fr) 50px 88px;
    gap: 8px;
  }

  .log-head .log-project,
  .log-row .log-project {
    display: none;
  }
}
</style>
