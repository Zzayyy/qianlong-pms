<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, RefreshCw, Search, X } from 'lucide-vue-next'
import {
  changeIssueStatus,
  deleteIssue,
  issueOptions,
  listIssues,
  updateIssue,
  type IssueFormOptions,
  type IssueItem
} from '@/api'
import { htmlToText } from '@/utils/richText'
import { ISSUE_REJECT_OPTIONS, ISSUE_REJECT_SOURCE, ISSUE_RESOLUTION, dictOf, type DictItem } from '@/utils/dict'
import { useUserStore } from '@/stores/user'
import { useKeepAliveRefresh } from '@/utils/keepAlive'
import IssueRejectDialog from '@/components/IssueRejectDialog.vue'
import IssueExpectDateDialog from '@/components/IssueExpectDateDialog.vue'

defineOptions({ name: 'IssuesPage' })

const route = useRoute()
const router = useRouter()
const store = useUserStore()

/** 类型由路由 meta 决定：/bugs 与 /prod-issues 共用这一个页面。 */
const mountedIssueType = String(route.meta.issueType || 'BUG').toUpperCase()
const issueType = computed(() => mountedIssueType)
const isProd = computed(() => issueType.value === 'PROD')
const listPath = computed(() => (isProd.value ? '/prod-issues' : '/bugs'))
const pageTitle = computed(() => (isProd.value ? '生产问题' : 'Bug 列表'))
const pageDesc = computed(() =>
  isProd.value
    ? '项目上线或交付后在真实环境出现的问题，登记后跟进到关闭'
    : '开发、测试、验收阶段发现的功能缺陷，登记后跟进到关闭'
)

const SEVERITY: Record<string, { label: string; type: 'info' | 'success' | 'warning' | 'danger' }> = {
  LOW: { label: '低', type: 'info' },
  MEDIUM: { label: '中', type: 'warning' },
  HIGH: { label: '高', type: 'danger' },
  URGENT: { label: '紧急', type: 'danger' }
}
const PRIORITY: Record<string, string> = { LOW: '低', MEDIUM: '中', HIGH: '高' }
const STATUS: Record<
  string,
  { label: string; type: 'primary' | 'info' | 'success' | 'warning' | 'danger' }
> = {
  OPEN: { label: '待处理', type: 'primary' },
  CLOSED: { label: '已关闭', type: 'success' }
}

const severityMeta = (value: string) => SEVERITY[value] || SEVERITY.MEDIUM
const statusMeta = (value: string): DictItem =>
  STATUS[value] || { label: value || '—', type: 'info' }
/** 已关闭问题展示关闭结论；未关闭统一显示真实状态。 */
const stateMeta = (row: any) =>
  row.status === 'CLOSED' && row.resolution
    ? dictOf(ISSUE_RESOLUTION, row.resolution)
    : statusMeta(row.status)

/** 驳回标记：待处理中被退回返工的附注，不顶替真实状态。 */
const isRejected = (row: any) => row.status !== 'CLOSED' && Boolean(row.rejectSource)
const rejectMeta = (row: any) => dictOf(ISSUE_REJECT_SOURCE, row.rejectSource)

/** 状态筛选：已关闭按结论拆开，驳回按驳回方拆开（Bug 只有测试一种）。 */
const STATUS_FILTERS = computed(() => {
  const rejectFilters = (ISSUE_REJECT_OPTIONS[issueType.value] || []).map((code) => ({
    value: `REJECTED:${code}`,
    label: ISSUE_REJECT_SOURCE[code]?.label || code
  }))
  return [
    { value: 'OPEN', label: '待处理' },
    // 生产问题有券商 / 运维两个驳回方，保留一个「全部驳回」入口
    ...(isProd.value ? [{ value: 'REJECTED', label: '被驳回待返工' }] : []),
    ...rejectFilters,
    { value: 'CLOSED', label: '已关闭（全部）' },
    { value: 'CLOSED:FIXED', label: '已解决' },
    { value: 'CLOSED:REJECTED', label: '不予处理' },
    { value: 'CLOSED:DUPLICATE', label: '重复' },
    { value: 'CLOSED:CANNOT_REPRO', label: '无法复现' },
    { value: 'CLOSED:DEFERRED', label: '遗留' }
  ]
})

const options = ref<IssueFormOptions>({
  projects: [],
  products: [],
  users: [],
  types: [],
  statuses: [],
  severities: [],
  priorities: [],
  canManage: false
})

