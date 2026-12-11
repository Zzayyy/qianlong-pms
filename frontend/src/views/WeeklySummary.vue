<script setup lang="ts">
/**
 * 项目周报汇总：按周、部门、项目查看收齐情况。
 *
 * 以活跃项目为基准，未生成周报的项目也会列出；数据范围由后端按
 * `weekly:project:view` + 部门范围过滤。
 */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ClipboardList, RefreshCw } from 'lucide-vue-next'
import {
  reportDepts,
  weeklyOptions,
  weeklySummary,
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
    label: status.value ? '筛选项目' : '应报项目',
    value: summary.value.projectCount,
    note: status.value
      ? `全部 ${data.value?.allProjectCount ?? summary.value.projectCount} 个`
      : '已有周报 + 执行期项目',
    tone: 'primary'
  },
  {
    key: 'generated',
    label: '已生成',
    value: summary.value.generatedCount,
    note: `覆盖率 ${summary.value.reportRate}%`,
    tone: 'generated'
  },
  {
    key: 'confirmed',
    label: '已确认',
    value: summary.value.confirmedCount,
    note: `确认率 ${summary.value.confirmRate}%`,
    tone: 'confirmed'
  },
  {
    key: 'pending',
    label: '待确认',
    value: summary.value.pendingCount,
    note: '已生成未确认',
    tone: 'pending'
  },
  {
    key: 'missing',
    label: '未生成',
    value: summary.value.missingCount,
    note: '尚未生成周报',
    tone: 'missing'
  },
  {
    key: 'confirmRate',
    label: '确认率',
    value: `${summary.value.confirmRate}%`,
    note: `${summary.value.confirmedCount} / ${summary.value.projectCount}`,
    tone: 'rate'
  }
])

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
  // 未生成时直达项目详情的「周报」页签，由项目经理 / PMO 生成
  void router.push({
    path: `/projects/${row.projectId}`,
    query: { tab: 'weekly' }
  })
}

onMounted(async () => {
  await loadOptions()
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
            <h2>周报汇总</h2>
            <p>按周查看各部门项目周报的生成与确认情况，已有周报和执行期项目都会列出</p>
          </div>
        </div>
        <div class="head-tags">
          <el-tag type="info" effect="plain" size="small">{{ scopeLabel }}</el-tag>
          <el-tag type="primary" effect="plain" size="small">{{ weekLabel }}</el-tag>
        </div>
      </div>

      <div class="filter-row">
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
        <el-checkbox
          v-model="includeSub"
          :disabled="!deptId"
          @change="onIncludeSubChange"
        >
          含下级部门
        </el-checkbox>
        <el-select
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
        <span class="filter-spacer"></span>
        <el-button @click="resetFilters">重置</el-button>
        <el-button circle :icon="RefreshCw" :loading="loading" title="刷新" @click="load" />
      </div>
    </div>

    <div class="summary-grid" v-loading="loading">
      <div
        v-for="item in summaryCards"
        :key="item.key"
        class="summary-stat"
        :class="`is-${item.tone}`"
      >
        <span class="summary-label">{{ item.label }}</span>
        <b class="summary-value">{{ item.value }}</b>
        <span class="summary-note">{{ item.note }}</span>
      </div>
    </div>

    <div class="pms-card list-card" v-loading="loading">
      <div class="list-head">
        <h3>
          部门明细
          <span class="list-note">
            共 {{ data?.allProjectCount ?? summary.projectCount }} 个项目
          </span>
        </h3>
        <span class="list-filter-note">
          显示 {{ data?.filteredCount ?? 0 }} /
          {{ data?.allProjectCount ?? summary.projectCount }} 个项目
        </span>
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
                <el-button link type="primary" @click="openReport(row)">
                  {{ row.reportId ? '查看' : '去生成' }}
                </el-button>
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

.f-week {
  width: 170px;
}

.f-dept {
  width: 220px;
}

.f-project {
  width: 230px;
}

.f-status {
  width: 140px;
}

.filter-spacer {
  flex: 1 1 auto;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 12px;
}

.summary-stat {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  padding: 14px 16px;
  border: 1px solid var(--pms-line);
  border-radius: var(--pms-radius);
  background: var(--pms-surface);
  box-shadow: 0 1px 2px rgba(16, 35, 70, 0.03);
}

.summary-label {
  font-size: 12px;
  color: var(--pms-text-3);
}

.summary-value {
  font-size: 23px;
  font-weight: 600;
  line-height: 1.2;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.summary-note {
  overflow: hidden;
  font-size: 11px;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.summary-stat.is-generated .summary-value,
.summary-stat.is-rate .summary-value {
  color: var(--pms-primary-deep);
}

.summary-stat.is-confirmed .summary-value {
  color: var(--pms-ok);
}

.summary-stat.is-pending .summary-value {
  color: var(--pms-warn);
}

.summary-stat.is-missing .summary-value {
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
  .summary-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 900px) {
  .filter-row {
    align-items: flex-start;
  }

  .filter-spacer {
    display: none;
  }

  .f-week,
  .f-dept,
  .f-project {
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
  .summary-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .list-card {
    padding: 14px;
  }

  .f-week,
  .f-dept,
  .f-project,
  .f-status {
    flex: 1 1 100%;
    width: 100%;
  }

  .list-filter-note {
    margin-left: 0;
  }

  .summary-note {
    white-space: normal;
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
