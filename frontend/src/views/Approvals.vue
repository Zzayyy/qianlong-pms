<script setup lang="ts">
defineOptions({ name: 'ApprovalsPage' })
import { computed, onActivated, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { RefreshCw, Search } from 'lucide-vue-next'
import { listProjectApprovals, type ProjectApprovalItem } from '@/api'
import { useUserStore } from '@/stores/user'
import { useKeepAliveRefresh } from '@/utils/keepAlive'
import { PAGE_STALE_EVENT } from '@/utils/navigation'

const route = useRoute()
const router = useRouter()
const store = useUserStore()
const canApproveProject = computed(() => store.has('project:approve'))

const rows = ref<ProjectApprovalItem[]>([])
const total = ref(0)
const loading = ref(false)
const page = reactive({ pageNum: 1, pageSize: 10 })
const filters = reactive({ approvalStatus: '', keyword: '', mineApproved: false })
const ALLOWED_STATUS = ['PENDING', 'APPROVED', 'REJECTED']
const normalizeStatus = (value: unknown) => {
  const code = String(Array.isArray(value) ? value[0] : value || '')
    .trim()
    .toUpperCase()
  return ALLOWED_STATUS.includes(code) ? code : ''
}
filters.approvalStatus = normalizeStatus(route.query.approvalStatus)
if (String(route.query.mineApproved || '') === '1') filters.mineApproved = true

const STATUS_TABS = [
  { value: '', label: '全部' },
  { value: 'PENDING', label: '待审批' },
  { value: 'APPROVED', label: '已通过' },
  { value: 'REJECTED', label: '已驳回' }
]

const STATUS_META: Record<
  string,
  { label: string; type: 'warning' | 'success' | 'danger' | 'info' }
> = {
  PENDING: { label: '待审批', type: 'warning' },
  APPROVED: { label: '已通过', type: 'success' },
  REJECTED: { label: '已驳回', type: 'danger' }
}
const statusMeta = (value: string) =>
  STATUS_META[String(value || '').toUpperCase()] || { label: value || '—', type: 'info' as const }

const load = async () => {
  loading.value = true
  try {
    const data = await listProjectApprovals({
      pageNum: page.pageNum,
      pageSize: page.pageSize,
      approvalStatus: filters.approvalStatus || undefined,
      keyword: filters.keyword.trim() || undefined,
      mineApproved: filters.mineApproved || undefined
    })
    rows.value = (data.list || []) as ProjectApprovalItem[]
    total.value = Number(data.total || 0)
    markLoaded()
  } finally {
    loading.value = false
  }
}

const { markLoaded } = useKeepAliveRefresh(load)

const search = () => {
  page.pageNum = 1
  void load()
}

const reset = () => {
  filters.keyword = ''
  filters.approvalStatus = ''
  filters.mineApproved = false
  page.pageNum = 1
  void load()
}

const selectStatus = (value: string) => {
  if (filters.approvalStatus === value) return
  filters.approvalStatus = value
  search()
}

const openDetail = (row: any) => {
  const id = String(row?.projectId || '')
  if (!id) return
  void router.push({ path: `/projects/${id}` })
}

/** 页面被 keep-alive 缓存时，工作台快捷入口带参数再次进入仍能切到对应状态。 */
watch(
  () => route.query.approvalStatus,
  (value) => {
    if (route.path !== '/approvals') return
    const next = normalizeStatus(value)
    if (next === filters.approvalStatus) return
    filters.approvalStatus = next
    page.pageNum = 1
    void load()
  }
)
watch(
  () => route.query.mineApproved,
  (value) => {
    if (route.path !== '/approvals') return
    const next = String(Array.isArray(value) ? value[0] : value || '') === '1'
    if (next === filters.mineApproved) return
    filters.mineApproved = next
    page.pageNum = 1
    void load()
  }
)

let stalePending = false
const onPageStale = (event: Event) => {
  const target = String((event as CustomEvent<{ path?: string }>).detail?.path || '')
  if (target !== '/approvals') return
  if (route.path === '/approvals') {
    void load()
    return
  }
  stalePending = true
}

onMounted(() => {
  window.addEventListener(PAGE_STALE_EVENT, onPageStale)
  void load()
})
onActivated(() => {
  if (!stalePending) return
  stalePending = false
  void load()
})
onUnmounted(() => window.removeEventListener(PAGE_STALE_EVENT, onPageStale))
</script>

<template>
  <div class="pms-page approval-page">
    <div class="pms-card">
      <div class="head-card">
        <div class="head-main">
          <h2>项目审批</h2>
          <p>集中查看立项审批记录；待审批项目可进入详情完善立项信息后审批通过或驳回</p>
        </div>
        <el-button
          circle
          :icon="RefreshCw"
          :loading="loading"
          title="刷新列表"
          @click="load"
        />
      </div>

      <div class="type-tabs">
        <button
          v-for="item in STATUS_TABS"
          :key="item.value || 'ALL'"
          type="button"
          :class="{ 'is-active': filters.approvalStatus === item.value }"
          @click="selectStatus(item.value)"
        >
          {{ item.label }}
        </button>
      </div>

      <div class="toolbar">
        <el-checkbox
          v-if="canApproveProject"
          v-model="filters.mineApproved"
          @change="search"
        >
          只看我审批过
        </el-checkbox>
        <el-input
          v-model="filters.keyword"
          class="search-input"
          placeholder="搜索项目名称 / 编号"
          clearable
          :prefix-icon="Search"
          @keyup.enter="search"
        />
        <el-button type="primary" @click="search">查询</el-button>
        <el-button @click="reset">重置</el-button>
      </div>

      <el-table v-loading="loading" :data="rows" size="small" row-key="projectId">
        <el-table-column label="项目" min-width="220">
          <template #default="{ row }">
            <div class="project-cell">
              <button type="button" class="project-link" @click="openDetail(row)">
                {{ row.projectName || '未命名项目' }}
              </button>
              <span class="project-code">{{ row.projectCode || '—' }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="提交人" width="120" show-overflow-tooltip>
          <template #default="{ row }">{{ row.submitterName || '—' }}</template>
        </el-table-column>
        <el-table-column label="提交时间" width="150">
          <template #default="{ row }">{{ row.submitTime || '—' }}</template>
        </el-table-column>
        <el-table-column label="审批状态" width="110">
          <template #default="{ row }">
            <el-tag size="small" :type="statusMeta(row.approvalStatus).type">
              {{ statusMeta(row.approvalStatus).label }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="审批人" width="110" show-overflow-tooltip>
          <template #default="{ row }">{{ row.approverName || '—' }}</template>
        </el-table-column>
        <el-table-column label="审批时间" width="150">
          <template #default="{ row }">{{ row.approveTime || '—' }}</template>
        </el-table-column>
        <el-table-column label="审批意见" min-width="200" show-overflow-tooltip>
          <template #default="{ row }">{{ row.reason || '—' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="110" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDetail(row)">
              {{ row.canApprove ? '去审批' : '查看' }}
            </el-button>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty description="暂无审批记录" :image-size="72" />
        </template>
      </el-table>

      <el-pagination
        v-model:current-page="page.pageNum"
        v-model:page-size="page.pageSize"
        :total="total"
        :page-sizes="[10, 20, 50]"
        layout="total, sizes, prev, pager, next"
        class="pager"
        @current-change="load"
        @size-change="search"
      />
    </div>
  </div>
</template>

<style scoped>
.head-card {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.head-main h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--pms-text);
}

.head-main p {
  margin: 6px 0 0;
  font-size: 12.5px;
  color: var(--pms-text-3);
}

.type-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--pms-line-soft);
}

.type-tabs button {
  height: 30px;
  padding: 0 12px;
  border: 1px solid transparent;
  border-radius: 999px;
  background: transparent;
  color: var(--pms-text-2);
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    color 0.16s ease;
}

.type-tabs button:hover {
  background: #f3f6fb;
  color: var(--pms-text);
}

.type-tabs button.is-active {
  border-color: var(--pms-brand-line);
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.search-input {
  width: 260px;
}

.project-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.project-link {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--pms-text);
  font: inherit;
  font-weight: 600;
  text-align: left;
  cursor: pointer;
}

.project-link:hover {
  color: var(--pms-primary-deep);
}

.project-code {
  font-size: 12px;
  color: var(--pms-text-3);
}

.pager {
  margin-top: 12px;
  justify-content: flex-end;
}

@media (max-width: 768px) {
  .search-input {
    width: 100%;
  }
}
</style>