const rows = ref<IssueItem[]>([])
const total = ref(0)
const page = ref({ pageNum: 1, pageSize: 10 })
const loading = ref(false)
const keyword = ref('')
const filterProject = ref('')
/** 产品筛选：仅生产问题有产品归属 */
const filterProduct = ref('')
const filterStatus = ref('')
const filterSeverity = ref('')
/** 预计完成筛选：空=全部，overdue=仅看逾期，unset=仅看未设置（均只针对未关闭） */
const filterExpect = ref('')
/** 列表排序：默认 / 严重度优先 / 逾期优先 / 预计完成近 / 最近更新 */
const SORT_OPTIONS = [
  { value: 'default', label: '默认' },
  { value: 'severity', label: '严重度优先' },
  { value: 'overdue', label: '逾期优先' },
  { value: 'due', label: '预计完成升序' },
  { value: 'updated', label: '最近更新' }
]
const rawSortMode = String(route.query.sort || '')
const sortMode = ref(SORT_OPTIONS.some((o) => o.value === rawSortMode) ? rawSortMode : 'default')
/** 列表视角：默认「指派给我」，个人待办优先；全部作为全局兜底放在最后。 */
const scope = ref<'ALL' | 'MINE_OWNER' | 'MINE_REPORTER' | 'MINE_CLOSED'>('MINE_OWNER')
/** 工作台统计卡下钻：?scope=MINE_OWNER&status=OPEN 或 ?scope=ALL&status=OPEN 精确落到对应范围。 */
const rawScope = String(route.query.scope || '')
if (['ALL', 'MINE_OWNER', 'MINE_REPORTER', 'MINE_CLOSED'].includes(rawScope)) {
  scope.value = rawScope as typeof scope.value
}
filterProject.value = String(route.query.projectId || '').trim()
const rawStatus = String(route.query.status || '').toUpperCase()
if (['OPEN', 'CLOSED'].includes(rawStatus)) {
  filterStatus.value = rawStatus
}

/**
 * 工作画像「查看全部」带过来的人员筛选：不落当前登录人，直接查指定人员的
 * 负责（ownerId）或解决（resolvedById）记录，列表顶部显示可清除的筛选条。
 */
const rawPersonId = String(route.query.personId || '').trim()
const personFilter = ref<{ id: string; name: string; mode: 'owner' | 'resolved' } | null>(
  rawPersonId
    ? {
        id: rawPersonId,
        name: String(route.query.personName || ''),
        mode: route.query.personMode === 'resolved' ? 'resolved' : 'owner'
      }
    : null
)

/** 由我解决 = 解决人是我（关闭时写入），状态筛选固定为已关闭；指定人员筛选时不锁状态。 */
const statusLocked = computed(() => !personFilter.value && scope.value === 'MINE_CLOSED')

const canManage = computed(() => Boolean(options.value.canManage))
const me = computed(() => String(store.profile?.id || ''))
/** 提报人、负责人、问题管理员可编辑/流转/删除。 */
const canEditRow = (row: any) =>
  canManage.value ||
  String(row.reporterId || '') === me.value ||
  String(row.ownerId || '') === me.value

/** 驳回只给提报人 / 问题管理员：负责人不能自己交付、自己验收。 */
const canRejectRow = (row: any) =>
  Boolean(row.rejectable) &&
  (canManage.value ||
    (String(row.reporterId || '') === me.value && String(row.ownerId || '') !== me.value))

/** 预计处理完成时间：负责人 / 问题管理员可设，未指派时提报人可临时填；关闭后锁定。 */
const canEditExpectRow = (row: any) => {
  if (!row || row.status === 'CLOSED') return false
  if (canManage.value) return true
  if (row.ownerId) return String(row.ownerId) === me.value
  return String(row.reporterId || '') === me.value
}

