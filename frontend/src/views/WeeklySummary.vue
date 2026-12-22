<script setup lang="ts">
/**
 * 周报统计：项目周报（项目维度）与个人周总结（人员维度）两个视图。
 *
 * - 页面入口权限 `weekly:summary:view`（部门领导只开通个人视图）；
 * - 项目视图需 `weekly:project:view`，按项目归属部门统计，未生成的项目也会列出；
 * - 个人视图按人员当前部门统计应报 / 已生成 / 已确认，支持催办；
 * - 管理层（`weekly:personal:read`）可查阅个人周总结正文，后端会写审计。
 */
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ClipboardList, RefreshCw, Search, Send, Users, FileText, CircleCheck, Timer, FileX, Percent } from 'lucide-vue-next'
import {
  personalWeeklySummary,
  remindPersonalWeeklies,
  reportDepts,
  weeklyOptions,
  weeklySummary,
  type PersonalSummaryData,
  type WeeklyOptions,
  type WeeklyParticipationRow,
  type WeeklySummaryData,
  type WeeklySummaryRow
} from '@/api'
import { mondayOf, toWeekStart, weekLabelOf } from '@/utils/weekly'
import { useUserStore } from '@/stores/user'

defineOptions({ name: 'WeeklySummaryPage' })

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

type TagTone = 'primary' | 'success' | 'warning' | 'danger' | 'info'

const router = useRouter()
const route = useRoute()
const userStore = useUserStore()

/** 非全公司范围的账号（如部门领导）默认只看自己部门，避免「全部部门」被误认为全公司。 */
const scopedDefaultDept = () =>
  userStore.profile?.allScope === false ? String(userStore.profile.deptId || '') : ''

const isScopedUser = computed(() => userStore.profile?.allScope === false)
const deptPlaceholder = computed(() =>
  isScopedUser.value ? '全部可见部门' : '全部部门'
)

const loading = ref(false)
const weekStart = ref(mondayOf())
const deptId = ref('')
const includeSub = ref(true)
const projectId = ref('')
const status = ref('')
const data = ref<WeeklySummaryData | null>(null)
const deptRows = ref<DeptRow[]>([])
const openDepts = ref<string[]>([])

/** 汇总视图：项目周报（项目维度）与个人周总结（人员维度）。 */
type SummaryMode = 'project' | 'personal'
/** 项目周报汇总只对持有 `weekly:project:view` 的账号开放（部门领导仅有个人视图）。 */
const canViewProjectSummary = computed(() => userStore.has('weekly:project:view'))
const mode = ref<SummaryMode>(canViewProjectSummary.value ? 'project' : 'personal')
const isPersonal = computed(() => mode.value === 'personal')
const personalData = ref<PersonalSummaryData | null>(null)
const personalKeyword = ref('')
/** 管理层可读他人个人周总结正文（详情页会写审计）。 */
const canReadPersonal = computed(() => userStore.has('weekly:personal:read'))
const reminding = ref(false)

const options = ref<WeeklyOptions>({
  weekStart: '',
  weekEnd: '',
  weekLabel: '',
  prevWeekStart: '',
  today: '',
  projects: [],
  autoEnabled: true,
  aiConfigured: false,
  canViewProjectWeekly: false
})

const STATUS_META: Record<
  WeeklySummaryRow['reportStatus'],
  { label: string; tone: TagTone }
> = {
  CONFIRMED: { label: '已确认', tone: 'success' },
  GENERATED: { label: '待确认', tone: 'warning' },
  MISSING: { label: '未生成', tone: 'danger' }
}

const statusMeta = (value: string) =>
  STATUS_META[value as WeeklySummaryRow['reportStatus']] || {
    label: value || '—',
    tone: 'info' as TagTone
  }
const statusLabel = (value: string) => statusMeta(value).label
const statusTone = (value: string): TagTone => statusMeta(value).tone

const EMPTY_STATS = {
  projectCount: 0,
  generatedCount: 0,
  confirmedCount: 0,
  pendingCount: 0,
  missingCount: 0,
  reportRate: 0,
  confirmRate: 0
}

