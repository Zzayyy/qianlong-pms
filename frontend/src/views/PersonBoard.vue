<script setup lang="ts">
import { computed, onMounted, ref, type Component } from 'vue'
import { useRouter } from 'vue-router'
import { CircleCheck, ShieldAlert, Timer, Users } from 'lucide-vue-next'
import { personDepts, personMembers } from '@/api'
import { useUserStore } from '@/stores/user'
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

interface PersonRow {
  userId: number
  realName: string
  username: string
  deptId: number
  deptName: string
  postName: string
  projectCount: number
  taskTotal: number
  taskDone: number
  taskOverdue: number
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

const store = useUserStore()
const router = useRouter()
const loading = ref(false)
const flatDepts = ref<DeptRow[]>([])
const deptId = ref('')
const includeSub = ref(false)
const days = ref(30)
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
  const own = String(store.profile?.deptId || '')
  if (flatDepts.value.some((item) => String(item.id) === own)) {
    deptId.value = own
  } else {
    const roots = buildDeptTree(flatDepts.value)
    deptId.value = roots[0]?.value || ALL_DEPT
  }
}

async function load() {
  if (!deptId.value) return
  loading.value = true
  try {
    const end = new Date()
    const start = new Date(end)
    start.setDate(end.getDate() - Math.max(days.value, 1) + 1)
    const data = await personMembers({
      deptIds: selectedDeptIds().join(','),
      includeSub: includeSub.value || undefined,
      dateFrom: isoDate(start),
      dateTo: isoDate(end),
      keyword: keyword.value.trim() || undefined,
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
  await loadDepts()
  await load()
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
          placeholder="选择部门"
          @change="onFilterChange"
        />
        <el-checkbox v-model="includeSub" size="small" @change="onFilterChange">
          含下级部门
        </el-checkbox>
        <el-select v-model="days" class="days-select" @change="onFilterChange">
          <el-option :value="30" label="近 30 天" />
          <el-option :value="90" label="近 90 天" />
          <el-option :value="180" label="近 180 天" />
        </el-select>
        <el-input
          v-model="keyword"
          class="table-search"
          placeholder="搜索姓名 / 账号"
          clearable
          @keyup.enter="onFilterChange"
          @clear="onFilterChange"
        />
        <el-button type="primary" :loading="loading" @click="onFilterChange">查询</el-button>
      </div>
    </div>

    <section class="kpi-board">
      <article v-for="item in kpis" :key="item.key" class="kpi">
        <span class="kpi-icon">
          <component :is="item.icon" :size="16" :stroke-width="1.75" />
        </span>
        <span class="kpi-value">{{ item.value }}</span>
        <span class="kpi-label">{{ item.label }}</span>
      </article>
    </section>

    <div class="pms-card">
      <div class="pms-card-head">
        <span class="title">成员列表</span>
        <span class="pms-note">
          {{ deptLabel }} · {{ rangeText }} · {{ total }} 人
        </span>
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
            <div class="member-name">{{ row.realName || row.username }}</div>
            <div class="member-meta">{{ row.username }}</div>
          </template>
        </el-table-column>
        <el-table-column label="部门 / 岗位" min-width="150" class-name="pms-mobile-hide">
          <template #default="{ row }">
            <div>{{ row.deptName || '—' }}</div>
            <div class="member-meta">{{ row.postName || '—' }}</div>
          </template>
        </el-table-column>
        <el-table-column label="参与项目" width="90" align="right">
          <template #default="{ row }">{{ row.projectCount }}</template>
        </el-table-column>
        <el-table-column label="Bug 负责/解决" width="124" align="right">
          <template #default="{ row }">
            <b class="num-cell">{{ row.bugOwned }}</b>
            <span class="member-meta"> / {{ row.bugResolved }}</span>
            <div class="member-meta">未闭 {{ row.bugOpen }}</div>
          </template>
        </el-table-column>
        <el-table-column label="生产问题 负责/解决" width="140" align="right">
          <template #default="{ row }">
            <b class="num-cell">{{ row.prodOwned }}</b>
            <span class="member-meta"> / {{ row.prodResolved }}</span>
            <div class="member-meta">未闭 {{ row.prodOpen }}</div>
          </template>
        </el-table-column>
        <el-table-column label="任务" width="96" align="right">
          <template #default="{ row }">
            <b class="num-cell">{{ row.taskTotal }}</b>
            <span v-if="row.taskOverdue" class="danger-text"> 逾期 {{ row.taskOverdue }}</span>
          </template>
        </el-table-column>
        <el-table-column label="工时" width="90" align="right">
          <template #default="{ row }">
            <b class="num-cell">{{ num(row.hours, 1) }}h</b>
          </template>
        </el-table-column>
        <el-table-column label="填写率" min-width="130">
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
  align-items: flex-start;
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

.dept-select {
  width: 220px;
}

.days-select {
  width: 120px;
}

.table-search {
  width: 190px;
}

.kpi-board {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 1px;
  margin-bottom: 14px;
  background: var(--pms-line);
  border: 1px solid var(--pms-line);
  border-radius: var(--pms-radius);
  overflow: hidden;
}

.kpi {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 16px 18px 17px;
  background: var(--pms-surface);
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

.num-cell {
  font-variant-numeric: tabular-nums;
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
  color: var(--pms-text-2);
  font-variant-numeric: tabular-nums;
}

.danger-text {
  color: var(--pms-danger);
  font-weight: 500;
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
  .head-ops {
    width: 100%;
    margin-left: 0;
  }

  .dept-select,
  .days-select,
  .table-search {
    width: 100%;
  }
}
</style>
