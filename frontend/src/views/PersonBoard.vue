<script setup lang="ts">
import { computed, onMounted, ref, type Component } from 'vue'
import { useRouter } from 'vue-router'
import { CircleCheck, Search, ShieldAlert, SlidersHorizontal, Timer, Users } from 'lucide-vue-next'
import { personDepts, personMembers, personRoles } from '@/api'
import { useKeepAliveRefresh } from '@/utils/keepAlive'

defineOptions({ name: 'PersonBoardPage' })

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

interface RoleOption {
  id: string
  roleCode: string
  roleName: string
}

interface PersonRow {
  userId: number
  realName: string
  username: string
  deptId: number
  deptName: string
  status?: string
  roles?: { id: string; roleName: string }[]
  projectCount: number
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
  logDays: number
  fillRate: number
}

interface PersonSummary {
  memberCount: number
  hours: number
  openIssues: number
  resolvedInRange: number
  avgFillRate: number
}

interface KpiItem {
  key: string
  label: string
  icon: Component
  value: string
}

const ALL_DEPT = '__all__'

const router = useRouter()
const loading = ref(false)
const flatDepts = ref<DeptRow[]>([])
const roleOptions = ref<RoleOption[]>([])
const deptId = ref('')
const roleId = ref('')
const includeSub = ref(false)
const includeDisabled = ref(false)
const days = ref(30)
const sortKey = ref('hours:desc')
const keyword = ref('')
const pageNum = ref(1)
const pageSize = ref(20)

const rows = ref<PersonRow[]>([])
const total = ref(0)
const summary = ref<PersonSummary>({
  memberCount: 0,
  hours: 0,
  openIssues: 0,
  resolvedInRange: 0,
  avgFillRate: 0
})
const range = ref({ dateFrom: '', dateTo: '' })

const num = (value: unknown, digits = 0) => {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) return '0'
  return digits > 0 ? parsed.toFixed(digits) : String(Math.round(parsed))
}

/** 部门标签配色：按部门名稳定散列，保证同一部门每次进入页面都是同一颜色 */
const DEPT_TONES = ['blue', 'teal', 'purple', 'amber', 'rose', 'cyan', 'slate'] as const

const deptTone = (row: any) => {
  const key = row.deptName || String(row.deptId || '')
  let hash = 0
  for (let i = 0; i < key.length; i += 1) hash = (hash * 31 + key.charCodeAt(i)) % 1009
  return DEPT_TONES[hash % DEPT_TONES.length]
}

const isoDate = (value: Date) =>
  `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, '0')}-${String(
    value.getDate()
  ).padStart(2, '0')}`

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

const rangeText = computed(() =>
  range.value.dateFrom ? `${range.value.dateFrom} ~ ${range.value.dateTo}` : ''
)

/** 当前所选部门是否存在下级部门（「全部可见部门」本身已是完整范围）。 */
const deptHasChildren = computed(() => {
  if (!deptId.value || deptId.value === ALL_DEPT) return false
  return flatDepts.value.some((item) => String(item.parentId) === deptId.value)
})

const includeSubDisabled = computed(() => deptId.value === ALL_DEPT || !deptHasChildren.value)
const includeSubTitle = computed(() =>
  deptId.value === ALL_DEPT
    ? '已展示全部可见部门'
    : deptHasChildren.value
      ? ''
      : '所选部门没有下级部门'
)

/** 「更多筛选」里已开启的次级条件数量（用于按钮高亮与角标）。 */
const moreFilterCount = computed(
  () => (includeSub.value && !includeSubDisabled.value ? 1 : 0) + (includeDisabled.value ? 1 : 0)
)

const kpis = computed<KpiItem[]>(() => [
  {
    key: 'members',
    label: '成员数',
    icon: Users,
    value: `${num(summary.value.memberCount)} 人`
  },
  {
    key: 'hours',
    label: '已确认工时',
    icon: Timer,
    value: `${num(summary.value.hours, 1)}h`
  },
  {
    key: 'issues',
    label: '未关闭问题',
    icon: ShieldAlert,
    value: `${num(summary.value.openIssues)} 个`
  },
  {
    key: 'resolved',
    label: '区间解决',
    icon: CircleCheck,
    value: `${num(summary.value.resolvedInRange)} 个`
  }
])