const summary = computed(() => data.value?.summary || EMPTY_STATS)
const departments = computed(() => data.value?.departments || [])
const deptIds = computed(() => departments.value.map((dept) => String(dept.deptId)))
const allDeptsExpanded = computed(
  () =>
    deptIds.value.length > 0 &&
    deptIds.value.every((deptId) => openDepts.value.includes(deptId))
)
const toggleAllDepts = () => {
  openDepts.value = allDeptsExpanded.value ? [] : [...deptIds.value]
}
/** 部门视图补充：本部门成员参与、归属其他部门的项目（只读，不计入应报统计）。 */
const participation = computed<WeeklyParticipationRow[]>(
  () => data.value?.participation || []
)
/** 部门成员的日志与填写率在「人员看板」，这里只给入口。 */
const canViewPersonBoard = computed(() => userStore.has('report:person:view'))
const weekLabel = computed(() => data.value?.weekLabel || weekLabelOf(weekStart.value))

const summaryCards = computed(() => [
  {
    key: 'projectCount',
    icon: ClipboardList,
    label: status.value ? '筛选项目' : '应报项目',
    value: summary.value.projectCount,
    note: status.value
      ? `全部 ${data.value?.allProjectCount ?? summary.value.projectCount} 个项目（未按状态过滤）`
      : '已有周报 + 当周执行期项目',
    tone: 'primary'
  },
  {
    key: 'generated',
    icon: FileText,
    label: '已生成',
    value: summary.value.generatedCount,
    note: `覆盖率 ${summary.value.reportRate}%（已生成 / 应报）`,
    tone: 'generated'
  },
  {
    key: 'confirmed',
    icon: CircleCheck,
    label: '已确认',
    value: summary.value.confirmedCount,
    note: `确认率 ${summary.value.confirmRate}%（已确认 / 应报）`,
    tone: 'confirmed'
  },
  {
    key: 'pending',
    icon: Timer,
    label: '待确认',
    value: summary.value.pendingCount,
    note: '已生成、尚未确认',
    tone: 'pending'
  },
  {
    key: 'missing',
    icon: FileX,
    label: '未生成',
    value: summary.value.missingCount,
    note: '当周还没有生成周报',
    tone: 'missing'
  },
  {
    key: 'confirmRate',
    icon: Percent,
    label: '确认率',
    value: `${summary.value.confirmRate}%`,
    note: `已确认 ${summary.value.confirmedCount} 个 / 应报 ${summary.value.projectCount} 个`,
    tone: 'rate'
  }
])

const EMPTY_PERSONAL_STATS = {
  headcount: 0,
  generatedCount: 0,
  confirmedCount: 0,
  pendingCount: 0,
  missingCount: 0,
  reportRate: 0,
  confirmRate: 0
}

const personalSummary = computed(
  () => personalData.value?.summary || EMPTY_PERSONAL_STATS
)
const personalDepartments = computed(() => personalData.value?.departments || [])

/** 单表展示：把部门分组摊平成行，保留部门块顺序。 */
const personalRows = computed(() =>
  personalDepartments.value.flatMap((dept) =>
    dept.members.map((member) => ({
      ...member,
      deptName: dept.deptName,
      deptHeadcount: dept.headcount,
      deptGenerated: dept.generatedCount
    }))
  )
)

/** 第一列「部门」按连续同部门合并，其余列正常展示。 */
const personalSpan = ({ rowIndex, columnIndex }: any) => {
  if (columnIndex !== 0) return
  const rows = personalRows.value
  const current = rows[rowIndex]?.deptId
  if (!current) return
  if (rowIndex > 0 && rows[rowIndex - 1]?.deptId === current) return [0, 0]
  let span = 1
  while (
    rowIndex + span < rows.length &&
    rows[rowIndex + span]?.deptId === current
  ) {
    span += 1
  }
  return [span, 1]
}