const loadOptions = async () => {
  try {
    options.value = await issueOptions()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

const load = async () => {
  /** 驳回不是独立状态：查待处理 + 驳回来源，`REJECTED:TEST` 可再按驳回方收窄。 */
  // el-select 清空后 v-model 可能拿到 undefined，先归一化为空串再判断
  const statusFilter = String(filterStatus.value || '')
  const rejectedOnly = statusFilter.startsWith('REJECTED')
  const [statusValue, resolutionValue] = statusFilter.split(':')
  const rejectSource = rejectedOnly && resolutionValue ? resolutionValue : undefined
  loading.value = true
  try {
    const data = await listIssues({
      issueType: issueType.value,
      pageNum: page.value.pageNum,
      pageSize: page.value.pageSize,
      keyword: keyword.value.trim() || undefined,
      projectId: filterProject.value || undefined,
      productId: filterProduct.value || undefined,
      status: statusLocked.value
        ? 'CLOSED'
        : rejectedOnly
          ? 'OPEN'
          : statusValue || undefined,
      resolution: statusLocked.value || rejectedOnly ? undefined : resolutionValue || undefined,
      rejected: rejectedOnly || undefined,
      rejectSource,
      severity: filterSeverity.value || undefined,
      overdue: filterExpect.value === 'overdue' || undefined,
      expectUnset: filterExpect.value === 'unset' || undefined,
      sort: sortMode.value,
      ownerId: personFilter.value
        ? personFilter.value.mode === 'owner'
          ? personFilter.value.id
          : undefined
        : scope.value === 'MINE_OWNER'
          ? me.value
          : undefined,
      reporterId: scope.value === 'MINE_REPORTER' ? me.value : undefined,
      resolvedById: personFilter.value
        ? personFilter.value.mode === 'resolved'
          ? personFilter.value.id
          : undefined
        : scope.value === 'MINE_CLOSED'
          ? me.value
          : undefined
    })
    rows.value = (data.list || []) as IssueItem[]
    total.value = Number(data.total || 0)
    markLoaded()
  } finally {
    loading.value = false
  }
}

/** 日期时间只显示到分钟，避免列表里出现秒和 T。 */
const timeText = (value: unknown) => {
  const text = String(value || '').replace('T', ' ').trim()
  return text ? text.slice(0, 16) : '—'
}

/** 预计完成超期天数：仅未关闭且预计完成日早于今天的按天计。 */
const expectOverdueDays = (row: any) => {
  if (!row || row.status === 'CLOSED' || !row.expectFinishDate) return 0
  const due = Date.parse(`${String(row.expectFinishDate).slice(0, 10)}T23:59:59`)
  if (!Number.isFinite(due)) return 0
  const diff = Date.now() - due
  return diff > 0 ? Math.ceil(diff / 86400000) : 0
}

/** 处理时间：系统在关闭时自动写入；悬停显示用时，短于一小时也说得清。 */
const processingHint = (row: any) => {
  if (!row.closeDate) return ''
  const start = Date.parse(String(row.foundDate || row.createTime || '').replace(' ', 'T'))
  const end = Date.parse(String(row.closeDate).replace(' ', 'T'))
  if (!start || !end || end < start) return ''
  const hours = (end - start) / 3600000
  if (hours < 1) return '处理用时不足 1 小时'
  if (hours < 24) return `处理用时 ${Math.round(hours)} 小时`
  return `处理用时 ${Math.round(hours / 24)} 天`
}

/** 筛选变化回到第一页（服务端筛选）。 */
const onSearch = () => {
  page.value.pageNum = 1
  load()
}

/**
 * 从工作台 / 工作画像等带参数进入时同步下钻条件（keep-alive 缓存命中也生效）。
 * 无参数返回（如详情点返回）保持原有筛选与分页不变。
 */
const applyRouteQuery = () => {
  const rawScopeValue = String(route.query.scope || '')
  scope.value = ['ALL', 'MINE_OWNER', 'MINE_REPORTER', 'MINE_CLOSED'].includes(rawScopeValue)
    ? (rawScopeValue as typeof scope.value)
    : 'MINE_OWNER'
  filterProject.value = String(route.query.projectId || '').trim()
  const statusValue = String(route.query.status || '').toUpperCase()
  filterStatus.value = ['OPEN', 'CLOSED'].includes(statusValue) ? statusValue : ''
  const personId = String(route.query.personId || '').trim()
  personFilter.value = personId
    ? {
        id: personId,
        name: String(route.query.personName || ''),
        mode: route.query.personMode === 'resolved' ? 'resolved' : 'owner'
      }
    : null
  const rawSort = String(route.query.sort || '')
  sortMode.value = SORT_OPTIONS.some((o) => o.value === rawSort) ? rawSort : 'default'
}

watch(
  () => [
    route.query.scope,
    route.query.status,
    route.query.projectId,
    route.query.personId,
    route.query.personName,
    route.query.personMode,
    route.query.sort
  ],
  () => {
    if (route.path !== listPath.value) return
    if (
      !route.query.scope &&
      !route.query.status &&
      !route.query.projectId &&
      !route.query.personId &&
      !route.query.sort
    ) {
      return
    }
    keyword.value = ''
    filterProject.value = ''
    filterProduct.value = ''
    filterSeverity.value = ''
    filterExpect.value = ''
    sortMode.value = 'default'
    applyRouteQuery()
    page.value.pageNum = 1
    load()
  }
)

/** 列表页被 keep-alive 缓存：从详情返回保留筛选分页；超过 60 秒再静默重拉。 */
const { markLoaded } = useKeepAliveRefresh(load)

/** 切换视角：由我解决时锁定状态为已关闭，切走时把锁定值还原。 */
const onScopeChange = () => {
  const current = String(filterStatus.value || '')
  if (statusLocked.value) {
    filterStatus.value = 'CLOSED'
  } else if (current.startsWith('CLOSED')) {
    filterStatus.value = ''
  }
  onSearch()
}

const resetFilters = () => {
  keyword.value = ''
  filterProject.value = ''
  filterProduct.value = ''
  filterStatus.value = ''
  filterSeverity.value = ''
  filterExpect.value = ''
  sortMode.value = 'default'
  scope.value = 'MINE_OWNER'
  if (personFilter.value) {
    personFilter.value = null
    router.replace({ path: route.path, query: {} })
  }
  onSearch()
}

/** 清除工作画像带来的「指定人员」筛选，恢复默认的指派给我视角。 */
const clearPersonFilter = () => {
  personFilter.value = null
  router.replace({ path: route.path, query: {} })
  page.value.pageNum = 1
  load()
}

/** 个人视角空状态：一键切回全部，避免误以为模块没有数据。 */
const viewAll = () => {
  if (statusLocked.value) filterStatus.value = ''
  scope.value = 'ALL'
  page.value.pageNum = 1
  load()
}

/** 空状态文案：个人视角说清楚“只是我这里没有”，有筛选时说明是筛选问题。 */
const hasFilters = computed(
  () =>
    Boolean(
      keyword.value ||
        filterProject.value ||
        filterProduct.value ||
        filterSeverity.value ||
        filterExpect.value
    ) ||
    (!statusLocked.value && Boolean(filterStatus.value))
)

const emptyText = computed(() => {
  if (hasFilters.value) return '当前筛选下没有问题'
  if (personFilter.value) {
    return personFilter.value.mode === 'resolved'
      ? '该人员暂未解决过问题'
      : '该人员暂无负责的问题'
  }
  if (scope.value === 'MINE_OWNER') return '没有指派给你的问题'
  if (scope.value === 'MINE_REPORTER') return '暂无你提的问题'
  if (scope.value === 'MINE_CLOSED') return '暂无你解决的问题'
  return `暂无${isProd.value ? '生产问题' : 'Bug'}`
})

const onSizeChange = () => {
  page.value.pageNum = 1
  load()
}

/**
 * 分页省略号按钮：Element Plus 默认只前进 pagerCount-2 页，会落到当前已显示的页码上
 * （如第 1 页点 » 只到第 6 页）。这里改为跳到当前可见页码范围之外的相邻一页。
 */
const onPagerMoreClick = (event: MouseEvent) => {
  const target = event.target as Element | null
  const more = target?.closest?.('.btn-quicknext, .btn-quickprev') as HTMLElement | null
  if (!more) return
  const pager = more.closest('.el-pager')
  if (!pager) return
  const totalPages = Math.max(1, Math.ceil(total.value / page.value.pageSize))
  const numbers = Array.from(pager.querySelectorAll<HTMLElement>('li.number'))
    .map((el) => Number(el.textContent))
    .filter((n) => Number.isFinite(n))
  const middle = numbers.filter((n) => n !== 1 && n !== totalPages)
  const forward = more.classList.contains('btn-quicknext')
  const raw = forward
    ? (middle.length ? Math.max(...middle) : 1) + 1
    : (middle.length ? Math.min(...middle) : totalPages) - 1
  const next = Math.min(Math.max(raw, 1), totalPages)
  event.preventDefault()
  event.stopPropagation()
  if (next === page.value.pageNum) return
  page.value.pageNum = next
  load()
}

/* 新建 / 编辑：改为独立页面，描述里要能放大贴图标注 */
const openCreate = () => {
  router.push(`${listPath.value}/new`)
}

const openEdit = (row: any) => {
  router.push(`${listPath.value}/${row.id}/edit`)
}

/** 查看详情：独立页面，可刷新、可分享。 */
const viewDetail = (row: any) => router.push(`${listPath.value}/${row.id}`)

/** 操作列状态按钮：待处理直接关闭（带结论），已关闭可重开。 */
const nextStatus = (row: any) => (row.status === 'OPEN' ? 'CLOSED' : 'OPEN')
const statusActionLabel = (row: any) => (row.status === 'OPEN' ? '关闭' : '重开')
const onRowCommand = (command: string, row: any) => {
  if (command === 'edit') openEdit(row)
  else if (command === 'reject') openReject(row)
  else if (command === 'delete') void remove(row)
}

const setStatus = async (row: any, status: string, resolution = '') => {
  try {
    await changeIssueStatus(String(row.id), status, resolution)
    ElMessage.success(
      status === 'CLOSED'
        ? `已关闭（${dictOf(ISSUE_RESOLUTION, resolution).label}）`
        : '状态已更新'
    )
    await load()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

/* ------------------------------ 预计处理完成时间快捷设置 ------------------------------ */

const expectVisible = ref(false)
const expectSaving = ref(false)
const expectTarget = ref<any>(null)
const expectDialogTitle = computed(() =>
  expectTarget.value?.expectFinishDate ? '修改预计处理完成时间' : '设置预计处理完成时间'
)
const expectDialogHint = '保存或调整后将通知提报人；仅负责人或问题管理员可修改。'

const openExpectDialog = (row: any) => {
  if (!canEditExpectRow(row)) {
    ElMessage.warning('仅负责人或问题管理员可修改预计处理完成时间')
    return
  }
  expectTarget.value = row
  expectVisible.value = true
}

const saveExpectDate = async (date: string) => {
  const row = expectTarget.value
  if (!row || expectSaving.value) return
  expectSaving.value = true
  let saved = false
  try {
    await updateIssue(String(row.id), { expectFinishDate: date })
    saved = true
    expectVisible.value = false
    const notifyReporter = String(row.reporterId || '') !== me.value
    ElMessage.success(
      notifyReporter ? '预计处理完成时间已更新，已通知提报人' : '预计处理完成时间已更新'
    )
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    expectSaving.value = false
    if (saved) await load()
  }
}

const remove = async (row: any) => {
  try {
    await ElMessageBox.confirm(`确认删除「${row.title}」？`, '删除问题', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await deleteIssue(String(row.id))
    ElMessage.success('问题已删除')
    await load()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

/* 驳回：弹窗内选择驳回类型（Bug 测试 / 生产问题券商或运维）并填写原因 */
const rejectVisible = ref(false)
const rejectRow = ref<IssueItem | null>(null)

const openReject = (row: any) => {
  rejectRow.value = row
  rejectVisible.value = true
}

const onRejectSuccess = async () => {
  rejectRow.value = null
  await load()
}

let resizeHandler: (() => void) | null = null
const isNarrow = ref(false)
const syncWidth = () => {
  isNarrow.value = window.innerWidth <= 768
}

onMounted(async () => {
  syncWidth()
  resizeHandler = syncWidth
  window.addEventListener('resize', resizeHandler)
  // 筛选项与列表分页互不依赖，并行请求
  await Promise.all([loadOptions(), load()])
})

onUnmounted(() => {
  if (resizeHandler) window.removeEventListener('resize', resizeHandler)
})
</script>

<template>
  <div v-loading="loading" class="pms-page">
    <div class="pms-card">
      <div class="head-card">
        <div class="head-main">
          <h2>{{ pageTitle }}</h2>
          <p>{{ pageDesc }}</p>
        </div>
        <div class="head-actions">
          <el-button
            circle
            :icon="RefreshCw"
            :loading="loading"
            title="刷新列表"
            @click="load"
          />
          <el-button type="primary" :icon="Plus" @click="openCreate">
            提交{{ isProd ? '生产问题' : 'Bug' }}
          </el-button>
        </div>
      </div>

      <div class="toolbar">
        <div v-if="personFilter" class="person-filter">
          <span class="person-filter-label">
            {{ personFilter.mode === 'resolved' ? '解决人' : '负责人' }}
          </span>
          <b class="person-filter-name">{{ personFilter.name || '指定人员' }}</b>
          <button type="button" class="person-filter-clear" aria-label="清除人员筛选" @click="clearPersonFilter">
            <X :size="13" :stroke-width="2" />
          </button>
        </div>
        <el-radio-group v-else v-model="scope" class="scope-tabs" @change="onScopeChange">
          <el-radio-button value="MINE_OWNER">指派给我</el-radio-button>
          <el-radio-button value="MINE_REPORTER">我提的</el-radio-button>
          <el-radio-button value="MINE_CLOSED">由我解决</el-radio-button>
          <el-radio-button value="ALL" class="scope-all">全部</el-radio-button>
        </el-radio-group>
        <span class="toolbar-divider" aria-hidden="true"></span>
        <el-select
          v-model="filterProject"
          class="filter-project"
          placeholder="全部项目"
          clearable
          filterable
          @change="onSearch"
        >
          <el-option
            v-for="item in options.projects"
            :key="String(item.id)"
            :label="item.projectName"
            :value="String(item.id)"
          />
        </el-select>
        <el-select
          v-if="isProd"
          v-model="filterProduct"
          class="filter-product"
          placeholder="全部产品"
          clearable
          filterable
          @change="onSearch"
        >
          <el-option
            v-for="item in options.products"
            :key="String(item.id)"
            :label="item.productName"
            :value="String(item.id)"
          />
        </el-select>
        <el-select
          v-model="filterStatus"
          class="filter-status"
          placeholder="全部状态"
          clearable
          :disabled="statusLocked"
          @change="onSearch"
        >
          <el-option
            v-for="item in STATUS_FILTERS"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
        <el-select
          v-model="filterSeverity"
          class="filter-severity"
          placeholder="全部严重程度"
          clearable
          @change="onSearch"
        >
          <el-option
            v-for="(meta, value) in SEVERITY"
            :key="value"
            :label="meta.label"
            :value="value"
          />
        </el-select>
        <el-select
          v-model="filterExpect"
          class="filter-expect"
          placeholder="全部预计完成"
          clearable
          @change="onSearch"
        >
          <el-option label="仅看逾期" value="overdue" />
          <el-option label="仅看未设置" value="unset" />
        </el-select>
        <el-select
          v-model="sortMode"
          class="filter-sort"
          placeholder="排序方式"
          @change="onSearch"
        >
          <el-option
            v-for="item in SORT_OPTIONS"
            :key="item.value"
            :label="`排序：${item.label}`"
            :value="item.value"
          />
        </el-select>
        <div class="toolbar-search">
          <el-input
            v-model="keyword"
            class="filter-keyword"
            placeholder="搜索编号 / 标题 / 描述"
            :prefix-icon="Search"
            clearable
            @keyup.enter="onSearch"
            @clear="onSearch"
          />
          <el-button type="primary" @click="onSearch">查询</el-button>
          <el-button @click="resetFilters">重置</el-button>
        </div>
      </div>
      <el-table :data="rows" row-key="id" size="small" :empty-text="`暂无${pageTitle}`">
        <template #empty>
          <div class="empty-scope">
            <el-empty :image-size="60" :description="emptyText" />
            <el-button v-if="hasFilters" link type="primary" @click="resetFilters">
              清除筛选
            </el-button>
            <el-button v-else-if="scope !== 'ALL'" link type="primary" @click="viewAll">
              查看全部{{ isProd ? '生产问题' : 'Bug' }}
            </el-button>
          </div>
        </template>
        <el-table-column label="编号" width="116">
          <template #default="{ row }">
            <el-button
              link
              type="primary"
              class="num-cell"
              :title="row.issueNo || '—'"
              @click="viewDetail(row)"
            >
              {{ row.issueNo || '—' }}
            </el-button>
          </template>
        </el-table-column>
        <el-table-column label="问题" min-width="220">
          <template #default="{ row }">
            <el-button link type="primary" class="cell-title" @click="viewDetail(row)">
              {{ row.title }}
            </el-button>
            <div v-if="htmlToText(row.description)" class="cell-sub">
              {{ htmlToText(row.description) }}
            </div>
          </template>
        </el-table-column>
        <el-table-column :label="isProd ? '项目 / 产品' : '项目'" min-width="130">
          <template #default="{ row }">
            <div class="cell-stack">
              <span
                class="text-line"
                :class="{ 'is-empty': !row.projectName }"
                :title="row.projectName || ''"
              >
                {{ row.projectName || '—' }}
              </span>
              <span
                v-if="isProd"
                class="text-line is-sub"
                :class="{ 'is-empty': !row.productName }"
                :title="`${row.productName || ''}${row.productVersion ? ` · ${row.productVersion}` : ''}`"
              >
                {{ row.productName || '—' }}
                <template v-if="row.productVersion"> · {{ row.productVersion }}</template>
              </span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="等级" width="92">
          <template #default="{ row }">
            <div class="cell-stack level-cell">
              <el-tag size="small" :type="severityMeta(row.severity).type" effect="plain">
                {{ severityMeta(row.severity).label }}
              </el-tag>
              <span class="priority-line">
                优先级 {{ PRIORITY[row.priority] || row.priority || '—' }}
              </span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="120">
          <template #default="{ row }">
            <div class="status-cell">
              <el-tag size="small" :type="stateMeta(row).type">
                {{ stateMeta(row).label }}
              </el-tag>
              <el-tag
                v-if="isRejected(row)"
                size="small"
                :type="rejectMeta(row).type"
                :title="row.rejectReason || ''"
              >
                {{ rejectMeta(row).label }}
              </el-tag>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="负责 / 提报" width="110">
          <template #default="{ row }">
            <div class="cell-stack">
              <span class="person-line">
                <em>负责</em>
                <span class="person-name" :title="row.ownerName || '未指派'">
                  {{ row.ownerName || '未指派' }}
                </span>
              </span>
              <span class="person-line is-muted">
                <em>提报</em>
                <span class="person-name" :title="row.reporterName || '—'">
                  {{ row.reporterName || '—' }}
                </span>
              </span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="预计完成" width="104">
          <template #default="{ row }">
            <div
              v-if="row.expectFinishDate"
              class="due-cell"
              :class="{ 'is-overdue': expectOverdueDays(row) > 0 }"
            >
              <button
                v-if="canEditExpectRow(row)"
                type="button"
                class="due-link"
                title="修改预计处理完成时间"
                @click="openExpectDialog(row)"
              >
                <span class="due-date">{{ row.expectFinishDate }}</span>
              </button>
              <span v-else class="due-date">{{ row.expectFinishDate }}</span>
              <span v-if="expectOverdueDays(row) > 0" class="overdue-tag">
                超期 {{ expectOverdueDays(row) }} 天
              </span>
            </div>
            <button
              v-else-if="canEditExpectRow(row)"
              type="button"
              class="due-set"
              @click="openExpectDialog(row)"
            >
              设置
            </button>
            <span v-else class="date-line is-empty">未设置</span>
          </template>
        </el-table-column>
        <el-table-column label="发现 / 处理" width="168">
          <template #default="{ row }">
            <div class="cell-stack">
              <span class="date-line" :class="{ 'is-empty': !row.foundDate }">
                <em>发现</em>{{ timeText(row.foundDate) }}
              </span>
              <span
                class="date-line"
                :class="{ 'is-empty': !row.closeDate }"
                :title="processingHint(row)"
              >
                <em>处理</em>{{ timeText(row.closeDate) }}
              </span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="124" fixed="right">
          <template #default="{ row }">
            <div class="row-ops">
              <el-button link type="primary" @click="viewDetail(row)">详情</el-button>
              <template v-if="canEditRow(row)">
                <el-dropdown
                  v-if="nextStatus(row) === 'CLOSED'"
                  trigger="click"
                  @command="(value) => setStatus(row, 'CLOSED', value)"
                >
                  <el-button link type="primary">关闭</el-button>
                  <template #dropdown>
                    <el-dropdown-menu>
                      <el-dropdown-item
                        v-for="(meta, value) in ISSUE_RESOLUTION"
                        :key="value"
                        :command="value"
                      >
                        {{ meta.label }}
                      </el-dropdown-item>
                    </el-dropdown-menu>
                  </template>
                </el-dropdown>
                <el-button
                  v-else
                  link
                  type="primary"
                  @click="setStatus(row, nextStatus(row))"
                >
                  {{ statusActionLabel(row) }}
                </el-button>
                <el-dropdown
                  trigger="click"
                  @command="(command) => onRowCommand(String(command), row)"
                >
                  <el-button link type="primary">更多</el-button>
                  <template #dropdown>
                    <el-dropdown-menu>
                      <el-dropdown-item command="edit">编辑</el-dropdown-item>
                      <el-dropdown-item
                        v-if="row.status === 'CLOSED' && canRejectRow(row)"
                        command="reject"
                      >
                        驳回
                      </el-dropdown-item>
                      <el-dropdown-item v-if="row.canDelete" command="delete" divided>
                        删除
                      </el-dropdown-item>
                    </el-dropdown-menu>
                  </template>
                </el-dropdown>
              </template>
            </div>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination
        v-model:current-page="page.pageNum"
        v-model:page-size="page.pageSize"
        :total="total"
        :page-sizes="[10, 20, 50]"
        :layout="isNarrow ? 'prev, pager, next' : 'total, sizes, prev, pager, next, jumper'"
        @click.capture="onPagerMoreClick"
        @current-change="load"
        @size-change="onSizeChange"
      />
    </div>

    <IssueExpectDateDialog
      v-model="expectVisible"
      :date="expectTarget?.expectFinishDate || ''"
      :title="expectDialogTitle"
      :hint="expectDialogHint"
      :loading="expectSaving"
      @confirm="saveExpectDate"
    />

    <IssueRejectDialog
      v-model="rejectVisible"
      :issue-id="String(rejectRow?.id || '')"
      :issue-type="issueType"
      :issue-no="rejectRow?.issueNo"
      @success="onRejectSuccess"
    />
  </div>
</template>

<style scoped>
.head-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 14px;
  padding-bottom: 14px;
  border-bottom: 1px dashed var(--pms-line-soft);
}

.head-main h2 {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 4px;
  font-size: 16px;
  font-weight: 600;
  color: var(--pms-text);
}

/* 标题前的品牌渐变短竖条，给页面一个色彩起点 */
.head-main h2::before {
  content: '';
  flex: none;
  width: 4px;
  height: 15px;
  border-radius: 2px;
  background: var(--pms-brand-grad);
}

.head-main p {
  margin: 0;
  font-size: 12.5px;
  color: var(--pms-text-3);
}

.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}

/* 列表视角切换：主筛选入口，放大一档并与条件筛选区隔开 */
.scope-tabs :deep(.el-radio-button__inner) {
  padding: 8px 16px;
  font-size: 14px;
  font-weight: 500;
}

.toolbar-divider {
  flex: none;
  width: 1px;
  height: 18px;
  margin: 0 2px;
  background: var(--el-border-color);
}

/* 工作画像跳转来的「指定人员」筛选：保留品牌色标记，但和右侧下拉同高 */
.person-filter {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 32px;
  padding: 0 4px 0 10px;
  border: 1px solid var(--el-color-primary-light-7);
  border-radius: var(--pms-radius-sm);
  background: var(--pms-primary-weak);
  font-size: 12.5px;
  color: var(--pms-primary-deep);
}

.person-filter-label {
  color: var(--pms-primary-deep);
  opacity: 0.72;
}

.person-filter-name {
  max-width: 160px;
  overflow: hidden;
  font-weight: 600;
  color: var(--pms-primary-deep);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.person-filter-clear {
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  padding: 0;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--pms-primary-deep);
  cursor: pointer;
  transition:
    background-color 0.16s ease,
    color 0.16s ease;
}

.person-filter-clear:hover {
  background: rgba(53, 109, 243, 0.14);
  color: var(--pms-primary-strong);
}

/* 「全部」是全局兜底，和三个个人视角隔开，单独成一个入口 */
.scope-tabs :deep(.el-radio-button.scope-all) {
  margin-left: 6px;
}

.scope-tabs :deep(.el-radio-button.scope-all .el-radio-button__inner) {
  border-radius: var(--el-border-radius-base);
}

.empty-scope {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 6px 0 2px;
}

/* 搜索与查询按钮紧跟筛选条件，作为同一组操作；放不下时整组换行，避免按钮单独掉队 */
.toolbar-search {
  display: flex;
  align-items: center;
  gap: 8px;
}

.toolbar-search :deep(.el-button + .el-button) {
  margin-left: 0;
}

.filter-keyword {
  width: 200px;
}

.filter-project,
.filter-product {
  width: 160px;
}

.filter-status,
.filter-severity {
  width: 128px;
}

.filter-expect {
  width: 138px;
}

.filter-sort {
  width: 150px;
}

.cell-title {
  padding: 0;
  font-size: 13px;
  font-weight: 500;
  text-align: left;
}

.cell-sub {
  overflow: hidden;
  margin-top: 2px;
  font-size: 12px;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 状态 + 驳回标记：真实状态在前，被驳回时并排再放一个红标，窄列自动换行 */
.status-cell {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
}

/* 等级列：严重程度标签 + 优先级两行 */
.level-cell {
  align-items: flex-start;
  gap: 2px;
}

.priority-line {
  font-size: 11px;
  line-height: 1.3;
  color: var(--pms-text-3);
  white-space: nowrap;
}

/* 项目 / 产品、负责 / 提报：两行堆叠，超长省略并保留 title */
.text-line {
  overflow: hidden;
  font-size: 12.5px;
  line-height: 1.35;
  color: var(--pms-text-2);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.text-line.is-sub {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.text-line.is-empty {
  color: var(--pms-text-3);
}

.person-line {
  display: flex;
  align-items: baseline;
  gap: 4px;
  min-width: 0;
  font-size: 12.5px;
  line-height: 1.35;
  color: var(--pms-text);
}

.person-line em {
  flex: none;
  font-style: normal;
  font-size: 10.5px;
  color: var(--pms-text-3);
}

.person-line.is-muted {
  color: var(--pms-text-2);
}

.person-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 发现 / 处理双日期：标签 + 日期两行，空值弱化 */
.cell-stack {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.date-line {
  display: flex;
  align-items: baseline;
  gap: 6px;
  font-size: 12.5px;
  line-height: 1.35;
  color: var(--pms-text-2);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.date-line em {
  flex: none;
  font-style: normal;
  font-size: 10.5px;
  color: var(--pms-text-3);
}

.date-line.is-empty {
  color: var(--pms-text-3);
}

/* 预计完成：超期标红并附超期天数 */
.due-cell {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.due-date {
  font-size: 12.5px;
  line-height: 1.35;
  color: var(--pms-text-2);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.due-link {
  display: inline-flex;
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
}

.due-link:hover .due-date {
  color: var(--pms-primary-deep);
  text-decoration: underline;
}

.due-set {
  padding: 0;
  border: 0;
  background: transparent;
  font-size: 12.5px;
  color: var(--pms-primary);
  cursor: pointer;
}

.due-set:hover {
  color: var(--pms-primary-deep);
  text-decoration: underline;
}

.due-cell.is-overdue .due-date {
  color: var(--pms-danger);
  font-weight: 600;
}

.overdue-tag {
  font-size: 11px;
  line-height: 1.3;
  color: var(--pms-danger);
  white-space: nowrap;
}

.num-cell {
  padding: 0;
  font-size: 12.5px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

/* 操作列：一行排开，不再折行 */
.row-ops {
  display: flex;
  align-items: center;
  gap: 10px;
  white-space: nowrap;
}

.row-ops :deep(.el-button) {
  margin-left: 0;
  padding: 0;
  font-size: 12.5px;
}

:deep(.el-pagination) {
  margin-top: 12px;
  justify-content: flex-end;
}

@media (max-width: 768px) {
  .toolbar-search {
    width: 100%;
    flex-wrap: wrap;
  }

  .toolbar-divider {
    display: none;
  }

  .filter-keyword,
  .filter-project,
  .filter-product,
  .filter-status,
  .filter-severity,
  .filter-expect,
  .filter-sort {
    width: 100%;
  }
}
</style>