const loadDepts = async () => {
  try {
    flatDepts.value = (await personDepts()) as unknown as DeptRow[]
  } catch {
    flatDepts.value = []
  }
  // 可见多个部门（公司领导 / 系统管理员 / 部门负责人）时默认看「全部可见部门」，
  // 避免一进看板只看到本部门直属的几个人；只可见一个部门时就用它。
  deptId.value =
    flatDepts.value.length === 1 ? String(flatDepts.value[0].id) : ALL_DEPT
}

const loadRoles = async () => {
  try {
    roleOptions.value = (await personRoles()) as unknown as RoleOption[]
  } catch {
    roleOptions.value = []
  }
}

async function load() {
  if (!deptId.value) return
  loading.value = true
  try {
    const end = new Date()
    const start = new Date(end)
    start.setDate(end.getDate() - Math.max(days.value, 1) + 1)
    const [sortBy, sortOrder] = sortKey.value.split(':')
    const data = await personMembers({
      deptIds: selectedDeptIds().join(','),
      includeSub: includeSub.value || undefined,
      includeDisabled: includeDisabled.value || undefined,
      dateFrom: isoDate(start),
      dateTo: isoDate(end),
      keyword: keyword.value.trim() || undefined,
      roleId: roleId.value || undefined,
      sortBy,
      sortOrder,
      pageNum: pageNum.value,
      pageSize: pageSize.value
    })
    rows.value = ((data.list as unknown as PersonRow[]) || []).slice()
    total.value = Number(data.total || 0)
    const stat = data.summary as unknown as PersonSummary | undefined
    if (stat) summary.value = stat
    const span = data.range as unknown as { dateFrom: string; dateTo: string } | undefined
    if (span) range.value = span
    markLoaded()
  } catch {
    rows.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

const { markLoaded } = useKeepAliveRefresh(load)

const onFilterChange = () => {
  pageNum.value = 1
  load()
}

/** 切换部门：选中有下级的部门时默认带上整棵子树，叶子部门不启用该选项。 */
const onDeptChange = () => {
  includeSub.value = deptHasChildren.value
  onFilterChange()
}

const onSizeChange = () => {
  pageNum.value = 1
  load()
}

const openPerson = (row: any) => {
  const start = range.value.dateFrom
  const end = range.value.dateTo
  if (!start || !end || !row?.userId) return
  router.push({
    name: 'person-profile',
    params: { userId: String(row.userId) },
    query: { dateFrom: start, dateTo: end }
  })
}

onMounted(async () => {
  // 先拿到可见部门确定默认 deptId；角色下拉与成员列表互不依赖，并行加载
  await loadDepts()
  await Promise.all([loadRoles(), load()])
})
</script>

<template>
  <div class="pms-page">
    <div class="pms-card page-head">
      <div class="head-copy">
        <h2>
          <Users :size="18" :stroke-width="1.9" />
          人员看板
        </h2>
        <p>按人查看项目投入、Bug、生产问题与工时，仅显示你数据范围内的人员。</p>
      </div>
      <div class="head-ops">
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
        <el-select
          v-model="roleId"
          class="role-select"
          placeholder="全部角色"
          clearable
          @change="onFilterChange"
        >
          <el-option
            v-for="item in roleOptions"
            :key="item.id"
            :value="item.id"
            :label="item.roleName"
          />
        </el-select>
        <el-select v-model="days" class="days-select" @change="onFilterChange">
          <el-option :value="30" label="近 30 天" />
          <el-option :value="90" label="近 90 天" />
          <el-option :value="180" label="近 180 天" />
          <el-option :value="365" label="近一年" />
        </el-select>
        <el-popover placement="bottom-end" trigger="click" :width="196">
          <template #reference>
            <button
              type="button"
              class="more-filter-btn"
              :class="{ 'is-active': moreFilterCount > 0 }"
            >
              <SlidersHorizontal :size="14" />
              <span>更多筛选</span>
              <span v-if="moreFilterCount" class="more-filter-count">{{ moreFilterCount }}</span>
            </button>
          </template>
          <div class="more-filter-panel">
            <div class="more-filter-title">筛选范围</div>
            <el-checkbox
              v-model="includeSub"
              class="more-filter-check"
              :disabled="includeSubDisabled"
              :title="includeSubDisabled ? includeSubTitle : ''"
              @change="onFilterChange"
            >
              含下级部门
            </el-checkbox>
            <el-checkbox
              v-model="includeDisabled"
              class="more-filter-check"
              @change="onFilterChange"
            >
              包含停用
            </el-checkbox>
          </div>
        </el-popover>
      </div>
    </div>

    <section class="kpi-board">
      <article
        v-for="item in kpis"
        :key="item.key"
        class="kpi"
        :class="`kpi-${item.key}`"
      >
        <span class="kpi-icon">
          <component :is="item.icon" :size="16" :stroke-width="1.75" />
        </span>
        <span class="kpi-value">{{ item.value }}</span>
        <span class="kpi-label">{{ item.label }}</span>
      </article>
    </section>

    <div class="pms-card">
      <div class="pms-card-head list-head">
        <div class="list-head-title">
          <span class="title">成员列表</span>
          <span class="list-summary">
            {{ deptLabel }} · {{ rangeText }} · {{ total }} 人
          </span>
        </div>
        <div class="list-tools">
          <el-select v-model="sortKey" class="sort-select" @change="onFilterChange">
            <el-option value="hours:desc" label="工时 高 → 低" />
            <el-option value="projectCount:desc" label="参与项目 多 → 少" />
            <el-option value="bugOwned:desc" label="Bug 负责 多 → 少" />
            <el-option value="bugOpen:desc" label="Bug 未闭 多 → 少" />
            <el-option value="prodOpen:desc" label="生产问题未闭 多 → 少" />
            <el-option value="fillRate:asc" label="日志填写率 低 → 高" />
            <el-option value="fillRate:desc" label="日志填写率 高 → 低" />
          </el-select>
          <el-input
            v-model="keyword"
            class="table-search"
            placeholder="搜索姓名 / 账号"
            :prefix-icon="Search"
            clearable
            @keyup.enter="onFilterChange"
            @clear="onFilterChange"
          />
          <el-button type="primary" :loading="loading" @click="onFilterChange">查询</el-button>
        </div>
      </div>
      <el-table
        v-loading="loading"
        :data="rows"
        size="small"
        class="member-table"
        @row-click="openPerson"
      >
        <template #empty>
          <el-empty description="当前范围暂无可查看成员" :image-size="60" />
        </template>
        <el-table-column label="成员" min-width="150">
          <template #default="{ row }">
            <div class="member-name">
              {{ row.realName || row.username }}
              <span v-if="row.status === 'DISABLED'" class="member-disabled-tag">停用</span>
            </div>
            <div class="member-meta">{{ row.username }}</div>
          </template>
        </el-table-column>
        <el-table-column label="部门" min-width="130" class-name="pms-mobile-hide">
          <template #default="{ row }">
            <span v-if="row.deptName" class="dept-tag" :class="`dept-${deptTone(row)}`">
              {{ row.deptName }}
            </span>
            <span v-else class="dept-empty">—</span>
          </template>
        </el-table-column>
        <el-table-column label="角色" min-width="150" class-name="pms-mobile-hide">
          <template #default="{ row }">
            <div v-if="row.roles?.length || row.username === 'zhujm'" class="role-tags">
              <span v-if="row.username === 'zhujm'" class="role-tag is-chair">董事长</span>
              <span v-for="role in row.roles" :key="role.id" class="role-tag">
                {{ role.roleName }}
              </span>
            </div>
            <span v-else class="dept-empty">—</span>
          </template>
        </el-table-column>
        <el-table-column label="参与项目" width="90" align="right">
          <template #default="{ row }">
            <b class="num-cell">{{ row.projectCount }}</b>
          </template>
        </el-table-column>
        <el-table-column width="124" align="right">
          <template #header>
            <div class="issue-head">
              <span class="issue-head-main">Bug</span>
              <span class="issue-head-sub">负责 / 解决</span>
            </div>
          </template>
          <template #default="{ row }">
            <div class="issue-cell">
              <div class="issue-nums">
                <b
                  class="issue-own"
                  :class="{ 'is-zero': Number(row.bugOwned) === 0 }"
                >
                  {{ row.bugOwned }}
                </b>
                <span class="issue-slash">/</span>
                <span
                  class="issue-resolved"
                  :class="{ 'is-zero': Number(row.bugResolved) === 0 }"
                >
                  {{ row.bugResolved }}
                </span>
              </div>
              <span
                class="issue-open"
                :class="{ 'is-clear': Number(row.bugOpen) === 0 }"
              >
                未闭 {{ row.bugOpen }}
              </span>
            </div>
          </template>
        </el-table-column>
        <el-table-column width="132" align="right">
          <template #header>
            <div class="issue-head">
              <span class="issue-head-main">生产问题</span>
              <span class="issue-head-sub">负责 / 解决</span>
            </div>
          </template>
          <template #default="{ row }">
            <div class="issue-cell">
              <div class="issue-nums">
                <b
                  class="issue-own"
                  :class="{ 'is-zero': Number(row.prodOwned) === 0 }"
                >
                  {{ row.prodOwned }}
                </b>
                <span class="issue-slash">/</span>
                <span
                  class="issue-resolved"
                  :class="{ 'is-zero': Number(row.prodResolved) === 0 }"
                >
                  {{ row.prodResolved }}
                </span>
              </div>
              <span
                class="issue-open"
                :class="{ 'is-clear': Number(row.prodOpen) === 0 }"
              >
                未闭 {{ row.prodOpen }}
              </span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="工时" width="90" align="right">
          <template #default="{ row }">
            <span class="num-cell">{{ num(row.hours, 1) }}<i class="num-unit">h</i></span>
          </template>
        </el-table-column>
        <el-table-column label="日志填写率" min-width="140">
          <template #default="{ row }">
            <div class="progress-cell">
              <el-progress
                :percentage="Math.min(Math.max(Number(row.fillRate) || 0, 0), 100)"
                :stroke-width="6"
                :show-text="false"
              />
              <span class="progress-text" :class="{ 'danger-text': Number(row.fillRate) < 60 }">
                {{ num(row.fillRate, 0) }}%
              </span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="画像" width="72" align="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click.stop="openPerson(row)">
              查看
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="pager">
        <el-pagination
          v-model:current-page="pageNum"
          v-model:page-size="pageSize"
          :page-sizes="[20, 50, 100]"
          :total="total"
          background
          layout="total, sizes, prev, pager, next"
          @current-change="load"
          @size-change="onSizeChange"
        />
      </div>
    </div>
  </div>
</template>

<style scoped>
.page-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 14px;
}

.head-copy h2 {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  font-size: 17px;
  font-weight: 600;
  color: var(--pms-text);
}

.head-copy p {
  margin: 6px 0 0;
  font-size: 12.5px;
  color: var(--pms-text-3);
}

.head-ops {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-left: auto;
}

.list-head {
  row-gap: 10px;
}

.list-head-title {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 4px 10px;
  min-width: 0;
}

.list-summary {
  font-size: 12px;
  font-weight: 400;
  color: var(--pms-text-3);
}

.list-tools {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-left: auto;
}

.dept-select {
  width: 220px;
}

.role-select {
  width: 130px;
}

.days-select {
  width: 120px;
}

/* 更多筛选：外观与旁边的输入/下拉控件保持一致，次级勾选项收进浮层 */
.more-filter-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 10px;
  border: 0;
  border-radius: var(--pms-radius-sm);
  background: #f8faff;
  box-shadow: 0 0 0 1px #d5e0f0 inset;
  font-size: 13px;
  color: var(--pms-text-2);
  cursor: pointer;
  transition:
    box-shadow 0.18s ease,
    background-color 0.16s ease,
    color 0.16s ease;
}