const personalCards = computed(() => [
  {
    key: 'headcount',
    icon: Users,
    label: status.value ? '筛选人数' : '应报人数',
    value: personalSummary.value.headcount,
    note: status.value
      ? `全部 ${personalData.value?.allHeadcount ?? personalSummary.value.headcount} 人（未按状态过滤）`
      : '应报 = 在职员工（不含系统管理员）',
    tone: 'primary'
  },
  {
    key: 'generated',
    icon: FileText,
    label: '已生成',
    value: personalSummary.value.generatedCount,
    note: `提交率 ${personalSummary.value.reportRate}%（已生成 / 应报）`,
    tone: 'generated'
  },
  {
    key: 'confirmed',
    icon: CircleCheck,
    label: '已确认',
    value: personalSummary.value.confirmedCount,
    note: `确认率 ${personalSummary.value.confirmRate}%（已确认 / 应报）`,
    tone: 'confirmed'
  },
  {
    key: 'pending',
    icon: Timer,
    label: '待确认',
    value: personalSummary.value.pendingCount,
    note: '已生成、尚未确认',
    tone: 'pending'
  },
  {
    key: 'missing',
    icon: FileX,
    label: '未生成',
    value: personalSummary.value.missingCount,
    note: '本人还没有提交周总结',
    tone: 'missing'
  },
  {
    key: 'confirmRate',
    icon: Percent,
    label: '确认率',
    value: `${personalSummary.value.confirmRate}%`,
    note: `已确认 ${personalSummary.value.confirmedCount} 人 / 应报 ${personalSummary.value.headcount} 人`,
    tone: 'rate'
  }
])

const activeCards = computed(() =>
  isPersonal.value ? personalCards.value : summaryCards.value
)
const activeWeekLabel = computed(() =>
  isPersonal.value
    ? personalData.value?.weekLabel || weekLabelOf(weekStart.value)
    : weekLabel.value
)

const deptTree = computed<DeptNode[]>(() => {
  const nodes = new Map<string, DeptNode>()
  deptRows.value.forEach((item) => {
    nodes.set(String(item.id), {
      value: String(item.id),
      label: item.deptName
    })
  })
  const roots: DeptNode[] = []
  deptRows.value.forEach((item) => {
    const node = nodes.get(String(item.id))
    if (!node) return
    const parent = nodes.get(String(item.parentId || ''))
    if (parent && parent.value !== node.value) {
      parent.children = parent.children || []
      parent.children.push(node)
    } else {
      roots.push(node)
    }
  })
  return roots
})

const scopeLabel = computed(() => {
  if (!deptId.value) return '全部可见部门'
  const dept = deptRows.value.find((item) => String(item.id) === deptId.value)
  return `${dept?.deptName || '所选部门'}${includeSub.value ? '及下级' : ''}`
})

/** 空列表原因：本页按「项目归属部门」统计，部门名下无项目时容易被误认为筛选失效。 */
const emptyDescription = computed(() => {
  const noOwned = deptId.value && (data.value?.allProjectCount ?? 0) === 0
  if (noOwned && participation.value.length) {
    return `${scopeLabel.value}在所选周没有归属项目，下方列出其成员参与的其他部门项目（只读参考）`
  }
  if (status.value) return '当前状态筛选下没有项目'
  if (projectId.value) return '所选项目不在当前筛选范围内'
  if (noOwned) {
    return `${scopeLabel.value}在所选周没有归属项目；本页按项目归属部门统计，成员参与的其他部门项目也不计入`
  }
  return '当前筛选条件下没有项目'
})

/** 个人视图的空列表原因：区分「没人应报」和「有人但筛选掉了」。 */
const personalEmptyDescription = computed(() => {
  if (personalKeyword.value) return '没有匹配的人员'
  if (status.value) return '当前状态筛选下没有人员'
  if (deptId.value && (personalData.value?.allHeadcount ?? 0) === 0) {
    return `${scopeLabel.value}没有应报的在职员工`
  }
  return '当前筛选条件下没有应报人员'
})

const loadOptions = async () => {
  const [opts, depts] = await Promise.all([
    weeklyOptions().catch(() => null),
    reportDepts().catch(() => [] as DeptRow[])
  ])
  if (opts) {
    options.value = opts
    if (opts.weekStart) weekStart.value = opts.weekStart
  }
  deptRows.value = (depts || []).map((item) => ({
    id: String(item.id),
    parentId: String(item.parentId || ''),
    deptName: item.deptName
  }))
  const ownDeptId = scopedDefaultDept()
  if (ownDeptId && deptRows.value.some((item) => item.id === ownDeptId)) {
    deptId.value = ownDeptId
  }
}

const load = async () => {
  loading.value = true
  try {
    if (isPersonal.value) {
      const result = await personalWeeklySummary({
        weekStart: weekStart.value,
        deptId: deptId.value || undefined,
        includeSub: includeSub.value,
        status: status.value || undefined,
        keyword: personalKeyword.value || undefined
      })
      personalData.value = result
      return
    }
    const result = await weeklySummary({
      weekStart: weekStart.value,
      deptId: deptId.value || undefined,
      includeSub: includeSub.value,
      projectId: projectId.value || undefined,
      status: status.value || undefined
    })
    data.value = result
    openDepts.value = result.departments.map((item) => String(item.deptId))
  } finally {
    loading.value = false
  }
}

/** 切换汇总视图：项目筛选与姓名关键字互不相干，切换时清空。 */
const switchMode = (value: SummaryMode) => {
  if (mode.value === value) return
  mode.value = value
  projectId.value = ''
  personalKeyword.value = ''
  void load()
}

const onPersonalKeywordChange = (value: string) => {
  personalKeyword.value = value
  void load()
}

/** 催办当前汇总范围里「未生成 / 待确认」的本人（站内通知）。 */
const remindPersonal = async () => {
  reminding.value = true
  try {
    const result = await remindPersonalWeeklies({
      weekStart: weekStart.value,
      deptId: deptId.value || 0,
      includeSub: includeSub.value
    })
    ElMessage.success(
      result.count
        ? `已向 ${result.count} 人发送站内提醒（${result.weekLabel}）`
        : '没有需要提醒的人员（可能已确认，或 24 小时内已提醒过）'
    )
  } finally {
    reminding.value = false
  }
}

/** 管理层查阅他人个人周总结（详情接口会写审计）。 */
const openPersonalReport = (row: any) => {
  if (!row.reportId) return
  void router.push({
    path: `/weeklies/${row.reportId}`,
    query: { from: 'summary', mode: 'personal' }
  })
}

const onWeekChange = (value: string | null) => {
  weekStart.value = toWeekStart(String(value || '')) || mondayOf()
  void load()
}

/** Element 的 change 事件可能早于 v-model 回写，这里显式同步后再请求。 */
const onDeptChange = (value: string | null) => {
  deptId.value = String(value || '')
  void load()
}

const onProjectChange = (value: string | null) => {
  projectId.value = String(value || '')
  void load()
}

const onStatusChange = (value: string | null) => {
  status.value = String(value || '')
  void load()
}

const onIncludeSubChange = (value: boolean | string | number) => {
  includeSub.value = Boolean(value)
  void load()
}

const resetFilters = () => {
  deptId.value = scopedDefaultDept()
  includeSub.value = true
  projectId.value = ''
  personalKeyword.value = ''
  status.value = ''
  weekStart.value = options.value.weekStart || mondayOf()
  void load()
}

const openReport = (row: any) => {
  if (row.reportId) {
    void router.push({
      path: `/weeklies/${row.reportId}`,
      query: { from: 'summary' }
    })
    return
  }
  if (row.canGenerate === false) return
  // 未生成时直达项目详情的「周报」页签，由项目经理 / PMO 生成
  void router.push({
    path: `/projects/${row.projectId}`,
    query: { tab: 'weekly' }
  })
}

onMounted(async () => {
  await loadOptions()
  // 从个人周总结详情返回时保持个人视图
  if (route.query.mode === 'personal') mode.value = 'personal'
  await load()
})
</script>