.more-filter-btn:hover {
  box-shadow: 0 0 0 1px #b9cdf3 inset;
  color: var(--pms-text);
}

.more-filter-btn.is-active {
  background: var(--pms-primary-weak);
  box-shadow: 0 0 0 1px var(--pms-brand-line) inset;
  color: var(--pms-primary-deep);
}

.more-filter-count {
  display: inline-grid;
  place-items: center;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  border-radius: 999px;
  background: var(--pms-primary);
  color: #fff;
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1;
  font-variant-numeric: tabular-nums;
}

.more-filter-panel {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.more-filter-title {
  margin-bottom: 4px;
  font-size: 12px;
  color: var(--pms-text-3);
}

.more-filter-check {
  height: 28px;
  margin-right: 0;
}

.more-filter-check :deep(.el-checkbox__label) {
  font-size: 13px;
  color: var(--pms-text-2);
}

.sort-select {
  width: 170px;
}

.table-search {
  width: 190px;
}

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

.kpi-members .kpi-icon {
  background: #e8f0ff;
  color: #356df3;
}

.kpi-hours .kpi-icon {
  background: #e4f7ef;
  color: #1f9d6b;
}

.kpi-issues .kpi-icon {
  background: #ffeedd;
  color: #d97706;
}

.kpi-resolved .kpi-icon {
  background: #eee9ff;
  color: #7c5cf0;
}

.member-table :deep(.el-table__row) {
  cursor: pointer;
}

.member-name {
  font-size: 13px;
  font-weight: 500;
  color: var(--pms-text);
}

.member-meta {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.member-disabled-tag {
  display: inline-block;
  margin-left: 4px;
  padding: 0 5px;
  border: 1px solid var(--pms-line);
  border-radius: 4px;
  background: #f2f5fb;
  font-size: 11px;
  font-weight: 400;
  line-height: 16px;
  color: var(--pms-text-3);
  vertical-align: 1px;
}

/* 部门颜色标签：浅底 + 深字 + 同色描边，颜色按部门名稳定分配 */
.dept-tag {
  display: inline-block;
  max-width: 100%;
  padding: 0 8px;
  border: 1px solid transparent;
  border-radius: 6px;
  font-size: 11.5px;
  font-weight: 500;
  line-height: 19px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  vertical-align: middle;
}

.dept-blue {
  background: var(--pms-primary-weak);
  border-color: var(--pms-brand-line);
  color: var(--pms-primary-deep);
}

.dept-teal {
  background: var(--pms-ok-weak);
  border-color: var(--pms-teal-line);
  color: var(--pms-ok);
}

.dept-purple {
  background: var(--pms-purple-weak);
  border-color: var(--pms-purple-line);
  color: var(--pms-purple-text);
}

.dept-amber {
  background: var(--pms-warn-weak);
  border-color: var(--pms-warn-line);
  color: var(--pms-warn);
}

.dept-rose {
  background: #fdeef3;
  border-color: #f7d2df;
  color: #b22c5b;
}

.dept-cyan {
  background: #e8f6fc;
  border-color: #c7e6f6;
  color: #0b6a94;
}

.dept-slate {
  background: #f2f5fb;
  border-color: var(--pms-line);
  color: var(--pms-text-2);
}

.role-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.role-tag {
  display: inline-block;
  padding: 0 6px;
  border: 1px solid var(--pms-line);
  border-radius: 5px;
  background: #f2f5fb;
  font-size: 11px;
  line-height: 18px;
  color: var(--pms-text-2);
  white-space: nowrap;
}

.role-tag.is-chair {
  background: var(--pms-warn-weak);
  border-color: var(--pms-warn-line);
  color: var(--pms-warn);
  font-weight: 600;
}

.dept-empty {
  color: var(--pms-text-3);
}

.num-cell {
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.num-unit {
  margin-left: 1px;
  font-size: 11px;
  font-style: normal;
  font-weight: 500;
  color: var(--pms-text-3);
}

.issue-head {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 1px;
  line-height: 1.25;
}

.issue-head-main {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--pms-text-2);
}

.issue-head-sub {
  font-size: 10.5px;
  font-weight: 400;
  color: var(--pms-text-3);
}

/* 上下两行：主数值对齐表头右缘，未闭作为次行状态；零值统一降为次要灰，避免一片深色 0 */
.issue-cell {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
}

.issue-nums {
  display: flex;
  align-items: baseline;
  justify-content: flex-end;
  gap: 3px;
  font-variant-numeric: tabular-nums;
}

.issue-own {
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
}

.issue-own.is-zero {
  font-weight: 500;
  color: var(--pms-text-3);
}

.issue-slash {
  font-size: 11px;
  color: var(--pms-text-3);
}

.issue-resolved {
  font-size: 12px;
  font-weight: 600;
  color: var(--pms-ok);
}

.issue-resolved.is-zero {
  font-weight: 500;
  color: var(--pms-text-3);
}

.issue-open {
  flex-shrink: 0;
  padding: 0 6px;
  border-radius: 999px;
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
  font-size: 10.5px;
  font-weight: 500;
  line-height: 16px;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.issue-open.is-clear {
  padding: 0;
  background: transparent;
  color: var(--pms-text-3);
  font-weight: 400;
}

.progress-cell {
  display: flex;
  align-items: center;
  gap: 8px;
}

.progress-cell :deep(.el-progress) {
  flex: 1;
}

.progress-text {
  min-width: 38px;
  text-align: right;
  font-size: 12px;
  font-weight: 600;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.danger-text {
  color: var(--pms-danger);
  font-weight: 600;
}

.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 14px;
}

@media (max-width: 1024px) {
  .kpi-board {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 768px) {
  .head-ops,
  .list-tools {
    width: 100%;
    margin-left: 0;
  }

  .dept-select,
  .role-select,
  .days-select,
  .sort-select,
  .table-search {
    width: 100%;
  }

  .more-filter-btn {
    width: 100%;
    justify-content: center;
  }
}
</style>