<template>
  <div class="pms-page weekly-summary-page">
    <div class="pms-card">
      <div class="head-card">
        <div class="head-main">
          <span class="head-icon"><ClipboardList :size="18" :stroke-width="1.8" /></span>
          <div>
            <h2>周报统计</h2>
            <p v-if="isPersonal">
              按周查看各部门个人周总结的提交与确认情况，应报口径为在职员工
            </p>
            <p v-else>
              按周查看各部门项目周报的生成与确认情况，已有周报和执行期项目都会列出
            </p>
          </div>
        </div>
        <div class="head-tags">
          <el-tag type="info" effect="plain" size="small">{{ scopeLabel }}</el-tag>
          <el-tag type="primary" effect="plain" size="small">{{ activeWeekLabel }}</el-tag>
        </div>
      </div>

      <div class="filter-row">
        <div v-if="canViewProjectSummary" class="seg view-seg">
          <button
            type="button"
            :class="{ 'is-active': mode === 'project' }"
            @click="switchMode('project')"
          >
            项目周报
          </button>
          <button
            type="button"
            :class="{ 'is-active': mode === 'personal' }"
            @click="switchMode('personal')"
          >
            个人周总结
          </button>
        </div>
        <span v-if="canViewProjectSummary" class="filter-divider"></span>
        <el-date-picker
          v-model="weekStart"
          type="week"
          format="YYYY 第 ww 周"
          value-format="YYYY-MM-DD"
          :first-day-of-week="1"
          :clearable="false"
          placeholder="选择周"
          class="f-week"
          @change="onWeekChange"
        />
        <el-tree-select
          v-model="deptId"
          :data="deptTree"
          default-expand-all
          filterable
          clearable
          :placeholder="deptPlaceholder"
          class="f-dept"
          @change="onDeptChange"
        />
        <el-select
          v-model="status"
          clearable
          placeholder="全部状态"
          class="f-status"
          @change="onStatusChange"
        >
          <el-option label="已确认" value="CONFIRMED" />
          <el-option label="待确认" value="GENERATED" />
          <el-option label="未生成" value="MISSING" />
        </el-select>
        <el-select
          v-if="!isPersonal"
          v-model="projectId"
          filterable
          clearable
          placeholder="全部项目"
          class="f-project"
          @change="onProjectChange"
        >
          <el-option
            v-for="project in options.projects"
            :key="String(project.id)"
            :label="`${project.projectName}（${project.projectCode}）`"
            :value="String(project.id)"
          />
        </el-select>
        <el-input
          v-else
          :model-value="personalKeyword"
          clearable
          placeholder="搜索姓名 / 部门"
          :prefix-icon="Search"
          class="f-keyword"
          @change="onPersonalKeywordChange"
        />
        <div class="filter-actions">
          <el-checkbox
            v-if="deptId"
            v-model="includeSub"
            @change="onIncludeSubChange"
          >
            含下级部门
          </el-checkbox>
          <el-button @click="resetFilters">重置</el-button>
          <el-button circle :icon="RefreshCw" :loading="loading" title="刷新" @click="load" />
        </div>
      </div>
    </div>

    <section class="kpi-board" v-loading="loading">
      <article
        v-for="item in activeCards"
        :key="item.key"
        class="kpi"
        :class="`tone-${item.tone}`"
        :title="item.note"
      >
        <span class="kpi-icon">
          <component :is="item.icon" :size="16" :stroke-width="1.75" />
        </span>
        <span class="kpi-value">{{ item.value }}</span>
        <span class="kpi-label">{{ item.label }}</span>
      </article>
    </section>

    <template v-if="!isPersonal">
    <div class="pms-card list-card" v-loading="loading">
      <div class="list-head">
        <h3>
          部门明细
          <span class="list-note">
            共 {{ data?.allProjectCount ?? summary.projectCount }} 个项目
          </span>
        </h3>
        <div class="list-head-right">
          <span class="list-filter-note">
            显示 {{ data?.filteredCount ?? 0 }} /
            {{ data?.allProjectCount ?? summary.projectCount }} 个项目
          </span>
          <el-button
            v-if="departments.length"
            link
            type="primary"
            size="small"
            @click="toggleAllDepts"
          >
            {{ allDeptsExpanded ? '一键收起' : '一键展开' }}
          </el-button>
        </div>
      </div>

      <el-collapse
        v-if="departments.length"
        v-model="openDepts"
        expand-icon-position="left"
        class="dept-collapse"
      >
        <el-collapse-item
          v-for="dept in departments"
          :key="dept.deptId"
          :name="String(dept.deptId)"
        >
          <template #title>
            <div class="dept-title">
              <span class="dept-name">{{ dept.deptName }}</span>
              <span class="dept-count">{{ dept.projectCount }} 个项目</span>
              <span class="dept-metrics">
                <span class="dept-metric is-generated">已生成 {{ dept.generatedCount }}</span>
                <span class="dept-metric is-confirmed">已确认 {{ dept.confirmedCount }}</span>
                <span class="dept-metric is-pending">待确认 {{ dept.pendingCount }}</span>
                <span class="dept-metric is-missing">未生成 {{ dept.missingCount }}</span>
              </span>
            </div>
          </template>

          <el-table :data="dept.projects" size="small" class="summary-table">
            <el-table-column label="项目" min-width="200">
              <template #default="{ row }">
                <div class="project-cell">
                  <span class="project-name">{{ row.projectName }}</span>
                  <span class="project-code">{{ row.projectCode }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="项目经理" width="110">
              <template #default="{ row }">{{ row.pmName || '—' }}</template>
            </el-table-column>
            <el-table-column label="状态" width="100">
              <template #default="{ row }">
                <el-tag :type="statusTone(row.reportStatus)" size="small">
                  {{ statusLabel(row.reportStatus) }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="周报标题" min-width="220" show-overflow-tooltip>
              <template #default="{ row }">{{ row.reportTitle || '—' }}</template>
            </el-table-column>
            <el-table-column label="版本" width="70" class-name="pms-mobile-hide">
              <template #default="{ row }">{{ row.revision ? `v${row.revision}` : '—' }}</template>
            </el-table-column>
            <el-table-column label="确认人" width="100" class-name="pms-mobile-hide">
              <template #default="{ row }">{{ row.confirmName || '—' }}</template>
            </el-table-column>
            <el-table-column label="确认时间" width="150" class-name="pms-mobile-hide">
              <template #default="{ row }">{{ row.confirmTime || '—' }}</template>
            </el-table-column>
            <el-table-column label="操作" width="88" fixed="right">
              <template #default="{ row }">
                <el-button
                  v-if="row.reportId || row.canGenerate !== false"
                  link
                  type="primary"
                  @click="openReport(row)"
                >
                  {{ row.reportId ? '查看' : '去生成' }}
                </el-button>
                <span v-else>—</span>
              </template>
            </el-table-column>
          </el-table>
        </el-collapse-item>
      </el-collapse>

      <el-empty v-else :description="emptyDescription" :image-size="64" />
    </div>

    <div v-if="participation.length" class="pms-card list-card">
      <div class="list-head">
        <h3>
          参与项目
          <span class="list-note">
            {{ scopeLabel }}成员参与 · 共 {{ participation.length }} 个
          </span>
        </h3>
        <span class="list-filter-note">
          只读参考，周报由各项目 PM 生成与确认，不计入上方应报统计
          <el-button
            v-if="canViewPersonBoard"
            link
            type="primary"
            class="list-link"
            @click="router.push('/person-board')"
          >
            成员填写情况
          </el-button>
        </span>
      </div>

      <el-table :data="participation" size="small" class="summary-table">
        <el-table-column label="项目" min-width="200">
          <template #default="{ row }">
            <div class="project-cell">
              <span class="project-name">{{ row.projectName }}</span>
              <span class="project-code">{{ row.projectCode }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="归属部门" width="130">
          <template #default="{ row }">{{ row.deptName || '—' }}</template>
        </el-table-column>
        <el-table-column label="项目经理" width="110">
          <template #default="{ row }">{{ row.pmName || '—' }}</template>
        </el-table-column>
        <el-table-column label="参与人数" width="100" class-name="pms-mobile-hide">
          <template #default="{ row }">{{ row.memberCount }} 人</template>
        </el-table-column>
        <el-table-column label="周报状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusTone(row.reportStatus)" size="small">
              {{ statusLabel(row.reportStatus) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="确认人" width="100" class-name="pms-mobile-hide">
          <template #default="{ row }">{{ row.confirmName || '—' }}</template>
        </el-table-column>
      </el-table>
    </div>
    </template>

    <div v-if="isPersonal" class="pms-card list-card" v-loading="loading">
      <div class="list-head">
        <h3>
          人员明细
          <span class="list-note">
            共 {{ personalData?.allHeadcount ?? 0 }} 人应报
          </span>
        </h3>
        <span class="list-filter-note">
          显示 {{ personalData?.filteredCount ?? 0 }} /
          {{ personalData?.allHeadcount ?? 0 }} 人 · 个人周总结由本人生成并确认
          <el-button
            type="primary"
            link
            :icon="Send"
            :loading="reminding"
            class="list-link"
            @click="remindPersonal"
          >
            催办未完成
          </el-button>
        </span>
      </div>

      <el-table
        v-if="personalRows.length"
        :data="personalRows"
        :span-method="personalSpan"
        size="small"
        class="summary-table"
      >
        <el-table-column label="部门" width="150">
          <template #default="{ row }">
            <div class="dept-cell">
              <span class="dept-cell-name">{{ row.deptName }}</span>
              <span class="dept-cell-count">
                {{ row.deptHeadcount }} 人 · 已生成 {{ row.deptGenerated }}
              </span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="姓名" min-width="150">
          <template #default="{ row }">
            <span class="project-name">{{ row.userName }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusTone(row.reportStatus)" size="small">
              {{ statusLabel(row.reportStatus) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="生成时间" width="170" class-name="pms-mobile-hide">
          <template #default="{ row }">{{ row.submitTime || '—' }}</template>
        </el-table-column>
        <el-table-column label="确认人" width="110" class-name="pms-mobile-hide">
          <template #default="{ row }">{{ row.confirmName || '—' }}</template>
        </el-table-column>
        <el-table-column label="确认时间" width="170" class-name="pms-mobile-hide">
          <template #default="{ row }">{{ row.confirmTime || '—' }}</template>
        </el-table-column>
        <el-table-column v-if="canReadPersonal" label="操作" width="88">
          <template #default="{ row }">
            <el-button
              v-if="row.reportId"
              link
              type="primary"
              @click="openPersonalReport(row)"
            >
              查看
            </el-button>
            <span v-else>—</span>
          </template>
        </el-table-column>
      </el-table>

      <el-empty v-else :description="personalEmptyDescription" :image-size="64" />
    </div>
  </div>
</template>

<style scoped>
.weekly-summary-page {
  --summary-gap: 14px;
}

.head-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 12px;
  padding-bottom: 14px;
  border-bottom: 1px dashed var(--pms-line-soft);
}

.head-main {
  display: flex;
  align-items: center;
  gap: 12px;
}

.head-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border-radius: 10px;
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.head-main h2 {
  margin: 0;
  font-size: 17px;
  font-weight: 600;
  color: var(--pms-text);
}

.head-main p {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--pms-text-3);
}

.head-tags {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.filter-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

/* 视图切换：沿用「客户中心」页签的分段控件，尺寸略放大 */
.seg {
  display: inline-flex;
  flex: 0 0 auto;
  gap: 2px;
  padding: 3px;
  border: 1px solid #e3e9f4;
  border-radius: 10px;
  background: #eef2f8;
}

.seg button {
  height: 32px;
  padding: 0 20px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--pms-text-2);
  font-size: 13.5px;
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

.filter-divider {
  flex: 0 0 1px;
  width: 1px;
  height: 22px;
  margin: 0 4px;
  background: var(--pms-line);
}

.f-week {
  width: 160px;
}

.f-dept {
  width: 210px;
}

.f-project {
  width: 220px;
}

.f-keyword {
  width: 190px;
}

.f-status {
  width: 130px;
}

.filter-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
  white-space: nowrap;
}

/* ---------------- 指标卡（与人员看板 / 公司看板同一套视觉） ---------------- */
.kpi-board {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}

.kpi {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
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

.kpi.tone-primary .kpi-icon,
.kpi.tone-generated .kpi-icon,
.kpi.tone-rate .kpi-icon {
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.kpi.tone-confirmed .kpi-icon {
  background: var(--pms-ok-weak);
  color: var(--pms-ok);
}

.kpi.tone-pending .kpi-icon {
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.kpi.tone-missing .kpi-icon {
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
}

.list-card {
  padding: 18px 20px;
}

.list-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}

.list-head h3 {
  margin: 0;
  font-size: 14.5px;
  font-weight: 600;
  color: var(--pms-text);
}

.list-note,
.list-filter-note {
  font-size: 12px;
  font-weight: 400;
  color: var(--pms-text-3);
}

.list-note {
  margin-left: 6px;
}

.list-filter-note {
  margin-left: auto;
  font-variant-numeric: tabular-nums;
}

.list-head-right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-left: auto;
}

.list-head-right .list-filter-note {
  margin-left: 0;
}

.list-link {
  margin-left: 6px;
  font-size: 12px;
  vertical-align: baseline;
}

.dept-collapse {
  border-top: 1px solid var(--pms-line-soft);
  border-bottom: 0;
}

.dept-collapse :deep(.el-collapse-item__header) {
  height: auto;
  min-height: 44px;
  padding: 10px 8px;
  border-bottom: 1px solid var(--pms-line-soft);
  background: transparent;
  line-height: 1.4;
  cursor: pointer;
  transition: background 0.16s ease;
}

/* 行悬停：整行给一点底色，明确「这里可以点」 */
.dept-collapse :deep(.el-collapse-item__header:hover) {
  background: var(--pms-bg-soft);
}

/* 展开箭头用 expand-icon-position="left" 挪到部门名左侧，这里只调颜色 */
.dept-collapse :deep(.el-collapse-item__arrow) {
  color: var(--pms-text-3);
}

.dept-collapse :deep(.el-collapse-item__header:hover .el-collapse-item__arrow) {
  color: var(--pms-primary);
}

.dept-collapse :deep(.el-collapse-item__wrap) {
  border-bottom: 0;
}

.dept-collapse :deep(.el-collapse-item__content) {
  padding: 0 0 12px;
}

.dept-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 10px;
  width: 100%;
  min-width: 0;
  padding-right: 8px;
}

.dept-name {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--pms-text);
}

.dept-count {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.dept-metrics {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-left: auto;
}

.dept-metric {
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 500;
  line-height: 1.5;
  font-variant-numeric: tabular-nums;
}

.dept-metric.is-generated {
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.dept-metric.is-confirmed {
  background: var(--pms-ok-weak);
  color: var(--pms-ok);
}

.dept-metric.is-pending {
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.dept-metric.is-missing {
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
}

.summary-table {
  width: 100%;
}

/* 个人视图：部门列按块合并，块内只显示一次部门名与人数 */
.dept-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.dept-cell-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
}

.dept-cell-count {
  font-size: 11px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.project-cell {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.project-name {
  overflow: hidden;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.project-code {
  font-size: 10.5px;
  color: var(--pms-text-3);
}

@media (max-width: 1200px) {
  .kpi-board {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 900px) {
  .filter-row {
    align-items: flex-start;
  }

  .filter-actions {
    margin-left: 0;
  }

  .f-week,
  .f-dept,
  .f-project,
  .f-keyword {
    flex: 1 1 180px;
    width: auto;
  }

  .f-status {
    flex: 0 0 140px;
  }

  .dept-metrics {
    width: 100%;
    margin-left: 0;
  }
}

@media (max-width: 768px) {
  .kpi-board {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .list-card {
    padding: 14px;
  }

  .seg {
    flex: 1 1 100%;
    width: 100%;
  }

  .seg button {
    flex: 1 1 auto;
  }

  .filter-divider {
    display: none;
  }

  .f-week,
  .f-dept,
  .f-project,
  .f-keyword,
  .f-status {
    flex: 1 1 100%;
    width: 100%;
  }

  .list-filter-note {
    margin-left: 0;
  }

  .dept-metrics {
    gap: 4px;
  }

  .dept-metric {
    padding: 2px 6px;
    font-size: 10.5px;
  }
}
</style>
