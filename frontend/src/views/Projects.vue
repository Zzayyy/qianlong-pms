<script setup lang="ts">
defineOptions({ name: 'ProjectsPage' })
import { computed, nextTick, onActivated, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ArrowDown,
  ArrowLeft,
  Check,
  ChevronRight,
  ClipboardCheck,
  CloudUpload,
  Plus,
  RefreshCw,
  Search,
  Timer,
  X,
  Zap
} from 'lucide-vue-next'
import {
  addMember,
  approveProject,
  changeProjectPm,
  changeProjectStatus,
  changeRiskStatus,
  confirmWeekly,
  convertProjectAlert,
  createProject,
  createRisk,
  createStage,
  customerDetail,
  deleteProjectFile,
  deleteRisk,
  deleteStage,
  deptOptions,
  downloadProjectFile,
  generateWeekly,
  ignoreAllProjectAlerts,
  ignoreProjectAlert,
  listCustomers,
  listMembers,
  listProjectAlerts,
  listProducts,
  listProjects,
  listRequirements,
  listRisks,
  listStages,
  listWeeklies,
  projectActivities,
  projectAttachments,
  projectFileObjectUrl,
  projectDetail,
  projectDirectors,
  projectIssueStats,
  projectOptions,
  projectTeamWorklogs,
  rejectProject,
  removeMember,
  setProjectDirectors,
  setupProject,
  stageStatus,
  submitProject,
  updateProject,
  updateProjectMember,
  updateRisk,
  updateStage,
  updateWeekly,
  uploadProjectFile,
  userOptions,
  weeklyDetail,
  worklogDetail,
  type ProjectActivity,
  type ProjectIssueStats,
  type TeamWorklogSummary,
  type WeeklyItem
} from '@/api'
import ChangeBoard from '@/components/ChangeBoard.vue'
import PersonPicker from '@/components/PersonPicker.vue'
import WorklogDetailBody from '@/components/WorklogDetailBody.vue'
import { useUserStore } from '@/stores/user'
import { useKeepAliveRefresh } from '@/utils/keepAlive'
import { renderMarkdown, stripLeadingTitle } from '@/utils/markdown'
import { setPageTitle } from '@/utils/pageTitle'
import { goBackOr, notifyPageStale, previousPagePath } from '@/utils/navigation'
import { bumpProjectData, projectDataVersion } from '@/utils/projectData'
import { confirmWeeklyOverwrite, mondayOf, toWeekStart, weekLabelOf } from '@/utils/weekly'
import {
  ASSIGNABLE_MEMBER_ROLE,
  HEALTH_KEY,
  HEALTH_STATUS,
  ISSUE_REJECT_SOURCE,
  ISSUE_RESOLUTION,
  MEMBER_ROLE,
  NODE_STATUS,
  PROJECT_STATUS,
  PROJECT_SUSPEND_REASON,
  PROJECT_SUSPEND_REASON_OPTIONS,
  RISK_LEVEL,
  RISK_STATUS,
  dictOf,
  type DictItem
} from '@/utils/dict'

const store = useUserStore()
const route = useRoute()
const router = useRouter()

/**
 * 当前实例对应的项目 ID：详情页按路由 `path` 作 key 渲染，一个项目一个实例，
 * 因此这里在 setup 时取一次即可，不会随其它实例的路由切换而串味。
 */
const projectId = String(route.params.id || '')
const isDetailView = Boolean(projectId)
/** 本实例对应的路由地址，用作页面标题注册表的 key。 */
const pagePath = route.path

const rows = ref<any[]>([])
const total = ref(0)
const page = ref({ pageNum: 1, pageSize: 10 })
const keyword = ref('')
const deptFilter = ref('')
const pmFilter = ref('')
const healthFilter = ref('')
/** 列表排序：默认风险优先；终态项目始终沉底，由后端统一处理 */
const sortMode = ref('default')
const SORT_OPTIONS = [
  { value: 'default', label: '风险优先' },
  { value: 'updated', label: '最近更新' },
  { value: 'deadline', label: '计划结束日' },
  { value: 'created', label: '创建时间' }
]
const loading = ref(false)

/**
 * 项目范围视角：全部 / 我负责 / 我参与。
 * 只影响列表筛选，可见性仍由后端四维权限（成员、本部门、公开项目）决定。
 */
type ProjectScope = 'all' | 'pm' | 'member'
const SCOPE_OPTIONS: { key: ProjectScope; label: string }[] = [
  { key: 'all', label: '全部' },
  { key: 'pm', label: '我负责' },
  { key: 'member', label: '我参与' }
]
const scopeFilter = ref<ProjectScope>('all')

/**
 * 项目与当前用户的关系（后端 listProjects 随行下发 relation）：
 * 本部门可见/公开项目也会进列表，打标区分，避免误以为是自己的项目。
 */
const RELATION_META: Record<string, { label: string; type: 'primary' | 'success' | 'info' }> = {
  PM: { label: '我负责', type: 'primary' },
  MEMBER: { label: '我参与', type: 'success' },
  DEPT: { label: '同部门', type: 'info' },
  PUBLIC: { label: '公开', type: 'info' }
}
const relationMeta = (value: unknown) => RELATION_META[String(value || '')] || null

/* 组织基础数据：部门与人员（用于下拉选择） */
const depts = ref<any[]>([])
const users = ref<any[]>([])
/** 本项目可编辑：以后端按「全局权限点 + 本项目负责人」算出的结果为准。 */
const canEdit = computed(() => {
  if (detail.value.canEdit !== undefined) return Boolean(detail.value.canEdit)
  return store.has('project:edit') && Boolean(detail.value.canManage)
})
/**
 * 合同额属敏感字段：仅项目维护者与审批人可见，
 * 开发/测试/运维/销售等普通人员看不到（后端同样不下发该字段）。
 */
const canViewAmount = computed(() => {
  if (detail.value.canViewAmount !== undefined) return Boolean(detail.value.canViewAmount)
  return store.has('project:edit') || store.has('project:approve')
})
const canCreateProject = computed(() => store.has('project:create'))
const canCreateRetro = computed(() => store.has('project:create:retro'))
const canCreateDirect = computed(() => store.has('project:create:direct'))
const canCreateWorklog = computed(() => store.has('worklog:create'))
const canApproveProject = computed(() => store.has('project:approve'))
/** 审批中的「完善立项信息」需要同时具备审批和编辑权限（PMO/管理员）；公司领导只审批不改项目。 */
const canSetupProject = computed(() => canApproveProject.value && canEdit.value)
const canViewCustomers = computed(() => store.has('crm:customer:view'))
const canViewRequirements = computed(() => store.has('crm:opp:view'))
const canViewProducts = computed(() => store.has('crm:product:view'))
const canUploadDoc = computed(() => store.has('project:doc:upload'))
const canManageDoc = computed(() => store.has('project:doc:manage'))

const isNarrow = ref(false)
const syncWidth = () => {
  isNarrow.value = window.innerWidth <= 768
}

/** 雪花 ID 超出 JS 安全整数（后端以字符串返回），一律按字符串比较与透传。 */
const userName = (id: string | number) => {
  const hit = users.value.find((item) => String(item.id) === String(id))
  return hit ? hit.realName : String(id || '—')
}

const money = (value: unknown) => {
  const amount = Number(value || 0)
  return amount >= 10000 ? `${Math.round(amount / 1000) / 10} 万` : amount.toLocaleString()
}

/** 部门名：无组织数据权限时返回空串，调用处按需省略展示。 */
const deptName = (id: unknown) =>
  depts.value.find((item) => String(item.id) === String(id))?.deptName || ''

/** 状态编码 → 文案/颜色统一走 `@/utils/dict`，避免页面出现 NOT_STARTED 这类裸编码。 */
const statusMeta = (code: string) => dictOf(PROJECT_STATUS, code)
const suspendReasonText = (code: string) => dictOf(PROJECT_SUSPEND_REASON, code).label
const healthMeta = (code: string) => ({
  label: dictOf(HEALTH_STATUS, code).label,
  key: HEALTH_KEY[String(code || '')] || 'green'
})

const progressWidth = (row: any) => `${Math.min(Math.max(Number(row.progress || 0), 0), 100)}%`

/** 列表「当前阶段」的计划周期：同年只写一次年份，两端都没排期时显示「未排期」。 */
const currentStageRange = (row: any) => {
  const start = String(row.currentStageStart || '')
  const end = String(row.currentStageEnd || '')
  if (!start && !end) return '未排期'
  if (start && end && start.slice(0, 4) === end.slice(0, 4)) {
    return `${start}~${end.slice(5)}`
  }
  return `${start || '—'}~${end || '—'}`
}

/** 列表「当前阶段」副标题：状态(+进度) · 周期 · 负责人，压成一行。 */
const currentStageSummary = (row: any) => {
  const status = dictOf(NODE_STATUS, row.currentStageStatus).label
  const progress =
    row.currentStageStatus === 'IN_PROGRESS'
      ? ` ${Math.round(Number(row.currentStageProgress || 0))}%`
      : ''
  return `${status}${progress} · ${currentStageRange(row)} · ${row.currentStageOwner || '未指定'}`
}

/* 状态页签：分组值以逗号传给后端，避免一屏堆满筛选器 */
const TABS = [
  // APPROVED 仅为兼容历史/异常数据保留：审批通过与直接立项都会立即进入进行中
  { key: 'RUNNING', label: '进行中', status: 'APPROVED,IN_PROGRESS,SUSPENDED' },
  // 无草稿态：创建即提交审批，审批中页签只包含等待审批的项目
  { key: 'APPROVING', label: '审批中', status: 'APPROVING' },
  { key: 'DONE', label: '已完成', status: 'COMPLETED,ACCEPTED' },
  { key: 'ENDED', label: '已结束', status: 'CLOSED,TERMINATED,REJECTED' }
]
const tab = ref('RUNNING')
const activeStatus = computed(() => TABS.find((item) => item.key === tab.value)?.status || '')

/**
 * 看板「项目状态」钻取：`?status=IN_PROGRESS` 精确过滤单个状态。
 * 页签是分组维度，精确状态单独存一份，避免被分组口径收敛后看不出差异。
 */
const statusFilter = ref('')

/** 状态编码 → 所属分组页签，用于页签高亮对齐。 */
const tabOfStatus = (code: string) =>
  TABS.find((item) => item.status.split(',').includes(code))?.key || ''

const applyStatusFilter = (code: string) => {
  if (!code || !PROJECT_STATUS[code]) return
  statusFilter.value = code
  const matched = tabOfStatus(code)
  if (matched) tab.value = matched
}

const createVisible = ref(false)
/** 同一个弹窗承载两种模式：create=新建项目；setup=审批中由 PMO 一次性完善立项信息 */
const createMode = ref<'create' | 'setup'>('create')
const setupSaving = ref(false)
/**
 * 立项即按这几段建立阶段；阶段负责人默认取项目经理，可在同一界面改。
 * 「结项」是状态流转动作（标记完成）而不是阶段，故不再作为默认阶段。
 */
const DEFAULT_STAGES = ['设计', '开发', '测试', '交付', '在线问题修复']
/** 默认权重按阶段数均分，保持合计 100（后端计算进度时仍会归一化）。 */
const DEFAULT_STAGE_WEIGHT = Math.round((100 / DEFAULT_STAGES.length) * 100) / 100
const createOptions = ref({
  approvalEnabled: false,
  retroDays: 7,
  defaultDeptId: ''
})
const buildStageDrafts = (ownerId: string) =>
  DEFAULT_STAGES.map((stageName, index) => ({
    stageName,
    ownerId,
    weight: DEFAULT_STAGE_WEIGHT,
    seq: index + 1,
    planStart: '',
    planEnd: ''
  }))
const createForm = ref<any>({
  projectName: '',
  deptId: '',
  pmId: '',
  customerId: '',
  summary: '',
  requirementIds: [] as string[],
  productIds: [] as string[],
  contractAmount: 0,
  planHours: 0,
  planStart: '',
  planEnd: '',
  memberIds: [] as string[],
  /** 组内角色：userId -> 角色编码数组（一人可多角色），未指定按「成员」入组 */
  memberRoles: {} as Record<string, string[]>,
  directorIds: [] as string[],
  // 创建方式：NONE=直接立项 / RETRO=先开工后补审批 / PRE=先审批后开工
  approvalMode: 'NONE' as 'NONE' | 'RETRO' | 'PRE',
  stages: [] as any[]
})
/** 用户手动改过所属部门后，不再跟随项目经理部门自动联动。 */
const createDeptTouched = ref(false)

/** 新建表单页签：基本信息 / 成员安排 / 时间安排（创建方式固定在最底部）。 */
const createTab = ref<'basic' | 'member' | 'time'>('basic')

/** 关联客户：可搜索下拉（客户数量有限，一次拉取后在本地过滤）。 */
const customerOptions = ref<{ id: string; label: string }[]>([])
const customerLoading = ref(false)
const loadCustomers = async () => {
  if (customerOptions.value.length) return
  customerLoading.value = true
  try {
    const data = await listCustomers({ pageNum: 1, pageSize: 200 })
    customerOptions.value = ((data?.list || []) as any[]).map((item) => ({
      id: String(item.id),
      label: `${item.customerName || '未命名客户'}${item.customerCode ? `（${item.customerCode}）` : ''}`
    }))
  } catch {
    // 无 CRM 权限或接口异常：保留空列表，客户非必填不影响立项
    customerOptions.value = []
  } finally {
    customerLoading.value = false
  }
}

/** 原始需求：远程搜索多选；带回客户信息用于自动关联客户。 */
interface RequirementOption {
  id: string
  label: string
  customerId?: string
  customerName?: string
}
const requirementOptions = ref<RequirementOption[]>([])
const requirementPicked = ref<Record<string, RequirementOption>>({})
const requirementLoading = ref(false)
/** 客户由所选需求带入时锁定下拉，避免再手动改成不一致的客户。 */
const requirementCustomerLocked = ref(false)
/** 当前已选需求确定的客户（用于远程搜索时过滤掉其他客户的需求）。 */
const derivedRequirementCustomer = computed(() => {
  for (const id of createForm.value.requirementIds || []) {
    const meta =
      requirementOptions.value.find((item) => item.id === String(id)) ||
      requirementPicked.value[String(id)]
    if (meta?.customerId) return meta.customerId
  }
  return ''
})
const searchRequirements = async (keyword = '') => {
  requirementLoading.value = true
  const picked = Object.values(requirementPicked.value)
  const lockedCustomer = derivedRequirementCustomer.value
  try {
    const data = await listRequirements({ pageNum: 1, pageSize: 20, keyword: String(keyword || '') })
    const options = ((data?.list || []) as any[])
      .map((item) => ({
        id: String(item.id),
        label: `${item.reqName || '未命名需求'}${item.reqCode ? `（${item.reqCode}）` : ''}`,
        customerId: String(item.customerId || ''),
        customerName: String(item.customerName || '')
      }))
      // 客户已由需求确定时，远程结果只保留同客户或未填客户的需求
      .filter((item) => !lockedCustomer || !item.customerId || item.customerId === lockedCustomer)
    requirementOptions.value = [
      ...picked.filter((item) => !options.some((row) => row.id === item.id)),
      ...options
    ]
  } catch {
    requirementOptions.value = picked
  } finally {
    requirementLoading.value = false
  }
}
/** 选中项回填 + 客户带入：同一项目只允许同一客户的需求，跨客户直接拦下。 */
watch(
  () => createForm.value.requirementIds,
  (ids: string[], prev: string[] = []) => {
    const selected = (ids || []).map(String)
    const next: Record<string, RequirementOption> = {}
    for (const id of selected) {
      next[id] =
        requirementOptions.value.find((item) => item.id === id) ||
        requirementPicked.value[id] || { id, label: id }
    }
    const customers = new Set(
      selected
        .map((id) => next[id]?.customerId)
        .filter((customerId): customerId is string => Boolean(customerId))
    )
    if (customers.size > 1) {
      ElMessage.warning('同一项目只能关联同一客户的需求，请先移除其他客户的需求')
      createForm.value.requirementIds = prev || []
      return
    }
    requirementPicked.value = next
    const customerId = [...customers][0] || ''
    requirementCustomerLocked.value = Boolean(customerId)
    if (!customerId) return
    createForm.value.customerId = customerId
    if (!customerOptions.value.some((item) => item.id === customerId)) {
      const name = selected.map((id) => next[id]?.customerName).find(Boolean)
      customerOptions.value.unshift({ id: customerId, label: name || `客户 ${customerId}` })
    }
  },
  { deep: true }
)

/** 关联产品：远程搜索多选（可选多条，含禅道迁移/停用产品均标注）。 */
interface ProductOption {
  id: string
  label: string
}
const productOptions = ref<ProductOption[]>([])
const productPicked = ref<Record<string, ProductOption>>({})
const productLoading = ref(false)
const productOptionLabel = (item: any) =>
  `${item.productName || '未命名产品'}${item.productCode ? `（${item.productCode}）` : ''}${
    String(item.status || '') === 'INACTIVE' ? ' · 停用' : ''
  }`
const searchProducts = async (keyword = '') => {
  productLoading.value = true
  const picked = Object.values(productPicked.value)
  try {
    const data = await listProducts({
      pageNum: 1,
      pageSize: 20,
      keyword: String(keyword || '').trim() || undefined
    })
    const options = ((data?.list || []) as any[]).map((item) => ({
      id: String(item.id),
      label: productOptionLabel(item)
    }))
    productOptions.value = [
      ...picked.filter((item) => !options.some((row) => row.id === item.id)),
      ...options
    ]
  } catch {
    productOptions.value = picked
  } finally {
    productLoading.value = false
  }
}
watch(
  () => createForm.value.productIds,
  (ids: string[]) => {
    const next: Record<string, ProductOption> = {}
    for (const raw of ids || []) {
      const id = String(raw)
      next[id] =
        productOptions.value.find((item) => item.id === id) ||
        productPicked.value[id] || { id, label: id }
    }
    productPicked.value = next
  },
  { deep: true }
)

/** 计划周期：一个范围选择器同时选开始与结束，落库仍是 planStart / planEnd。 */
const createPlanRange = computed<any>({
  get: () =>
    createForm.value.planStart && createForm.value.planEnd
      ? [createForm.value.planStart, createForm.value.planEnd]
      : null,
  set: (value: any) => {
    const [start, end] = Array.isArray(value) ? value : []
    createForm.value.planStart = start || ''
    createForm.value.planEnd = end || ''
  }
})
/** 阶段排期同样是范围选择（可留空）。 */
const stageRange = (stage: any) =>
  stage.planStart && stage.planEnd ? [stage.planStart, stage.planEnd] : null
const setStageRange = (stage: any, value: any) => {
  const [start, end] = Array.isArray(value) ? value : []
  stage.planStart = start || ''
  stage.planEnd = end || ''
}
/** 阶段弹窗计划周期：范围选择器一次选起止，落库仍是 stageForm.planStart / planEnd。 */
const stageFormRange = computed<any>({
  get: () =>
    stageForm.value.planStart && stageForm.value.planEnd
      ? [stageForm.value.planStart, stageForm.value.planEnd]
      : null,
  set: (value: any) => {
    const [start, end] = Array.isArray(value) ? value : []
    stageForm.value.planStart = start || ''
    stageForm.value.planEnd = end || ''
  }
})
/** 该成员是否是本次选中的项目总监（总监身份由「项目总监」入口管理） */
const isDraftDirector = (id: any) =>
  (createForm.value.directorIds || []).map(String).includes(String(id || ''))
/** 组内角色跟随人员选择同步：新选的人默认「成员」，移除的人清掉遗留角色 */
watch(
  () => createForm.value.memberIds,
  (next: string[]) => {
    const roles: Record<string, string[]> = { ...(createForm.value.memberRoles || {}) }
    const ids = (next || []).map(String)
    for (const id of Object.keys(roles)) {
      if (!ids.includes(id)) delete roles[id]
    }
    for (const id of ids) {
      // 项目经理 / 总监不占组内业务角色，默认留空，避免显示成「成员」
      if (roles[id] === undefined) {
        roles[id] =
          isDraftDirector(id) || id === String(createForm.value.pmId) ? [] : ['MEMBER']
      }
    }
    createForm.value.memberRoles = roles
    // 阶段负责人只能从项目组成员里选：人员被移出组后清空，回到「默认项目经理」
    for (const stage of createForm.value.stages || []) {
      const owner = String(stage.ownerId || '')
      if (owner && owner !== String(createForm.value.pmId) && !ids.includes(owner)) {
        stage.ownerId = ''
      }
    }
  },
  { deep: true, immediate: true }
)
const memberName = (id: string) =>
  users.value.find((user: any) => String(user.id) === String(id))?.realName || '未知人员'
/** 组内角色：项目经理由「项目经理」字段决定，其余人员可多选分工角色 */
const setMemberRole = (id: string, roles: string[]) => {
  // 同一角色不重复；项目经理 / 总监允许留空（身份由各自字段表达）
  const next: string[] = []
  for (const code of (roles || []).map(String)) {
    if (code && !next.includes(code)) next.push(code)
  }
  const keepEmpty = isDraftDirector(id) || String(id) === String(createForm.value.pmId)
  createForm.value.memberRoles = {
    ...(createForm.value.memberRoles || {}),
    [String(id)]: next.length ? next : keepEmpty ? [] : ['MEMBER']
  }
}

/** 可分配的组内角色码（顺序与下拉一致） */
const assignableRoleCodes = Object.keys(ASSIGNABLE_MEMBER_ROLE)
/** 该成员当前的角色列表（总监/经理可为空，其余默认「成员」） */
const draftRoleCodes = (id: string): string[] => {
  const list = createForm.value.memberRoles?.[String(id)]
  if (Array.isArray(list)) return list.map(String)
  return isDraftDirector(id) || String(id) === String(createForm.value.pmId) ? [] : ['MEMBER']
}
/** 修改第 index 个角色（传空表示清空该角色） */
const setMemberRoleAt = (id: string, index: number, code: string) => {
  const codes = [...draftRoleCodes(id)]
  if (!code) {
    codes.splice(index, 1)
    setMemberRole(id, codes)
    return
  }
  codes[index] = String(code)
  setMemberRole(id, codes)
}
/** 追加一个尚未使用的角色（一人多角色是少数情况，用「+」按需添加） */
const addMemberRole = (id: string) => {
  const codes = [...draftRoleCodes(id)]
  const next = assignableRoleCodes.find((code) => !codes.includes(code))
  if (!next) return
  setMemberRole(id, [...codes, next])
}
/** 移除第 index 个角色（最后一个不允许移除，改为切换） */
const removeMemberRole = (id: string, index: number) => {
  const codes = [...draftRoleCodes(id)]
  if (codes.length <= 1) return
  codes.splice(index, 1)
  setMemberRole(id, codes)
}

interface MemberSummaryRow {
  id: string
  name: string
  /** 本人在项目中承担的全部身份（可同时是开发 + 阶段负责人），按标签展示 */
  roles: string[]
  /** 标签配色：主要成员橙色、含阶段负责人蓝色、其余灰色 */
  tone: 'warning' | 'primary' | 'info'
}

/**
 * 成员概览：按后端立项时的自动入组规则汇总最终成员——
 * 项目组 + 项目经理 + 项目总监 + 阶段负责人（后三者由后端自动补进项目组）。
 * 一个人可身兼多职（如开发 + 阶段负责人），这里把身份全部列出来，不做合并取舍。
 */
const memberSummary = computed<MemberSummaryRow[]>(() => {
  const pm = String(createForm.value.pmId || '')
  const directors = new Set<string>((createForm.value.directorIds || []).map(String))
  const members = new Set<string>((createForm.value.memberIds || []).map(String))
  const stageOwners = new Set<string>(
    (createForm.value.stages || [])
      .map((stage: any) => String(stage.ownerId || createForm.value.pmId || ''))
      .filter(Boolean)
  )
  // 按「经理 → 总监 → 组员 → 阶段负责人」的顺序合并去重，保持直觉排序
  const ids: string[] = []
  const add = (id: any) => {
    const key = String(id || '')
    if (key && !ids.includes(key)) ids.push(key)
  }
  add(pm)
  for (const id of createForm.value.directorIds || []) add(id)
  for (const id of createForm.value.memberIds || []) add(id)
  for (const id of stageOwners) add(id)

  return ids.map((id) => {
    const roles: string[] = []
    if (id === pm) roles.push('项目经理')
    if (directors.has(id)) roles.push('项目总监')
    // 项目经理本身就在项目组里，不再额外显示「成员」，避免「项目经理 / 成员」的重复
    if (members.has(id) && id !== pm) {
      for (const code of draftRoleCodes(id)) {
        const label = MEMBER_ROLE[code]?.label || '成员'
        if (!roles.includes(label)) roles.push(label)
      }
    }
    if (stageOwners.has(id)) roles.push('阶段负责人')
    // 主要成员橙色、含阶段负责人蓝色，其余灰色，扫一眼能分出层级
    const tone: MemberSummaryRow['tone'] =
      id === pm || directors.has(id) ? 'warning' : stageOwners.has(id) ? 'primary' : 'info'
    return { id, name: memberName(id), roles, tone }
  })
})


/** 把某人补进项目组：项目经理 / 总监在后端会自动入组，前端保持一致便于分工 */
const ensureMemberId = (id: any) => {
  const key = String(id || '')
  if (!key) return
  const ids = (createForm.value.memberIds || []).map(String)
  if (ids.includes(key)) return
  createForm.value.memberIds = [...ids, key]
}

/** 人员所属部门：优先人员选项，未加载时退回当前登录人资料。 */
const deptIdOfUser = (userId: string) => {
  const hit = users.value.find((item) => String(item.id) === String(userId))
  const deptId = String(hit?.deptId ?? '')
  if (deptId && deptId !== '0') return deptId
  if (String(userId) === String(store.profile?.id || '')) {
    const own = String(store.profile?.deptId ?? '')
    return own === '0' ? '' : own
  }
  return ''
}

/** 项目经理改选时：补进项目组；仍指向原项目经理的阶段跟着调整，已单独指定的保持不变。 */
watch(
  () => createForm.value.pmId,
  (next, prev) => {
    const before = String(prev || '')
    const after = String(next || '')
    ensureMemberId(after)
    for (const stage of createForm.value.stages || []) {
      if (!stage.ownerId || String(stage.ownerId) === before) stage.ownerId = after
    }
    // 所属部门默认跟随项目经理；用户手动改过部门后不再联动
    if (!createDeptTouched.value) {
      const pmDept = deptIdOfUser(after)
      const fallback =
        createOptions.value.defaultDeptId ||
        depts.value.find((dept) => dept.deptCode === 'ROOT')?.id ||
        ''
      if (pmDept || fallback) createForm.value.deptId = pmDept || fallback
    }
  }
)
/** 项目总监同样自动入组：选中即出现在「成员安排」，可以继续给他分角色。 */
watch(
  () => createForm.value.directorIds,
  (next: string[]) => {
    for (const id of next || []) ensureMemberId(id)
  },
  { deep: true }
)

const detailLoading = ref(false)
const detail = ref<any>({})

interface ApprovalLogRow {
  id: string | number
  action: string
  operatorId: string | number
  operatorName?: string
  reason?: string
  fromStatus?: string
  toStatus?: string
  createTime?: string
}
const approvalLogs = computed<ApprovalLogRow[]>(() =>
  Array.isArray(detail.value?.approvalLogs) ? detail.value.approvalLogs : []
)
const latestApprovalLog = computed<ApprovalLogRow | null>(() => approvalLogs.value[0] || null)
const approvalActionLabels: Record<string, string> = {
  SUBMIT: '提交审批',
  APPROVE: '审批通过',
  REJECT: '审批驳回'
}
const approvalActionLabel = (action: string) => approvalActionLabels[action] || action || '审批记录'
const approvalActionTone = (action: string): 'success' | 'info' | 'danger' =>
  action === 'APPROVE' ? 'success' : action === 'REJECT' ? 'danger' : 'info'
const approvalTimeText = (value: string | undefined) => String(value || '').slice(0, 16)

/** 详情头部展示的关联需求：最多 3 条，超出用 +N 收起 */
const detailRequirements = computed(() => (detail.value?.requirements || []) as any[])
const visibleDetailRequirements = computed(() => detailRequirements.value.slice(0, 3))
const extraDetailRequirements = computed(() => detailRequirements.value.slice(3))
const extraDetailRequirementNames = computed(() =>
  extraDetailRequirements.value
    .map((item) => `${item.reqName || '未命名需求'}（${item.reqCode || '—'}）`)
    .join('、')
)
const requirementTagText = (item: any) =>
  String(item.reqName || item.reqCode || item.id || '')

/** 详情头部展示的关联产品：最多 3 条，超出用 +N 收起 */
const detailProducts = computed(() => (detail.value?.products || []) as any[])
const visibleDetailProducts = computed(() => detailProducts.value.slice(0, 3))
const extraDetailProducts = computed(() => detailProducts.value.slice(3))
const extraDetailProductNames = computed(() =>
  extraDetailProducts.value
    .map(
      (item) =>
        `${item.productName || '未命名产品'}${item.productCode ? `（${item.productCode}）` : ''}`
    )
    .join('、')
)
const productTagText = (item: any) =>
  String(item.productName || item.productCode || item.id || '')

/** 详情头部的关联信息：客户与需求、产品统一收拢到同一区域展示。 */
const detailCustomer = computed(() => {
  const id = String(detail.value?.customerId || '')
  if (!id || id === '0') return null
  return {
    name: String(detail.value?.customerName || '未命名客户'),
    code: String(detail.value?.customerCode || '')
  }
})
const hasDetailRelations = computed(
  () =>
    Boolean(detailCustomer.value) ||
    detailRequirements.value.length > 0 ||
    detailProducts.value.length > 0
)

/* ------------------------------ 健康度明细 ------------------------------ */
const healthDetailVisible = ref(false)
const HEALTH_LEVEL_META: Record<string, DictItem> = {
  RED: { label: '风险', type: 'danger' },
  YELLOW: { label: '预警', type: 'warning' },
  GREEN: { label: '健康', type: 'success' },
  'N/A': { label: '暂无数据', type: 'info' }
}
const healthDetail = computed(
  () => detail.value?.healthDetail || { dimensions: [], disabled: [], note: '' }
)
const healthDimensions = computed(() => (healthDetail.value.dimensions || []) as any[])
const healthSummary = computed(() => {
  const dims = healthDimensions.value.filter(
    (item) => item.level === 'RED' || item.level === 'YELLOW'
  )
  if (!dims.length) return '已启用指标均正常'
  return dims.map((item) => `${item.label} ${item.display}`).join('；')
})
const healthProblemCount = computed(
  () => healthDimensions.value.filter((item) => item.level === 'RED' || item.level === 'YELLOW').length
)
const HEALTH_LEVEL_RANK: Record<string, number> = { RED: 0, YELLOW: 1, GREEN: 2, 'N/A': 3 }
/** CSS 类名：N/A 的斜杠不能直接进 class */
const healthLevelClass = (level: string) =>
  String(level || '') === 'N/A' ? 'na' : String(level || '').toLowerCase()
/** 明细按严重程度排序：风险 → 预警 → 健康 → 暂无数据 */
const sortedHealthDimensions = computed(() =>
  [...healthDimensions.value].sort(
    (a, b) => (HEALTH_LEVEL_RANK[String(a.level)] ?? 9) - (HEALTH_LEVEL_RANK[String(b.level)] ?? 9)
  )
)
const healthLevelMeta = (level: string): DictItem =>
  HEALTH_LEVEL_META[String(level || '')] || { label: level || '—', type: 'info' }

/**
 * 列表页与详情页是两个实例，详情里的改动不会自动反映到缓存中的列表。
 * 监听列表会展示的字段，一经变化就自增版本号，让列表页重新取数。
 */
watch(
  () =>
    [
      detail.value.id,
      detail.value.status,
      detail.value.progress,
      detail.value.health,
      detail.value.pmId,
      detail.value.deptId,
      detail.value.contractAmount,
      detail.value.planStart,
      detail.value.planEnd,
      detail.value.projectName
    ].join('|'),
  () => {
    if (!isDetailView) return
    if (!detail.value.id) return
    bumpProjectData()
  }
)

watch(projectDataVersion, () => {
  if (!isDetailView) void load()
})

/** 补审批是否已逾期：只做提示，不阻断执行。 */
const retroDuePassed = computed(() => {
  const due = String(detail.value.retroDue || '')
  if (!due) return false
  return overdueDays({ planDate: due, status: 'PENDING' }) > 0
})
/** 详情页签：默认落在「计划」，项目详情主要就是看阶段排期与进度。 */
const activeTab = ref('plan')
const stages = ref<any[]>([])
const members = ref<any[]>([])
const addMemberIds = ref<string[]>([])
/** 已在项目组的人不再进入「选择成员」候选，避免选完才提示添加失败。 */
const memberCandidates = computed(() => {
  const inTeam = new Set(members.value.map((item: any) => String(item.userId ?? item.id)))
  return users.value.filter((user: any) => !inTeam.has(String(user.id)))
})

/* 项目节点与文档 */
/** 阶段维护：后端按「阶段编辑权限点 + 本项目负责人」下发 canEditStage。 */
const canManageStage = computed(() => {
  if (detail.value.canEditStage !== undefined) return Boolean(detail.value.canEditStage)
  return store.has('project:stage:edit') && Boolean(detail.value.canManage)
})
/** 当前用户是否本项目的项目经理 / PMO（由详情接口下发，避免点了才报 40301）。 */
const canManage = computed(() => Boolean(detail.value.canManage))
/** 项目详情快捷写日志：仅进行中项目，且本人是项目经理或项目成员（与填报范围一致）。 */
const canWriteProjectLog = computed(() => {
  if (!canCreateWorklog.value || detail.value.status !== 'IN_PROGRESS') return false
  const me = String(store.profile?.id || '')
  if (!me) return false
  if (String(detail.value.pmId || '') === me) return true
  return members.value.some((item: any) => String(item.userId ?? item.id) === me)
})
const writeProjectLog = () => {
  if (!canWriteProjectLog.value || !detail.value.id) return
  void router.push({
    path: '/worklogs',
    query: { projectId: String(detail.value.id), create: '1' }
  })
}
/** 阶段维护既要有功能权限，也要是本项目管理者。 */
const canManageNode = computed(() => canManageStage.value && canManage.value)
/** 成员维护（加人/改组内角色/移出）：`project:edit` + 本项目管理者，后端同样校验。 */
const canManageMembers = computed(() => canEdit.value && canManage.value)
const directors = ref<any[]>([])
const directorIds = ref<string[]>([])
const docs = ref<any[]>([])
const docFilter = ref('')
const docKeyword = ref('')
/** 文档列表前端分页：默认每页 10 条，避免上传多了整页一次性渲染 */
const docPage = ref({ pageNum: 1, pageSize: 10 })
const DOC_PAGE_SIZES = [10, 20, 50, 100]
const docUploadTarget = ref<'PROJECT' | 'STAGE' | 'OTHER'>('PROJECT')
const docUploadBizId = ref('')
/** 上传文档弹窗：上传是低频动作，收进弹窗后列表页只留筛选行 */
const docUploadVisible = ref(false)
const openDocUpload = () => {
  docUploadVisible.value = true
}
const uploading = ref(false)
const stageVisible = ref(false)
const stageForm = ref<any>({
  id: '',
  stageName: '',
  ownerId: '',
  weight: 1,
  seq: 1,
  planStart: '',
  planEnd: ''
})

const loadNodeData = async () => {
  // 总监与文档互不依赖，和阶段 / 成员 / 风险等详情数据一起并行取
  const [directorList, attachments] = await Promise.all([
    projectDirectors(detail.value.id),
    projectAttachments(detail.value.id)
  ])
  directors.value = directorList
  directorIds.value = directorList.map((item: any) => String(item.userId))
  docs.value = attachments
}

/* ------------------------------ 问题（Bug / 生产问题） ------------------------------ */
/** 项目问题页签：数量、工时占比与列表（切到页签时懒加载）。 */
const issueStats = ref<ProjectIssueStats>({
  bugTotal: 0,
  prodTotal: 0,
  openTotal: 0,
  bugOpen: 0,
  prodOpen: 0,
  projectHours: 0,
  issueHours: 0,
  hoursRatio: 0,
  bySeverity: {},
  byStatus: {},
  list: []
})
const issueLoading = ref(false)
/** 问题页签缓存标记：切页签不重复请求，超过 STALE_MS 后在后台静默刷新 */
const issueStatsLoadedKey = ref('')
const issueStatsLoadedAt = ref(0)
const ISSUE_STATS_STALE_MS = 60_000
let issueStatsRequestSeq = 0
/** 问题列表前端分页：默认每页 20 条，避免几百条问题一次性全部渲染 */
const issuePage = ref({ pageNum: 1, pageSize: 20 })
const ISSUE_PAGE_SIZES = [10, 20, 50, 100]
const pagedIssueList = computed(() => {
  const start = (issuePage.value.pageNum - 1) * issuePage.value.pageSize
  return issueStats.value.list.slice(start, start + issuePage.value.pageSize)
})
const onIssueSizeChange = () => {
  issuePage.value.pageNum = 1
}

const ISSUE_SEVERITY: Record<string, { label: string; type: 'info' | 'warning' | 'danger' }> = {
  LOW: { label: '低', type: 'info' },
  MEDIUM: { label: '中', type: 'warning' },
  HIGH: { label: '高', type: 'danger' },
  URGENT: { label: '紧急', type: 'danger' }
}
const ISSUE_STATUS: Record<
  string,
  { label: string; type: 'info' | 'success' | 'warning' | 'danger' }
> = {
  OPEN: { label: '待处理', type: 'danger' },
  IN_PROGRESS: { label: '处理中', type: 'warning' },
  CLOSED: { label: '已关闭', type: 'success' }
}

const issueSeverityMeta = (value: string) => ISSUE_SEVERITY[value] || ISSUE_SEVERITY.MEDIUM
const issueStatusMeta = (value: string) =>
  ISSUE_STATUS[value] || { label: value || '—', type: 'info' as const }
/** 状态标签：已关闭显示关闭结论（已解决/不予处理/重复/无法复现/遗留），与问题列表一致 */
const issueStateMeta = (row: any) =>
  row.status === 'CLOSED' && row.resolution
    ? dictOf(ISSUE_RESOLUTION, row.resolution)
    : issueStatusMeta(row.status)
const isIssueRejected = (row: any) =>
  row.status !== 'CLOSED' && Boolean(row.rejectSource)
const issueRejectMeta = (row: any) => dictOf(ISSUE_REJECT_SOURCE, row.rejectSource)
const issueTypeLabel = (value: string) => (value === 'PROD' ? '生产问题' : 'Bug')

const issueStatsKey = () => String(detail.value.id || '')

const fetchIssueStats = async (silent = false) => {
  if (!detail.value.id) return
  const key = issueStatsKey()
  const seq = ++issueStatsRequestSeq
  if (!silent) issueLoading.value = true
  try {
    const data = await projectIssueStats(detail.value.id)
    if (seq !== issueStatsRequestSeq) return
    issueStats.value = data
    issueStatsLoadedKey.value = key
    issueStatsLoadedAt.value = Date.now()
    const total = data.list?.length || 0
    const maxPage = Math.max(1, Math.ceil(total / issuePage.value.pageSize))
    if (issuePage.value.pageNum > maxPage) issuePage.value.pageNum = maxPage
  } catch {
    if (seq !== issueStatsRequestSeq || silent) return
  } finally {
    if (!silent && seq === issueStatsRequestSeq) issueLoading.value = false
  }
}

/** 进入问题页签：同项目命中缓存直接展示，超过 60 秒后台静默刷新。 */
const ensureIssueStatsLoaded = () => {
  if (!detail.value.id || issueLoading.value) return
  const key = issueStatsKey()
  if (issueStatsLoadedKey.value !== key) {
    void fetchIssueStats(false)
    return
  }
  if (Date.now() - issueStatsLoadedAt.value >= ISSUE_STATS_STALE_MS) {
    void fetchIssueStats(true)
  }
}

/** 点问题行跳到对应的独立详情页（Bug / 生产问题两个路由）。 */
const openIssueDetail = (row: any) => {
  router.push(row.issueType === 'PROD' ? `/prod-issues/${row.id}` : `/bugs/${row.id}`)
}

/** 项目已结束（已关闭 / 已终止）：不能直接挂 Bug；生产问题仍需同时关联产品。 */
const projectIssueClosed = computed(() =>
  ['CLOSED', 'TERMINATED'].includes(String(detail.value?.status || '').toUpperCase())
)

/** 从项目详情直接登记问题：复用新建页，预填当前项目（IssueEditor 支持 projectId 参数）。 */
const createIssueInProject = (kind: 'BUG' | 'PROD') => {
  const projectId = String(detail.value?.id || '')
  if (!projectId) return
  router.push({
    name: kind === 'PROD' ? 'prod-issue-create' : 'bug-create',
    query: { projectId }
  })
}

/* ------------------------------ 风险与问题 ------------------------------ */
const risks = ref<any[]>([])
/** 台账只有「风险」一种类型（已发生的问题走项目「Bug / 生产问题」页签），这里只留状态筛选 */
const riskOnlyOpen = ref(false)
/* 风险台账筛选：关键字 / 等级 / 来源，与「只看未关闭」叠加生效 */
const riskKeyword = ref('')
const riskLevel = ref('')
const riskSourceFilter = ref('')
const riskVisible = ref(false)
const riskForm = ref<any>({
  id: '',
  riskType: 'RISK',
  title: '',
  description: '',
  level: 'MEDIUM',
  probability: 50,
  ownerId: '',
  ownerName: '',
  dueDate: ''
})
/** 风险登记与节点维护同权：project:edit + 本项目管理权。 */
const canManageRisk = computed(() => canEdit.value && canManage.value)
/** 按「只看未关闭 + 关键字 + 等级 + 来源」收窄后的台账，表格与空状态都看它。 */
const riskScoped = computed(() => {
  const keyword = riskKeyword.value.trim().toLowerCase()
  return risks.value.filter((item) => {
    if (riskOnlyOpen.value && item.status !== 'OPEN') return false
    if (riskLevel.value && item.level !== riskLevel.value) return false
    if (riskSourceFilter.value && item.source !== riskSourceFilter.value) return false
    if (!keyword) return true
    const text = [item.title, item.description, item.ownerName]
      .map((value) => String(value || '').toLowerCase())
      .join(' ')
    return text.includes(keyword)
  })
})

/** 是否处于筛选态：空状态文案据此区分「没有风险」和「筛选没结果」。 */
const riskFiltering = computed(
  () => Boolean(riskKeyword.value || riskLevel.value || riskSourceFilter.value || riskOnlyOpen.value)
)

/** 标题下的副信息：历史「问题」类型条目额外标注类型（发生概率已独立成列）。 */
const riskSubText = (row: any) => (row.riskType === 'ISSUE' ? '问题' : '')
/** 发生概率列：未填写（0）时显示占位，与表单的百分比口径一致。 */
const riskProbabilityText = (row: any) => {
  const probability = Number(row.probability || 0)
  return probability > 0 ? `${Math.round(probability)}%` : '—'
}
/** 责任人列：无负责人时显示未指派，不显示空白或原始数字 ID。 */
const riskOwnerText = (row: any) => {
  if (row.ownerName) return row.ownerName
  if (!row.ownerId) return '未指派'
  const hit = users.value.find((user: any) => String(user.id) === String(row.ownerId))
  return hit?.realName || '—'
}
const openRiskCount = computed(() => risks.value.filter((item) => item.status === 'OPEN').length)

const loadRisks = async () => {
  risks.value = await listRisks(detail.value.id)
}

/* ------------------------------ 风险预警（只读建议） ------------------------------ */
/**
 * 预警来自进度延期与日志问题，不直接进风险台账：
 * 由 PM/PMO 确认「转为风险」后才计入未关闭风险与健康度，或忽略 7 天。
 */
const alerts = ref<any[]>([])
const alertsLoading = ref(false)
const alertConverting = ref('')
const alertIgnoringAll = ref(false)
/** 列表默认只露 3 条，条数多时折叠，避免预警把风险台账挤出首屏 */
const ALERT_PREVIEW_LIMIT = 3
const alertExpanded = ref(false)

const ALERT_LEVEL: Record<string, { label: string; type: 'danger' | 'warning' | 'info' }> = {
  HIGH: { label: '高', type: 'danger' },
  MEDIUM: { label: '中', type: 'warning' },
  LOW: { label: '低', type: 'info' }
}
const alertLevel = (code: string) => ALERT_LEVEL[String(code || '')] || ALERT_LEVEL.MEDIUM

/** 头部等级分布：如「高 4 · 中 2」，一眼看出严重程度而不用逐条看 */
const alertLevelStats = computed(() =>
  (['HIGH', 'MEDIUM', 'LOW'] as const)
    .map((code) => ({
      code,
      ...ALERT_LEVEL[code],
      count: alerts.value.filter((item) => item.level === code).length
    }))
    .filter((item) => item.count > 0)
)
/** 折叠态只展示优先级最高的前几条（后端已按等级排序） */
const alertVisible = computed(() =>
  alertExpanded.value ? alerts.value : alerts.value.slice(0, ALERT_PREVIEW_LIMIT)
)
const alertFoldable = computed(() => alerts.value.length > ALERT_PREVIEW_LIMIT)

/** 风险来源：人工登记 / 日志自动生成 / 预警转正 */
const RISK_SOURCE: Record<string, { label: string; type: 'info' | 'success' | 'warning' }> = {
  MANUAL: { label: '人工', type: 'info' },
  WORKLOG: { label: '日志', type: 'success' },
  ALERT: { label: '预警', type: 'warning' }
}
const riskSource = (code: string) => RISK_SOURCE[String(code || '')] || RISK_SOURCE.MANUAL

const loadAlerts = async () => {
  if (!detail.value.id) {
    alerts.value = []
    return
  }
  alertsLoading.value = true
  try {
    const data = await listProjectAlerts(detail.value.id)
    // 任务与里程碑已从界面下线：后端仍会按历史数据推导逾期预警，这里过滤掉无法处理的条目
    alerts.value = (data.list || []).filter(
      (item: any) => item.source !== 'MILESTONE' && item.source !== 'TASK'
    )
  } catch {
    alerts.value = []
  } finally {
    alertsLoading.value = false
  }
}

/** 预警转正：内容以服务端实时计算为准，前端只传 key。 */
const convertAlert = async (row: any) => {
  try {
    await ElMessageBox.confirm(
      `将「${row.title}」登记为正式风险？登记后会计入未关闭风险与项目健康度。`,
      '转为风险',
      { type: 'info', confirmButtonText: '转为风险', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  alertConverting.value = String(row.key)
  try {
    await convertProjectAlert(detail.value.id, String(row.key))
    ElMessage.success('已转为正式风险')
    await loadRisks()
    await loadAlerts()
    detail.value = await projectDetail(detail.value.id)
  } finally {
    alertConverting.value = ''
  }
}

/** 忽略预警：一段时间内不再提示，避免同一个延期反复打扰。 */
const ignoreAlert = async (row: any) => {
  try {
    await ElMessageBox.confirm(
      `忽略「${row.title}」？7 天内不再提示；如果情况恶化，仍可手动登记风险。`,
      '忽略预警',
      { type: 'info', confirmButtonText: '忽略 7 天', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  const result = await ignoreProjectAlert(detail.value.id, String(row.key), 7)
  ElMessage.success(`已忽略至 ${result.mutedUntil}`)
  await loadAlerts()
}

/** 一键忽略当前展示的全部待处理预警（默认 7 天，仍可手动登记风险）。 */
const ignoreAllAlerts = async () => {
  if (!alerts.value.length || alertIgnoringAll.value) return
  try {
    await ElMessageBox.confirm(
      `忽略当前 ${alerts.value.length} 条待处理预警？7 天内不再提示；如果情况恶化，仍可手动登记风险。`,
      '一键忽略预警',
      { type: 'info', confirmButtonText: '全部忽略 7 天', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  alertIgnoringAll.value = true
  try {
    const keys = alerts.value.map((item: any) => String(item.key))
    const result = await ignoreAllProjectAlerts(detail.value.id, keys, 7)
    ElMessage.success(`已忽略 ${result.count} 条预警至 ${result.mutedUntil}`)
    alertExpanded.value = false
    await loadAlerts()
  } finally {
    alertIgnoringAll.value = false
  }
}

/**
 * 描述合并读取：老数据里「潜在影响 / 应对措施」是独立字段，
 * 编辑时并回描述，避免历史信息在合并后丢失。
 */
const riskDescription = (row: any) =>
  [row.description, row.impact, row.strategy]
    .map((item) => String(item || '').trim())
    .filter(Boolean)
    .join('\n')

const openRisk = (row?: any) => {
  riskForm.value = row
    ? {
        id: String(row.id),
        riskType: row.riskType || 'RISK',
        title: row.title,
        description: riskDescription(row),
        level: row.level || 'MEDIUM',
        probability: Number(row.probability || 0),
        ownerId: row.ownerId ? String(row.ownerId) : '',
        ownerName: row.ownerName || '',
        dueDate: row.dueDate || ''
      }
    : {
        id: '',
        riskType: 'RISK',
        title: '',
        description: '',
        level: 'MEDIUM',
        probability: 50,
        ownerId: String(store.profile?.id || ''),
        ownerName: String(store.profile?.realName || ''),
        dueDate: ''
      }
  riskVisible.value = true
}

const saveRisk = async () => {
  if (!riskForm.value.title.trim()) {
    ElMessage.warning('请填写风险标题')
    return
  }
  const payload = {
    riskType: riskForm.value.riskType,
    title: riskForm.value.title.trim(),
    // 影响 / 措施并入描述统一填写；不传旧字段，后端会保留历史值
    description: riskForm.value.description,
    level: riskForm.value.level,
    probability: Number(riskForm.value.probability || 0),
    ownerId: riskForm.value.ownerId || 0,
    // 传空串而非 null，便于后端识别「清空截止日」
    dueDate: riskForm.value.dueDate || ''
  }
  if (riskForm.value.id) {
    await updateRisk(detail.value.id, riskForm.value.id, payload)
  } else {
    await createRisk(detail.value.id, payload)
  }
  riskVisible.value = false
  ElMessage.success(riskForm.value.id ? '已保存' : '已登记')
  await loadRisks()
  // 风险会参与健康度判定（高风险判红、未关闭问题计数），刷新一次
  detail.value = await projectDetail(detail.value.id)
  await load()
}

const toggleRisk = async (row: any) => {
  const closing = row.status !== 'CLOSED'
  if (closing) {
    try {
      await ElMessageBox.confirm(`确认关闭「${row.title}」？关闭后不再计入未关闭风险。`, '关闭风险', {
        type: 'warning',
        confirmButtonText: '关闭',
        cancelButtonText: '取消'
      })
    } catch {
      return
    }
  }
  await changeRiskStatus(detail.value.id, String(row.id), closing ? 'CLOSED' : 'OPEN')
  ElMessage.success(closing ? '已关闭' : '已重新打开')
  await loadRisks()
  detail.value = await projectDetail(detail.value.id)
  await load()
}

const removeRisk = async (row: any) => {
  try {
    await ElMessageBox.confirm(`确认删除「${row.title}」？`, '删除风险', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  await deleteRisk(detail.value.id, String(row.id))
  ElMessage.success('已删除')
  await loadRisks()
  // 删除的是预警转正的风险时，对应预警会重新出现
  await loadAlerts()
  detail.value = await projectDetail(detail.value.id)
  await load()
}

/* 项目总监：与「项目成员」同用 PersonPicker，选中即进入待保存状态，点「保存总监」落库 */
/** 选择器人员源：接口已下发 realName，没有人员列表权限时补一条，避免标签显示成 ID。 */
const directorPickerUsers = computed(() => {
  const list = users.value.slice()
  directors.value.forEach((item: any) => {
    const exists = list.some((user) => String(user.id) === String(item.userId))
    if (!exists) {
      list.push({
        id: item.userId,
        realName: item.realName || String(item.userId),
        username: '',
        deptId: item.deptId,
        disabled: Boolean(item.userDisabled)
      })
    }
  })
  return list
})
/** 是否为项目总监：会签权记在 `t_prj_director`，成员角色只是展示口径。 */
const isProjectDirector = (row: any) => directorIds.value.includes(String(row.userId))

/* ------------------------------ 文档 ------------------------------ */
const DOC_TYPE_LABEL: Record<string, string> = {
  PROJECT: '项目文档',
  STAGE: '阶段文档',
  MILESTONE: '里程碑文档',
  TASK: '任务文档',
  ISSUE: '问题附件',
  OTHER: '其他'
}
const DOC_TABS = [
  { key: '', label: '全部' },
  { key: 'PROJECT', label: '项目文档' },
  { key: 'STAGE', label: '阶段文档' },
  { key: 'ISSUE_BUG', label: 'Bug 附件' },
  { key: 'ISSUE_PROD', label: '生产问题附件' },
  { key: 'OTHER', label: '其他' }
]
/** 问题附件的类型（后端在附件出参里补的 issueType）：BUG / PROD。 */
const docIssueType = (row: any) => String(row.issueType || '').toUpperCase()
/** 归属文案：问题附件按 Bug / 生产问题分开，其余按 bizType 映射。 */
const docTypeLabel = (row: any) => {
  if (row.bizType === 'ISSUE') {
    if (docIssueType(row) === 'PROD') return '生产问题附件'
    if (docIssueType(row) === 'BUG') return 'Bug 附件'
    return '问题附件'
  }
  return DOC_TYPE_LABEL[row.bizType] || row.bizType
}
/**
 * 归档类型比对：问题附件按 Bug / 生产问题拆开；
 * 「其他」兜住零散的里程碑 / 任务 / 其他文档，以及问题已删除、类型未知的附件。
 */
const docTabMatch = (row: any, key: string) => {
  if (!key) return true
  const bizType = String(row.bizType || '')
  const issueType = docIssueType(row)
  if (key === 'ISSUE_BUG') return bizType === 'ISSUE' && issueType === 'BUG'
  if (key === 'ISSUE_PROD') return bizType === 'ISSUE' && issueType === 'PROD'
  if (key === 'OTHER') {
    if (bizType === 'PROJECT' || bizType === 'STAGE') return false
    if (bizType === 'ISSUE') return issueType !== 'BUG' && issueType !== 'PROD'
    return true
  }
  return bizType === key
}
/** 文件类型筛选（按扩展名归档，和左侧格式块同一套口径）。 */
const docKindFilter = ref('')
const DOC_KIND_OPTIONS = [
  { value: '', label: '全部类型' },
  { value: 'image', label: '图片' },
  { value: 'pdf', label: 'PDF' },
  { value: 'word', label: 'Word' },
  { value: 'excel', label: '表格' },
  { value: 'ppt', label: 'PPT' },
  { value: 'archive', label: '压缩包' },
  { value: 'other', label: '其他文件' }
]
const docTagType = (row: any): 'info' | 'success' | 'warning' | 'primary' => {
  const bizType = String(row.bizType || '')
  if (bizType === 'PROJECT') return 'info'
  if (bizType === 'STAGE') return 'success'
  if (bizType === 'ISSUE') return docIssueType(row) === 'PROD' ? 'warning' : 'primary'
  return 'warning'
}

/** 附件归属的问题：点编号直接跳到对应问题详情 */
const openDocIssue = (row: any) => {
  const base = docIssueType(row) === 'PROD' ? '/prod-issues' : '/bugs'
  router.push(`${base}/${String(row.bizId || '')}`)
}
const docCountOf = (key: string) =>
  key
    ? docs.value.filter((item) => docTabMatch(item, key)).length
    : docs.value.length

/** 归属节点名称：阶段被删除时给出兜底文案；里程碑已停用，仅保留历史文档展示。 */
const docScopeName = (row: any) => {
  if (row.bizType === 'STAGE') {
    const hit = stages.value.find((item) => String(item.id) === String(row.bizId))
    return hit ? hit.stageName : '阶段已删除'
  }
  if (row.bizType === 'MILESTONE') return '里程碑（已停用）'
  return ''
}

const filteredDocs = computed(() => {
  const keyword = docKeyword.value.trim().toLowerCase()
  return docs.value.filter((item) => {
    if (!docTabMatch(item, docFilter.value)) return false
    if (docKindFilter.value && docKind(item.fileName) !== docKindFilter.value) return false
    if (!keyword) return true
    const name = String(item.fileName || '').toLowerCase()
    const uploader = String(item.uploader || '').toLowerCase()
    return name.includes(keyword) || uploader.includes(keyword)
  })
})

const pagedDocs = computed(() => {
  const start = (docPage.value.pageNum - 1) * docPage.value.pageSize
  return filteredDocs.value.slice(start, start + docPage.value.pageSize)
})

/** 筛选条件 / 项目切换后回到第一页；数据变少时把页码钳制到最后一页 */
watch([docFilter, docKindFilter, docKeyword, () => detail.value.id], () => {
  docPage.value.pageNum = 1
})
watch(
  () => filteredDocs.value.length,
  (total) => {
    const maxPage = Math.max(1, Math.ceil(total / docPage.value.pageSize))
    if (docPage.value.pageNum > maxPage) docPage.value.pageNum = maxPage
  }
)

const onDocSizeChange = () => {
  docPage.value.pageNum = 1
}

const docTotalSize = computed(() =>
  filteredDocs.value.reduce((sum, item) => sum + Number(item.size || 0), 0)
)

const formatSize = (bytes: unknown) => {
  const size = Number(bytes || 0)
  if (size <= 0) return '0 KB'
  if (size < 1024 * 1024) return `${Math.max(Math.round(size / 102.4) / 10, 0.1)} KB`
  return `${Math.round(size / 104857.6) / 10} MB`
}

const docExt = (fileName: string) => {
  const parts = String(fileName || '').split('.')
  return parts.length > 1 ? parts[parts.length - 1].toUpperCase().slice(0, 4) : 'FILE'
}

/** 扩展名归档：用于左侧格式块的配色与文件类型文案。 */
const DOC_KIND: Record<string, string> = {
  pdf: 'pdf',
  doc: 'word',
  docx: 'word',
  xls: 'excel',
  xlsx: 'excel',
  csv: 'excel',
  ppt: 'ppt',
  pptx: 'ppt',
  png: 'image',
  jpg: 'image',
  jpeg: 'image',
  gif: 'image',
  webp: 'image',
  svg: 'image',
  bmp: 'image',
  zip: 'archive',
  rar: 'archive',
  '7z': 'archive',
  tar: 'archive',
  gz: 'archive'
}
const DOC_KIND_LABEL: Record<string, string> = {
  pdf: 'PDF 文档',
  word: 'Word 文档',
  excel: 'Excel 表格',
  ppt: 'PPT 演示',
  image: '图片',
  archive: '压缩包',
  other: '其他文件'
}
const docKind = (fileName: string) => DOC_KIND[docExt(fileName).toLowerCase()] || 'other'
const docFormatLabel = (fileName: string) => DOC_KIND_LABEL[docKind(fileName)]

/* 图片文档在列表里显示缩略图：下载接口要鉴权，逐条转成 objectURL */
const docThumbs = ref<Record<string, string>>({})
const thumbFailed = new Set<string>()

const revokeDocThumbs = () => {
  Object.values(docThumbs.value).forEach((url) => URL.revokeObjectURL(url))
  docThumbs.value = {}
}

const loadDocThumbs = async () => {
  // 只给当前页的图片文档补缩略图，翻页时再按需加载
  const targets = pagedDocs.value
    .filter(
      (item) =>
        docKind(String(item.fileName || '')) === 'image' &&
        !docThumbs.value[String(item.fileId)] &&
        !thumbFailed.has(String(item.fileId))
    )
    // 图片很多时别一次性发几十个请求，先取前 40 张
    .slice(0, 40)
  for (const item of targets) {
    const key = String(item.fileId)
    try {
      const url = await projectFileObjectUrl(key)
      docThumbs.value = { ...docThumbs.value, [key]: url }
    } catch {
      thumbFailed.add(key)
    }
  }
}

watch(docs, () => {
  // 列表变了：先回收已经不在列表里的缩略图，再补新的，避免 blob 泄漏
  const alive = new Set(docs.value.map((item) => String(item.fileId)))
  Object.keys(docThumbs.value).forEach((key) => {
    if (alive.has(key)) return
    URL.revokeObjectURL(docThumbs.value[key])
    delete docThumbs.value[key]
  })
})
watch(pagedDocs, () => {
  void loadDocThumbs()
})

onUnmounted(revokeDocThumbs)

/** `YYYY-MM-DD` → Date，供日期选择器的 default-value 定位到对应月份。 */
const toDate = (iso?: string): Date | undefined => {
  if (!iso) return undefined
  const date = new Date(`${iso}T00:00:00`)
  return Number.isNaN(date.getTime()) ? undefined : date
}

/** 日期 +1 天（用于「接着上一阶段排期」的建议值）。 */
const nextDayText = (iso: string) => {
  if (!iso) return ''
  const date = new Date(`${iso}T00:00:00`)
  if (Number.isNaN(date.getTime())) return ''
  date.setDate(date.getDate() + 1)
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${date.getFullYear()}-${month}-${day}`
}

/** 新增阶段时参考上一个阶段：默认从上一阶段结束的次日开始。 */
const lastStage = computed(() =>
  [...stages.value].sort((a, b) => Number(a.seq || 0) - Number(b.seq || 0)).at(-1)
)

const stageReference = computed(() => {
  if (stageForm.value.id) return ''
  const prev = lastStage.value
  if (!prev) {
    return detail.value.planStart
      ? `项目计划开始于 ${detail.value.planStart}，可直接沿用`
      : '尚未有阶段，可先按项目计划起点排期'
  }
  if (!prev.planStart && !prev.planEnd) {
    return `上一阶段「${prev.stageName}」尚未排期，建议先补上它的计划起止`
  }
  const range = `${prev.planStart || '—'} ~ ${prev.planEnd || '—'}`
  const suggest = nextDayText(prev.planEnd || '')
  return `上一阶段「${prev.stageName}」${range}${suggest ? `，建议本阶段从 ${suggest} 开始` : ''}`
})

const openStage = (row?: any) => {
  if (row) {
    stageForm.value = {
      id: row.id,
      stageName: row.stageName,
      ownerId: row.ownerId ? String(row.ownerId) : '',
      weight: Number(row.weight ?? 0),
      seq: Number(row.seq ?? 1),
      planStart: row.planStart || '',
      planEnd: row.planEnd || ''
    }
  } else {
    // 新建：默认接在上一阶段结束的次日，避免不知道从哪天开始
    const prev = lastStage.value
    stageForm.value = {
      id: '',
      stageName: '',
      ownerId: String(detail.value.pmId || ''),
      weight: 1,
      seq: stages.value.length + 1,
      planStart: prev?.planEnd ? nextDayText(prev.planEnd) : detail.value.planStart || '',
      planEnd: ''
    }
  }
  stageVisible.value = true
}

/** 起止跨度（含头含尾）。 */
const daySpan = (start?: string, end?: string) => {
  if (!start || !end) return ''
  const days = (new Date(end).getTime() - new Date(start).getTime()) / 86400000
  return `${Math.round(days) + 1} 天`
}

/** 逾期天数：计划日已过且未完成。 */
const overdueDays = (row: any) => {
  if (!row?.planDate || row.status === 'REACHED') return 0
  const plan = new Date(`${row.planDate}T00:00:00`).getTime()
  const today = new Date(new Date().toDateString()).getTime()
  if (Number.isNaN(plan) || plan >= today) return 0
  return Math.round((today - plan) / 86400000)
}

/** 阶段逾期天数：计划结束日已过且未完成 / 未取消时返回天数。 */
const stageOverdueDays = (row: any) => {
  if (!row?.planEnd || row.status === 'DONE' || row.status === 'CANCELLED') return 0
  const end = new Date(`${row.planEnd}T00:00:00`).getTime()
  const today = new Date(new Date().toDateString()).getTime()
  if (Number.isNaN(end) || end >= today) return 0
  return Math.round((today - end) / 86400000)
}

/** 状态列：过了计划结束日仍未完成时显示「已超时」，其余沿用阶段状态字典。 */
const stageStatusMeta = (row: any): DictItem =>
  stageOverdueDays(row) > 0 ? { label: '已超时', type: 'danger' } : dictOf(NODE_STATUS, row?.status)

/** 把上一阶段结束的次日填入计划开始（结束默认到项目计划结束），适配范围选择器一次选起止。 */
const applySuggestedStart = () => {
  const suggest = nextDayText(lastStage.value?.planEnd || '')
  if (!suggest) {
    ElMessage.info('上一阶段还没有计划结束日期，请先补全或手动选择')
    return
  }
  const projEnd = String(detail.value.planEnd || '')
  const end = projEnd && projEnd >= suggest ? projEnd : suggest
  stageForm.value.planStart = suggest
  stageForm.value.planEnd = end
  ElMessage.success(`已填入建议周期 ${suggest} ~ ${end}`)
}

const saveStage = async () => {
  if (!stageForm.value.stageName.trim()) {
    ElMessage.warning('请填写阶段名称')
    return
  }
  if (stageForm.value.planStart && stageForm.value.planEnd && stageForm.value.planEnd < stageForm.value.planStart) {
    ElMessage.warning('计划结束不能早于计划开始')
    return
  }
  if (
    stageForm.value.planStart &&
    stageForm.value.planEnd &&
    ((detail.value.planStart && stageForm.value.planStart < detail.value.planStart) ||
      (detail.value.planEnd && stageForm.value.planEnd > detail.value.planEnd))
  ) {
    ElMessage.warning(
      `阶段计划需落在项目计划周期（${detail.value.planStart || '—'} ~ ${detail.value.planEnd || '—'}）内，如需超出请先调整项目计划周期`
    )
    return
  }
  const payload = {
    stageName: stageForm.value.stageName,
    ownerId: stageForm.value.ownerId || 0,
    weight: Number(stageForm.value.weight || 0),
    seq: Number(stageForm.value.seq ?? 1),
    planStart: stageForm.value.planStart || null,
    planEnd: stageForm.value.planEnd || null
  }
  if (stageForm.value.id) {
    await updateStage(detail.value.id, stageForm.value.id, payload)
  } else {
    await createStage(detail.value.id, payload)
  }
  stageVisible.value = false
  ElMessage.success('阶段已保存')
  stages.value = await listStages(detail.value.id)
}

/** 切到「文档」页签并预选该阶段，用户上传后回来再点完成。 */
const goUploadStageDoc = (row: any) => {
  activeTab.value = 'docs'
  docFilter.value = 'STAGE'
  docUploadTarget.value = 'STAGE'
  docUploadBizId.value = String(row.id)
  docKeyword.value = ''
  docUploadVisible.value = true
  ElMessage.info(`已定位到「${row.stageName}」的文档上传，选文件上传后即可标记完成`)
}

/** 取后端业务错误文案（`AxiosError.response.data.message` 或 `Error.message`）。 */
const errorText = (err: unknown) => {
  const data = (err as { response?: { data?: { message?: string } } })?.response?.data
  return String(data?.message || (err as Error)?.message || '')
}

/** 缺交付文档时的引导弹窗：确认后跳到「文档」页签并预选该阶段。 */
const promptUploadDoc = async (row: any) => {
  try {
    await ElMessageBox.confirm(
      `阶段「${row.stageName}」还没有交付文档，按系统规则不能标记完成。现在去上传？`,
      '需要交付文档',
      { type: 'warning', confirmButtonText: '去上传', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  goUploadStageDoc(row)
}

const finishStage = async (row: any) => {
  // 交付文档是否必填由后端参数 project.stage.docRequired 控制：
  // 前端不再缓存开关预判（参数改过、文档被删都会失效），直接以接口结果为准
  try {
    await stageStatus(detail.value.id, row.id, 'DONE')
  } catch (err) {
    if (!errorText(err).includes('交付文档')) return
    if (!canUploadDoc.value) {
      ElMessage.warning(
        `阶段「${row.stageName}」需先上传交付文档才能完成，当前账号无文档上传权限，请联系项目经理或 PMO 上传`
      )
      return
    }
    await promptUploadDoc(row)
    return
  }
  ElMessage.success('阶段已完成')
  stages.value = await listStages(detail.value.id)
  detail.value = await projectDetail(detail.value.id)
}

const removeStage = async (row: any) => {
  try {
    await ElMessageBox.confirm(`确认删除阶段「${row.stageName}」？`, '提示', { type: 'warning' })
  } catch {
    return
  }
  await deleteStage(detail.value.id, row.id)
  ElMessage.success('阶段已删除')
  stages.value = await listStages(detail.value.id)
}

/**
 * 项目总监：选中/移除即保存，不再需要「保存总监」按钮。
 *
 * 说明：后端会把总监自动入组（并在取消时退组），所以保存后要同步刷新成员列表；
 * 请求失败时回滚为服务端的真实结果，避免界面停留在未生效的状态。
 */
let directorSyncing = false
const syncDirectors = async (ids: string[]) => {
  if (directorSyncing) return
  const target = Array.from(new Set(ids.map(String))).sort().join(',')
  const current = directors.value.map((item: any) => String(item.userId)).sort().join(',')
  if (target === current) return
  directorSyncing = true
  try {
    await setProjectDirectors(detail.value.id, target ? target.split(',') : [])
    const rows = await projectDirectors(detail.value.id)
    directors.value = rows
    directorIds.value = rows.map((item: any) => String(item.userId))
    members.value = await listMembers(detail.value.id)
    ElMessage.success('项目总监已更新，成员已同步')
  } catch {
    const rows = await projectDirectors(detail.value.id)
    directors.value = rows
    directorIds.value = rows.map((item: any) => String(item.userId))
  } finally {
    // 等上面的赋值触发的水合 watcher 跑完，再解除同步锁
    await nextTick()
    directorSyncing = false
  }
}

watch(directorIds, (next) => {
  if (directorSyncing) return
  void syncDirectors(next || [])
})

/** 文档拖拽区反馈：拖入高亮 / 松手上传，上传中显示流动进度 */
const docDragActive = ref(false)
const docDragDepth = ref(0)
const onDocDragEnter = () => {
  if (uploading.value) return
  docDragDepth.value += 1
  docDragActive.value = true
}
const onDocDragLeave = () => {
  docDragDepth.value = Math.max(docDragDepth.value - 1, 0)
  if (docDragDepth.value === 0) docDragActive.value = false
}
const onDocDrop = () => {
  docDragDepth.value = 0
  docDragActive.value = false
}

/** el-upload 自定义上传：统一走 `/files`，成功后刷新列表。 */
const doUpload = async (options: any) => {
  if (!canUploadDoc.value) {
    ElMessage.warning('当前账号无文档上传权限')
    return
  }
  if (!['PROJECT', 'OTHER'].includes(docUploadTarget.value) && !docUploadBizId.value) {
    ElMessage.warning('请先选择所属阶段')
    return
  }
  uploading.value = true
  try {
    const form = new FormData()
    form.append('file', options.file)
    form.append('projectId', String(detail.value.id))
    form.append('bizType', docUploadTarget.value)
    form.append('bizId', String(docUploadBizId.value || 0))
    await uploadProjectFile(form)
    ElMessage.success('文档已上传')
    docs.value = await projectAttachments(detail.value.id)
    options.onSuccess?.({})
  } catch (error) {
    options.onError?.(error)
  } finally {
    uploading.value = false
  }
}

const downloadDoc = async (row: any) => {
  await downloadProjectFile(String(row.fileId), row.fileName)
}

const removeDoc = async (row: any) => {
  await ElMessageBox.confirm(`确认删除文档「${row.fileName}」？`, '提示', { type: 'warning' })
  await deleteProjectFile(String(row.fileId))
  ElMessage.success('文档已删除')
  docs.value = await projectAttachments(detail.value.id)
}

/**
 * 列表（/projects）与详情（/projects/:id）在 keep-alive 里是两个缓存实例，
 * 详情里改完状态后通知已缓存的列表实例后台刷新，避免返回时仍是旧行数据。
 */
const PROJECTS_LIST_STALE_EVENT = 'pms:projects-list-stale'
let listLoadSeq = 0

const load = async () => {
  if (isDetailView) {
    window.dispatchEvent(new Event(PROJECTS_LIST_STALE_EVENT))
    return
  }
  const seq = ++listLoadSeq
  loading.value = true
  try {
    const data = await listProjects({
      pageNum: page.value.pageNum,
      pageSize: page.value.pageSize,
      keyword: keyword.value.trim() || undefined,
      status: statusFilter.value || activeStatus.value || undefined,
      deptId: deptFilter.value || undefined,
      pmId: pmFilter.value || undefined,
      health: healthFilter.value || undefined,
      sort: sortMode.value,
      scope: scopeFilter.value === 'all' ? undefined : scopeFilter.value
    })
    if (seq !== listLoadSeq) return
    rows.value = data.list || []
    total.value = data.total || 0
    markLoaded()
  } finally {
    if (seq === listLoadSeq) loading.value = false
  }
}

const onProjectsListStale = () => {
  if (!isDetailView) void load()
}

const { markLoaded } = useKeepAliveRefresh(load)

const search = () => {
  page.value.pageNum = 1
  load()
}

const switchTab = (key: string) => {
  if (tab.value === key) return
  // 手动切页签视为放弃单状态钻取，回到分组口径
  statusFilter.value = ''
  tab.value = key
  search()
}

/** 清掉看板带入的状态筛选，回到当前页签分组。 */
const clearStatusFilter = () => {
  if (!statusFilter.value) return
  statusFilter.value = ''
  search()
}

const switchScope = (key: ProjectScope) => {
  if (scopeFilter.value === key) return
  scopeFilter.value = key
  search()
}

const resetFilters = () => {
  keyword.value = ''
  deptFilter.value = ''
  pmFilter.value = ''
  healthFilter.value = ''
  sortMode.value = 'default'
  scopeFilter.value = 'all'
  statusFilter.value = ''
  tab.value = 'RUNNING'
  search()
}

const refreshAll = async () => {
  await load()
  if (isDetailView && detail.value.id) {
    detail.value = await projectDetail(detail.value.id)
    stages.value = await listStages(detail.value.id)
    members.value = await listMembers(detail.value.id)
    await loadNodeData()
    await loadRisks()
    await loadAlerts()
  }
}

const loadBase = async () => {
  // 部门 / 人员 / 项目配置三项互不依赖，并行加载减少列表页进入等待
  const [deptRows, userRows, options] = await Promise.all([
    deptOptions().catch(() => []),
    userOptions().catch(() => []),
    projectOptions().catch(() => null)
  ])
  depts.value = (deptRows || []) as any[]
  users.value = (userRows || []) as any[]
  if (options) {
    createOptions.value = {
      approvalEnabled: Boolean(options?.approvalEnabled),
      retroDays: Number(options?.retroDays || 7),
      defaultDeptId: String(options?.defaultDeptId || '')
    }
  }
}

const openCreate = () => {
  createMode.value = 'create'
  const me = store.profile?.id ? String(store.profile.id) : ''
  const rootDept = depts.value.find((dept) => dept.deptCode === 'ROOT')
  // 项目归口默认取项目经理部门；项目经理没设部门时才退回系统默认/总公司
  const defaultDept = deptIdOfUser(me) || createOptions.value.defaultDeptId || rootDept?.id || 0
  createDeptTouched.value = false
  createForm.value = {
    projectName: '',
    deptId: defaultDept,
    pmId: store.profile?.id || 0,
    customerId: '',
    summary: '',
    requirementIds: [],
    productIds: [],
    contractAmount: 0,
    planHours: 0,
    planStart: '',
    planEnd: '',
    memberIds: store.profile?.id ? [store.profile.id] : [],
    memberRoles: {},
    directorIds: [],
    approvalMode: canCreateDirect.value
      ? createOptions.value.approvalEnabled
        ? 'PRE'
        : 'NONE'
      : canCreateProject.value
        ? 'PRE'
        : canCreateRetro.value
          ? 'RETRO'
          : 'PRE',
    stages: buildStageDrafts(me)
  }
  createTab.value = 'basic'
  requirementOptions.value = []
  requirementPicked.value = {}
  requirementCustomerLocked.value = false
  productOptions.value = []
  productPicked.value = {}
  // 普通业务角色没有客户/商机查看权限：不请求客户与原始需求下拉，避免开窗即报 403
  if (canViewCustomers.value) void loadCustomers()
  if (canViewRequirements.value) void searchRequirements()
  if (canViewProducts.value) void searchProducts()
  createVisible.value = true
}

/** 审批中项目：PMO 打开与新建项目一致的三页签弹窗，一次性补齐基础信息/成员/阶段排期。 */
const openSetup = async () => {
  if (!canSetupProject.value || detail.value.status !== 'APPROVING') return
  const id = String(detail.value.id || '')
  if (!id) return
  if (canViewCustomers.value) await loadCustomers()

  const requirementBriefs = ((detail.value?.requirements || []) as any[]).map((item) => ({
    id: String(item.id),
    label: `${item.reqName || '未命名需求'}${item.reqCode ? `（${item.reqCode}）` : ''}`,
    customerId: String(item.customerId || ''),
    customerName: String(item.customerName || '')
  }))
  requirementPicked.value = Object.fromEntries(
    requirementBriefs.map((item) => [item.id, item])
  )
  requirementOptions.value = [...requirementBriefs]
  const requirementIds = requirementBriefs.map((item) => item.id)
  const productBriefs = ((detail.value?.products || []) as any[]).map((item) => ({
    id: String(item.id),
    label: productOptionLabel(item)
  }))
  productPicked.value = Object.fromEntries(productBriefs.map((item) => [item.id, item]))
  productOptions.value = [...productBriefs]
  const productIds = productBriefs.map((item) => item.id)

  const customerId = String(detail.value.customerId || '')
  if (customerId && !customerOptions.value.some((item) => item.id === customerId)) {
    customerOptions.value.unshift({
      id: customerId,
      label: `${detail.value.customerName || '未命名客户'}${
        detail.value.customerCode ? `（${detail.value.customerCode}）` : ''
      }`
    })
  }

  const pmId = String(detail.value.pmId || '')
  const directorIds = directors.value.map((item: any) => String(item.userId)).filter(Boolean)
  const memberIds = members.value.map((item: any) => String(item.userId)).filter(Boolean)
  const knownUserIds = new Set(users.value.map((user: any) => String(user.id)))
  const stageDrafts = stages.value.length
    ? stages.value.map((stage: any) => ({
        id: stage.id,
        stageName: stage.stageName,
        // 历史错误负责人（例如被精度截断的 ID）查不到姓名也不在人员列表里，回落到当前项目经理
        ownerId:
          stage.ownerId &&
          (stage.ownerName || knownUserIds.has(String(stage.ownerId)))
            ? String(stage.ownerId)
            : pmId,
        weight: Number(stage.weight ?? DEFAULT_STAGE_WEIGHT),
        seq: Number(stage.seq ?? 0),
        planStart: stage.planStart || '',
        planEnd: stage.planEnd || ''
      }))
    : buildStageDrafts(pmId)
  const everyone = new Set<string>(memberIds)
  if (pmId) everyone.add(pmId)
  for (const uid of directorIds) everyone.add(uid)
  for (const stage of stageDrafts) if (stage.ownerId) everyone.add(String(stage.ownerId))

  const memberRoles: Record<string, string[]> = {}
  for (const row of members.value) {
    const uid = String(row.userId || '')
    if (!uid) continue
    const isLeader = uid === pmId || directorIds.includes(uid)
    const codes = rowRoleCodes(row).filter((code) => assignableRoleCodes.includes(code))
    memberRoles[uid] = isLeader ? [] : codes.length ? codes : ['MEMBER']
  }
  for (const uid of everyone) {
    if (memberRoles[uid] === undefined) memberRoles[uid] = ['MEMBER']
  }

  createDeptTouched.value = true
  requirementCustomerLocked.value = false
  createForm.value = {
    projectName: String(detail.value.projectName || ''),
    deptId: String(detail.value.deptId || ''),
    pmId,
    customerId,
    summary: String(detail.value.summary || ''),
    requirementIds,
    productIds,
    contractAmount: Number(detail.value.contractAmount || 0),
    planHours: Number(detail.value.planHours || 0),
    planStart: String(detail.value.planStart || ''),
    planEnd: String(detail.value.planEnd || ''),
    memberIds: [...everyone],
    memberRoles,
    directorIds,
    approvalMode: 'PRE',
    stages: stageDrafts
  }
  createTab.value = 'basic'
  createMode.value = 'setup'
  createVisible.value = true
}

/** 保存审批中的立项信息；approve=true 时保存成功后直接审批通过。 */
const saveSetup = async (approve: boolean) => {
  if (setupSaving.value) return
  const id = String(detail.value.id || '')
  if (!id) return
  const projectName = String(createForm.value.projectName || '').trim()
  if (!projectName) {
    createTab.value = 'basic'
    ElMessage.warning('请填写项目名称')
    return
  }
  if (!createForm.value.pmId) {
    createTab.value = 'basic'
    ElMessage.warning('请选择项目经理')
    return
  }
  const stages: any[] = createForm.value.stages || []
  if (approve && !stages.length) {
    createTab.value = 'time'
    ElMessage.warning('请先添加项目阶段并完善排期')
    return
  }
  if (
    createForm.value.planStart &&
    createForm.value.planEnd &&
    createForm.value.planEnd < createForm.value.planStart
  ) {
    createTab.value = 'time'
    ElMessage.warning('计划结束不能早于计划开始')
    return
  }
  const badStage = stages.find(
    (stage) => stage.planStart && stage.planEnd && stage.planEnd < stage.planStart
  )
  if (badStage) {
    createTab.value = 'time'
    ElMessage.warning(`阶段「${badStage.stageName}」的计划结束不能早于计划开始`)
    return
  }
  const noSchedule = stages.filter((stage) => !stage.planStart || !stage.planEnd)
  const projectNoSchedule = !createForm.value.planStart || !createForm.value.planEnd
  if (noSchedule.length || projectNoSchedule) {
    const parts: string[] = []
    if (projectNoSchedule) parts.push('项目计划起止日期未填完整')
    if (noSchedule.length) {
      parts.push(`阶段「${noSchedule.map((stage) => stage.stageName).join('、')}」未填满计划起止`)
    }
    try {
      await ElMessageBox.confirm(
        `${parts.join('；')}。未排期也可以保存，后续可在项目详情补充。确认继续？`,
        '时间未填完整，确认保存',
        { type: 'warning', confirmButtonText: '仍然保存', cancelButtonText: '返回补填' }
      )
    } catch {
      return
    }
  }

  const nextPm = String(createForm.value.pmId || '')
  const directorIds = (createForm.value.directorIds || []).map(String)
  const desiredMembers = new Set<string>((createForm.value.memberIds || []).map(String))
  if (nextPm) desiredMembers.add(nextPm)
  for (const uid of directorIds) desiredMembers.add(uid)
  for (const stage of stages) {
    if (stage.ownerId) desiredMembers.add(String(stage.ownerId))
  }
  const rolesOf = (uid: string) => {
    const roles = (createForm.value.memberRoles?.[uid] || ['MEMBER']).filter((code: string) =>
      assignableRoleCodes.includes(code)
    )
    return roles.length ? roles : ['MEMBER']
  }

  setupSaving.value = true
  try {
    // ID 一律按字符串提交，避免雪花 ID 转 Number 丢精度（阶段负责人会变成不存在的数字）
    await setupProject(id, {
      projectName,
      summary: String(createForm.value.summary || '').trim(),
      customerId: createForm.value.customerId || 0,
      requirementIds: (createForm.value.requirementIds || []).map(String),
      productIds: (createForm.value.productIds || []).map(String),
      deptId: createForm.value.deptId || 0,
      contractAmount: Number(createForm.value.contractAmount || 0),
      planHours: Number(createForm.value.planHours || 0),
      planStart: createForm.value.planStart || null,
      planEnd: createForm.value.planEnd || null,
      pmId: nextPm,
      directorIds,
      members: [...desiredMembers].map((uid) => ({
        userId: uid,
        roleInProjects: rolesOf(uid)
      })),
      stages: stages.map((stage, index) => ({
        ...(stage.id ? { id: String(stage.id) } : {}),
        stageName: stage.stageName,
        ownerId: String(stage.ownerId || nextPm || ''),
        weight: Number(stage.weight ?? DEFAULT_STAGE_WEIGHT),
        seq: Number(stage.seq ?? index + 1),
        planStart: stage.planStart || null,
        planEnd: stage.planEnd || null
      }))
    })

    if (approve) {
      await approveProject(id)
      createVisible.value = false
      ElMessage.success('立项信息已保存，审批已通过，项目已进入进行中')
      await backToList()
      return
    }
    createVisible.value = false
    ElMessage.success('立项信息已保存')
    await refreshAll()
  } finally {
    setupSaving.value = false
  }
}

/**
 * 创建项目：直接立项 / 先开工后补审批创建即进入进行中；
 * 先审批后开工创建即提交审批，审批通过后自动进入进行中。
 */
const doCreate = async () => {
  const mode = createForm.value.approvalMode
  if (mode === 'NONE' && !canCreateDirect.value) {
    ElMessage.warning('当前角色不可直接立项，请选择先审批后开工')
    return
  }
  if (mode === 'RETRO' && !canCreateRetro.value) {
    ElMessage.warning('当前角色不可先开工后补审批立项')
    return
  }
  if (mode === 'PRE' && !canCreateProject.value) {
    ElMessage.warning('当前角色没有立项权限')
    return
  }
  // 校验失败要跳到对应页签，否则提示了但用户看不到出错字段
  const projectName = String(createForm.value.projectName || '').trim()
  if (!projectName) {
    createTab.value = 'basic'
    ElMessage.warning('请填写项目名称')
    return
  }
  if (projectName.length > 50) {
    createTab.value = 'basic'
    ElMessage.warning('项目名称不能超过 50 字')
    return
  }
  if (!createForm.value.pmId) {
    createTab.value = 'basic'
    ElMessage.warning('请选择项目经理')
    return
  }
  const stages: any[] = createForm.value.stages || []
  if (
    createForm.value.planStart &&
    createForm.value.planEnd &&
    createForm.value.planEnd < createForm.value.planStart
  ) {
    ElMessage.warning('计划结束不能早于计划开始')
    return
  }
  const badStage = stages.find(
    (stage) => stage.planStart && stage.planEnd && stage.planEnd < stage.planStart
  )
  if (badStage) {
    ElMessage.warning(`阶段「${badStage.stageName}」的计划结束不能早于计划开始`)
    return
  }
  // 阶段时间可留空，但提交前必须让用户确认一次，避免无意生成无排期阶段
  const noSchedule = stages.filter((stage) => !stage.planStart || !stage.planEnd)
  const projectNoSchedule = !createForm.value.planStart || !createForm.value.planEnd
  if (noSchedule.length || projectNoSchedule) {
    const parts: string[] = []
    if (projectNoSchedule) parts.push('项目的计划起止日期未填完整')
    if (noSchedule.length) {
      parts.push(`阶段「${noSchedule.map((stage) => stage.stageName).join('、')}」未填满计划起止`)
    }
    try {
      await ElMessageBox.confirm(
        `${parts.join('；')}。未排期不影响创建，后续可在项目详情补充。确认继续？`,
        '时间未填完整，确认创建',
        { type: 'warning', confirmButtonText: '仍然创建', cancelButtonText: '返回补填' }
      )
    } catch {
      return
    }
  }
  const memberIds: string[] = createForm.value.memberIds || []
  const result = await createProject({
    projectName,
    deptId: createForm.value.deptId || 0,
    pmId: createForm.value.pmId,
    customerId: createForm.value.customerId || null,
    summary: String(createForm.value.summary || '').trim(),
    requirementIds: (createForm.value.requirementIds || []).map(String),
    productIds: (createForm.value.productIds || []).map(String),
    contractAmount: Number(createForm.value.contractAmount || 0),
    planHours: Number(createForm.value.planHours || 0),
    planStart: createForm.value.planStart || null,
    planEnd: createForm.value.planEnd || null,
    // 立项即带入项目组成员与组内角色（可多选）；项目经理和阶段负责人会自动入组，重复会被忽略
    members: memberIds.map((userId) => ({
      userId,
      roleInProjects: createForm.value.memberRoles?.[userId] || ['MEMBER']
    })),
    directorIds: createForm.value.directorIds || [],
    approvalMode: mode,
    // 直接立项 / 先开工后补审批立即进入进行中；先审批后开工忽略该值，审批通过后自动进入进行中
    startNow: mode !== 'PRE',
    stages: stages.map((stage, index) => ({
      stageName: stage.stageName,
      // 阶段负责人留空即由项目经理默认负责，避免每个阶段都要重复选一次
      ownerId: stage.ownerId || createForm.value.pmId,
      weight: Number(stage.weight || 0),
      seq: index + 1,
      planStart: stage.planStart || null,
      planEnd: stage.planEnd || null
    }))
  })
  createVisible.value = false
  // 总监再走一次既有设置接口：兼容尚未加载新字段的后端，且接口本身幂等
  const directorIds = (createForm.value.directorIds || []).map(String)
  if (directorIds.length) {
    try {
      await setProjectDirectors(result.id, directorIds)
    } catch {
      ElMessage.warning('项目已创建，但项目总监保存失败，请到详情「团队」页签补选')
    }
  }
  ElMessage.success(
    mode === 'RETRO'
      ? `项目已创建并开工：${result.projectCode}，请在 ${createOptions.value.retroDays || 7} 天内提交补审批`
      : mode === 'PRE'
        ? `项目已创建并提交审批：${result.projectCode}，审批通过后自动进入进行中`
        : `项目已创建并启动：${result.projectCode}`
  )
  // 切到新项目所在分组，避免创建后列表里看不到
  tab.value = mode === 'PRE' ? 'APPROVING' : 'RUNNING'
  page.value.pageNum = 1
  await load()
}

/**
 * 打开项目详情页。`tab` 指定落地页签（列表「直达」下拉用）；
 * 表格 `row-click` 会把 column 对象透传进来，非字符串时落到默认「计划」。
 */
const openDetail = async (row: any, tab?: unknown) => {
  const target = typeof tab === 'string' ? tab : ''
  await router.push({
    path: `/projects/${String(row.id)}`,
    query: target ? { tab: target } : {}
  })
}

/** 返回上一页（列表 / 工作台 / 审批等）；直接打开详情时回落项目列表。 */
const backToList = async () => {
  try {
    await load()
  } catch {
    /* 刷新失败不阻断返回，保留缓存列表，错误提示由请求拦截器统一弹出 */
  }
  // 从审批列表进入并完成审批后，通知缓存的审批页重新加载
  if (previousPagePath().split('?')[0] === '/approvals') notifyPageStale('/approvals')
  goBackOr(router, '/projects')
}

const pageEl = ref<HTMLElement | null>(null)

/* ------------------------------ 近期动态 ------------------------------ */
const activities = ref<ProjectActivity[]>([])
const activitiesLoading = ref(false)
const activityCollapsed = ref(false)
const activityMoreVisible = ref(false)
const activityMoreLoading = ref(false)
const activityMoreRows = ref<ProjectActivity[]>([])

/** 近期动态：变更、风险与问题关键事件按时间倒序，最多 10 条。 */
const loadActivities = async (id: string) => {
  activitiesLoading.value = true
  try {
    activities.value = await projectActivities(id)
  } catch {
    activities.value = []
  } finally {
    activitiesLoading.value = false
  }
}

/** 查看更多：抽屉里取最近 50 条关键动态。 */
const openActivityMore = async () => {
  if (!detail.value.id) return
  activityMoreVisible.value = true
  activityMoreLoading.value = true
  try {
    activityMoreRows.value = await projectActivities(detail.value.id, 50)
  } catch {
    activityMoreRows.value = []
  } finally {
    activityMoreLoading.value = false
  }
}

/** 小卡片里时间只留「月-日 时:分」，完整时间放 title 提示。 */
const shortTime = (value: string) => (value ? value.slice(5, 16) : '—')

const activityTagType = (item: ProjectActivity): 'primary' | 'warning' | 'danger' => {
  if (item.type === 'CHANGE') return 'primary'
  if (item.type === 'BUG') return 'danger'
  if (item.type === 'PROD') return 'warning'
  return item.type === 'ISSUE' ? 'danger' : 'warning'
}

/** 点条目跳到对应明细：问题去独立详情页，风险/变更留在项目页签。 */
const openActivity = (item: ProjectActivity) => {
  if (!item) return
  activityMoreVisible.value = false
  if (item.type === 'BUG' || item.type === 'PROD') {
    if (!item.issueId) return
    router.push(item.type === 'PROD' ? `/prod-issues/${item.issueId}` : `/bugs/${item.issueId}`)
    return
  }
  if (item.type === 'CHANGE') {
    activeTab.value = store.has('change:view') ? 'changes' : 'risks'
    return
  }
  activeTab.value = 'risks'
}

/**
 * 详情页取数：只依赖路由里的项目 ID，支持直接打开 / 刷新 / 分享链接。
 * 落地页签由 `?tab=` 决定（缺省「计划」），变更记录 / 周报按权限决定是否可用，不可用时回落到「计划」。
 */
const loadDetail = async (id: string, tab?: unknown) => {
  const projectChanged = String(detail.value.id || '') !== String(id)
  if (projectChanged) {
    issuePage.value.pageNum = 1
    issueStatsLoadedKey.value = ''
    issueStatsLoadedAt.value = 0
  }
  detailLoading.value = true
  try {
    detail.value = await projectDetail(id)
    // 拿到项目名就立即更新标签栏 / 面包屑，不等后面各页签的统计接口全部加载完
    setPageTitle(pagePath, String(detail.value.projectName || ''))
    addMemberIds.value = []
    riskOnlyOpen.value = false
    weeklyFilter.value = { weekStart: '', status: '' }
    weeklyPage.value.pageNum = 1
    weeklyTargetReport.value = null
    // 页签标题要显示问题数量，详情加载时取一次；同项目已有缓存则复用
    ensureIssueStatsLoaded()
    // 阶段 / 成员 / 总监与文档 / 风险 / 预警 / 近期动态 / 周报互不依赖，全部并行请求，
    // 右侧近期动态不必等前面串行请求逐个返回后才开始
    await Promise.all([
      listStages(id).then((rows) => {
        stages.value = rows
      }),
      listMembers(id).then((rows) => {
        members.value = rows
      }),
      loadNodeData(),
      loadRisks(),
      loadAlerts(),
      loadActivities(id),
      loadWeeklies()
    ])
    // 换项目时团队日志回到本周第一页，避免沿用上一个项目的筛选；同一项目从标签栏返回时保留缓存
    if (projectChanged) {
      projectLogsScope.value = 'WEEK'
      projectLogsKeyword.value = ''
      projectLogsUserId.value = ''
      projectLogsPage.value.pageNum = 1
      projectLogs.value = []
      projectLogsTotal.value = 0
      projectLogsSummary.value = null
      projectLogsRoleRestricted.value = false
      projectLogsLoadedKey.value = ''
      projectLogsLoadedAt.value = 0
    }
    // 标签栏与面包屑改用项目名，同时打开多个项目时不再是一排「项目详情」
    const target = typeof tab === 'string' ? tab : 'plan'
    const allowed = new Set(['team', 'plan', 'risks', 'issues', 'docs'])
    if (store.has('change:view')) allowed.add('changes')
    if (canViewWeekly.value) allowed.add('weekly')
    if (canViewTeamLogs.value) allowed.add('logs')
    activeTab.value = allowed.has(target) ? target : 'plan'
    if (activeTab.value === 'logs') ensureProjectLogsLoaded()
    // 从其他页面经标签栏返回时地址栏不带 ?tab=，把当前页签补回地址栏，刷新后也能保持
    const queryTab = Array.isArray(route.query.tab) ? route.query.tab[0] : route.query.tab
    if (String(queryTab || '') !== activeTab.value) {
      void router.replace({ path: route.path, query: { ...route.query, tab: activeTab.value } })
    }
    await nextTick()
    pageEl.value?.scrollIntoView({ block: 'start' })
  } catch {
    // 项目不存在或无权查看：退回列表，错误提示由请求拦截器统一给出
    await router.replace('/projects')
  } finally {
    detailLoading.value = false
  }
}

/** 切到「风险」时重新算一次预警，避免在计划页改完排期后仍然看到旧预警。 */
watch(activeTab, (value) => {
  if (isDetailView && value === 'risks' && detail.value.id) void loadAlerts()
  if (isDetailView && value === 'issues' && detail.value.id) ensureIssueStatsLoaded()
  if (isDetailView && value === 'logs' && detail.value.id) ensureProjectLogsLoaded()
  // 明细页签里改过风险 / 变更后回到概览，动态要跟上
  if (isDetailView && detail.value.id) void loadActivities(String(detail.value.id))
})

/** 页签同步到地址栏，刷新后还能回到同一个页签。 */
watch(activeTab, (value) => {
  if (!isDetailView) return
  if (String(route.query.tab || '') === value) return
  void router.replace({ path: route.path, query: { ...route.query, tab: value } })
})

const refreshDetail = async () => {
  detail.value = await projectDetail(detail.value.id)
  members.value = await listMembers(detail.value.id)
}

/** 项目经理选择器回显：单选 PersonPicker 需要数组形态。 */
const pmPickerIds = computed(() => (detail.value.pmId ? [String(detail.value.pmId)] : []))
/** 迁移保留的停用项目经理不在启用人员列表里，补一条回显（选择弹窗内会过滤掉不可重选）。 */
const pmPickerUsers = computed(() => {
  const list = users.value.slice()
  const pmId = String(detail.value.pmId || '')
  if (!pmId || list.some((user: any) => String(user.id) === pmId)) return list
  const member: any = members.value.find(
    (item: any) => String(item.userId ?? item.id) === pmId
  )
  list.push({
    id: detail.value.pmId,
    realName: detail.value.pmName || member?.realName || '未知人员',
    username: member?.username || '',
    deptId: member?.deptId || detail.value.deptId || 0,
    disabled: true
  })
  return list
})
const pmDisabled = computed(() =>
  members.value.some(
    (item: any) =>
      String(item.userId ?? item.id) === String(detail.value.pmId || '') && item.userDisabled
  )
)

/**
 * 项目经理改为「选完即生效」：不再需要确认按钮，留痕原因由系统按
 * 「原负责人 → 新负责人」自动生成（后端 reason 允许为空时也会兜底）。
 */
const onPickPm = async (ids: string[]) => {
  const target = String(ids?.[0] || '')
  if (!target || target === String(detail.value.pmId || '')) return
  await doChangePm(target)
}

const doChangePm = async (target: string) => {
  if (!target || target === String(detail.value.pmId || '')) return
  const before = detail.value.pmName || userName(detail.value.pmId)
  const after = users.value.find((item) => String(item.id) === target)?.realName || '—'
  await changeProjectPm(detail.value.id, target, `变更项目经理：${before} → ${after}`)
  ElMessage.success('项目经理已变更，原项目经理已转为普通成员')
  await refreshDetail()
  await load()
}

/* 基础信息（名称 / 说明 / 客户 / 部门 / 合同金额 / 预计工时 / 计划周期）：立项后列表里不可改，详情顶部「编辑信息」维护 */
const basicVisible = ref(false)
const basicSaving = ref(false)
const basicForm = ref<{
  projectName: string
  summary: string
  customerId: string
  requirementIds: string[]
  productIds: string[]
  deptId: string | number
  contractAmount: number
  planHours: number
  planStart: string
  planEnd: string
}>({
  projectName: '',
  summary: '',
  customerId: '',
  requirementIds: [],
  productIds: [],
  deptId: '',
  contractAmount: 0,
  planHours: 0,
  planStart: '',
  planEnd: ''
})

/* 编辑弹窗的原始需求：与新建项目同一套规则（客户跟随、跨客户拦截）。 */
const basicRequirementOptions = ref<RequirementOption[]>([])
const basicRequirementPicked = ref<Record<string, RequirementOption>>({})
const basicRequirementLoading = ref(false)
const basicRequirementLocked = ref(false)
/** 打开弹窗时的初值：保存时只提交真正改过的字段，避免把历史脏数据再写一遍。 */
const basicInitialRequirementIds = ref<string[]>([])
const basicInitialCustomerId = ref('')
const derivedBasicRequirementCustomer = computed(() => {
  for (const id of basicForm.value.requirementIds || []) {
    const meta =
      basicRequirementOptions.value.find((item) => item.id === String(id)) ||
      basicRequirementPicked.value[String(id)]
    if (meta?.customerId) return meta.customerId
  }
  return ''
})
const searchBasicRequirements = async (keyword = '') => {
  basicRequirementLoading.value = true
  const picked = Object.values(basicRequirementPicked.value)
  const lockedCustomer = derivedBasicRequirementCustomer.value
  try {
    const data = await listRequirements({ pageNum: 1, pageSize: 20, keyword: String(keyword || '') })
    const options = ((data?.list || []) as any[])
      .map((item) => ({
        id: String(item.id),
        label: `${item.reqName || '未命名需求'}${item.reqCode ? `（${item.reqCode}）` : ''}`,
        customerId: String(item.customerId || ''),
        customerName: String(item.customerName || '')
      }))
      .filter((item) => !lockedCustomer || !item.customerId || item.customerId === lockedCustomer)
    basicRequirementOptions.value = [
      ...picked.filter((item) => !options.some((row) => row.id === item.id)),
      ...options
    ]
  } catch {
    basicRequirementOptions.value = picked
  } finally {
    basicRequirementLoading.value = false
  }
}
watch(
  () => basicForm.value.requirementIds,
  (ids: string[], prev: string[] = []) => {
    const selected = (ids || []).map(String)
    const next: Record<string, RequirementOption> = {}
    for (const id of selected) {
      next[id] =
        basicRequirementOptions.value.find((item) => item.id === id) ||
        basicRequirementPicked.value[id] || { id, label: id }
    }
    const customers = new Set(
      selected
        .map((id) => next[id]?.customerId)
        .filter((customerId): customerId is string => Boolean(customerId))
    )
    if (customers.size > 1) {
      ElMessage.warning('同一项目只能关联同一客户的需求，请先移除其他客户的需求')
      basicForm.value.requirementIds = prev || []
      return
    }
    basicRequirementPicked.value = next
    const customerId = [...customers][0] || ''
    basicRequirementLocked.value = Boolean(customerId)
    if (!customerId) return
    basicForm.value.customerId = customerId
    if (!customerOptions.value.some((item) => item.id === customerId)) {
      const name = selected.map((id) => next[id]?.customerName).find(Boolean)
      customerOptions.value.unshift({ id: customerId, label: name || `客户 ${customerId}` })
    }
  },
  { deep: true }
)
/** 编辑弹窗的关联产品：与新建项目同一套远程搜索，保存时仅提交变更项。 */
const basicProductOptions = ref<ProductOption[]>([])
const basicProductPicked = ref<Record<string, ProductOption>>({})
const basicProductLoading = ref(false)
const basicInitialProductIds = ref<string[]>([])
const searchBasicProducts = async (keyword = '') => {
  basicProductLoading.value = true
  const picked = Object.values(basicProductPicked.value)
  try {
    const data = await listProducts({
      pageNum: 1,
      pageSize: 20,
      keyword: String(keyword || '').trim() || undefined
    })
    const options = ((data?.list || []) as any[]).map((item) => ({
      id: String(item.id),
      label: productOptionLabel(item)
    }))
    basicProductOptions.value = [
      ...picked.filter((item) => !options.some((row) => row.id === item.id)),
      ...options
    ]
  } catch {
    basicProductOptions.value = picked
  } finally {
    basicProductLoading.value = false
  }
}
watch(
  () => basicForm.value.productIds,
  (ids: string[]) => {
    const next: Record<string, ProductOption> = {}
    for (const raw of ids || []) {
      const id = String(raw)
      next[id] =
        basicProductOptions.value.find((item) => item.id === id) ||
        basicProductPicked.value[id] || { id, label: id }
    }
    basicProductPicked.value = next
  },
  { deep: true }
)

/* 项目级「自动通知」开关：关闭后该项目不再排队立项/审批/状态变更等邮件 */
const notifySaving = ref(false)
const toggleNotify = async (value: any) => {
  const enabled = Boolean(value)
  notifySaving.value = true
  try {
    // 原因留空：后端按「自动通知：是 → 否」这类字段变化自动生成留痕原因
    await updateProject(detail.value.id, { notifyEnabled: enabled })
    detail.value.notifyEnabled = enabled
    ElMessage.success(
      enabled ? '已开启本项目自动通知' : '已关闭本项目自动通知，之后不再发送该项目邮件'
    )
  } catch {
    detail.value.notifyEnabled = !enabled
  } finally {
    notifySaving.value = false
  }
}

const openBasic = async () => {
  if (canViewCustomers.value) await loadCustomers()
  const requirementBriefs = ((detail.value?.requirements || []) as any[]).map((item) => ({
    id: String(item.id),
    label: `${item.reqName || '未命名需求'}${item.reqCode ? `（${item.reqCode}）` : ''}`,
    customerId: String(item.customerId || ''),
    customerName: String(item.customerName || '')
  }))
  basicRequirementPicked.value = Object.fromEntries(
    requirementBriefs.map((item) => [item.id, item])
  )
  basicRequirementOptions.value = [...requirementBriefs]
  const storedRequirementIds = ((detail.value?.requirementIds || []) as unknown[]).map(String)
  // 详情已能解析出需求名称时，以 brief 里的 id 为准（可纠正历史上被前端转 Number 丢精度的脏关联）
  const resolvedRequirementIds = requirementBriefs.map((item) => item.id)
  const requirementIds =
    resolvedRequirementIds.length === storedRequirementIds.length
      ? resolvedRequirementIds
      : storedRequirementIds
  const productBriefs = ((detail.value?.products || []) as any[]).map((item) => ({
    id: String(item.id),
    label: productOptionLabel(item)
  }))
  basicProductPicked.value = Object.fromEntries(productBriefs.map((item) => [item.id, item]))
  basicProductOptions.value = [...productBriefs]
  const storedProductIds = ((detail.value?.productIds || []) as unknown[]).map(String)
  const resolvedProductIds = productBriefs.map((item) => item.id)
  const productIds =
    resolvedProductIds.length === storedProductIds.length ? resolvedProductIds : storedProductIds
  basicForm.value = {
    projectName: String(detail.value.projectName || ''),
    summary: String(detail.value.summary || ''),
    customerId: String(detail.value.customerId || ''),
    requirementIds,
    productIds,
    deptId: String(detail.value.deptId || ''),
    contractAmount: Number(detail.value.contractAmount || 0),
    planHours: Number(detail.value.planHours || 0),
    planStart: String(detail.value.planStart || ''),
    planEnd: String(detail.value.planEnd || '')
  }
  basicInitialRequirementIds.value = requirementIds.slice()
  basicInitialProductIds.value = productIds.slice()
  basicInitialCustomerId.value = basicForm.value.customerId
  basicVisible.value = true
  // 先拉一次默认列表：否则未输入关键词时远程下拉只有「无数据」
  void searchBasicRequirements()
  if (canViewProducts.value) void searchBasicProducts()
  // 客户列表可能分页截断或当前账号无 CRM 权限：补一条占位，避免把已关联客户显示成裸 ID
  const customerId = basicForm.value.customerId
  if (customerId && !customerOptions.value.some((item) => item.id === customerId)) {
    try {
      const data: any = await customerDetail(customerId)
      customerOptions.value.unshift({
        id: customerId,
        label: `${data?.customerName || '未命名客户'}${data?.customerCode ? `（${data.customerCode}）` : ''}`
      })
    } catch {
      customerOptions.value.unshift({ id: customerId, label: `客户 ${customerId}` })
    }
  }
}
const saveBasic = async () => {
  const {
    projectName,
    summary,
    customerId,
    requirementIds,
    productIds,
    deptId,
    contractAmount,
    planHours,
    planStart,
    planEnd
  } = basicForm.value
  if (!projectName.trim()) {
    ElMessage.warning('项目名称不能为空')
    return
  }
  if (planStart && planEnd && planStart > planEnd) {
    ElMessage.warning('计划开始日期不能晚于计划结束日期')
    return
  }
  basicSaving.value = true
  try {
    const nextRequirements = (requirementIds || []).map(String)
    const payload: Record<string, unknown> = {
      projectName: projectName.trim(),
      summary: summary.trim(),
      deptId: deptId || 0,
      contractAmount: Number(contractAmount || 0),
      planHours: Number(planHours || 0),
      // 显式传 null 表示清空计划日期，让项目回到「未排期」
      planStart: planStart || null,
      planEnd: planEnd || null
    }
    // 需求和客户只在真的改过时提交：ID 是雪花号，按字符串传，避免历史脏数据被再次回写
    if (nextRequirements.join(',') !== basicInitialRequirementIds.value.join(',')) {
      payload.requirementIds = nextRequirements
    }
    const nextProducts = (productIds || []).map(String)
    if (nextProducts.join(',') !== basicInitialProductIds.value.join(',')) {
      payload.productIds = nextProducts
    }
    if (String(customerId || '') !== basicInitialCustomerId.value) {
      payload.customerId = customerId || 0
    }
    await updateProject(detail.value.id, payload)
    ElMessage.success('项目信息已更新')
    basicVisible.value = false
    await refreshDetail()
    await load()
  } finally {
    basicSaving.value = false
  }
}

/* ------------------------------ 项目周报 ------------------------------ */
interface WeeklyStats {
  totalHours?: number
  logCount?: number
  memberCount?: number
  riskLogCount?: number
  dateFrom?: string
  dateTo?: string
}

const WEEKLY_STATUS_LABEL: Record<string, string> = { GENERATED: '待确认', CONFIRMED: '已确认' }
const WEEKLY_SOURCE_LABEL: Record<string, string> = {
  AUTO: '自动生成',
  MANUAL: '手动生成'
}
const LOG_STATUS_LABEL: Record<string, string> = {
  DRAFT: '草稿',
  SUBMITTED: '待确认',
  PENDING_APPROVE: '补填待审批',
  CONFIRMED: '已确认',
  REJECTED: '已驳回'
}

/** 项目周报只对项目经理与领导层开放：以后端下发的 `canViewWeekly` 为准 */
const canViewWeekly = computed(() => {
  if (detail.value?.canViewWeekly !== undefined) return Boolean(detail.value.canViewWeekly)
  return store.has('worklog:view')
})
/** 项目周报生成 / 编辑 / 确认：实际项目经理、PMO 或管理员；公司领导只读（后端下发） */
const canManageWeekly = computed(() => Boolean(detail.value?.canManageWeekly))
/** 团队日志：项目经理 / 领导层，或项目成员且开启「项目组互看」，以后端下发为准 */
const canViewTeamLogs = computed(() => {
  if (detail.value?.canViewTeamLogs !== undefined) return Boolean(detail.value.canViewTeamLogs)
  return canViewWeekly.value
})
const weeklies = ref<WeeklyItem[]>([])
const weeklyLoading = ref(false)
const weeklyGenerating = ref(false)
const weeklyTotal = ref(0)
const weeklyPage = ref({ pageNum: 1, pageSize: 5 })
const weeklyFilter = ref({ weekStart: '', status: '' })
const weeklyReportVisible = ref(false)
const weeklyReportLoading = ref(false)
const weeklyReport = ref<WeeklyItem | null>(null)
const weeklyReportTab = ref<'content' | 'logs'>('content')
const weeklyLogs = ref<any[]>([])
const weeklyLogsLoading = ref(false)
/** 周报团队日志详情：项目页内右侧抽屉，不离开当前项目上下文 */
const teamLogDetailVisible = ref(false)
const teamLogDetailLoading = ref(false)
const teamLogDetailData = ref<any | null>(null)
/** 团队日志范围：WEEK=周报所属周（默认），ALL=项目全周期 */
const teamLogScope = ref<'WEEK' | 'ALL'>('WEEK')
const teamLogKeyword = ref('')
const teamLogPage = ref({ pageNum: 1, pageSize: 20 })
const teamLogTotal = ref(0)
const teamLogSummary = ref<TeamWorklogSummary | null>(null)
/* 项目详情「团队日志」主页签：与周报里的子页签同源，默认看本周、可切整个项目周期 */
const projectLogs = ref<Record<string, unknown>[]>([])
const projectLogsLoading = ref(false)
const projectLogsTotal = ref(0)
const projectLogsSummary = ref<TeamWorklogSummary | null>(null)
const projectLogsScope = ref<'WEEK' | 'ALL'>('WEEK')
const projectLogsKeyword = ref('')
const projectLogsUserId = ref('')
const projectLogsPage = ref({ pageNum: 1, pageSize: 20 })
/** 团队日志提交人筛选项：仅本项目成员，避免列出与项目无关的人。 */
const projectLogsAuthorOptions = computed(() => {
  const seen = new Set<string>()
  const list: any[] = []
  for (const item of members.value) {
    const id = String(item.userId ?? item.id ?? '')
    if (!id || seen.has(id)) continue
    seen.add(id)
    list.push(item)
  }
  if (projectLogsUserId.value && !seen.has(projectLogsUserId.value)) {
    list.push({ id: projectLogsUserId.value, realName: `用户 ${projectLogsUserId.value}` })
  }
  return list.sort((a, b) =>
    String(a.realName || a.username || '').localeCompare(
      String(b.realName || b.username || ''),
      'zh-CN'
    )
  )
})
/** 团队日志页签缓存标记：切页签不重复请求，超过 STALE_MS 后在后台静默刷新 */
const projectLogsLoadedKey = ref('')
const projectLogsLoadedAt = ref(0)
const PROJECT_LOGS_STALE_MS = 60_000
/** 当前账号是否受团队日志组内角色隔离（用于工具栏提示） */
const projectLogsRoleRestricted = ref(false)
const weeklyEditing = ref(false)
const weeklySaving = ref(false)

/**
 * 日期列时刻：同一天提交时补上 HH:mm，用来分辨同日多条日志。
 * 补填日志的提交日与工作日期不同，不并排显示（容易被误读成当天），完整时间放在悬浮提示里。
 */
const logClockText = (row: any) => {
  const raw = String(row.submitAt || '').trim()
  if (!raw) return ''
  const [day, clock = ''] = raw.split(' ')
  if (!clock || day !== String(row.logDate || '')) return ''
  return clock.slice(0, 5)
}
const weeklyForm = ref({ title: '', content: '' })

const weeklyStats = computed<WeeklyStats>(() => (weeklyReport.value?.stats as WeeklyStats) || {})
const weeklyHtml = computed(() => renderMarkdown(stripLeadingTitle(weeklyReport.value?.content || '')))
const weeklyDirty = computed(
  () =>
    !!weeklyReport.value &&
    (weeklyForm.value.content !== (weeklyReport.value.content || '') ||
      weeklyForm.value.title !== (weeklyReport.value.title || ''))
)

/** 「生成周报」的目标周：选了周次就按周次（已归一为 ISO 周一），否则按本周 */
const weeklyTargetWeek = computed(
  () => toWeekStart(weeklyFilter.value.weekStart) || mondayOf()
)
/** 目标周文案：选了周次显示该周标签，否则明确写成「本周」 */
const weeklyTargetLabel = computed(() => {
  const label = weekLabelOf(weeklyTargetWeek.value)
  return weeklyFilter.value.weekStart ? label : `本周（${label}）`
})
/** 目标周已有的周报：用来把按钮变成「重新生成」并提前提示会覆盖 */
const weeklyTargetReport = ref<WeeklyItem | null>(null)

const loadWeeklyTarget = async () => {
  if (!detail.value.id || !canViewWeekly.value) {
    weeklyTargetReport.value = null
    return
  }
  try {
    const data = await listWeeklies({
      scope: 'PROJECT',
      projectId: detail.value.id,
      weekStart: weeklyTargetWeek.value,
      pageNum: 1,
      pageSize: 1
    })
    weeklyTargetReport.value = (data.list || [])[0] || null
  } catch {
    weeklyTargetReport.value = null
  }
}

const loadWeeklies = async () => {
  if (!detail.value.id || !canViewWeekly.value) {
    weeklies.value = []
    weeklyTotal.value = 0
    return
  }
  weeklyLoading.value = true
  try {
    const data = await listWeeklies({
      scope: 'PROJECT',
      projectId: detail.value.id,
      weekStart: weeklyFilter.value.weekStart || undefined,
      status: weeklyFilter.value.status || undefined,
      pageNum: weeklyPage.value.pageNum,
      pageSize: weeklyPage.value.pageSize
    })
    weeklies.value = data.list || []
    weeklyTotal.value = Number(data.total || 0)
  } catch {
    weeklies.value = []
    weeklyTotal.value = 0
  } finally {
    weeklyLoading.value = false
  }
  await loadWeeklyTarget()
}

const searchWeeklies = () => {
  weeklyPage.value.pageNum = 1
  loadWeeklies()
}

/** 周选择器返回「周日」，换算成后端使用的 ISO 周一后再查，否则按周过滤查不到 */
const onWeeklyWeekChange = (value: any) => {
  weeklyFilter.value.weekStart = toWeekStart(String(value || ''))
  searchWeeklies()
}

/** 生成目标周的项目周报；同一周已有则弹窗确认覆盖，后端会校验项目经理权限 */
const generateProjectWeekly = async () => {
  const weekStart = weeklyTargetWeek.value
  if (!(await confirmWeeklyOverwrite({ scope: 'PROJECT', projectId: detail.value.id, weekStart }))) return
  weeklyGenerating.value = true
  try {
    const item = await generateWeekly({
      scope: 'PROJECT',
      projectId: detail.value.id,
      weekStart
    })
    ElMessage.success(
      `周报已${Number(item.revision || 1) > 1 ? '覆盖更新' : '生成'}（v${item.revision || 1}），请核对后确认`
    )
    await loadWeeklies()
    await openWeeklyReport(item)
  } finally {
    weeklyGenerating.value = false
  }
}

/** 周报团队日志：在项目页内打开只读详情抽屉，不切换路由。 */
const openTeamWorklog = async (row: Record<string, unknown>) => {
  const worklogId = String(row?.id || '')
  if (!worklogId) return
  teamLogDetailVisible.value = true
  teamLogDetailLoading.value = true
  teamLogDetailData.value = null
  try {
    teamLogDetailData.value = await worklogDetail(worklogId)
  } catch {
    teamLogDetailVisible.value = false
  } finally {
    teamLogDetailLoading.value = false
  }
}

/** 团队日志：与项目周报同权限，只回已生效日志，支持「本周 / 全周期」切换与分页 */
const loadTeamLogs = async () => {
  const report = weeklyReport.value
  if (!report) return
  weeklyLogsLoading.value = true
  try {
    const weekOnly = teamLogScope.value === 'WEEK'
    const data = await projectTeamWorklogs({
      projectId: report.projectId || detail.value.id,
      dateFrom: weekOnly ? report.weekStart : undefined,
      dateTo: weekOnly ? report.weekEnd : undefined,
      keyword: teamLogKeyword.value.trim() || undefined,
      pageNum: teamLogPage.value.pageNum,
      pageSize: teamLogPage.value.pageSize
    })
    weeklyLogs.value = data.list || []
    teamLogTotal.value = Number(data.total || 0)
    teamLogSummary.value = data.summary || null
  } catch {
    weeklyLogs.value = []
    teamLogTotal.value = 0
    teamLogSummary.value = null
  } finally {
    weeklyLogsLoading.value = false
  }
}

/** 团队日志范围：胶囊筛选，与「文档」页签的分类胶囊同一套样式 */
const LOG_SCOPE_TABS: { key: 'WEEK' | 'ALL'; label: string }[] = [
  { key: 'WEEK', label: '本周' },
  { key: 'ALL', label: '整个项目周期' }
]

/** 切换范围 / 关键字后从第一页重新取数 */
const searchTeamLogs = () => {
  teamLogPage.value.pageNum = 1
  loadTeamLogs()
}

const switchTeamLogScope = (key: 'WEEK' | 'ALL') => {
  if (teamLogScope.value === key) return
  teamLogScope.value = key
  searchTeamLogs()
}

/* ------------------------------ 团队日志（项目主页签） ------------------------------ */
/** 本周一与本周日（ISO 周，项目团队日志「本周」范围）。 */
const currentWeekRange = () => {
  const start = mondayOf()
  const endDate = new Date(`${start}T00:00:00`)
  endDate.setDate(endDate.getDate() + 6)
  const month = String(endDate.getMonth() + 1).padStart(2, '0')
  const day = String(endDate.getDate()).padStart(2, '0')
  return { start, end: `${endDate.getFullYear()}-${month}-${day}` }
}

/** 团队日志当前查询条件标识：项目 + 范围 + 关键字 + 页码。 */
const projectLogsKey = () => {
  const weekOnly = projectLogsScope.value === 'WEEK'
  const week = currentWeekRange()
  return [
    detail.value.id,
    projectLogsScope.value,
    weekOnly ? `${week.start}|${week.end}` : '',
    projectLogsKeyword.value.trim(),
    projectLogsUserId.value,
    projectLogsPage.value.pageNum,
    projectLogsPage.value.pageSize
  ].join('|')
}

let projectLogsRequestSeq = 0

/** 项目团队日志：按「本周 / 整个项目周期」取已生效日志，附人数与工时汇总。 */
const fetchProjectLogs = async (silent = false) => {
  if (!detail.value.id || !canViewTeamLogs.value) return
  const key = projectLogsKey()
  const seq = ++projectLogsRequestSeq
  if (!silent) projectLogsLoading.value = true
  try {
    const weekOnly = projectLogsScope.value === 'WEEK'
    const week = currentWeekRange()
    const data = await projectTeamWorklogs({
      projectId: detail.value.id,
      dateFrom: weekOnly ? week.start : undefined,
      dateTo: weekOnly ? week.end : undefined,
      keyword: projectLogsKeyword.value.trim() || undefined,
      userId: projectLogsUserId.value || undefined,
      pageNum: projectLogsPage.value.pageNum,
      pageSize: projectLogsPage.value.pageSize
    })
    if (seq !== projectLogsRequestSeq) return
    projectLogs.value = data.list || []
    projectLogsTotal.value = Number(data.total || 0)
    projectLogsSummary.value = data.summary || null
    projectLogsRoleRestricted.value = Boolean(data.roleRestricted)
    projectLogsLoadedKey.value = key
    projectLogsLoadedAt.value = Date.now()
  } catch {
    if (seq !== projectLogsRequestSeq || silent) return
    projectLogs.value = []
    projectLogsTotal.value = 0
    projectLogsSummary.value = null
    projectLogsRoleRestricted.value = false
    projectLogsLoadedKey.value = ''
    projectLogsLoadedAt.value = 0
  } finally {
    if (!silent && seq === projectLogsRequestSeq) projectLogsLoading.value = false
  }
}

/** 手动刷新 / 筛选 / 分页：强制请求并显示加载状态。 */
const loadProjectLogs = () => {
  void fetchProjectLogs(false)
}

/** 进入团队日志页签：同查询条件下命中缓存直接展示，超过 60 秒后台静默刷新。 */
const ensureProjectLogsLoaded = () => {
  if (!detail.value.id || !canViewTeamLogs.value || projectLogsLoading.value) return
  const key = projectLogsKey()
  if (projectLogsLoadedKey.value !== key) {
    void fetchProjectLogs(false)
    return
  }
  if (Date.now() - projectLogsLoadedAt.value >= PROJECT_LOGS_STALE_MS) {
    void fetchProjectLogs(true)
  }
}

const searchProjectLogs = () => {
  projectLogsPage.value.pageNum = 1
  void fetchProjectLogs(false)
}

const switchProjectLogScope = (key: 'WEEK' | 'ALL') => {
  if (projectLogsScope.value === key) return
  projectLogsScope.value = key
  searchProjectLogs()
}

const openWeeklyReport = async (row: any) => {
  weeklyReportVisible.value = true
  weeklyReportLoading.value = true
  weeklyReportTab.value = 'content'
  weeklyEditing.value = false
  weeklyReport.value = row as WeeklyItem
  weeklyForm.value = {
    title: weeklyReport.value?.title || '',
    content: weeklyReport.value?.content || ''
  }
  weeklyLogs.value = []
  teamLogScope.value = 'WEEK'
  teamLogKeyword.value = ''
  teamLogPage.value.pageNum = 1
  teamLogTotal.value = 0
  teamLogSummary.value = null
  try {
    weeklyReport.value = await weeklyDetail(String(row.id))
    weeklyForm.value = {
      title: weeklyReport.value.title || '',
      content: weeklyReport.value.content || ''
    }
    await loadTeamLogs()
  } finally {
    weeklyReportLoading.value = false
  }
}

const toggleWeeklyEdit = () => {
  if (!weeklyReport.value) return
  if (!weeklyEditing.value) {
    // 编辑的是周报正文：在「团队日志」页签点编辑时先切回正文，避免看起来没反应
    weeklyReportTab.value = 'content'
  }
  if (weeklyEditing.value && weeklyDirty.value) {
    weeklyForm.value = {
      title: weeklyReport.value.title || '',
      content: weeklyReport.value.content || ''
    }
  }
  weeklyEditing.value = !weeklyEditing.value
}

/** 确认前可自由改标题 / 正文，保存后仍在「待确认」 */
const saveWeekly = async () => {
  if (!weeklyReport.value) return
  if (!weeklyForm.value.content.trim()) {
    ElMessage.warning('周报正文不能为空')
    return
  }
  weeklySaving.value = true
  try {
    weeklyReport.value = await updateWeekly(String(weeklyReport.value.id), {
      title: weeklyForm.value.title.trim(),
      content: weeklyForm.value.content
    })
    weeklyForm.value = {
      title: weeklyReport.value.title || '',
      content: weeklyReport.value.content || ''
    }
    weeklyEditing.value = false
    ElMessage.success('已保存')
    await loadWeeklies()
  } finally {
    weeklySaving.value = false
  }
}

/** 重新生成：覆盖现有正文（版本 +1），已确认的会回到待确认，需要重新确认 */
const regenerateWeekly = async () => {
  const report = weeklyReport.value
  if (!report) return
  if (
    !(await confirmWeeklyOverwrite({
      scope: 'PROJECT',
      projectId: detail.value.id,
      weekStart: report.weekStart
    }))
  ) {
    return
  }
  weeklyGenerating.value = true
  try {
    const item = await generateWeekly({
      scope: 'PROJECT',
      projectId: detail.value.id,
      weekStart: report.weekStart
    })
    weeklyReport.value = item
    weeklyForm.value = { title: item.title || '', content: item.content || '' }
    weeklyEditing.value = false
    ElMessage.success('已重新生成')
    await loadWeeklies()
  } finally {
    weeklyGenerating.value = false
  }
}

const doConfirmWeekly = async (row: any) => {
  try {
    await ElMessageBox.confirm(
      '确认后周报归档，不再随日志自动变化，正文也不能再编辑。确认提交？',
      '确认周报',
      { type: 'warning', confirmButtonText: '确认归档', cancelButtonText: '再看看' }
    )
  } catch {
    return
  }
  // 还没保存的编辑先落库，避免确认后丢失改动
  if (weeklyEditing.value && weeklyDirty.value) await saveWeekly()
  const updated = await confirmWeekly(String(row.id))
  weeklyReport.value = updated
  weeklyForm.value = { title: updated.title || '', content: updated.content || '' }
  weeklyEditing.value = false
  ElMessage.success('周报已确认归档')
  await loadWeeklies()
}

/**
 * 项目成员：选完即入组，不再需要「添加成员」按钮。
 *
 * 失败（例如已在组内、账号已停用）不会中断整批，最后统一提示失败人数。
 */
let memberAdding = false
const doAddMember = async (ids: string[]) => {
  if (memberAdding || !ids.length) return
  memberAdding = true
  addMemberIds.value = []
  let added = 0
  const failed: string[] = []
  try {
    for (const userId of ids) {
      const user = users.value.find((item) => String(item.id) === String(userId))
      try {
        await addMember(detail.value.id, {
          userId,
          deptId: String(user?.deptId || '0'),
          // 默认「成员」；需要区分开发/测试等角色时在列表里行内改
          roleInProject: 'MEMBER'
        })
        added += 1
      } catch {
        failed.push(user?.realName || String(userId))
      }
    }
  } finally {
    memberAdding = false
  }
  if (added) {
    ElMessage.success(`已添加 ${added} 名成员`)
    await refreshDetail()
  }
  if (failed.length) {
    ElMessage.warning(`${failed.join('、')} 添加失败（可能已在组内或账号已停用）`)
  }
}

watch(addMemberIds, (next) => {
  if (memberAdding || !next?.length) return
  void doAddMember(next.map(String))
})

/** 成员组内角色：优先读数组，兼容旧的单值字符串（逗号分隔也能解析）。 */
const rowRoleCodes = (row: any): string[] => {
  const list = row?.roleInProjects
  if (Array.isArray(list) && list.length) return list.map(String)
  const raw = String(row?.roleInProject || '')
  return raw
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)
}
const rowRoleLabel = (row: any) =>
  rowRoleCodes(row)
    .map((code) => dictOf(MEMBER_ROLE, code).label)
    .join(' / ') || '—'
const rowRoleTagType = (row: any) => dictOf(MEMBER_ROLE, rowRoleCodes(row)[0] || '').type
const rowIsDirector = (row: any) => rowRoleCodes(row).includes('DIRECTOR')

/** 项目成员筛选与前端分页：人多时按姓名/账号/组内角色收窄，列表只渲染当前页 */
const memberKeyword = ref('')
const memberRoleFilter = ref('')
const memberPage = ref({ pageNum: 1, pageSize: 10 })
const MEMBER_PAGE_SIZES = [10, 20, 50, 100]
const filteredMembers = computed(() => {
  const kw = memberKeyword.value.trim().toLowerCase()
  const role = memberRoleFilter.value
  return members.value.filter((row) => {
    if (role && !rowRoleCodes(row).includes(role)) return false
    if (!kw) return true
    const name = String(row.realName || '').toLowerCase()
    const username = String(row.username || '').toLowerCase()
    return name.includes(kw) || username.includes(kw)
  })
})
const pagedMembers = computed(() => {
  const start = (memberPage.value.pageNum - 1) * memberPage.value.pageSize
  return filteredMembers.value.slice(start, start + memberPage.value.pageSize)
})
const onMemberSizeChange = () => {
  memberPage.value.pageNum = 1
}
watch([memberKeyword, memberRoleFilter, () => detail.value.id], () => {
  memberPage.value.pageNum = 1
})
watch(
  () => filteredMembers.value.length,
  (total) => {
    const maxPage = Math.max(1, Math.ceil(total / memberPage.value.pageSize))
    if (memberPage.value.pageNum > maxPage) memberPage.value.pageNum = maxPage
  }
)
watch(
  () => detail.value.id,
  () => {
    memberKeyword.value = ''
    memberRoleFilter.value = ''
  }
)

/** 行内调整组内角色（可多选；PM 角色走「变更项目经理」，这里不出现）。 */
const changeMemberRole = async (row: any, roles: string[]) => {
  const next = (roles || []).map(String).filter(Boolean)
  if (!next.length) return
  const before = rowRoleCodes(row)
  if (before.length === next.length && before.every((code, index) => code === next[index])) return
  // 组内角色属于日常分工微调：不弹原因输入框，留痕原因由后端自动生成
  await updateProjectMember(detail.value.id, String(row.id), { roleInProjects: next })
  ElMessage.success('组内角色已更新')
  members.value = await listMembers(detail.value.id)
}

const doRemoveMember = async (row: any) => {
  const name = row.realName || row.username || '该成员'
  const stillDirector = directors.value.some(
    (item: any) => String(item.userId) === String(row.userId)
  )
  try {
    await ElMessageBox.confirm(
      stillDirector
        ? `「${name}」同时是本项目总监，移出成员后仍保留变更会签权；如需取消请到「项目总监」页签移除。确认移出？`
        : `移出后该成员将无法查看本项目，也不能再填报本项目日志。确认移出「${name}」？`,
      '移出成员',
      { type: 'warning', confirmButtonText: '移出', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  await removeMember(detail.value.id, row.id)
  ElMessage.success('成员已移出')
  await refreshDetail()
}

const doSubmit = async () => {
  // 补审批：项目已开工，提交后仍在执行，只把状态切到「审批中」等领导确认
  try {
    await ElMessageBox.confirm(
      '提交后进入补审批，项目按原计划继续执行，审批结果不影响交付。确认提交？',
      '提交补审批',
      { type: 'info', confirmButtonText: '提交', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  await submitProject(detail.value.id)
  ElMessage.success('已提交补审批')
  await refreshDetail()
}

const doApprove = async () => {
  // 补审批：项目已开工，通过后回到执行中，不再重复冻结基线
  const retro = Boolean(detail.value.retroApproval)
  if (!retro && !stages.value.length) {
    if (canSetupProject.value) {
      ElMessage.warning('请先完善立项信息（阶段与排期）后再审批通过')
      await openSetup()
    } else {
      ElMessage.warning('请先联系 PMO 完善立项信息（阶段与排期）后再审批通过')
    }
    return
  }
  try {
    await ElMessageBox.confirm(
      retro
        ? '通过后补审批完成，项目继续按原计划执行。确认通过？'
        : '通过后项目自动进入进行中，可开始执行与填报日志。确认通过？',
      retro ? '补审批通过' : '审批通过',
      { type: 'warning', confirmButtonText: '通过', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  await approveProject(detail.value.id)
  ElMessage.success(retro ? '补审批已通过，项目继续执行' : '立项已通过，项目已进入进行中')
  if (retro) {
    await refreshDetail()
    return
  }
  await backToList()
}

const doReject = async () => {
  const retro = Boolean(detail.value.retroApproval)
  let reason = ''
  try {
    const result = await ElMessageBox.prompt(
      retro
        ? '驳回后项目仍继续执行，原因会记入项目变更记录，整改后可重新提交补审批'
        : '驳回后项目将进入「已驳回」并结束本次立项流程，原因会记入立项审批记录；如需继续请重新立项',
      retro ? '驳回补审批' : '驳回立项',
      {
        confirmButtonText: '驳回',
        cancelButtonText: '取消',
        inputPlaceholder: '驳回原因（必填）',
        inputValidator: (value: string) => (value && value.trim() ? true : '请填写驳回原因')
      }
    )
    reason = String(result.value || '').trim()
  } catch {
    return
  }
  await rejectProject(detail.value.id, reason)
  ElMessage.success(retro ? '补审批已驳回，项目继续执行' : '项目已驳回')
  if (retro) {
    await refreshDetail()
    return
  }
  await backToList()
}

/** 状态流转的二次确认文案（启动/暂停/完成/关闭都会改项目可见状态，确认一下更稳）。 */
const STATUS_ACTIONS: Record<string, { title: string; tip: string; confirm: string; type: 'warning' | 'info' | 'success' }> = {
  IN_PROGRESS: {
    title: '启动项目',
    tip: '启动后项目进入执行阶段，成员可填报工作日志。',
    confirm: '启动',
    type: 'info'
  },
  SUSPENDED: {
    title: '暂停项目',
    tip: '暂停后工作日志与工时填报会受影响，确认暂停？',
    confirm: '暂停',
    type: 'warning'
  },
  COMPLETED: {
    title: '标记完成',
    tip: '标记完成后停止填报工时，之后可关闭项目归档，也可重新打开。确认项目交付已完成？',
    confirm: '标记完成',
    type: 'warning'
  },
  CLOSED: {
    title: '关闭项目',
    tip: '关闭后项目归档，不能再流转。确认关闭？',
    confirm: '关闭',
    type: 'warning'
  }
}

const doStatus = async (status: string) => {
  // 暂停必须选原因：改用弹窗收集原因与备注，不再走简单 confirm
  if (status === 'SUSPENDED') {
    suspendForm.value = { reason: '', note: '' }
    suspendVisible.value = true
    return
  }
  const action = STATUS_ACTIONS[status]
  if (action) {
    const resuming =
      status === 'IN_PROGRESS' && String(detail.value.status || '') === 'SUSPENDED'
    const reopening =
      status === 'IN_PROGRESS' && String(detail.value.status || '') === 'COMPLETED'
    try {
      await ElMessageBox.confirm(
        resuming ? '恢复后项目回到进行中，继续计入进度与工时。' : reopening ? '重新打开后项目回到进行中，可继续调整阶段节点。' : action.tip,
        resuming ? '恢复项目' : reopening ? '重新打开项目' : action.title,
        {
          type: action.type,
          confirmButtonText: resuming ? '恢复' : reopening ? '重新打开' : action.confirm,
          cancelButtonText: '取消'
        }
      )
    } catch {
      return
    }
  }
  // 原因留空：后端按「项目状态：进行中 → 已完成」自动生成留痕原因，不再强制手填
  await changeProjectStatus(detail.value.id, status)
  ElMessage.success(`状态已变更为 ${statusMeta(status).label}`)
  await refreshDetail()
  await load()
}

/** 暂停项目：原因必选、备注选填；恢复时后端会清空当前原因，历史留在变更记录。 */
const suspendVisible = ref(false)
const suspendSaving = ref(false)
const suspendForm = ref({ reason: '', note: '' })

const submitSuspend = async () => {
  if (!suspendForm.value.reason) {
    ElMessage.warning('请选择暂停原因')
    return
  }
  suspendSaving.value = true
  try {
    await changeProjectStatus(detail.value.id, 'SUSPENDED', {
      suspendReason: suspendForm.value.reason,
      suspendNote: suspendForm.value.note.trim()
    })
    ElMessage.success(`项目已暂停（${suspendReasonText(suspendForm.value.reason)}）`)
    suspendVisible.value = false
    await refreshDetail()
    await load()
  } finally {
    suspendSaving.value = false
  }
}

/** 可终止的状态：已立项 / 进行中 / 已暂停（审批中走驳回，完成与验收后走关闭）。 */
const canTerminate = computed(() =>
  ['APPROVED', 'IN_PROGRESS', 'SUSPENDED'].includes(String(detail.value.status || ''))
)

/** 终止项目：必填原因，写入 `t_prj_project.terminate_reason`，便于追溯。 */
const doTerminate = async () => {
  let reason = ''
  try {
    const result = await ElMessageBox.prompt(
      '终止后项目归档且不可恢复，成员也不能再填报本项目日志。请填写终止原因，会记录在项目详情中。',
      '终止项目',
      {
        type: 'warning',
        confirmButtonText: '确认终止',
        cancelButtonText: '取消',
        inputType: 'textarea',
        inputPlaceholder: '终止原因（必填）',
        inputValidator: (value: string) => (value && value.trim() ? true : '请填写终止原因')
      }
    )
    reason = String(result.value || '').trim()
  } catch {
    return
  }
  await changeProjectStatus(detail.value.id, 'TERMINATED', { reason })
  ElMessage.success('项目已终止')
  await refreshDetail()
  await load()
}

/** 人员候选分组：给定「优先人员」后拆成两组，供下拉分组展示。 */
const groupUsers = (preferred: Set<string>) => ({
  picked: users.value.filter((user) => preferred.has(String(user.id))),
  rest: users.value.filter((user) => !preferred.has(String(user.id)))
})

/** 项目内负责人候选（任务 / 阶段通用）：项目组成员与项目经理排前面。 */
const ownerOptions = computed(() => {
  const preferred = new Set<string>(members.value.map((item: any) => String(item.userId)))
  if (detail.value.pmId) preferred.add(String(detail.value.pmId))
  return groupUsers(preferred)
})

/** 风险责任人候选：当前责任人已停用而不在启用人员列表里时，补占位选项避免回显数字 ID。 */
const riskOwnerOptions = computed(() => {
  const base = ownerOptions.value
  const currentId = String(riskForm.value.ownerId || '')
  if (!currentId) return base
  const exists = [...base.picked, ...base.rest].some(
    (user: any) => String(user.id) === currentId
  )
  if (exists) return base
  return {
    picked: base.picked,
    rest: [
      {
        id: currentId,
        realName: riskForm.value.ownerName || '原负责人',
        username: '',
        inactive: true
      },
      ...base.rest
    ]
  }
})

/** 编辑阶段负责人候选：历史阶段负责人已停用时补占位回显，避免编辑弹窗显示数字 ID。 */
const stageEditOwnerOptions = computed(() => {
  const base = ownerOptions.value
  const currentId = String(stageForm.value.ownerId || '')
  if (!currentId) return base
  const exists = [...base.picked, ...base.rest].some(
    (user: any) => String(user.id) === currentId
  )
  if (exists) return base
  const stage: any = stages.value.find(
    (item: any) => String(item.id) === String(stageForm.value.id)
  )
  return {
    picked: base.picked,
    rest: [
      {
        id: currentId,
        realName: stage?.ownerName || '原负责人',
        username: '',
        inactive: true
      },
      ...base.rest
    ]
  }
})

/** 立项阶段负责人候选：只列本次已选的项目组成员（项目经理默认在组内），避免和成员选择重复。 */
const stageOwnerOptions = computed(() => {
  const ids = new Set<string>((createForm.value.memberIds || []).map(String))
  if (createForm.value.pmId) ids.add(String(createForm.value.pmId))
  return users.value.filter((user) => ids.has(String(user.id)))
})

/** 工时数字：保留最多两位小数，整数不带小数点（5 → 5，5.5 → 5.5，0.25 → 0.25）。 */
const hoursNum = (value: unknown) => {
  const num = Math.round(Number(value || 0) * 100) / 100
  return Number.isFinite(num) ? String(num) : '0'
}

/** 入口参数：`?scope=pm|member` 落到对应视角，`?create=1` 直接打开立项弹窗。 */
const applyEntryQuery = () => {
  const rawScope = route.query.scope
  const scope = Array.isArray(rawScope) ? rawScope[0] : rawScope
  if (scope === 'pm' || scope === 'member') {
    scopeFilter.value = scope as ProjectScope
  }
  const rawCreate = route.query.create
  const create = Array.isArray(rawCreate) ? rawCreate[0] : rawCreate
  if (create === '1' && canCreateProject.value) openCreate()
  // 看板状态分布钻取：`?status=IN_PROGRESS`
  const rawStatus = route.query.status
  const status = Array.isArray(rawStatus) ? rawStatus[0] : rawStatus
  if (status) applyStatusFilter(String(status))
}

/**
 * 页面被 keep-alive 缓存，再次从看板 / 工作台钻取时不会重跑 onMounted：
 * 这里靠 path + query.status 变化同步状态筛选；离开筛选页（path 不再是 /projects）
 * 或返回时不带 status 参数，要清掉一次性的「状态：审批中」标签，避免一直挂着。
 */
watch(
  () => [route.path, route.query.status] as const,
  ([path, rawStatus]) => {
    if (isDetailView || path !== '/projects') return
    const code = Array.isArray(rawStatus) ? rawStatus[0] : rawStatus
    if (!code) {
      if (statusFilter.value) {
        statusFilter.value = ''
        search()
      }
      return
    }
    applyStatusFilter(String(code))
    search()
  }
)

/** 页面被缓存后，从工作台再次点「我的项目」时路径不变，靠 scope 变化切换视角。 */
watch(
  () => route.query.scope,
  (value) => {
    const code = Array.isArray(value) ? value[0] : value
    if (code !== 'pm' && code !== 'member') return
    scopeFilter.value = code
    search()
  }
)

onMounted(async () => {
  syncWidth()
  window.addEventListener('resize', syncWidth)
  window.addEventListener(PROJECTS_LIST_STALE_EVENT, onProjectsListStale)
  if (isDetailView) {
    await loadBase()
    await loadDetail(projectId, route.query.tab)
    return
  }
  const pendingCreate = String(route.query.create || '') === '1'
  if (!pendingCreate) {
    // 列表与基础选项互不依赖，并行请求；?create=1 需要等部门就绪后再打开新建弹窗
    applyEntryQuery()
    await Promise.all([loadBase(), load()])
    return
  }
  await loadBase()
  applyEntryQuery()
  await load()
})

/**
 * 详情页被缓存后再次进入（列表 → 详情 → 列表 → 详情）不会重跑 onMounted，
 * 这里补一次刷新，避免看到旧状态；首次挂载时详情还没加载完，直接跳过。
 */
onActivated(() => {
  if (!isDetailView || !detail.value.id) return
  // 从问题详情等页面经标签栏返回时地址栏不带 ?tab=，沿用缓存里当前页签避免跳回阶段
  void loadDetail(projectId, route.query.tab ?? activeTab.value)
})

onUnmounted(() => {
  window.removeEventListener('resize', syncWidth)
  window.removeEventListener(PROJECTS_LIST_STALE_EVENT, onProjectsListStale)
})
</script>

<template>
  <div ref="pageEl" class="pms-page">
    <div v-if="!isDetailView" class="pms-card list-card">
      <div class="list-head">
        <div class="seg">
          <button
            v-for="item in TABS"
            :key="item.key"
            type="button"
            :class="{ 'is-active': tab === item.key }"
            @click="switchTab(item.key)"
          >
            {{ item.label }}
          </button>
        </div>
        <div class="list-side">
          <el-tag v-if="statusFilter" size="small" type="primary" closable @close="clearStatusFilter">
            状态：{{ statusMeta(statusFilter).label }}
          </el-tag>
          <span class="list-total">共 {{ total }} 个项目</span>
          <el-button
            circle
            size="small"
            :icon="RefreshCw"
            :loading="loading"
            title="刷新"
            @click="refreshAll"
          />
          <el-button
            v-if="canCreateProject"
            type="primary"
            :icon="Plus"
            class="pms-create-btn"
            @click="openCreate"
          >
            新建项目
          </el-button>
        </div>
      </div>

      <div class="filter-row">
        <div class="seg seg-scope" role="group" aria-label="项目范围">
          <button
            v-for="item in SCOPE_OPTIONS"
            :key="item.key"
            type="button"
            :class="{ 'is-active': scopeFilter === item.key }"
            :aria-pressed="scopeFilter === item.key"
            @click="switchScope(item.key)"
          >
            {{ item.label }}
          </button>
        </div>
        <el-select v-model="deptFilter" class="f-dept" placeholder="全部部门" clearable filterable>
          <el-option v-for="dept in depts" :key="dept.id" :label="dept.deptName" :value="dept.id" />
        </el-select>
        <el-select v-model="pmFilter" class="f-pm" placeholder="全部项目经理" clearable filterable>
          <el-option
            v-for="user in users"
            :key="user.id"
            :label="`${user.realName}（${user.username}）`"
            :value="user.id"
          />
        </el-select>
        <el-select v-model="healthFilter" class="f-health" placeholder="全部健康度" clearable>
          <el-option
            v-for="(item, code) in HEALTH_STATUS"
            :key="code"
            :label="item.label"
            :value="code"
          />
        </el-select>
        <el-select v-model="sortMode" class="f-sort" placeholder="排序方式" @change="search">
          <el-option
            v-for="item in SORT_OPTIONS"
            :key="item.value"
            :label="`排序：${item.label}`"
            :value="item.value"
          />
        </el-select>
        <el-input
          v-model="keyword"
          class="f-keyword"
          placeholder="搜索项目名称 / 编号"
          :prefix-icon="Search"
          clearable
          @keyup.enter="search"
          @clear="search"
        />
        <div class="filter-actions">
          <el-button type="primary" :loading="loading" @click="search">查询</el-button>
          <el-button @click="resetFilters">重置</el-button>
        </div>
      </div>

      <el-table
        v-loading="loading"
        :data="rows"
        size="small"
        class="project-table"
        @row-click="openDetail"
      >
        <el-table-column label="项目" min-width="200">
          <template #default="{ row }">
            <div class="cell-main">
              {{ row.projectName }}
              <el-tag
                v-if="relationMeta(row.relation)"
                size="small"
                effect="plain"
                class="relation-tag"
                :type="relationMeta(row.relation)?.type"
              >
                {{ relationMeta(row.relation)?.label }}
              </el-tag>
            </div>
            <div class="cell-sub">{{ row.projectCode }}</div>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="148">
          <template #default="{ row }">
            <div class="project-status-cell">
              <el-tag size="small" :type="statusMeta(row.status).type">
                {{ statusMeta(row.status).label }}
              </el-tag>
              <el-tag
                v-if="row.status === 'SUSPENDED' && row.suspendReason"
                size="small"
                type="info"
                :title="row.suspendNote || ''"
              >
                {{ suspendReasonText(row.suspendReason) }}
              </el-tag>
            </div>
          </template>
        </el-table-column>
        <!-- 当前阶段：进行中 / 已排期的优先，全部完成时显示「全部完成」 -->
        <el-table-column label="当前阶段" min-width="240">
          <template #default="{ row }">
            <el-tag v-if="row.currentStageStatus === 'DONE'" size="small" type="success">
              {{ row.currentStage || '全部完成' }}
            </el-tag>
            <div v-else-if="row.currentStage">
              <div class="cell-main">{{ row.currentStage }}</div>
              <div class="cell-sub stage-summary" :title="currentStageSummary(row)">
                {{ currentStageSummary(row) }}
                <span
                  v-if="Number(row.currentStageOverdueDays || 0) > 0"
                  class="stage-overdue"
                >
                  超期 {{ row.currentStageOverdueDays }} 天
                </span>
              </div>
            </div>
            <span v-else class="cell-sub">未排阶段</span>
          </template>
        </el-table-column>
        <el-table-column label="健康度" width="92">
          <template #default="{ row }">
            <span class="health" :class="`is-${healthMeta(row.health).key}`">
              <i></i>{{ healthMeta(row.health).label }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="计划进度" width="150">
          <template #default="{ row }">
            <div class="progress-cell">
              <span class="progress-track">
                <span class="progress-fill" :style="{ width: progressWidth(row) }"></span>
              </span>
              <b>{{ Math.round(Number(row.progress || 0)) }}%</b>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="项目经理" width="110" class-name="pms-mobile-hide">
          <template #default="{ row }">{{ row.pmName || userName(row.pmId) }}</template>
        </el-table-column>
        <el-table-column label="计划周期" width="190" class-name="pms-mobile-hide">
          <template #default="{ row }">{{ row.planStart || '—' }} ~ {{ row.planEnd || '—' }}</template>
        </el-table-column>
        <el-table-column
          v-if="canViewAmount"
          label="合同额"
          width="110"
          align="right"
          class-name="pms-mobile-hide"
        >
          <template #default="{ row }">
            <span class="num-cell">{{ money(row.contractAmount) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="132">
          <template #default="{ row }">
            <div class="row-actions" @click.stop>
              <el-button link type="primary" @click.stop="openDetail(row)">详情</el-button>
              <!-- 直达：跳过详情默认页签，直接落到团队/计划/风险/文档等 -->
              <el-dropdown trigger="click" @command="(tab: string) => openDetail(row, tab)">
                <el-button link type="primary">
                  直达<el-icon class="row-actions-caret"><ArrowDown /></el-icon>
                </el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="plan">阶段</el-dropdown-item>
                    <el-dropdown-item command="issues">Bug / 生产问题</el-dropdown-item>
                    <el-dropdown-item v-if="canViewTeamLogs" command="logs">团队日志</el-dropdown-item>
                    <el-dropdown-item command="risks">风险</el-dropdown-item>
                    <el-dropdown-item v-if="store.has('change:view')" command="changes">
                      变更记录
                    </el-dropdown-item>
                    <el-dropdown-item command="docs">文档</el-dropdown-item>
                    <el-dropdown-item command="weekly">周报</el-dropdown-item>
                    <el-dropdown-item command="team">项目成员</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty description="还没有项目，点右上角「新建项目」开始" :image-size="76" />
        </template>
      </el-table>

      <el-pagination
        v-model:current-page="page.pageNum"
        v-model:page-size="page.pageSize"
        :total="total"
        :page-sizes="[10, 20, 50]"
        :layout="isNarrow ? 'prev, pager, next' : 'total, sizes, prev, pager, next'"
        class="pager"
        @current-change="load"
        @size-change="search"
      />
    </div>

    <el-dialog
      v-model="createVisible"
      :title="createMode === 'setup' ? '完善立项信息' : '新建项目'"
      width="min(920px, 96vw)"
      align-center
      :close-on-click-modal="false"
    >
      <div class="dialog-body">
        <el-tabs v-model="createTab" class="create-tabs">
          <el-tab-pane label="基本信息" name="basic">
          <div class="form-grid">
            <div class="field span-2">
              <label>项目名称 <em>*</em></label>
              <el-input v-model="createForm.projectName" maxlength="50" show-word-limit placeholder="如：客户订单系统中台建设" />
            </div>
            <div class="field">
              <label>项目经理 <em>*</em></label>
              <el-select v-model="createForm.pmId" filterable placeholder="选择项目经理">
                <el-option
                  v-for="user in users"
                  :key="user.id"
                  :label="`${user.realName}（${user.username}）`"
                  :value="user.id"
                />
              </el-select>
            </div>
            <div class="field">
              <label>项目总监</label>
              <PersonPicker
                v-model="createForm.directorIds"
                :users="users"
                :depts="depts"
                title="选择项目总监"
                placeholder="选择总监"
              />
            </div>
            <div class="field">
              <label>合同金额（元）</label>
              <el-input-number v-model="createForm.contractAmount" :min="0" :step="1000" />
            </div>
            <div class="field">
              <label class="field-label-row">
                所属部门
                <span class="field-hint">默认项目经理部门，可调整</span>
              </label>
              <el-select
                v-model="createForm.deptId"
                filterable
                clearable
                placeholder="默认项目经理部门"
                @change="createDeptTouched = true"
              >
                <el-option v-for="dept in depts" :key="dept.id" :label="dept.deptName" :value="dept.id" />
              </el-select>
            </div>
            <div v-if="canViewRequirements" class="field">
              <label>关联原始需求<span class="optional">可多选</span></label>
              <el-select
                v-model="createForm.requirementIds"
                multiple
                filterable
                remote
                reserve-keyword
                collapse-tags
                collapse-tags-tooltip
                :remote-method="searchRequirements"
                :loading="requirementLoading"
                placeholder="输入需求名称 / 编号搜索"
                @visible-change="(visible: boolean) => visible && searchRequirements()"
              >
                <el-option
                  v-for="item in requirementOptions"
                  :key="item.id"
                  :label="item.label"
                  :value="item.id"
                />
              </el-select>
            </div>
            <div v-if="canViewProducts" class="field">
              <label>关联产品<span class="optional">可多选</span></label>
              <el-select
                v-model="createForm.productIds"
                multiple
                filterable
                remote
                reserve-keyword
                collapse-tags
                collapse-tags-tooltip
                :remote-method="searchProducts"
                :loading="productLoading"
                placeholder="输入产品名称 / 编码搜索"
                @visible-change="(visible: boolean) => visible && searchProducts()"
              >
                <el-option
                  v-for="item in productOptions"
                  :key="item.id"
                  :label="item.label"
                  :value="item.id"
                />
              </el-select>
            </div>
            <div v-if="canViewCustomers" class="field">
              <label>
                关联客户
                <span v-if="requirementCustomerLocked" class="optional">由原始需求带入</span>
              </label>
              <el-select
                v-model="createForm.customerId"
                filterable
                clearable
                :disabled="requirementCustomerLocked"
                :loading="customerLoading"
                placeholder="搜索客户名称 / 编码"
              >
                <el-option
                  v-for="item in customerOptions"
                  :key="item.id"
                  :label="item.label"
                  :value="item.id"
                />
              </el-select>
            </div>
            <div class="field span-2">
              <label>简要说明</label>
              <el-input
                v-model="createForm.summary"
                type="textarea"
                :rows="6"
                maxlength="200"
                show-word-limit
                placeholder="一句话说清项目要解决什么问题、交付什么"
              />
            </div>
          </div>
          </el-tab-pane>

          <el-tab-pane label="成员安排" name="member">
          <div class="form-grid">
            <div class="field span-2">
              <label>项目组成员</label>
              <PersonPicker
                v-model="createForm.memberIds"
                :users="users"
                :depts="depts"
                title="选择项目组成员"
                placeholder="选择成员"
              />
            </div>
            <div v-if="createForm.memberIds?.length" class="field">
              <label>组内角色</label>
              <div class="member-role-list">
                <div v-for="id in createForm.memberIds" :key="id" class="member-role-row">
                  <span class="member-role-name">{{ memberName(id) }}</span>
                  <el-tag v-if="String(id) === String(createForm.pmId)" size="small" type="warning">
                    项目经理
                  </el-tag>
                  <!-- 默认一个角色，多个角色时用「+」追加，避免下拉里塞一堆标签 -->
                  <div v-else class="role-editor">
                    <el-tag v-if="isDraftDirector(id)" size="small" type="warning" effect="plain">
                      总监
                    </el-tag>
                    <el-select
                      :model-value="draftRoleCodes(id)[0] || ''"
                      size="small"
                      :clearable="isDraftDirector(id)"
                      :placeholder="isDraftDirector(id) ? '兼角色' : '选择角色'"
                      @change="
                        (value: any) => setMemberRoleAt(String(id), 0, value ? String(value) : '')
                      "
                    >
                      <el-option
                        v-for="(label, code) in ASSIGNABLE_MEMBER_ROLE"
                        :key="code"
                        :label="label"
                        :value="code"
                        :disabled="draftRoleCodes(id).includes(code) && draftRoleCodes(id)[0] !== code"
                      />
                    </el-select>
                    <span
                      v-for="(code, index) in draftRoleCodes(id).slice(1)"
                      :key="`role-${id}-${index}`"
                      class="role-extra"
                    >
                      <el-select
                        :model-value="code"
                        size="small"
                        @change="
                          (value: any) => setMemberRoleAt(String(id), index + 1, String(value))
                        "
                      >
                        <el-option
                          v-for="(label, optionCode) in ASSIGNABLE_MEMBER_ROLE"
                          :key="optionCode"
                          :label="label"
                          :value="optionCode"
                          :disabled="draftRoleCodes(id).includes(optionCode) && optionCode !== code"
                        />
                      </el-select>
                      <el-button
                        link
                        :icon="X"
                        title="移除该角色"
                        @click="removeMemberRole(String(id), index + 1)"
                      />
                    </span>
                    <!-- 用浏览器原生 title：悬停才显示，不遮挡表单 -->
                    <el-button
                      class="role-add"
                      circle
                      size="small"
                      :icon="Plus"
                      title="再添加一个角色"
                      :disabled="draftRoleCodes(id).length >= assignableRoleCodes.length"
                      @click="addMemberRole(String(id))"
                    />
                  </div>
                </div>
              </div>
            </div>
            <div class="field" :class="{ 'span-2': !createForm.memberIds?.length }">
              <label>阶段负责人<span class="optional">限项目组成员</span></label>
              <div class="stage-owner-list">
                <div
                  v-for="(stage, index) in createForm.stages"
                  :key="stage.stageName"
                  class="stage-draft-row"
                >
                  <span class="stage-draft-index">{{ index + 1 }}</span>
                  <span class="stage-draft-name">{{ stage.stageName }}</span>
                  <el-select
                    v-model="stage.ownerId"
                    filterable
                    clearable
                    class="stage-owner"
                    placeholder="默认项目经理"
                  >
                    <el-option
                      v-for="user in stageOwnerOptions"
                      :key="user.id"
                      :label="`${user.realName}（${user.username}）`"
                      :value="user.id"
                    />
                  </el-select>
                </div>
              </div>
              <span v-if="!stageOwnerOptions.length" class="field-hint">
                先在「项目组成员」里选人，阶段负责人从这里挑
              </span>
            </div>
            <div class="field span-2">
              <label>成员概览<span class="optional">橙色主要成员 · 蓝色阶段负责人</span></label>
              <div class="member-overview">
                <el-tag
                  v-for="item in memberSummary"
                  :key="`all-${item.id}`"
                  size="small"
                  :type="item.tone"
                  :effect="item.tone === 'info' ? 'plain' : 'light'"
                >
                  {{ item.name }} · {{ item.roles.join(' / ') }}
                </el-tag>
                <span v-if="!memberSummary.length" class="overview-empty">还没有选择成员</span>
              </div>
            </div>
          </div>
          </el-tab-pane>

          <el-tab-pane label="时间安排" name="time">
          <div class="form-grid">
            <div class="field">
              <label>预计工时（小时）</label>
              <el-input-number
                v-model="createForm.planHours"
                :min="0"
                :step="0.5"
                controls-position="right"
                style="width: 160px"
              />
            </div>
            <div class="field span-2">
              <label>计划周期</label>
              <el-date-picker
                v-model="createPlanRange"
                type="daterange"
                value-format="YYYY-MM-DD"
                start-placeholder="计划开始"
                end-placeholder="计划结束"
                range-separator="~"
                unlink-panels
                style="width: 100%; max-width: 520px"
              />
            </div>
          </div>
          <div class="stage-section">
            <div class="stage-section-head">
              <h4>阶段排期</h4>
              <span class="section-note">可留空，负责人到「成员安排」选</span>
            </div>
            <div v-for="(stage, index) in createForm.stages" :key="stage.stageName" class="stage-draft-row">
              <span class="stage-draft-index">{{ index + 1 }}</span>
              <span class="stage-draft-name">{{ stage.stageName }}</span>
              <el-date-picker
                :model-value="stageRange(stage)"
                type="daterange"
                value-format="YYYY-MM-DD"
                class="stage-date"
                start-placeholder="开始"
                end-placeholder="结束"
                range-separator="~"
                unlink-panels
                @update:model-value="(value: any) => setStageRange(stage, value)"
              />
            </div>
          </div>
          </el-tab-pane>
        </el-tabs>

        <section v-if="createMode === 'create'" class="form-section create-mode">
          <div class="section-head">
            <h4>创建方式</h4>
            <span class="section-note">决定审批与开工时机</span>
          </div>
          <div class="mode-grid">
            <button
              v-if="canCreateDirect"
              type="button"
              class="mode-card"
              :class="{ 'is-active': createForm.approvalMode === 'NONE' }"
              :aria-pressed="createForm.approvalMode === 'NONE'"
              @click="createForm.approvalMode = 'NONE'"
            >
              <span class="mode-icon"><el-icon><Zap /></el-icon></span>
              <span class="mode-body">
                <b>直接立项</b>
                <small>不审批，创建即通过，可直接开工</small>
              </span>
              <el-icon v-if="createForm.approvalMode === 'NONE'" class="mode-check"><Check /></el-icon>
            </button>
            <button
              v-if="canCreateRetro"
              type="button"
              class="mode-card"
              :class="{ 'is-active': createForm.approvalMode === 'RETRO' }"
              :aria-pressed="createForm.approvalMode === 'RETRO'"
              @click="createForm.approvalMode = 'RETRO'"
            >
              <span class="mode-icon is-approval"><el-icon><Timer /></el-icon></span>
              <span class="mode-body">
                <b>先开工后补审批</b>
                <small>立即执行，{{ createOptions.retroDays || 7 }} 天内补办审批</small>
              </span>
              <el-icon v-if="createForm.approvalMode === 'RETRO'" class="mode-check"><Check /></el-icon>
            </button>
            <button
              v-if="canCreateProject"
              type="button"
              class="mode-card"
              :class="{ 'is-active': createForm.approvalMode === 'PRE' }"
              :aria-pressed="createForm.approvalMode === 'PRE'"
              @click="createForm.approvalMode = 'PRE'"
            >
              <span class="mode-icon is-approval"><el-icon><ClipboardCheck /></el-icon></span>
              <span class="mode-body">
                <b>先审批后开工</b>
                <small>创建即提交审批，通过后自动进入进行中</small>
              </span>
              <el-icon v-if="createForm.approvalMode === 'PRE'" class="mode-check"><Check /></el-icon>
            </button>
          </div>
        </section>
      </div>
      <template #footer>
        <div class="drawer-footer">
          <span class="footer-spacer"></span>
          <template v-if="createMode === 'setup'">
            <el-button @click="createVisible = false">取消</el-button>
            <el-button :loading="setupSaving" @click="saveSetup(false)">保存</el-button>
            <el-button type="primary" :loading="setupSaving" @click="saveSetup(true)">
              保存并审批通过
            </el-button>
          </template>
          <template v-else>
            <el-button @click="createVisible = false">取消</el-button>
            <el-button type="primary" @click="doCreate()">
              {{ createForm.approvalMode === 'PRE' ? '创建并提交审批' : '创建项目' }}
            </el-button>
          </template>
        </div>
      </template>
    </el-dialog>

    <!-- 立项后仍可维护的基础信息：名称 / 说明 / 客户 / 部门 / 金额 / 工时 / 周期 -->
    <el-dialog v-model="basicVisible" title="编辑项目信息" width="min(560px, 94vw)" append-to-body>
      <div class="form-grid">
        <div class="field span-2">
          <label>项目名称 <em>*</em></label>
          <el-input
            v-model="basicForm.projectName"
            maxlength="50"
            show-word-limit
            placeholder="如：客户订单系统中台建设"
          />
        </div>
        <div class="field span-2">
          <label>简要说明</label>
          <el-input
            v-model="basicForm.summary"
            type="textarea"
            :rows="3"
            maxlength="200"
            show-word-limit
            placeholder="一句话说清项目要解决什么问题、交付什么"
          />
        </div>
        <div class="field">
          <label>关联原始需求<span class="optional">可多选</span></label>
          <el-select
            v-model="basicForm.requirementIds"
            multiple
            filterable
            remote
            reserve-keyword
            collapse-tags
            collapse-tags-tooltip
            :remote-method="searchBasicRequirements"
            :loading="basicRequirementLoading"
            placeholder="输入需求名称 / 编号搜索"
            @visible-change="(visible: boolean) => visible && searchBasicRequirements()"
          >
            <el-option
              v-for="item in basicRequirementOptions"
              :key="item.id"
              :label="item.label"
              :value="item.id"
            />
          </el-select>
        </div>
        <div v-if="canViewProducts" class="field">
          <label>关联产品<span class="optional">可多选</span></label>
          <el-select
            v-model="basicForm.productIds"
            multiple
            filterable
            remote
            reserve-keyword
            collapse-tags
            collapse-tags-tooltip
            :remote-method="searchBasicProducts"
            :loading="basicProductLoading"
            placeholder="输入产品名称 / 编码搜索"
            @visible-change="(visible: boolean) => visible && searchBasicProducts()"
          >
            <el-option
              v-for="item in basicProductOptions"
              :key="item.id"
              :label="item.label"
              :value="item.id"
            />
          </el-select>
        </div>
        <div class="field">
          <label>
            关联客户
            <span v-if="basicRequirementLocked" class="optional">由原始需求带入</span>
          </label>
          <el-select
            v-model="basicForm.customerId"
            filterable
            clearable
            :disabled="basicRequirementLocked"
            :loading="customerLoading"
            placeholder="不关联客户"
          >
            <el-option
              v-for="item in customerOptions"
              :key="item.id"
              :label="item.label"
              :value="item.id"
            />
          </el-select>
        </div>
        <div class="field">
          <label>所属部门</label>
          <el-select v-model="basicForm.deptId" filterable clearable placeholder="默认总公司">
            <el-option v-for="dept in depts" :key="dept.id" :label="dept.deptName" :value="dept.id" />
          </el-select>
          <span class="field-hint">
            按交付责任部门选择，部门看板与周报汇总都按这个部门统计；留空即为总公司
          </span>
        </div>
        <div class="field">
          <label>合同金额（元）</label>
          <el-input-number v-model="basicForm.contractAmount" :min="0" :step="1000" controls-position="right" />
        </div>
        <div class="field">
          <label>预计工时（小时）</label>
          <el-input-number
            v-model="basicForm.planHours"
            :min="0"
            :step="0.5"
            controls-position="right"
          />
        </div>
        <div class="field span-2">
          <label>计划周期</label>
          <div class="basic-range">
            <el-date-picker
              v-model="basicForm.planStart"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="开始日期"
            />
            <span class="basic-range-sep">~</span>
            <el-date-picker
              v-model="basicForm.planEnd"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="结束日期"
            />
          </div>
        </div>
      </div>
      <template #footer>
        <el-button @click="basicVisible = false">取消</el-button>
        <el-button type="primary" :loading="basicSaving" @click="saveBasic">保存</el-button>
      </template>
    </el-dialog>

    <!-- 项目周报详情：正文（可编辑）+ 当周日志明细 -->
    <el-dialog
      v-model="weeklyReportVisible"
      title="项目周报"
      width="min(880px, 94vw)"
      align-center
      append-to-body
      :close-on-click-modal="false"
    >
      <div v-loading="weeklyReportLoading" class="weekly-report">
        <div v-if="weeklyReport" class="weekly-report-head">
          <h4>{{ weeklyReport.title || '未命名周报' }}</h4>
          <div class="weekly-meta">
            <el-tag size="small" effect="plain">{{ weeklyReport.weekLabel }}</el-tag>
            <el-tag
              :type="weeklyReport.status === 'CONFIRMED' ? 'success' : 'warning'"
              size="small"
            >
              {{ WEEKLY_STATUS_LABEL[weeklyReport.status] || weeklyReport.status }}
            </el-tag>
            <el-tag size="small" type="info" effect="plain">
              {{ WEEKLY_SOURCE_LABEL[weeklyReport.source] || weeklyReport.source }}
            </el-tag>
            <el-tag size="small" type="info" effect="plain">v{{ weeklyReport.revision }}</el-tag>
            <span v-if="weeklyStats.dateFrom" class="block-tip">
              {{ weeklyStats.dateFrom }} ~ {{ weeklyStats.dateTo }}
            </span>
            <span v-if="weeklyReport.confirmTime" class="block-tip">
              {{ weeklyReport.confirmName }} 于 {{ weeklyReport.confirmTime }} 确认
            </span>
          </div>
          <el-alert
            v-if="!weeklyReport.aiUsed"
            type="warning"
            :closable="false"
            show-icon
            :title="weeklyReport.aiMessage || 'AI 生成不可用，已降级为数据模板，请人工补充'"
          />
          <div class="weekly-stats">
            <div class="weekly-stat">
              <span>日志</span>
              <b>{{ weeklyStats.logCount ?? 0 }} 条</b>
            </div>
            <div class="weekly-stat">
              <span>工时</span>
              <b>{{ weeklyStats.totalHours ?? 0 }} h</b>
            </div>
            <div class="weekly-stat">
              <span>参与人</span>
              <b>{{ weeklyStats.memberCount ?? 0 }} 人</b>
            </div>
            <div class="weekly-stat">
              <span>问题 / 风险</span>
              <b>{{ weeklyStats.riskLogCount ?? 0 }} 条</b>
            </div>
          </div>
        </div>

        <el-tabs v-model="weeklyReportTab">
          <el-tab-pane label="周报正文" name="content">
            <template v-if="weeklyEditing">
              <el-input
                v-model="weeklyForm.title"
                maxlength="200"
                show-word-limit
                class="weekly-edit-title"
                placeholder="周报标题"
              />
              <el-input
                v-model="weeklyForm.content"
                type="textarea"
                :rows="16"
                resize="vertical"
                placeholder="周报正文（支持 Markdown：## 标题、- 列表、> 引用、**加粗**）"
              />
            </template>
            <div v-else class="md-body" v-html="weeklyHtml"></div>
          </el-tab-pane>
          <el-tab-pane :label="`团队日志（${teamLogTotal}）`" name="logs">
            <div class="pane-ops">
              <div class="chip-tabs">
                <button
                  v-for="item in LOG_SCOPE_TABS"
                  :key="item.key"
                  type="button"
                  class="chip"
                  :class="{ 'is-active': teamLogScope === item.key }"
                  :aria-pressed="teamLogScope === item.key"
                  @click="switchTeamLogScope(item.key)"
                >
                  {{ item.label }}
                </button>
              </div>
              <el-input
                v-model="teamLogKeyword"
                class="ops-search"
                size="small"
                clearable
                placeholder="搜索内容 / 问题 / 计划"
                :prefix-icon="Search"
                @keyup.enter="searchTeamLogs"
                @clear="searchTeamLogs"
              />
              <el-button size="small" type="primary" @click="searchTeamLogs">查询</el-button>
              <el-button
                circle
                size="small"
                :icon="RefreshCw"
                :loading="weeklyLogsLoading"
                title="刷新"
                @click="loadTeamLogs"
              />
            </div>
            <el-table
              v-loading="weeklyLogsLoading"
              :data="weeklyLogs"
              size="small"
              max-height="420"
              class="weekly-log-table"
              empty-text="当前范围内没有已生效的团队日志"
              @row-click="openTeamWorklog"
            >
              <el-table-column label="日期" width="146">
                <template #default="{ row }">
                  <span :title="row.submitAt ? `提交于 ${row.submitAt}` : ''">
                    {{ row.logDate }}
                    <span v-if="logClockText(row)" class="cell-time">{{ logClockText(row) }}</span>
                  </span>
                </template>
              </el-table-column>
              <el-table-column label="填报人" width="100">
                <template #default="{ row }">{{ row.realName || row.userName || '—' }}</template>
              </el-table-column>
              <el-table-column label="工时" width="80" align="right">
                <template #default="{ row }">{{ Number(row.totalHours || 0) }} h</template>
              </el-table-column>
              <el-table-column label="内容" min-width="240" show-overflow-tooltip>
                <template #default="{ row }">{{ row.content || '—' }}</template>
              </el-table-column>
              <el-table-column label="问题 / 风险" min-width="170" show-overflow-tooltip>
                <template #default="{ row }">
                  {{ row.riskFlag ? row.problem || '已标记风险' : row.problem || '—' }}
                </template>
              </el-table-column>
              <el-table-column label="状态" width="100">
                <template #default="{ row }">
                  <el-tag size="small">
                    {{ LOG_STATUS_LABEL[row.status] || row.status }}
                  </el-tag>
                </template>
              </el-table-column>
            </el-table>
            <el-pagination
              v-model:current-page="teamLogPage.pageNum"
              :page-size="teamLogPage.pageSize"
              :total="teamLogTotal"
              layout="total, prev, pager, next"
              class="weekly-pager"
              @current-change="loadTeamLogs"
            />
          </el-tab-pane>
        </el-tabs>
      </div>
      <template #footer>
        <div class="weekly-footer">
          <span class="pane-spacer"></span>
          <template v-if="weeklyReport && canManageWeekly">
            <el-button :loading="weeklyGenerating" @click="regenerateWeekly">重新生成</el-button>
            <el-button v-if="weeklyReport.status === 'GENERATED'" @click="toggleWeeklyEdit">
              {{ weeklyEditing ? '取消编辑' : '编辑' }}
            </el-button>
            <el-button v-if="weeklyEditing" type="primary" :loading="weeklySaving" @click="saveWeekly">
              保存修改
            </el-button>
            <el-button
              v-if="weeklyReport.status === 'GENERATED'"
              type="primary"
              @click="doConfirmWeekly(weeklyReport)"
            >
              确认周报
            </el-button>
          </template>
        </div>
      </template>
    </el-dialog>

    <el-drawer v-model="teamLogDetailVisible" title="日志详情" size="min(680px, 94vw)" class="pms-drawer-flush">
      <WorklogDetailBody v-loading="teamLogDetailLoading" :detail="teamLogDetailData" />
      <template #footer>
        <el-button @click="teamLogDetailVisible = false">关闭</el-button>
      </template>
    </el-drawer>

    <div v-if="isDetailView" class="detail-page">
      <div class="detail-bar">
        <el-button link :icon="ArrowLeft" @click="backToList">返回</el-button>
      </div>

      <div
        v-if="detail.id"
        class="detail-layout"
        :class="{ 'is-collapsed': activityCollapsed }"
      >
      <div class="pms-card detail-card">
      <div class="detail">
        <div class="detail-head">
          <div>
            <div class="detail-title-row">
              <h3>{{ detail.projectName || '项目详情' }}</h3>
              <el-tag :type="statusMeta(detail.status).type">
                {{ statusMeta(detail.status).label }}
              </el-tag>
              <el-tag
                v-if="detail.retroApproval === 1"
                :type="retroDuePassed ? 'danger' : 'warning'"
              >
                待补审批{{ detail.retroDue ? ` · 截止 ${detail.retroDue}` : '' }}
              </el-tag>
              <el-tag v-else-if="detail.retroApproval === 2" type="danger">
                补审批被驳回
              </el-tag>
              <el-tag
                v-if="detail.status === 'SUSPENDED' && detail.suspendReason"
                type="info"
                :title="detail.suspendNote || ''"
              >
                暂停原因：{{ suspendReasonText(detail.suspendReason) }}
              </el-tag>
            </div>
            <p class="detail-meta">
              {{ detail.projectCode }}
              <template v-if="deptName(detail.deptId)"> · {{ deptName(detail.deptId) }}</template>
              · 项目经理 {{ detail.pmName || userName(detail.pmId) }}
              <el-tag
                v-if="pmDisabled"
                size="small"
                type="info"
                effect="plain"
                class="member-disabled-tag"
              >
                已停用
              </el-tag>
              <template v-if="latestApprovalLog">
                ·
                <el-popover placement="bottom-start" :width="360" trigger="hover">
                  <template #reference>
                    <span class="approval-summary-link">
                      立项审批：{{ approvalActionLabel(latestApprovalLog.action) }} ·
                      {{ latestApprovalLog.operatorName || userName(latestApprovalLog.operatorId) || '—' }}
                      <template v-if="latestApprovalLog.createTime">
                        · {{ approvalTimeText(latestApprovalLog.createTime) }}
                      </template>
                    </span>
                  </template>
                  <div class="approval-history">
                    <div class="approval-history-title">立项审批记录</div>
                    <div v-for="log in approvalLogs" :key="log.id" class="approval-history-row">
                      <el-tag size="small" :type="approvalActionTone(log.action)">
                        {{ approvalActionLabel(log.action) }}
                      </el-tag>
                      <div class="approval-history-main">
                        <div class="approval-history-head">
                          <b>{{ log.operatorName || userName(log.operatorId) || '—' }}</b>
                          <span>{{ approvalTimeText(log.createTime) }}</span>
                        </div>
                        <p v-if="log.reason" class="approval-history-reason">{{ log.reason }}</p>
                      </div>
                    </div>
                  </div>
                </el-popover>
              </template>
            </p>
            <p v-if="detail.summary" class="detail-summary">{{ detail.summary }}</p>
            <div v-if="hasDetailRelations" class="detail-relations">
              <div v-if="detailCustomer" class="detail-relation-row">
                <span class="relation-label">关联客户</span>
                <div class="relation-tags">
                  <el-tag
                    size="small"
                    type="info"
                    effect="plain"
                    class="relation-tag"
                    :title="`${detailCustomer.name}${detailCustomer.code ? `（${detailCustomer.code}）` : ''}`"
                  >
                    {{ detailCustomer.name
                    }}<template v-if="detailCustomer.code">（{{ detailCustomer.code }}）</template>
                  </el-tag>
                </div>
              </div>
              <div v-if="detailRequirements.length" class="detail-relation-row">
                <span class="relation-label">关联需求</span>
                <div class="relation-tags">
                  <el-tag
                    v-for="item in visibleDetailRequirements"
                    :key="String(item.id)"
                    size="small"
                    type="info"
                    effect="plain"
                    class="relation-tag"
                    :title="`${item.reqName || '未命名需求'}（${item.reqCode || '—'}）· 客户 ${item.customerName || '—'}`"
                  >
                    {{ requirementTagText(item) }}
                  </el-tag>
                  <el-tooltip
                    v-if="extraDetailRequirements.length"
                    :content="extraDetailRequirementNames"
                  >
                    <el-tag size="small" type="info" effect="plain">
                      +{{ extraDetailRequirements.length }}
                    </el-tag>
                  </el-tooltip>
                </div>
              </div>
              <div v-if="detailProducts.length" class="detail-relation-row">
                <span class="relation-label">关联产品</span>
                <div class="relation-tags">
                  <el-tag
                    v-for="item in visibleDetailProducts"
                    :key="String(item.id)"
                    size="small"
                    type="info"
                    effect="plain"
                    class="relation-tag"
                    :title="`${item.productName || '未命名产品'}（${item.productCode || '—'}）${
                      item.status === 'INACTIVE' ? ' · 停用' : ''
                    }`"
                  >
                    {{ productTagText(item) }}
                  </el-tag>
                  <el-tooltip v-if="extraDetailProducts.length" :content="extraDetailProductNames">
                    <el-tag size="small" type="info" effect="plain">
                      +{{ extraDetailProducts.length }}
                    </el-tag>
                  </el-tooltip>
                </div>
              </div>
            </div>
          </div>
          <!-- 第一行：项目设置（编辑信息 / 自动通知）；第二行：状态流转按钮（用 ops-break 强制换行） -->
          <div class="detail-head-ops">
            <el-button
              v-if="canWriteProjectLog"
              size="small"
              type="primary"
              :icon="Plus"
              @click="writeProjectLog"
            >
              写日志
            </el-button>
            <span v-if="canWriteProjectLog" class="ops-divider"></span>
            <el-button v-if="canEdit && canManage" link type="primary" @click="openBasic">
              编辑信息
            </el-button>
            <span v-if="canEdit && canManage" class="ops-divider"></span>
            <span v-if="canEdit && canManage" class="notify-switch">
              <el-tooltip
                content="关闭后本项目不再自动发送立项提交、审批结果、状态变更等邮件，其它项目不受影响"
                placement="top"
              >
                <span class="notify-label">自动通知</span>
              </el-tooltip>
              <el-switch
                :model-value="Boolean(detail.notifyEnabled)"
                :loading="notifySaving"
                size="small"
                @change="toggleNotify"
              />
            </span>
            <!-- 终止项目排在最前，竖线后是状态流转按钮 -->
            <span class="ops-break"></span>
            <el-button
              v-if="canTerminate && canEdit"
              size="small"
              type="danger"
              plain
              @click="doTerminate"
            >
              终止项目
            </el-button>
            <span v-if="canTerminate && canEdit" class="ops-divider"></span>
            <!-- 先开工后补审批：已开工项目在期限内提交补审批，逾期仅提示 -->
            <el-button
              v-if="detail.status === 'IN_PROGRESS' && detail.retroApproval && canCreateProject"
              size="small"
              :type="retroDuePassed ? 'warning' : 'primary'"
              plain
              @click="doSubmit"
            >
              {{ detail.retroApproval === 2 ? '重新提交补审批' : '提交补审批' }}
            </el-button>
            <el-button
              v-if="detail.status === 'APPROVING' && canSetupProject"
              size="small"
              type="primary"
              plain
              @click="openSetup"
            >
              完善立项信息
            </el-button>
            <el-button
              v-if="detail.status === 'APPROVING' && canApproveProject"
              size="small"
              type="primary"
              @click="doApprove"
            >
              审批通过
            </el-button>
            <el-button
              v-if="detail.status === 'APPROVING' && canApproveProject"
              size="small"
              type="danger"
              link
              @click="doReject"
            >
              驳回
            </el-button>
            <el-button
              v-if="detail.status === 'APPROVED' && canEdit"
              size="small"
              type="primary"
              @click="doStatus('IN_PROGRESS')"
            >
              启动项目
            </el-button>
            <el-button
              v-if="detail.status === 'IN_PROGRESS' && canEdit"
              size="small"
              type="warning"
              plain
              @click="doStatus('SUSPENDED')"
            >
              暂停项目
            </el-button>
            <el-button
              v-if="detail.status === 'SUSPENDED' && canEdit"
              size="small"
              type="primary"
              plain
              @click="doStatus('IN_PROGRESS')"
            >
              恢复项目
            </el-button>
            <el-button
              v-if="detail.status === 'IN_PROGRESS' && canEdit"
              size="small"
              type="primary"
              @click="doStatus('COMPLETED')"
            >
              完成项目
            </el-button>
            <el-button
              v-if="detail.status === 'COMPLETED' && canEdit"
              size="small"
              @click="doStatus('IN_PROGRESS')"
            >
              重新打开
            </el-button>
            <el-button
              v-if="detail.status === 'COMPLETED' && canEdit"
              size="small"
              type="primary"
              @click="doStatus('CLOSED')"
            >
              关闭项目
            </el-button>
            <!-- 历史数据：已验收的项目只保留「关闭」出口 -->
            <el-button
              v-if="detail.status === 'ACCEPTED' && canEdit"
              size="small"
              type="primary"
              @click="doStatus('CLOSED')"
            >
              关闭项目
            </el-button>
          </div>
        </div>

        <div class="metrics">
          <div class="metric is-progress">
            <el-tooltip
              content="按已排期且未取消的阶段权重加权计算（未排期阶段不计入）；还有未完成阶段时最高 99%，全部完成后为 100%"
              placement="top"
            >
              <span>进度</span>
            </el-tooltip>
            <b>{{ Math.round(Number(detail.progress || 0)) }}%</b>
          </div>
          <div class="metric is-hours">
            <el-tooltip
              content="预计工时在「编辑项目信息」里填，未填时取任务计划工时合计；实际工时来自已确认的工作日志"
              placement="top"
            >
              <span>工时</span>
            </el-tooltip>
            <div class="hours-pair">
              <div class="hours-line is-plan">
                <em class="hours-tag">预计</em>
                <b>{{ hoursNum(detail.planHours) }}h</b>
              </div>
              <div class="hours-line is-actual">
                <em class="hours-tag">实际</em>
                <b>{{ hoursNum(detail.actualHours) }}h</b>
              </div>
            </div>
          </div>
          <div class="metric is-plan">
            <span>计划周期</span>
            <b>{{ detail.planStart || '—' }} ~ {{ detail.planEnd || '—' }}</b>
          </div>
          <div v-if="canViewAmount" class="metric is-amount">
            <span>合同额</span>
            <b>{{ money(detail.contractAmount) }}</b>
          </div>
          <div
            class="metric metric-clickable"
            :class="`is-health-${healthMeta(detail.health).key}`"
            role="button"
            tabindex="0"
            :title="`点击查看健康度明细：${healthSummary}`"
            @click="healthDetailVisible = true"
            @keydown.enter.prevent="healthDetailVisible = true"
            @keydown.space.prevent="healthDetailVisible = true"
          >
            <span>
              健康度
              <em class="health-more health-card-more">
                明细<ChevronRight :size="11" :stroke-width="2" />
              </em>
            </span>
            <b>{{ healthMeta(detail.health).label }}</b>
          </div>
        </div>

        <el-alert
          v-if="detail.status === 'TERMINATED'"
          class="terminate-alert"
          type="error"
          :closable="false"
          show-icon
          :title="`项目已终止：${detail.terminateReason || '未填写原因'}`"
        />

        <el-alert
          v-if="detail.status === 'APPROVING' && canApproveProject"
          class="terminate-alert"
          type="info"
          :closable="false"
          show-icon
          title="审批前需由 PMO 通过「完善立项信息」补齐项目经理、成员、阶段与计划周期；审批通过后自动冻结基线并进入进行中"
        />

        <el-tabs v-model="activeTab" style="margin-top: 14px">
          <el-tab-pane label="阶段" name="plan">
            <!-- 阶段按行平铺：时间周期 / 负责人 / 状态一屏横向对比 -->
            <template v-if="stages.length">
              <div class="plan-head">
                <div class="plan-title">
                  <h4>阶段</h4>
                  <span class="count-chip">{{ stages.length }}</span>
                </div>
              </div>
              <el-table :data="stages" size="small" row-key="id" class="plan-table">
                <el-table-column label="阶段" min-width="180">
                  <template #default="{ row }">
                    <span class="cell-main">{{ row.stageName }}</span>
                  </template>
                </el-table-column>
                <el-table-column label="计划周期" min-width="260" class-name="pms-mobile-hide">
                  <template #default="{ row }">
                    <template v-if="row.planStart || row.planEnd">
                      <span>{{ row.planStart || '—' }} ~ {{ row.planEnd || '—' }}</span>
                      <span v-if="daySpan(row.planStart, row.planEnd)" class="date-span">
                        {{ daySpan(row.planStart, row.planEnd) }}
                      </span>
                      <el-tag
                        v-if="Number(row.overdueDays || 0) > 0"
                        size="small"
                        type="danger"
                        effect="plain"
                        class="overdue-tag"
                      >
                        超期 {{ row.overdueDays }} 天
                      </el-tag>
                    </template>
                    <span v-else class="cell-muted">未排期</span>
                  </template>
                </el-table-column>
                <el-table-column label="实际开始" min-width="140" class-name="pms-mobile-hide">
                  <template #header>
                    <el-tooltip
                      content="阶段实际启动日期（禅道迁移项目取源库 realBegan），仅作对照展示，不改变计划进度口径"
                      placement="top"
                    >
                      <span>实际开始</span>
                    </el-tooltip>
                  </template>
                  <template #default="{ row }">
                    <div v-if="row.actualStart" class="actual-start-cell">
                      <span class="actual-start-date">
                        {{ String(row.actualStart).slice(0, 10) }}
                      </span>
                      <small
                        v-if="
                          String(row.actualStart).slice(0, 10) >
                          String(row.planStart || '').slice(0, 10)
                        "
                        class="actual-late-hint"
                      >
                        晚于计划
                      </small>
                    </div>
                    <span v-else class="cell-muted">未记录</span>
                  </template>
                </el-table-column>
                <el-table-column label="阶段负责人" width="150" class-name="pms-mobile-hide">
                  <template #default="{ row }">
                    <span class="member-name">
                      <span>{{
                        row.ownerName || (row.ownerId ? '未知人员' : '未指定')
                      }}</span>
                      <el-tag
                        v-if="row.ownerDisabled"
                        size="small"
                        type="info"
                        effect="plain"
                      >
                        已停用
                      </el-tag>
                    </span>
                  </template>
                </el-table-column>
                <el-table-column label="计划进度" width="150" class-name="pms-mobile-hide">
                  <template #header>
                    <el-tooltip
                      content="按阶段计划起止日期自动计算：已过天数 ÷ 计划工期，完成时 100%"
                      placement="top"
                    >
                      <span>计划进度</span>
                    </el-tooltip>
                  </template>
                  <template #default="{ row }">
                    <div
                      v-if="(row.planStart && row.planEnd) || row.status === 'DONE'"
                      class="progress-cell"
                    >
                      <span class="progress-track">
                        <span class="progress-fill" :style="{ width: progressWidth(row) }"></span>
                      </span>
                      <b>{{ Math.round(Number(row.progress || 0)) }}%</b>
                    </div>
                    <span v-else class="cell-muted">未排期</span>
                  </template>
                </el-table-column>
                <el-table-column label="状态" width="110">
                  <template #default="{ row }">
                    <el-tooltip
                      v-if="stageOverdueDays(row) > 0"
                      :content="`计划 ${row.planEnd} 结束，已超 ${stageOverdueDays(row)} 天`"
                      placement="top"
                    >
                      <el-tag size="small" :type="stageStatusMeta(row).type">
                        {{ stageStatusMeta(row).label }}
                      </el-tag>
                    </el-tooltip>
                    <el-tag v-else size="small" :type="stageStatusMeta(row).type">
                      {{ stageStatusMeta(row).label }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="操作" width="120" fixed="right">
                  <template #default="{ row }">
                    <div class="ops-cell">
                      <el-button
                        link
                        type="primary"
                        :disabled="!canManageNode || row.status === 'DONE'"
                        @click="finishStage(row)"
                      >
                        完成
                      </el-button>
                      <el-button link type="primary" :disabled="!canManageNode" @click="openStage(row)">
                        编辑
                      </el-button>
                    </div>
                  </template>
                </el-table-column>
              </el-table>
            </template>
            <el-empty v-else description="当前项目暂无阶段" :image-size="64" />
          </el-tab-pane>

          <el-tab-pane
            :label="`Bug / 生产问题（${issueStats.bugTotal + issueStats.prodTotal}）`"
            name="issues"
          >
            <div v-if="store.has('issue:view')" class="issue-pane-ops">
              <el-tooltip
                v-if="projectIssueClosed"
                content="项目已结束，Bug 需挂未结束的项目"
                placement="top"
              >
                <span>
                  <el-button size="small" type="primary" :icon="Plus" disabled>
                    提交 Bug
                  </el-button>
                </span>
              </el-tooltip>
              <el-button
                v-else
                size="small"
                type="primary"
                :icon="Plus"
                @click="createIssueInProject('BUG')"
              >
                提交 Bug
              </el-button>
              <el-button
                size="small"
                type="warning"
                :icon="Plus"
                @click="createIssueInProject('PROD')"
              >
                提交生产问题
              </el-button>
            </div>
            <div v-loading="issueLoading" class="issue-summary">
              <div class="issue-kpi">
                <span>Bug</span>
                <b>{{ issueStats.bugTotal }}</b>
                <em>未关闭 {{ issueStats.bugOpen }}</em>
              </div>
              <div class="issue-kpi">
                <span>生产问题</span>
                <b>{{ issueStats.prodTotal }}</b>
                <em>未关闭 {{ issueStats.prodOpen }}</em>
              </div>
              <div class="issue-kpi">
                <span>未关闭合计</span>
                <b>{{ issueStats.openTotal }}</b>
                <em>全部 {{ issueStats.bugTotal + issueStats.prodTotal }} 条</em>
              </div>
              <div class="issue-kpi">
                <span>问题工时 / 项目工时</span>
                <b>{{ issueStats.issueHours }}h / {{ issueStats.projectHours }}h</b>
                <em>占比 {{ issueStats.hoursRatio }}%</em>
              </div>
            </div>

            <template v-if="issueStats.list.length">
              <el-table :data="pagedIssueList" size="small" class="issue-table">
                <el-table-column label="编号" width="120">
                  <template #default="{ row }">
                    <el-button
                      link
                      type="primary"
                      class="issue-no-link"
                      :title="row.issueNo"
                      @click="openIssueDetail(row)"
                    >
                      {{ row.issueNo }}
                    </el-button>
                  </template>
                </el-table-column>
                <el-table-column label="类型" width="100">
                  <template #default="{ row }">
                    <el-tag
                      size="small"
                      effect="plain"
                      :type="row.issueType === 'PROD' ? 'warning' : 'primary'"
                    >
                      {{ issueTypeLabel(row.issueType) }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="标题" min-width="220" show-overflow-tooltip>
                  <template #default="{ row }">{{ row.title }}</template>
                </el-table-column>
                <el-table-column label="严重程度" width="92">
                  <template #default="{ row }">
                    <el-tag
                      size="small"
                      effect="plain"
                      :type="issueSeverityMeta(row.severity).type"
                    >
                      {{ issueSeverityMeta(row.severity).label }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="状态" width="148">
                  <template #default="{ row }">
                    <div class="issue-state-cell">
                      <el-tag size="small" :type="issueStateMeta(row).type">
                        {{ issueStateMeta(row).label }}
                      </el-tag>
                      <el-tag
                        v-if="isIssueRejected(row)"
                        size="small"
                        :type="issueRejectMeta(row).type"
                        :title="row.rejectReason || ''"
                      >
                        {{ issueRejectMeta(row).label }}
                      </el-tag>
                    </div>
                  </template>
                </el-table-column>
                <el-table-column label="负责人" width="110" show-overflow-tooltip>
                  <template #default="{ row }">{{ row.ownerName || '未指派' }}</template>
                </el-table-column>
                <el-table-column label="发现日期" width="112">
                  <template #default="{ row }">
                    {{ String(row.foundDate || '').slice(0, 10) || '—' }}
                  </template>
                </el-table-column>
              </el-table>
              <el-pagination
                v-model:current-page="issuePage.pageNum"
                v-model:page-size="issuePage.pageSize"
                :page-sizes="ISSUE_PAGE_SIZES"
                :total="issueStats.list.length"
                :layout="isNarrow ? 'prev, pager, next' : 'total, sizes, prev, pager, next'"
                class="weekly-pager"
                @size-change="onIssueSizeChange"
              />
            </template>
            <el-empty v-else description="该项目暂无 Bug / 生产问题" :image-size="64" />
          </el-tab-pane>

          <el-tab-pane v-if="canViewTeamLogs" label="团队日志" name="logs" lazy>
            <div class="pane-ops">
              <div class="chip-tabs">
                <button
                  v-for="item in LOG_SCOPE_TABS"
                  :key="item.key"
                  type="button"
                  class="chip"
                  :class="{ 'is-active': projectLogsScope === item.key }"
                  :aria-pressed="projectLogsScope === item.key"
                  @click="switchProjectLogScope(item.key)"
                >
                  {{ item.label }}
                </button>
              </div>
              <el-select
                v-model="projectLogsUserId"
                class="ops-user"
                size="small"
                placeholder="全部提交人"
                clearable
                filterable
                @change="searchProjectLogs"
              >
                <el-option
                  v-for="item in projectLogsAuthorOptions"
                  :key="String(item.userId ?? item.id)"
                  :label="item.realName || item.username || `用户 ${item.userId ?? item.id}`"
                  :value="String(item.userId ?? item.id)"
                />
              </el-select>
              <el-input
                v-model="projectLogsKeyword"
                class="ops-search"
                size="small"
                clearable
                placeholder="搜索内容 / 问题 / 计划"
                :prefix-icon="Search"
                @keyup.enter="searchProjectLogs"
                @clear="searchProjectLogs"
              />
              <el-button size="small" type="primary" @click="searchProjectLogs">查询</el-button>
              <el-button
                circle
                size="small"
                :icon="RefreshCw"
                :loading="projectLogsLoading"
                title="刷新"
                @click="loadProjectLogs"
              />
              <span class="pane-spacer"></span>
              <span
                class="block-tip log-scope-tip"
                title="团队日志按项目组内角色隔离：普通成员仅显示本人与同角色成员的日志，开发与测试互看；项目经理 / 总监及管理角色可查看全部"
              >
                {{
                  projectLogsRoleRestricted
                    ? '仅显示同角色日志（开发与测试互看）'
                    : '当前账号可查看全部日志'
                }}
              </span>
              <span class="block-tip">
                实时数据 · {{ projectLogsSummary?.memberCount ?? 0 }} 人参与 /
                {{ projectLogsSummary?.totalHours ?? 0 }} h
              </span>
            </div>
            <el-table
              v-loading="projectLogsLoading"
              :data="projectLogs"
              size="small"
              max-height="460"
              class="weekly-log-table"
              empty-text="当前范围内没有已生效的团队日志"
              @row-click="openTeamWorklog"
            >
              <el-table-column label="日期" width="146">
                <template #default="{ row }">
                  <span :title="row.submitAt ? `提交于 ${row.submitAt}` : ''">
                    {{ row.logDate }}
                    <span v-if="logClockText(row)" class="cell-time">{{ logClockText(row) }}</span>
                  </span>
                </template>
              </el-table-column>
              <el-table-column label="填报人" width="100">
                <template #default="{ row }">{{ row.realName || row.userName || '—' }}</template>
              </el-table-column>
              <el-table-column label="工时" width="80" align="right">
                <template #default="{ row }">{{ Number(row.totalHours || 0) }} h</template>
              </el-table-column>
              <el-table-column label="内容" min-width="240" show-overflow-tooltip>
                <template #default="{ row }">{{ row.content || '—' }}</template>
              </el-table-column>
              <el-table-column label="问题 / 风险" min-width="170" show-overflow-tooltip>
                <template #default="{ row }">
                  {{ row.riskFlag ? row.problem || '已标记风险' : row.problem || '—' }}
                </template>
              </el-table-column>
              <el-table-column label="状态" width="100">
                <template #default="{ row }">
                  <el-tag size="small">
                    {{ LOG_STATUS_LABEL[row.status] || row.status }}
                  </el-tag>
                </template>
              </el-table-column>
            </el-table>
            <el-pagination
              v-model:current-page="projectLogsPage.pageNum"
              :page-size="projectLogsPage.pageSize"
              :total="projectLogsTotal"
              layout="total, prev, pager, next"
              class="weekly-pager"
              @current-change="loadProjectLogs"
            />
          </el-tab-pane>

          <el-tab-pane label="风险" name="risks">
            <!-- 系统预警：进度延期、日志问题，确认后才进风险台账 -->
            <div v-if="alerts.length" class="alert-panel">
              <div class="alert-head">
                <h4 title="进度延期与日志问题自动推导，确认后才计入风险台账">
                  待处理预警 <i>{{ alerts.length }}</i>
                </h4>
                <div class="alert-stats">
                  <span
                    v-for="item in alertLevelStats"
                    :key="item.code"
                    class="alert-stat"
                    :class="`is-${item.type}`"
                  >
                    {{ item.label }} {{ item.count }}
                  </span>
                </div>
                <span class="pane-spacer"></span>
                <span v-if="!canManageRisk" class="alert-tip">仅项目经理 / PMO 可处理</span>
                <el-button
                  v-if="canManageRisk"
                  size="small"
                  link
                  :loading="alertIgnoringAll"
                  title="忽略全部待处理预警 7 天"
                  @click="ignoreAllAlerts"
                >
                  一键忽略
                </el-button>
                <el-button
                  circle
                  size="small"
                  :icon="RefreshCw"
                  :loading="alertsLoading"
                  title="刷新"
                  @click="loadAlerts"
                />
              </div>
              <div v-for="item in alertVisible" :key="item.key" class="alert-item">
                <el-tag size="small" effect="plain" :type="alertLevel(item.level).type">
                  {{ alertLevel(item.level).label }}
                </el-tag>
                <div class="alert-main">
                  <div class="alert-title">{{ item.title }}</div>
                  <div class="alert-meta">
                    <span class="alert-source">{{ item.sourceLabel }}</span>
                    {{ item.evidence }}
                  </div>
                </div>
                <div v-if="canManageRisk" class="alert-ops">
                  <el-button
                    size="small"
                    type="primary"
                    plain
                    :loading="alertConverting === item.key"
                    @click="convertAlert(item)"
                  >
                    转为风险
                  </el-button>
                  <el-button size="small" link @click="ignoreAlert(item)"> 忽略 7 天 </el-button>
                </div>
              </div>
              <div v-if="alertFoldable" class="alert-more">
                <el-button link type="primary" size="small" @click="alertExpanded = !alertExpanded">
                  {{ alertExpanded ? '收起' : `展开剩余 ${alerts.length - ALERT_PREVIEW_LIMIT} 条` }}
                </el-button>
              </div>
            </div>

            <div class="list-head risk-head">
              <div class="risk-filters">
                <el-input
                  v-model="riskKeyword"
                  class="risk-search"
                  size="small"
                  clearable
                  placeholder="搜索标题 / 描述 / 责任人"
                  :prefix-icon="Search"
                />
                <el-select
                  v-model="riskLevel"
                  class="risk-select"
                  size="small"
                  clearable
                  placeholder="全部等级"
                >
                  <el-option
                    v-for="(item, code) in RISK_LEVEL"
                    :key="code"
                    :label="item.label"
                    :value="code"
                  />
                </el-select>
                <el-select
                  v-model="riskSourceFilter"
                  class="risk-select"
                  size="small"
                  clearable
                  placeholder="全部来源"
                >
                  <el-option
                    v-for="(item, code) in RISK_SOURCE"
                    :key="code"
                    :label="item.label"
                    :value="code"
                  />
                </el-select>
              </div>
              <div class="list-side">
                <label class="risk-open-filter">
                  <el-switch v-model="riskOnlyOpen" size="small" />
                  只看未关闭
                  <b>{{ openRiskCount }}</b>
                </label>
                <el-button size="small" type="primary" :disabled="!canManageRisk" @click="openRisk()">
                  登记风险
                </el-button>
              </div>
            </div>
            <p v-if="!canManageRisk" class="perm-hint">仅项目经理 / PMO 可登记与关闭风险，其他成员可查看</p>
            <el-table :data="riskScoped" size="small">
              <template #empty>
                <el-empty
                  :description="
                    riskFiltering
                      ? '当前筛选条件下没有风险'
                      : '还没有风险：登记后会计入看板「开放风险」与健康度判定'
                  "
                  :image-size="64"
                >
                  <el-button v-if="canManageRisk" size="small" type="primary" @click="openRisk()">
                    登记风险
                  </el-button>
                </el-empty>
              </template>
              <el-table-column label="标题" min-width="200">
                <template #default="{ row }">
                  <div class="cell-main">{{ row.title }}</div>
                  <div v-if="riskSubText(row)" class="cell-sub">{{ riskSubText(row) }}</div>
                </template>
              </el-table-column>
              <!-- 影响 / 措施并入描述，列表只显示一行，hover 看全文 -->
              <el-table-column label="描述" min-width="240" show-overflow-tooltip>
                <template #default="{ row }">
                  <span :class="{ muted: !riskDescription(row) }">
                    {{ riskDescription(row) || '—' }}
                  </span>
                </template>
              </el-table-column>
              <el-table-column label="等级" width="80">
                <template #default="{ row }">
                  <el-tag size="small" effect="plain" :type="dictOf(RISK_LEVEL, row.level).type">
                    {{ dictOf(RISK_LEVEL, row.level).label }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="概率" width="72">
                <template #default="{ row }">{{ riskProbabilityText(row) }}</template>
              </el-table-column>
              <el-table-column label="来源" width="86">
                <template #default="{ row }">
                  <el-tag size="small" effect="plain" :type="riskSource(row.source).type">
                    {{ riskSource(row.source).label }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="责任人" width="100">
                <template #default="{ row }">{{ riskOwnerText(row) }}</template>
              </el-table-column>
              <el-table-column label="截止日" width="118" class-name="pms-mobile-hide">
                <template #default="{ row }">{{ row.dueDate || '—' }}</template>
              </el-table-column>
              <el-table-column label="状态" width="96">
                <template #default="{ row }">
                  <el-tag size="small" :type="dictOf(RISK_STATUS, row.status).type">
                    {{ dictOf(RISK_STATUS, row.status).label }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="操作" width="150">
                <template #default="{ row }">
                  <el-button link type="primary" :disabled="!canManageRisk" @click="openRisk(row)">
                    编辑
                  </el-button>
                  <el-button
                    link
                    :type="row.status === 'CLOSED' ? 'primary' : 'success'"
                    :disabled="!canManageRisk"
                    @click="toggleRisk(row)"
                  >
                    {{ row.status === 'CLOSED' ? '重开' : '关闭' }}
                  </el-button>
                  <el-button link type="danger" :disabled="!canManageRisk" @click="removeRisk(row)">
                    删除
                  </el-button>
                </template>
              </el-table-column>
            </el-table>
          </el-tab-pane>

          <el-tab-pane v-if="store.has('change:view')" label="变更记录" name="changes" lazy>
            <ChangeBoard
              :project-id="String(detail.id || '')"
              :project-name="String(detail.projectName || '')"
              embedded
            />
          </el-tab-pane>


          <el-tab-pane label="文档" name="docs">
            <div class="doc-toolbar">
              <div class="chip-tabs">
                <button
                  v-for="item in DOC_TABS"
                  :key="item.key"
                  type="button"
                  class="chip"
                  :class="[`is-${item.key || 'ALL'}`, { 'is-active': docFilter === item.key }]"
                  :aria-pressed="docFilter === item.key"
                  @click="docFilter = item.key"
                >
                  <i class="chip-dot"></i>
                  {{ item.label }}
                  <em>{{ docCountOf(item.key) }}</em>
                </button>
              </div>
              <div class="doc-toolbar-side">
                <el-select
                  v-model="docKindFilter"
                  class="doc-kind-filter"
                  size="small"
                  placeholder="全部类型"
                >
                  <el-option
                    v-for="item in DOC_KIND_OPTIONS"
                    :key="item.value"
                    :label="item.label"
                    :value="item.value"
                  />
                </el-select>
                <el-input
                  v-model="docKeyword"
                  class="doc-search"
                  size="small"
                  placeholder="搜索文件名 / 上传人"
                  :prefix-icon="Search"
                  clearable
                />
                <span class="list-total">
                  {{ filteredDocs.length }} 个文件 · {{ formatSize(docTotalSize) }}
                </span>
                <el-button
                  v-if="canUploadDoc"
                  type="primary"
                  size="small"
                  :icon="CloudUpload"
                  @click="openDocUpload"
                >
                  上传文档
                </el-button>
              </div>
            </div>
            <p v-if="!canUploadDoc" class="doc-readonly">当前账号无文档上传权限，仅可查看与下载</p>

            <el-table :data="pagedDocs" size="small" style="margin-top: 10px">
              <template #empty>
                <el-empty
                  :description="
                    docKeyword || docFilter || docKindFilter
                      ? '没有匹配的文档'
                      : '还没有文档，上传后按项目 / 阶段归档'
                  "
                  :image-size="64"
                />
              </template>
              <el-table-column label="文件" min-width="260">
                <template #default="{ row }">
                  <div class="doc-cell">
                    <span v-if="docThumbs[String(row.fileId)]" class="doc-thumb">
                      <img :src="docThumbs[String(row.fileId)]" :alt="row.fileName" />
                    </span>
                    <span
                      v-else
                      class="doc-ext"
                      :class="`is-${docKind(row.fileName)}`"
                      :title="row.mime || '未知类型'"
                    >
                      {{ docExt(row.fileName) }}
                    </span>
                    <div class="doc-meta">
                      <div class="cell-main">{{ row.fileName }}</div>
                      <div class="cell-sub">
                        {{ docFormatLabel(row.fileName) }} · {{ formatSize(row.size) }}
                      </div>
                    </div>
                  </div>
                </template>
              </el-table-column>
              <el-table-column label="归属" width="210">
                <template #default="{ row }">
                  <el-tag size="small" effect="plain" :type="docTagType(row)">
                    {{ docTypeLabel(row) }}
                  </el-tag>
                  <el-button
                    v-if="row.bizType === 'ISSUE' && row.issueNo"
                    link
                    type="primary"
                    class="doc-scope"
                    @click="openDocIssue(row)"
                  >
                    {{ row.issueNo }}
                  </el-button>
                  <span v-else-if="docScopeName(row)" class="doc-scope">{{ docScopeName(row) }}</span>
                </template>
              </el-table-column>
              <el-table-column label="上传人" width="110">
                <template #default="{ row }">{{ row.uploader || '—' }}</template>
              </el-table-column>
              <el-table-column prop="uploadTime" label="上传时间" width="170" class-name="pms-mobile-hide" />
              <el-table-column label="操作" width="120">
                <template #default="{ row }">
                  <el-button link type="primary" @click="downloadDoc(row)">下载</el-button>
                  <el-button link type="danger" :disabled="!canManageDoc" @click="removeDoc(row)">删除</el-button>
                </template>
              </el-table-column>
            </el-table>
            <el-pagination
              v-if="filteredDocs.length > 0"
              v-model:current-page="docPage.pageNum"
              v-model:page-size="docPage.pageSize"
              :page-sizes="DOC_PAGE_SIZES"
              :total="filteredDocs.length"
              :layout="isNarrow ? 'prev, pager, next' : 'total, sizes, prev, pager, next'"
              class="weekly-pager"
              @size-change="onDocSizeChange"
            />
          </el-tab-pane>

          <el-tab-pane v-if="canViewWeekly" label="周报" name="weekly">
            <div class="pane-ops">
              <el-date-picker
                v-model="weeklyFilter.weekStart"
                type="week"
                format="YYYY 第 ww 周"
                value-format="YYYY-MM-DD"
                :first-day-of-week="1"
                size="small"
                class="weekly-week"
                placeholder="全部周次"
                @change="onWeeklyWeekChange"
              />
              <el-select
                v-model="weeklyFilter.status"
                class="ops-select narrow"
                size="small"
                placeholder="全部状态"
                clearable
                @change="searchWeeklies"
              >
                <el-option label="待确认" value="GENERATED" />
                <el-option label="已确认" value="CONFIRMED" />
              </el-select>
              <el-button
                circle
                size="small"
                :icon="RefreshCw"
                :loading="weeklyLoading"
                title="刷新"
                @click="loadWeeklies"
              />
              <span class="block-tip">每周五 12:00 自动生成，生成后由项目经理核对确认</span>
              <span class="pane-spacer"></span>
              <span class="weekly-target" :class="{ 'is-warn': weeklyTargetReport }">
                <template v-if="weeklyTargetReport">
                  {{ weeklyTargetReport.weekLabel }} 已生成 v{{ weeklyTargetReport.revision }}（{{
                    WEEKLY_STATUS_LABEL[weeklyTargetReport.status] || weeklyTargetReport.status
                  }}），再次生成会覆盖
                </template>
                <template v-else>{{ weeklyTargetLabel }} 还没有周报</template>
              </span>
              <el-tooltip
                :content="
                  canManageWeekly
                    ? weeklyTargetReport
                      ? `将覆盖 ${weeklyTargetLabel} 已生成的周报（版本 +1，回到待确认）`
                      : `按 ${weeklyTargetLabel} 的工作日志生成项目周报`
                    : '生成 / 重新生成需项目经理（PMO）权限，其他人可查看已生成的周报'
                "
                placement="top"
                :disabled="canManageWeekly && !weeklyTargetReport"
              >
                <span>
                  <el-button
                    size="small"
                    :type="weeklyTargetReport ? 'warning' : 'primary'"
                    :loading="weeklyGenerating"
                    :disabled="!canManageWeekly"
                    @click="generateProjectWeekly"
                  >
                    {{ weeklyTargetReport ? '重新生成' : '生成' }}{{
                      weeklyFilter.weekStart ? '所选周' : '本周'
                    }}
                  </el-button>
                </span>
              </el-tooltip>
            </div>

            <el-table v-loading="weeklyLoading" :data="weeklies" size="small">
              <el-table-column label="周次" width="110" prop="weekLabel" />
              <el-table-column label="标题" min-width="240" show-overflow-tooltip>
                <template #default="{ row }">
                  <el-button link type="primary" class="weekly-title" @click="openWeeklyReport(row)">
                    {{ row.title || '未命名周报' }}
                  </el-button>
                </template>
              </el-table-column>
              <el-table-column label="状态" width="96">
                <template #default="{ row }">
                  <el-tag
                    :type="row.status === 'CONFIRMED' ? 'success' : 'warning'"
                    size="small"
                  >
                    {{ WEEKLY_STATUS_LABEL[row.status] || row.status }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="生成" width="110" class-name="pms-mobile-hide">
                <template #default="{ row }">
                  {{ WEEKLY_SOURCE_LABEL[row.source] || row.source }}
                  <span v-if="!row.aiUsed" class="ops-hint">（模板）</span>
                </template>
              </el-table-column>
              <el-table-column label="确认人" width="110" class-name="pms-mobile-hide">
                <template #default="{ row }">{{ row.confirmName || '—' }}</template>
              </el-table-column>
              <el-table-column label="生成时间" prop="createTime" width="160" class-name="pms-mobile-hide" />
              <el-table-column label="操作" width="110">
                <template #default="{ row }">
                  <el-button link type="primary" @click="openWeeklyReport(row)">查看</el-button>
                  <el-button
                    v-if="row.status === 'GENERATED' && canManageWeekly"
                    link
                    type="primary"
                    @click="doConfirmWeekly(row)"
                  >
                    确认
                  </el-button>
                </template>
              </el-table-column>
              <template #empty>
                <el-empty
                  description="还没有生成过周报，可点右上角「生成周报」汇总本周日志"
                  :image-size="64"
                />
              </template>
            </el-table>
            <el-pagination
              v-model:current-page="weeklyPage.pageNum"
              :page-size="weeklyPage.pageSize"
              :total="weeklyTotal"
              layout="total, prev, pager, next"
              class="weekly-pager"
              @current-change="loadWeeklies"
            />
          </el-tab-pane>

          <el-tab-pane label="项目成员" name="team">
            <!-- 三个维护入口压成一行，统一用人员选择弹窗；选完即生效，无需确认按钮 -->
            <div class="member-toolbar">
              <div class="member-field">
                <span class="member-label">项目经理</span>
                <PersonPicker
                  v-if="canEdit"
                  :model-value="pmPickerIds"
                  class="pm-picker"
                  size="small"
                  single
                  :users="pmPickerUsers"
                  :depts="depts"
                  title="选择项目经理"
                  placeholder="选择项目经理"
                  @update:model-value="onPickPm"
                />
                <b v-else class="member-pm">
                  {{ detail.pmName || userName(detail.pmId) }}
                  <el-tag v-if="pmDisabled" size="small" type="info" effect="plain" class="member-disabled-tag">
                    已停用
                  </el-tag>
                </b>
              </div>

              <div class="member-field">
                <el-tooltip
                  v-if="!directorIds.length"
                  content="未指派时无法提交变更评估"
                  placement="top"
                >
                  <span class="member-label is-warn">项目总监</span>
                </el-tooltip>
                <span v-else class="member-label">项目总监</span>
                <PersonPicker
                  v-model="directorIds"
                  class="director-picker"
                  size="small"
                  :users="directorPickerUsers"
                  :depts="depts"
                  title="选择项目总监"
                  placeholder="选择总监"
                  :disabled="!canEdit || !canManage"
                />
              </div>

              <div class="member-field">
                <span class="member-label">添加成员</span>
                <!-- 选完即入组：成员维护属项目管理动作，无权限时不可选 -->
                <PersonPicker
                  v-model="addMemberIds"
                  class="member-picker"
                  size="small"
                  :users="memberCandidates"
                  :depts="depts"
                  title="选择要加入的成员"
                  placeholder="选择成员"
                  :disabled="!canManageMembers"
                />
              </div>

              <span class="pane-spacer"></span>
              <el-select
                v-model="memberRoleFilter"
                class="ops-select narrow"
                size="small"
                placeholder="全部角色"
              >
                <el-option label="全部角色" value="" />
                <el-option
                  v-for="(label, code) in ASSIGNABLE_MEMBER_ROLE"
                  :key="code"
                  :label="label"
                  :value="code"
                />
              </el-select>
              <el-input
                v-model="memberKeyword"
                class="ops-search"
                size="small"
                placeholder="搜索姓名 / 账号"
                :prefix-icon="Search"
                clearable
              />
              <span class="member-count">
                共 {{ filteredMembers.length }} 人<template v-if="filteredMembers.length !== members.length"> / 全部 {{ members.length }} 人</template>
              </span>
            </div>

            <el-table
              :data="pagedMembers"
              size="small"
              :empty-text="memberKeyword || memberRoleFilter ? '没有匹配的成员' : '暂无成员'"
            >
              <el-table-column label="姓名" min-width="130">
                <template #default="{ row }">
                  <span class="member-name" :class="{ muted: row.userMissing }">
                    {{ row.realName || '账号已删除' }}
                    <el-tag
                      v-if="row.userDisabled"
                      size="small"
                      type="info"
                      effect="plain"
                    >
                      已停用
                    </el-tag>
                  </span>
                </template>
              </el-table-column>
              <el-table-column prop="username" label="账号" min-width="120" class-name="pms-mobile-hide" />
              <el-table-column label="组内角色" width="200">
                <template #default="{ row }">
                  <div class="role-cell">
                    <!-- 角色直接行内调整：添加成员时不用先选角色，减少一次判断 -->
                    <el-select
                      v-if="
                        canManageMembers &&
                        String(row.userId) !== String(detail.pmId) &&
                        !rowIsDirector(row)
                      "
                      size="small"
                      multiple
                      collapse-tags
                      collapse-tags-tooltip
                      :model-value="rowRoleCodes(row)"
                      @change="(value: any) => changeMemberRole(row, value)"
                    >
                      <el-option
                        v-for="(label, code) in ASSIGNABLE_MEMBER_ROLE"
                        :key="code"
                        :label="label"
                        :value="code"
                      />
                    </el-select>
                    <el-tag
                      v-else
                      size="small"
                      effect="plain"
                      :type="rowRoleTagType(row)"
                    >
                      {{ rowRoleLabel(row) }}
                    </el-tag>
                    <!-- 总监身份由「项目总监」入口管理，这里只读叠加，避免与会签权脱节 -->
                    <el-tag
                      v-if="isProjectDirector(row) && !rowIsDirector(row)"
                      size="small"
                      type="warning"
                      effect="plain"
                    >
                      总监
                    </el-tag>
                    <span v-if="String(row.userId) === String(detail.pmId)" class="owner-mark">当前</span>
                  </div>
                </template>
              </el-table-column>
              <el-table-column prop="joinDate" label="加入日期" width="120" class-name="pms-mobile-hide" />
              <el-table-column label="操作" width="90">
                <template #default="{ row }">
                  <el-button
                    link
                    type="danger"
                    :disabled="!canManageMembers || String(row.userId) === String(detail.pmId)"
                    :title="String(row.userId) === String(detail.pmId) ? '项目经理需先变更项目经理' : ''"
                    @click="doRemoveMember(row)"
                  >
                    移出
                  </el-button>
                </template>
              </el-table-column>
            </el-table>
            <el-pagination
              v-if="filteredMembers.length > 0"
              v-model:current-page="memberPage.pageNum"
              v-model:page-size="memberPage.pageSize"
              :page-sizes="MEMBER_PAGE_SIZES"
              :total="filteredMembers.length"
              :layout="isNarrow ? 'prev, pager, next' : 'total, sizes, prev, pager, next'"
              class="weekly-pager"
              @size-change="onMemberSizeChange"
            />
          </el-tab-pane>
        </el-tabs>
      </div>

      </div>

      <aside class="pms-card activity-card" :class="{ 'is-collapsed': activityCollapsed }">
        <template v-if="!activityCollapsed">
          <div class="activity-card-head">
            <div>
              <b>近期动态</b>
              <span>变更、风险与问题 · 按更新时间</span>
            </div>
            <button type="button" class="activity-toggle" @click="activityCollapsed = true">
              <span>收起</span>
              <ChevronRight :size="13" :stroke-width="1.8" />
            </button>
          </div>
          <div v-loading="activitiesLoading" class="activity-card-body">
            <ul v-if="activities.length" class="activity-list">
              <el-tooltip
                v-for="item in activities"
                :key="`${item.type}-${item.id}`"
                placement="top-start"
                :show-after="200"
                effect="light"
              >
                <li class="activity-item" @click="openActivity(item)">
                  <el-tag
                    size="small"
                    effect="light"
                    round
                    class="activity-type-tag"
                    :type="activityTagType(item)"
                  >
                    {{ item.typeLabel }}
                  </el-tag>
                  <span class="activity-main">
                    <span class="activity-title">{{ item.title || '未命名记录' }}</span>
                    <span v-if="item.detail" class="activity-detail">{{ item.detail }}</span>
                  </span>
                  <span class="activity-time">{{ shortTime(item.time) }}</span>
                </li>
                <template #content>
                  <div class="activity-tip">
                    <div class="activity-tip-head">
                      <el-tag
                        size="small"
                        effect="light"
                        round
                        :type="activityTagType(item)"
                      >
                        {{ item.typeLabel }}
                      </el-tag>
                      <span v-if="item.operatorName">{{ item.operatorName }}</span>
                      <span class="activity-tip-time">{{ item.time }}</span>
                    </div>
                    <div class="activity-tip-title">{{ item.title || '未命名记录' }}</div>
                    <div v-if="item.detail" class="activity-tip-detail">{{ item.detail }}</div>
                  </div>
                </template>
              </el-tooltip>
            </ul>
            <p v-else-if="!activitiesLoading" class="activity-empty">暂无动态</p>
          </div>
          <button
            v-if="activities.length"
            type="button"
            class="activity-more"
            @click="openActivityMore"
          >
            <span>查看更多</span>
            <ChevronRight :size="13" :stroke-width="1.8" />
          </button>
        </template>
        <button
          v-else
          type="button"
          class="activity-expand"
          title="展开项目动态"
          @click="activityCollapsed = false"
        >
          <span class="activity-expand-label">动态</span>
          <em>{{ activities.length }}</em>
        </button>
      </aside>
      </div>

      <div v-else v-loading="detailLoading" class="pms-card detail-loading">
        <p class="detail-loading-tip">正在加载项目详情…</p>
      </div>
    </div>

    <el-drawer v-model="activityMoreVisible" title="项目动态" size="min(520px, 94vw)" class="pms-drawer-flush">
      <div v-loading="activityMoreLoading" class="activity-drawer">
        <button
          v-for="item in activityMoreRows"
          :key="`more-${item.type}-${item.id}-${item.time}`"
          type="button"
          class="activity-drawer-item"
          @click="openActivity(item)"
        >
          <div class="activity-drawer-tag">
            <el-tag
              size="small"
              effect="light"
              round
              class="activity-type-tag"
              :type="activityTagType(item)"
            >
              {{ item.typeLabel }}
            </el-tag>
            <span>{{ item.time }}</span>
          </div>
          <b>{{ item.title }}</b>
          <span v-if="item.detail" class="activity-drawer-detail">{{ item.detail }}</span>
          <span class="activity-drawer-meta">
            {{ item.operatorName || '系统' }}
            <template v-if="item.type === 'BUG' || item.type === 'PROD'">
              · 点击查看问题详情
            </template>
          </span>
        </button>
        <el-empty
          v-if="!activityMoreLoading && !activityMoreRows.length"
          description="暂无动态"
          :image-size="72"
        />
      </div>
    </el-drawer>

    <el-dialog v-model="stageVisible" :title="stageForm.id ? '编辑阶段' : '新增阶段'" width="min(560px, 94vw)" align-center>
      <p v-if="stageReference" class="form-hint stage-ref">
        {{ stageReference }}
        <el-button
          v-if="!stageForm.id && lastStage?.planEnd"
          link
          type="primary"
          @click="applySuggestedStart"
        >
          使用建议日期
        </el-button>
      </p>
      <div class="form-grid">
        <div class="field span-2">
          <label>阶段名称 <em>*</em></label>
          <el-input v-model="stageForm.stageName" placeholder="如：需求 / 开发 / 测试 / 上线" />
        </div>
        <div class="field span-2">
          <label>阶段负责人</label>
          <el-select v-model="stageForm.ownerId" filterable clearable placeholder="选择负责人">
            <el-option-group v-if="stageEditOwnerOptions.picked.length" label="项目组成员">
              <el-option
                v-for="user in stageEditOwnerOptions.picked"
                :key="user.id"
                :label="user.username ? `${user.realName}（${user.username}）` : `${user.realName}（已停用）`"
                :value="user.id"
                :disabled="user.inactive"
              />
            </el-option-group>
            <el-option-group label="其他人员">
              <el-option
                v-for="user in stageEditOwnerOptions.rest"
                :key="user.id"
                :label="user.username ? `${user.realName}（${user.username}）` : `${user.realName}（已停用）`"
                :value="user.id"
                :disabled="user.inactive"
              />
            </el-option-group>
          </el-select>
        </div>
        <div class="field span-2">
          <label>计划周期</label>
          <el-date-picker
            v-model="stageFormRange"
            type="daterange"
            value-format="YYYY-MM-DD"
            start-placeholder="计划开始"
            end-placeholder="计划结束"
            range-separator="~"
            unlink-panels
            style="width: 100%"
          />
        </div>
        <div class="field">
          <label>顺序<span class="optional">0 排最前</span></label>
          <el-input-number v-model="stageForm.seq" :min="0" />
        </div>
      </div>
      <template #footer>
        <el-button @click="stageVisible = false">取消</el-button>
        <el-button type="primary" @click="saveStage">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="riskVisible"
      :title="riskForm.id ? '编辑风险' : '登记风险'"
      width="min(680px, 94vw)"
      align-center
      :close-on-click-modal="false"
    >
      <div class="form-grid">
        <div class="field">
          <label>等级</label>
          <el-select v-model="riskForm.level">
            <el-option v-for="(item, code) in RISK_LEVEL" :key="code" :label="item.label" :value="code" />
          </el-select>
        </div>
        <div class="field">
          <label>发生概率（%）</label>
          <el-input-number v-model="riskForm.probability" :min="0" :max="100" :step="10" />
        </div>
        <div class="field span-2">
          <label>标题 <em>*</em></label>
          <el-input v-model="riskForm.title" maxlength="200" show-word-limit placeholder="如：第三方接口联调进度不可控" />
        </div>
        <div class="field">
          <label>责任人</label>
          <el-select v-model="riskForm.ownerId" filterable clearable placeholder="选择责任人">
            <el-option-group v-if="riskOwnerOptions.picked.length" label="项目组成员">
              <el-option
                v-for="user in riskOwnerOptions.picked"
                :key="user.id"
                :label="user.username ? `${user.realName}（${user.username}）` : user.realName"
                :value="String(user.id)"
              />
            </el-option-group>
            <el-option-group label="其他人员">
              <el-option
                v-for="user in riskOwnerOptions.rest"
                :key="user.id"
                :label="
                  user.username
                    ? `${user.realName}（${user.username}）`
                    : `${user.realName}（已停用）`
                "
                :value="String(user.id)"
                :disabled="user.inactive"
              />
            </el-option-group>
          </el-select>
        </div>
        <div class="field">
          <label>截止日</label>
          <el-date-picker
            v-model="riskForm.dueDate"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="选择日期"
            :default-value="toDate(riskForm.dueDate)"
          />
        </div>
        <div class="field span-2">
          <label>描述</label>
          <el-input
            v-model="riskForm.description"
            type="textarea"
            :rows="3"
            maxlength="500"
            show-word-limit
            placeholder="描述风险内容，可附上影响与应对措施"
          />
        </div>
      </div>
      <template #footer>
        <el-button @click="riskVisible = false">取消</el-button>
        <el-button type="primary" @click="saveRisk">保存</el-button>
      </template>
    </el-dialog>

    <!-- 上传文档：低频操作收进弹窗，页面上的筛选行不再被上传区占位 -->
    <el-dialog
      v-model="docUploadVisible"
      title="上传文档"
      width="min(560px, 94vw)"
      align-center
      :close-on-click-modal="false"
    >
      <div class="doc-upload-form">
        <div class="doc-upload-form-row">
          <label>归档到</label>
          <el-select
            v-model="docUploadTarget"
            class="doc-upload-target"
            @change="docUploadBizId = ''"
          >
            <el-option label="项目文档" value="PROJECT" />
            <el-option label="阶段文档" value="STAGE" />
            <el-option label="其他" value="OTHER" />
          </el-select>
          <template v-if="docUploadTarget === 'STAGE'">
            <label>所属阶段 <em>*</em></label>
            <el-select
              v-model="docUploadBizId"
              class="doc-upload-stage"
              placeholder="选择阶段"
            >
              <el-option
                v-for="item in stages"
                :key="item.id"
                :label="item.stageName"
                :value="String(item.id)"
              />
            </el-select>
          </template>
        </div>
        <p v-if="docUploadTarget === 'STAGE' && !stages.length" class="ops-hint">
          请先在「阶段」页签新增阶段
        </p>
        <div
          class="doc-drop-zone"
          :class="{ 'is-dragover': docDragActive, 'is-uploading': uploading }"
          @dragenter.prevent="onDocDragEnter"
          @dragover.prevent
          @dragleave.prevent="onDocDragLeave"
          @drop.prevent="onDocDrop"
        >
          <el-upload
            class="doc-drop is-dialog"
            drag
            action="#"
            multiple
            :show-file-list="false"
            :disabled="uploading"
            :http-request="doUpload"
          >
            <div v-loading="uploading" class="doc-drop-text">
              <b v-if="docDragActive">松开鼠标即可上传</b>
              <b v-else-if="uploading">正在上传，请稍候…</b>
              <b v-else>拖拽文件到此处，或点击选择</b>
              <span v-if="!docDragActive && !uploading">支持多选，单文件 ≤ 20MB</span>
            </div>
          </el-upload>
        </div>
      </div>
      <template #footer>
        <el-button @click="docUploadVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="suspendVisible"
      title="暂停项目"
      width="min(460px, 94vw)"
      append-to-body
    >
      <div class="suspend-form">
        <div class="field">
          <label>暂停原因 <em>*</em></label>
          <el-select v-model="suspendForm.reason" placeholder="请选择暂停原因" style="width: 100%">
            <el-option
              v-for="item in PROJECT_SUSPEND_REASON_OPTIONS"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </div>
        <div class="field">
          <label>备注<span class="optional">选填，200 字以内</span></label>
          <el-input
            v-model="suspendForm.note"
            type="textarea"
            :rows="3"
            maxlength="200"
            show-word-limit
            placeholder="补充说明，如预计恢复时间、阻塞事项"
          />
        </div>
      </div>
      <template #footer>
        <el-button @click="suspendVisible = false">取消</el-button>
        <el-button type="warning" :loading="suspendSaving" @click="submitSuspend">
          暂停项目
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="healthDetailVisible"
      title="项目健康度"
      width="min(560px, 94vw)"
      append-to-body
    >
      <div class="health-summary-row">
        <el-tag :type="dictOf(HEALTH_STATUS, detail.health).type" effect="light">
          {{ dictOf(HEALTH_STATUS, detail.health).label }}
        </el-tag>
        <span class="health-note">
          {{
            healthDetail.note ||
            (healthProblemCount ? `主要问题：${healthSummary}` : '已启用指标均正常')
          }}
        </span>
      </div>
      <div v-if="healthDimensions.length" class="health-dim-list">
        <div class="health-dim-head">
          <span>指标</span>
          <span>当前值</span>
          <span>判定</span>
        </div>
        <div
          v-for="item in sortedHealthDimensions"
          :key="item.key"
          class="health-dim"
          :class="`is-${healthLevelClass(item.level)}`"
        >
          <div class="health-dim-main">
            <span class="health-dim-label">{{ item.label }}</span>
            <span class="health-dim-hint">{{ item.hint }}</span>
          </div>
          <span class="health-dim-value" :class="`is-${healthLevelClass(item.level)}`">
            {{ item.display }}
          </span>
          <el-tag size="small" :type="healthLevelMeta(item.level).type">
            {{ healthLevelMeta(item.level).label }}
          </el-tag>
        </div>
      </div>
      <p v-else class="health-note">暂无可展示的健康度指标</p>
    </el-dialog>
  </div>
</template>

<style scoped>
/* ---------------- 列表 ---------------- */
.list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 14px;
}

/* 右侧计数 + 操作按钮：保持间距，避免文字贴到按钮上 */
.list-side {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-left: auto;
}

.seg {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 2px;
  padding: 3px;
  border: 1px solid #e3e9f4;
  border-radius: 10px;
  background: #eef2f8;
}

.seg button {
  height: 30px;
  padding: 0 14px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--pms-text-2);
  font-size: 13px;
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

.list-total {
  font-size: 12.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

/* 风险台账：筛选与状态开关分开，筛选靠左、操作靠右 */
.risk-filters {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.risk-filters :deep(.risk-search) {
  width: 220px;
}

.risk-filters :deep(.risk-select) {
  width: 120px;
}

/* 风险台账：状态开关与类型 chip 分开，开关后面带未关闭条数 */
.risk-open-filter {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 12.5px;
  color: var(--pms-text-2);
  white-space: nowrap;
  cursor: pointer;
}

.risk-open-filter b {
  font-weight: 600;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.filter-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
}

.filter-row :deep(.f-keyword) {
  flex: 1 1 240px;
  min-width: 180px;
  max-width: 360px;
}

/* 「全部 / 我负责 / 我参与」范围胶囊：固定在筛选行最前，不参与伸缩 */
.seg-scope {
  flex: none;
  white-space: nowrap;
}

.seg-scope button {
  height: 28px;
  padding: 0 12px;
  font-size: 12.5px;
}

.filter-row :deep(.f-dept) {
  flex: 0 0 170px;
}

.filter-row :deep(.f-pm) {
  flex: 0 0 180px;
}

.filter-row :deep(.f-health) {
  flex: 0 0 132px;
}

.filter-row :deep(.f-sort) {
  flex: 0 0 150px;
}

.filter-row :deep(.el-input),
.filter-row :deep(.el-select) {
  width: 100%;
}

.filter-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  white-space: nowrap;
}

.cell-main {
  font-weight: 500;
  color: var(--pms-text);
}

.relation-tag {
  margin-left: 6px;
  vertical-align: 1px;
}

/* 日期后面的时刻：弱化成次级信息，不影响日期本身的辨识 */
.cell-time {
  margin-left: 6px;
  font-size: 11.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.cell-sub {
  margin-top: 2px;
  font-size: 11.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

/* 状态 + 暂停原因：并排展示，窄列自动换行 */
.project-status-cell {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
}

/* 问题状态 + 驳回来源：与问题列表同一规则 */
.issue-state-cell {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
}

/* 问题编号：保证 BUG-ZT / PRD-ZT 完整显示，不被省略 */
.issue-no-link {
  padding: 0;
  font-size: 12.5px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

/* 暂停原因弹窗：字段纵向排列 */
.suspend-form {
  display: grid;
  gap: 14px;
}

/* 当前阶段副标题固定一行，超出省略，hover 看全文 */
.stage-summary {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 当前阶段已超期：副标题里补一句天数，用警示色，扫列表时一眼能看见 */
.stage-overdue {
  margin-left: 6px;
  font-weight: 600;
  color: var(--pms-danger);
}

/* 阶段表里的超期标记 */
.overdue-tag {
  margin-left: 8px;
}

/* 操作列：详情 + 直达下拉 */
.row-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

/* 列表整行可点进详情：光标 + 悬停时项目名转主色，补上「可进入」的反馈 */
.project-table :deep(.el-table__row) {
  cursor: pointer;
}

.project-table .cell-main {
  transition: color 0.15s ease;
}

.project-table :deep(.el-table__body tr:hover) .cell-main {
  color: var(--pms-primary-deep);
}

.row-actions-caret {
  margin-left: 2px;
  font-size: 11px;
}

.health {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12.5px;
  color: var(--pms-text-2);
}

.health i {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--pms-teal);
}

.health.is-yellow i {
  background: var(--pms-orange);
}

.health.is-red i {
  background: var(--pms-red);
}

/* 健康度徽标可点击看明细：字号对齐状态标签，右侧带「明细」提示 */
.health-btn {
  padding: 0;
  border: 0;
  background: none;
  cursor: pointer;
  font-family: inherit;
  font-size: 12.5px;
  line-height: 1;
  vertical-align: middle;
}

.health-more {
  display: inline-flex;
  align-items: center;
  gap: 1px;
  margin-left: 2px;
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.health-btn:hover {
  color: var(--pms-primary);
}

.health-btn:hover .health-more {
  color: var(--pms-primary);
}

.health-summary-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
  font-size: 12.5px;
  color: var(--pms-text-2);
}

.health-note {
  color: var(--pms-text-3);
}

.health-dim-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

/* 表头与行共用三列：指标 / 当前值 / 判定 */
.health-dim-head,
.health-dim {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 96px 76px;
  align-items: center;
  gap: 10px;
}

.health-dim-head {
  padding: 0 10px;
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.health-dim-head span:nth-child(2),
.health-dim-head span:nth-child(3) {
  text-align: right;
}

.health-dim {
  padding: 9px 10px;
  border: 1px solid var(--pms-line-soft);
  border-radius: 8px;
}

.health-dim > .el-tag {
  justify-self: end;
}

/* 异常项浅底高亮，扫一眼先看到是哪一项 */
.health-dim.is-red {
  border-color: var(--pms-danger-line);
  background: var(--pms-danger-weak);
}

.health-dim.is-yellow {
  border-color: var(--pms-warn-line);
  background: var(--pms-warn-weak);
}

.health-dim.is-na {
  border-style: dashed;
}

.health-dim-main {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}

.health-dim-label {
  font-size: 13px;
  color: var(--pms-text);
}

.health-dim-hint {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.health-dim-value {
  font-size: 13.5px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: var(--pms-text-2);
  text-align: right;
}

.health-dim-value.is-red {
  color: var(--pms-danger);
}

.health-dim-value.is-yellow {
  color: var(--pms-warn);
}

.health-dim-value.is-na {
  font-weight: 400;
  color: var(--pms-text-3);
}

.progress-cell {
  display: flex;
  align-items: center;
  gap: 8px;
}

.progress-track {
  position: relative;
  flex: 1;
  height: 6px;
  overflow: hidden;
  border-radius: 4px;
  background: var(--pms-line-soft);
}

.progress-fill {
  display: block;
  height: 100%;
  border-radius: 4px;
  background: var(--pms-primary);
}

.progress-cell b {
  flex: none;
  width: 38px;
  font-size: 12px;
  font-weight: 500;
  color: var(--pms-text-2);
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.num-cell {
  font-variant-numeric: tabular-nums;
}

.pager {
  flex-wrap: wrap;
  row-gap: 8px;
  margin-top: 14px;
  justify-content: flex-end;
}

/* ---------------- 弹窗表单 ---------------- */
/*
 * 新建项目：整体定高 + 页签内容区内部滚动。
 * 三个页签内容长短不一，定高后切换不再改变弹窗尺寸；「创建方式」固定在底部，
 * 始终与提交按钮相邻，不随页签内容滚走。
 */
.dialog-body {
  display: flex;
  flex-direction: column;
  height: min(72vh, 640px);
  min-height: 420px;
  overflow: hidden;
  padding-right: 4px;
}

.form-hint {
  margin: 0 0 14px;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--pms-text-3);
}

.stage-ref {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 2px 6px;
  padding: 8px 10px;
  border-radius: 8px;
  background: #f7f9fd;
  color: var(--pms-text-2);
}

.basic-range {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.basic-range :deep(.el-date-editor) {
  flex: 1 1 0;
  min-width: 0;
}

.basic-range-sep {
  flex: none;
  color: var(--pms-text-3);
}

/* ---------------- 周报页签 ---------------- */
.pane-spacer {
  flex: 1 1 auto;
}

/* 详情头部的「自动通知」开关 */
.notify-switch {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.notify-label {
  font-size: 12px;
  color: var(--pms-text-3);
  cursor: help;
}

.weekly-week {
  width: 150px;
}

/* 生成按钮左侧的状态提示：本周已生成时提示会覆盖 */
.weekly-target {
  font-size: 12px;
  color: var(--pms-text-3);
}

.weekly-target.is-warn {
  color: var(--el-color-warning);
}

.weekly-title {
  font-weight: 500;
  text-align: left;
}

.weekly-pager {
  margin-top: 10px;
  justify-content: flex-end;
}

/* 周报里的团队日志：整行可点击，进入完整日志详情 */
.weekly-log-table :deep(.el-table__row) {
  cursor: pointer;
}

.weekly-report {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 220px;
  /* 弹窗比正文宽时也让内容整体居中，避免大面积右侧留白 */
  max-width: 820px;
  margin: 0 auto;
}

.weekly-footer {
  display: flex;
  align-items: center;
  gap: 8px;
}

.weekly-edit-title {
  margin-bottom: 10px;
}

.weekly-report-head {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.weekly-report-head h4 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  line-height: 1.5;
  color: var(--pms-text);
}

.weekly-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.weekly-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}

.weekly-stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 12px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
}

.weekly-stat span {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.weekly-stat b {
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
}

/* 周报正文（v-html 渲染的极简 Markdown） */
.md-body {
  max-height: 52vh;
  overflow-y: auto;
  padding: 4px 2px;
  font-size: 13.5px;
  line-height: 1.95;
  color: var(--pms-text);
  word-break: break-word;
  overflow-wrap: anywhere;
}

.md-body :deep(h2),
.md-body :deep(h3),
.md-body :deep(h4) {
  margin: 18px 0 8px;
  padding-left: 10px;
  border-left: 3px solid var(--pms-primary);
  font-size: 14px;
  font-weight: 600;
  line-height: 1.6;
}

.md-body :deep(h2:first-child),
.md-body :deep(h3:first-child) {
  margin-top: 6px;
}

.md-body :deep(p) {
  margin: 8px 0;
}

.md-body :deep(ul),
.md-body :deep(ol) {
  margin: 8px 0;
  padding-left: 22px;
}

.md-body :deep(li) {
  margin: 4px 0;
}

.md-body :deep(blockquote) {
  margin: 10px 0;
  padding: 8px 14px;
  border-left: 3px solid var(--pms-primary);
  border-radius: 0 8px 8px 0;
  background: #f4f6fa;
  font-size: 12.5px;
  color: var(--pms-text-2);
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px 16px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.field > label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--pms-label);
}

/* 标签右侧的轻量说明（如所属部门的默认取数规则） */
.field-label-row {
  display: flex;
  align-items: baseline;
  gap: 6px;
}

.field-label-row .field-hint {
  font-weight: 400;
}

.field em {
  margin-left: 2px;
  font-style: normal;
  color: var(--el-color-danger);
}

.field.span-2 {
  grid-column: span 2;
}

.field :deep(.el-date-editor),
.field :deep(.el-select),
.field :deep(.el-input-number) {
  width: 100%;
  max-width: 100%;
  min-width: 0;
}

.optional,
.owner-mark {
  margin-left: 6px;
  font-size: 11.5px;
  font-weight: 400;
  color: var(--pms-text-3, #909399);
}

.owner-mark {
  color: var(--el-color-primary);
}

.member-name {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.member-disabled-tag {
  margin-left: 4px;
}

/* 立项时的人+组内角色分配：行内左对齐，下拉固定宽度避免被 .field 的 100% 规则撑满 */
/* 组内角色：与「阶段负责人」左右并排，块内一人一行 */
.member-role-list {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 6px;
  padding: 8px 10px;
  border: 1px dashed var(--el-border-color-lighter);
  border-radius: 6px;
}

/* 角色多了整行可换行：姓名在上、角色编辑掉到下一行，不会撑破半宽栏 */
.member-role-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 8px;
}

.member-role-name {
  flex: 1 1 88px;
  min-width: 0;
  overflow: hidden;
  font-size: 12.5px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 组内角色编辑：默认一个角色，需要多个时用「+」追加 */
.role-editor {
  display: flex;
  flex: 1 1 auto;
  min-width: 0;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 4px 6px;
}

.role-editor :deep(.el-select) {
  width: 112px;
  flex: none;
}

.role-extra {
  display: inline-flex;
  align-items: center;
  gap: 2px;
}

/* 去掉 Element Plus 相邻按钮的左边距，避免额外角色挤不下 */
.role-editor :deep(.el-button) {
  margin-left: 0;
}

.role-add {
  flex: none;
}

/* 组内角色与阶段负责人并排时两块等高，避免长短不一显得参差 */
.field > .member-role-list,
.field > .stage-owner-list {
  flex: 1 1 auto;
}

/* 成员概览：主要成员（项目经理/总监）与所有成员并列，主要成员在下方高亮重复出现 */
/* 成员概览：直接罗列「姓名 · 身份」标签，不再套卡片与小标题 */
.member-overview {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.member-overview :deep(.el-tag) {
  max-width: 100%;
  height: auto;
  padding: 2px 8px;
  line-height: 18px;
  white-space: normal;
}

.overview-empty {
  font-size: 12px;
  color: var(--pms-text-3);
}

.form-section {
  margin-top: 18px;
}

.form-section:first-of-type {
  margin-top: 12px;
}

.section-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}

.section-no {
  display: inline-flex;
  width: 20px;
  height: 20px;
  flex: none;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
  font-size: 12px;
  font-weight: 600;
}

.section-head h4 {
  margin: 0;
  color: var(--pms-text-1, var(--el-text-color-primary));
  font-size: 13.5px;
  font-weight: 600;
}

.section-note {
  color: var(--pms-text-3, var(--el-text-color-secondary));
  font-size: 11.5px;
}

.mode-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 12px;
}

.mode-card {
  position: relative;
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 14px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  background: var(--el-fill-color-blank);
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition: border-color 0.18s, background 0.18s, box-shadow 0.18s;
}

.mode-card:hover {
  border-color: var(--el-color-primary-light-5);
  background: var(--el-fill-color-light);
}

.mode-card.is-active {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  box-shadow: inset 0 0 0 1px var(--el-color-primary);
}

.mode-icon {
  display: inline-flex;
  width: 34px;
  height: 34px;
  flex: none;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  background: var(--el-color-primary-light-8);
  color: var(--el-color-primary);
  font-size: 18px;
}

.mode-icon.is-approval {
  background: var(--el-fill-color-light);
  color: var(--el-text-color-secondary);
}

.mode-card.is-active .mode-icon {
  background: var(--el-color-primary);
  color: #fff;
}

.mode-body {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 3px;
  padding-right: 18px;
}

.mode-body b {
  font-size: 13.5px;
  font-weight: 600;
}

.mode-body small {
  color: var(--pms-text-2, var(--el-text-color-regular));
  font-size: 11.5px;
  line-height: 1.4;
}

.mode-check {
  position: absolute;
  top: 12px;
  right: 12px;
  color: var(--el-color-primary);
  font-size: 15px;
}

/* 新建项目：三个页签（基本信息 / 成员安排 / 时间安排）——
   弹窗定高后，页签内容区自己滚动，切页签不再改变弹窗尺寸 */
.create-tabs {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  min-height: 0;
}

.create-tabs :deep(.el-tabs__header) {
  flex: none;
  margin-bottom: 16px;
}

.create-tabs :deep(.el-tabs__item) {
  font-size: 13px;
  font-weight: 500;
}

.create-tabs :deep(.el-tabs__content) {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  padding-right: 6px;
}

/* 创建方式固定在表单最底部，与页签内容用分隔线隔开 */
.create-mode {
  flex: none;
  margin-top: 12px;
  padding-top: 14px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.stage-section {
  padding: 2px 0 0;
}

.stage-section-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 16px 0 6px;
}

.stage-section-head h4 {
  margin: 0;
  color: var(--pms-text-1, var(--el-text-color-primary));
  font-size: 13.5px;
  font-weight: 600;
}

.stage-draft-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 0;
  border-bottom: 1px dashed var(--el-border-color-lighter);
}

/* 「成员安排」里的阶段负责人列表：整块虚线框，最后一行不画分隔线 */
.stage-owner-list {
  padding: 2px 10px;
  border: 1px dashed var(--el-border-color-lighter);
  border-radius: 6px;
}

.stage-owner-list .stage-draft-row:last-child {
  border-bottom: none;
}

/* 阶段负责人的补充说明（候选为空时提示先去选成员） */
.field-hint {
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--pms-text-3);
}

.stage-draft-index {
  display: inline-flex;
  width: 20px;
  height: 20px;
  flex: none;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
  font-size: 12px;
}

.stage-draft-name {
  width: 56px;
  flex: none;
  font-size: 13px;
  font-weight: 500;
}

.stage-draft-name em {
  color: var(--el-color-danger);
  font-style: normal;
}

.stage-owner {
  flex: 1 1 200px;
  min-width: 170px;
}

.stage-date {
  flex: 1 1 240px;
  max-width: 460px;
  min-width: 220px;
}

.stage-draft-sep {
  color: var(--pms-text-3, #909399);
}

.drawer-footer {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  width: 100%;
}

.footer-spacer {
  flex: 1;
}

/* ---------------- 详情页 ---------------- */
.detail-bar {
  display: flex;
  align-items: center;
  margin-bottom: 8px;
}

.detail-card {
  position: relative;
  padding: 0;
}

.detail-loading {
  min-height: 240px;
}

.detail-loading-tip {
  margin: 0;
  padding: 40px 0;
  text-align: center;
  font-size: 12.5px;
  color: var(--pms-text-3);
}

.detail {
  padding: 20px 20px 24px;
}

/* 状态标签 + 全部操作同排靠右，与项目名共用一行 */
.detail-head-ops {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
  min-width: 0;
  margin-left: auto;
}

.detail-head-ops .ops-divider {
  width: 1px;
  height: 16px;
  margin: 0 2px;
  background: var(--pms-line);
}

/* ---------------- 项目问题页签 ---------------- */
.issue-pane-ops {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}

.issue-pane-ops :deep(.el-button + .el-button) {
  margin-left: 0;
}

.issue-pane-ops :deep(.el-tooltip__trigger) {
  display: inline-flex;
}

.issue-summary {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}

.issue-kpi {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 10px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
}

.issue-kpi span {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.issue-kpi b {
  font-size: 15px;
  font-weight: 600;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.issue-kpi em {
  font-style: normal;
  font-size: 11.5px;
  color: var(--pms-text-3);
}

/* ---------------- 头部操作两行 + 右侧项目动态 ---------------- */
/* 头部操作区强制两行：状态/设置一行，业务按钮一行 */
.ops-break {
  flex-basis: 100%;
  height: 0;
}

.detail-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  align-items: start;
  gap: 14px;
}

.detail-layout.is-collapsed {
  grid-template-columns: minmax(0, 1fr) 44px;
}

.detail-card {
  min-width: 0;
  margin-bottom: 0;
}

.activity-card {
  position: sticky;
  top: 12px;
  display: flex;
  flex-direction: column;
  max-height: calc(100vh - 128px);
  margin-bottom: 0;
  padding: 14px;
}

.activity-card.is-collapsed {
  align-items: center;
  padding: 8px 4px;
}

.activity-card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--pms-line-soft);
}

.activity-card-head div {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.activity-card-head b {
  font-size: 13.5px;
  color: var(--pms-text);
}

.activity-card-head span {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.activity-toggle {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 2px;
  padding: 2px 4px 2px 6px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--pms-text-3);
  font-family: inherit;
  font-size: 11.5px;
  cursor: pointer;
  transition:
    background-color 0.15s ease,
    color 0.15s ease;
}

.activity-toggle:hover {
  background: var(--pms-bg-soft);
  color: var(--pms-text-2);
}

.activity-card-body {
  display: flex;
  flex: 1 1 auto;
  min-height: 96px;
  overflow: hidden;
}

.activity-list {
  flex: 1 1 auto;
  margin: 0;
  padding: 0;
  list-style: none;
  overflow-y: auto;
}

.activity-item {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 4px;
  border-radius: 4px;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.activity-item:hover {
  background: #f0f5ff;
}

/* 近期动态悬浮详情：用 el-tooltip 展示完整标题、操作人与时间，替掉原生 title 长条 */
.activity-tip {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: max-content;
  max-width: 320px;
}

.activity-tip-head {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--pms-text-2);
}

.activity-tip-time {
  margin-left: auto;
  font-size: 11px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.activity-tip-title {
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--pms-text);
  white-space: normal;
  word-break: break-word;
}

.activity-tip-detail {
  font-size: 11.5px;
  line-height: 1.5;
  color: var(--pms-text-3);
  white-space: normal;
  word-break: break-word;
}

.activity-type-tag {
  font-weight: 500;
}

.activity-main {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.activity-title {
  overflow: hidden;
  font-size: 12px;
  line-height: 1.5;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.activity-detail {
  overflow: hidden;
  font-size: 11px;
  line-height: 1.4;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.activity-time {
  flex: none;
  font-size: 11px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.activity-empty {
  margin: 0;
  padding: 18px 0;
  align-self: center;
  width: 100%;
  text-align: center;
  font-size: 12px;
  color: var(--pms-text-3);
}

.activity-more {
  display: inline-flex;
  align-items: center;
  align-self: flex-end;
  gap: 2px;
  margin-top: 8px;
  padding: 3px 4px 3px 8px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--pms-primary);
  font-family: inherit;
  font-size: 11.5px;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.activity-more:hover {
  background: var(--pms-bg-soft);
}

.activity-drawer {
  min-height: 160px;
}

.activity-drawer-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
  padding: 12px;
  border: 1px solid var(--pms-line-soft);
  border-radius: 9px;
  background: var(--pms-surface);
  text-align: left;
  font-family: inherit;
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease;
}

.activity-drawer-item + .activity-drawer-item {
  margin-top: 8px;
}

.activity-drawer-item:hover {
  border-color: var(--pms-brand-line);
  background: var(--pms-primary-weak);
}

.activity-drawer-tag {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.activity-drawer-tag span {
  font-size: 11.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.activity-drawer-item b {
  font-size: 13px;
  font-weight: 500;
  line-height: 1.55;
  color: var(--pms-text);
}

.activity-drawer-detail {
  font-size: 12px;
  line-height: 1.5;
  color: var(--pms-text-2);
  word-break: break-word;
}

.activity-drawer-meta {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.activity-expand {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 7px;
  width: 100%;
  padding: 10px 0;
  border: 0;
  background: transparent;
  color: var(--pms-primary);
  font-family: inherit;
  font-size: 12px;
  cursor: pointer;
}

.activity-expand-label {
  writing-mode: vertical-rl;
  letter-spacing: 0.16em;
}

.activity-expand em {
  font-style: normal;
  font-size: 11px;
  line-height: 1;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

@media (max-width: 1280px) {
  .detail-layout,
  .detail-layout.is-collapsed {
    grid-template-columns: minmax(0, 1fr);
  }

  .activity-card {
    position: static;
    max-height: none;
  }

  .activity-card.is-collapsed {
    align-items: stretch;
    padding: 10px 14px;
  }

  .activity-card.is-collapsed .activity-expand {
    flex-direction: row;
  }

  .activity-card.is-collapsed .activity-expand-label {
    writing-mode: horizontal-tb;
    letter-spacing: normal;
  }
}

/* ---------------- 风险预警 ---------------- */
/* 只读建议区：底色与风险台账区分开，避免被当成已登记的风险 */
.alert-panel {
  margin: 2px 0 14px;
  padding: 12px 14px;
  border: 1px solid #ffe0b8;
  border-radius: var(--pms-radius-sm);
  background: #fffaf1;
}

.alert-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 8px;
}

.alert-head h4 {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 0;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--pms-text);
}

.alert-head h4 i {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 9px;
  background: #ffe8c8;
  color: #b96a00;
  font-size: 11px;
  font-style: normal;
  font-weight: 600;
}

.alert-stats {
  display: flex;
  align-items: center;
  gap: 6px;
}

.alert-stat {
  padding: 0 6px;
  border-radius: 8px;
  font-size: 11px;
  line-height: 18px;
  white-space: nowrap;
  background: #f4f5f7;
  color: var(--pms-text-3);
}

.alert-stat.is-danger {
  background: #fef0f0;
  color: #d93026;
}

.alert-stat.is-warning {
  background: #fff4e5;
  color: #b96a00;
}

.alert-stat.is-info {
  background: #eef2f8;
  color: #4a6382;
}

.alert-tip {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.alert-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 7px 0;
  border-top: 1px dashed #f0e0c8;
}

.alert-item:first-of-type {
  border-top: 0;
}

.alert-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.alert-title {
  font-size: 13px;
  font-weight: 500;
  color: var(--pms-text);
}

.alert-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 12px;
  color: var(--pms-text-3);
}

.alert-source {
  color: var(--pms-text-2);
}

.alert-ops {
  flex: none;
  display: flex;
  align-items: center;
  gap: 4px;
}

/* 折叠入口：贴右侧，避免额外占一行高度 */
.alert-more {
  display: flex;
  justify-content: flex-end;
  margin-top: 2px;
  padding-top: 4px;
  border-top: 1px dashed #f0e0c8;
}

.detail-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

/* 标题行：项目名 + 状态 / 待补审批 / 暂停原因等只读信息标签 */
.detail-title-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.detail-head h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}

.detail-meta {
  margin: 5px 0 0;
  font-size: 12px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.approval-summary-link {
  border-bottom: 1px dashed var(--pms-line);
  color: var(--pms-primary-deep);
  cursor: help;
}

.approval-history {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.approval-history-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--pms-text-3);
}

.approval-history-row {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.approval-history-main {
  flex: 1;
  min-width: 0;
}

.approval-history-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 12.5px;
  color: var(--pms-text-2);
}

.approval-history-head span {
  flex: none;
  font-size: 11.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.approval-history-reason {
  margin: 4px 0 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--pms-text-3);
  white-space: pre-wrap;
  word-break: break-word;
}

/* 立项时填写的简要说明，标题下方一行灰字 */
.detail-summary {
  margin: 6px 0 0;
  max-width: 720px;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--pms-text-2);
}

/* 关联信息统一区域：客户 / 需求 / 产品同一标签样式，最多 3 条 + N */
.detail-relations {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 8px;
  font-size: 12px;
}

.detail-relation-row {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  min-width: 0;
}

.detail-relations .relation-label {
  flex: 0 0 56px;
  line-height: 22px;
  color: var(--pms-text-3);
  white-space: nowrap;
}

.detail-relations .relation-tags {
  display: flex;
  flex: 1 1 auto;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
}

.detail-relations :deep(.relation-tag) {
  max-width: 480px;
}

.detail-relations :deep(.relation-tag .el-tag__content) {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

@media (max-width: 768px) {
  .detail-relations :deep(.relation-tag) {
    max-width: 220px;
  }
}

.metrics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
  margin: 16px 0 14px;
}

.metric {
  --metric-tone: var(--pms-text-3);
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  padding: 10px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
}

.metric.is-progress {
  --metric-tone: var(--pms-primary);
  background: #f7faff;
}

.metric.is-hours {
  --metric-tone: var(--pms-teal);
  background: #f6fcfa;
}

/* 工时卡把预计与实际并排放在一行，分别加标签与颜色区分 */
.hours-pair {
  display: flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: 10px;
  min-width: 0;
}

.hours-line {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
  white-space: nowrap;
}

.hours-tag {
  flex: none;
  font-style: normal;
  font-size: 11px;
  font-weight: 500;
  line-height: 1;
}

.hours-line.is-plan .hours-tag {
  color: var(--pms-text-3);
}

.hours-line.is-actual .hours-tag {
  color: var(--pms-teal);
}

.hours-line b {
  font-size: 12.5px;
  line-height: 1.2;
}

.hours-line.is-actual b {
  color: var(--pms-teal);
}

.metric.is-plan {
  --metric-tone: var(--pms-purple);
  background: #faf8ff;
}

.metric.is-amount {
  --metric-tone: var(--pms-warn);
  background: #fffcf6;
}

.metric.is-health-green {
  --metric-tone: var(--pms-teal);
  background: #f6fcfa;
}

.metric.is-health-yellow {
  --metric-tone: var(--pms-warn);
  background: #fffcf4;
}

.metric.is-health-red {
  --metric-tone: var(--pms-danger);
  background: #fff8f8;
}

.metric.is-health-green b {
  color: var(--pms-ok);
}

.metric.is-health-yellow b {
  color: var(--pms-warn);
}

.metric.is-health-red b {
  color: var(--pms-danger);
}

.metric span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.metric span::before {
  width: 6px;
  height: 6px;
  flex: none;
  border-radius: 50%;
  background: var(--metric-tone);
  content: '';
}

.metric b {
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

/* 健康度卡片可点击打开明细：整卡热区 + 键盘可访问 */
.metric-clickable {
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    box-shadow 0.15s ease;
}

.metric-clickable > span {
  width: 100%;
}

.metric-clickable:hover,
.metric-clickable:focus-visible {
  border-color: var(--pms-primary);
  box-shadow: 0 0 0 2px rgba(53, 109, 243, 0.12);
  outline: none;
}

.health-card-more {
  margin-left: auto;
  font-style: normal;
  font-size: 11px;
}

.metric-clickable:hover .health-card-more,
.metric-clickable:focus-visible .health-card-more {
  color: var(--pms-primary);
}

.terminate-alert {
  margin-top: 12px;
}

.pane-ops {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}

.ops-select {
  width: 200px;
}

.ops-user {
  width: 150px;
}

/* 页签工具栏里的搜索框：与下拉同宽，统一用类名控制，不再写行内 style */
.ops-search {
  width: 200px;
}

/* 项目成员页签：三个维护入口压成一行，空间留给成员列表 */
.member-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
}

/* 每组「标签 + 选择器」自成一体，靠左侧留白与分隔线区分，避免张冠李戴 */
.member-field {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.member-field + .member-field {
  margin-left: 12px;
  padding-left: 20px;
  border-left: 1px solid var(--pms-line-soft, #e6ebf2);
}

.member-label {
  flex: none;
  font-size: 12.5px;
  color: var(--pms-text-3);
}

.member-label.is-warn {
  color: var(--el-color-warning);
}

.member-pm {
  font-weight: 600;
  color: var(--pms-text);
}

.member-toolbar .pm-picker,
.member-toolbar .director-picker,
.member-toolbar .member-picker {
  flex: 0 1 150px;
  min-width: 120px;
  max-width: 190px;
}

.member-count {
  flex: none;
  font-size: 12px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.ops-select.narrow {
  width: 132px;
}

.ops-hint {
  font-size: 12px;
  color: var(--pms-text-3);
}

/* ---------------- 计划：分节标题 ---------------- */
.plan-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding-bottom: 8px;
  margin-bottom: 10px;
  border-bottom: 1px solid var(--pms-line-soft);
}

.plan-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}

.plan-title h4 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
}

.count-chip {
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 9px;
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
  font-size: 11px;
  line-height: 18px;
  text-align: center;
  font-variant-numeric: tabular-nums;
}

.plan-tip {
  font-size: 12px;
  color: var(--pms-text-3);
}

.plan-ops {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.plan-table :deep(td.el-table__cell) {
  padding: 6px 0;
}

/* 成员角色单元格：角色控件 + 总监/当前标记并排 */
.role-cell {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: nowrap;
  white-space: nowrap;
}

.date-span {
  margin-left: 6px;
  font-size: 11.5px;
  font-weight: 400;
  color: var(--pms-text-3);
}

.actual-start-cell {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px;
}

.actual-start-date {
  font-variant-numeric: tabular-nums;
}

.actual-late-hint {
  font-size: 11px;
  color: #d97706;
}

.row-more {
  margin-left: 2px;
  vertical-align: middle;
}

.block-tip {
  font-size: 12px;
  color: var(--pms-text-3);
}

.log-scope-tip {
  color: var(--pms-warn, #b96a00);
}

/* ---------------- 计划：阶段按行平铺 ---------------- */
/* 第一列：名称，垂直居中 */
.plan-table :deep(td.el-table__cell:first-child .cell) {
  display: flex;
  align-items: center;
  min-width: 0;
}

/* 操作列：等距排列，去掉 el-button 默认 margin 造成的前后不齐 */
.plan-table :deep(.ops-cell) {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: nowrap;
  white-space: nowrap;
}

.plan-table :deep(.ops-cell .el-button) {
  margin-left: 0;
  padding: 0;
}


/* ---------------- 文档 ---------------- */
.doc-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 10px;
}

/* 归属 / 状态筛选：药丸胶囊，刻意区别于上方 el-tabs 的导航样式 */
.chip-tabs {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 28px;
  padding: 0 10px;
  border: 1px solid transparent;
  border-radius: 999px;
  background: transparent;
  color: var(--pms-text-2);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    color 0.16s ease;
}

.chip:hover {
  background: #f3f6fb;
  color: var(--pms-text);
}

.chip.is-active {
  border-color: #d5e3ff;
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.chip-dot {
  flex: none;
  display: block;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #b9c4d6;
}

/* 文档归属：项目 / 阶段 / 其他 */
.chip.is-PROJECT .chip-dot {
  background: var(--pms-primary);
}

.chip.is-STAGE .chip-dot {
  background: var(--pms-ok);
}

.chip.is-OTHER .chip-dot {
  background: var(--pms-warn);
}

/* 风险与问题：风险 / 问题 / 已关闭（已关闭沿用默认灰点） */
.chip.is-RISK .chip-dot {
  background: var(--pms-danger);
}

.chip.is-ISSUE .chip-dot {
  background: var(--pms-warn);
}

.chip em {
  font-style: normal;
  font-size: 11px;
  font-weight: 500;
  line-height: 16px;
  padding: 0 5px;
  border-radius: 999px;
  background: #eef2f8;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.chip.is-active em {
  background: #fff;
  color: var(--pms-primary-deep);
}

.doc-toolbar-side {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-left: auto;
}

.doc-toolbar-side :deep(.doc-search) {
  width: 200px;
}

.doc-toolbar-side :deep(.doc-kind-filter) {
  width: 130px;
}

/* 上传弹窗：归档目标一行 + 拖拽区 */
.doc-upload-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.doc-upload-form-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 10px;
}

.doc-upload-form-row > label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--pms-label);
  white-space: nowrap;
}

.doc-upload-form-row em {
  margin-left: 2px;
  font-style: normal;
  color: var(--el-color-danger);
}

.doc-upload-form-row :deep(.doc-upload-target) {
  width: 132px;
}

.doc-upload-form-row :deep(.doc-upload-stage) {
  width: 160px;
}

.doc-drop {
  display: flex;
  flex: 1 1 240px;
  min-width: 0;
}

/* 弹窗是纵向布局：按内容高度显示，避免拖拽区外留下可点击空白 */
.doc-drop.is-dialog {
  flex: 0 0 auto;
}

.doc-drop :deep(.el-upload) {
  display: flex;
  width: 100%;
}

.doc-drop :deep(.el-upload-dragger) {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: auto;
  min-height: 34px;
  padding: 0 12px;
  border-radius: 8px;
  background: #fff;
}

/* 弹窗里空间充足，拖拽区给足高度，方便一次拖好几个文件 */
.doc-drop.is-dialog :deep(.el-upload-dragger) {
  min-height: 132px;
  flex-direction: column;
  gap: 6px;
}

.doc-drop-text {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 0 8px;
}

.doc-drop-text b {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--pms-text-2);
}

.doc-drop-text span {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

/* 文档拖拽区：与问题附件保持同一套拖入 / 上传中反馈 */
.doc-drop-zone {
  position: relative;
  border-radius: 8px;
}

.doc-drop-zone :deep(.el-upload-dragger) {
  transition:
    border-color 0.18s ease,
    background 0.18s ease,
    box-shadow 0.18s ease,
    transform 0.18s ease;
}

.doc-drop-zone:not(.is-uploading):hover :deep(.el-upload-dragger) {
  border-color: var(--pms-primary, #2f6bff);
  background: #f2f6ff;
}

.doc-drop-zone.is-dragover :deep(.el-upload-dragger),
.doc-drop-zone .doc-drop :deep(.el-upload-dragger.is-dragover) {
  border-style: solid;
  border-color: var(--pms-primary, #2f6bff);
  background: #edf3ff;
  box-shadow: 0 0 0 3px rgba(53, 109, 243, 0.12);
  transform: translateY(-1px);
}

.doc-drop-zone.is-dragover .doc-drop-text b {
  color: var(--pms-primary-deep, #285edb);
  animation: doc-drop-bounce 0.7s ease-in-out infinite alternate;
}

@keyframes doc-drop-bounce {
  from {
    transform: translateY(0);
  }
  to {
    transform: translateY(-3px);
  }
}

.doc-drop-zone.is-uploading :deep(.el-upload-dragger) {
  border-color: var(--pms-primary, #2f6bff);
  background: #f5f8ff;
  cursor: progress;
}

.doc-drop-zone.is-uploading::after {
  content: '';
  position: absolute;
  left: 8px;
  right: 8px;
  bottom: 4px;
  height: 2px;
  border-radius: 999px;
  background: linear-gradient(
    90deg,
    transparent 0%,
    var(--pms-primary, #2f6bff) 45%,
    transparent 100%
  );
  background-size: 50% 100%;
  background-repeat: no-repeat;
  animation: doc-drop-progress 1.1s linear infinite;
  pointer-events: none;
}

@keyframes doc-drop-progress {
  from {
    background-position: -60% 0;
  }
  to {
    background-position: 160% 0;
  }
}

.perm-hint {
  margin: 0 0 10px;
  font-size: 12px;
  color: var(--pms-text-3);
}

.doc-cell {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

/* 文件格式块：按类型着色，扫列表时不必读后缀 */
.doc-ext {
  flex: none;
  width: 34px;
  height: 34px;
  display: grid;
  place-items: center;
  border-radius: 8px;
  background: #eef2f8;
  color: var(--pms-text-2);
  font-size: 9.5px;
  font-weight: 700;
  letter-spacing: 0.02em;
}

/* 图片缩略图：和格式块同尺寸，列表里一眼能认出是哪张图 */
.doc-thumb {
  flex: none;
  width: 34px;
  height: 34px;
  overflow: hidden;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #f7f9fd;
}

.doc-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.doc-ext.is-pdf {
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
}

.doc-ext.is-word {
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.doc-ext.is-excel {
  background: var(--pms-ok-weak);
  color: var(--pms-ok);
}

.doc-ext.is-ppt {
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.doc-ext.is-image {
  background: #f1edff;
  color: #6c4bd8;
}

.doc-ext.is-archive {
  background: #f3f5f9;
  color: #6b7789;
}

.doc-meta {
  min-width: 0;
}

.doc-meta .cell-main {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.doc-scope {
  margin-left: 6px;
  font-size: 12px;
  color: var(--pms-text-3);
}

/* 文档归属里的关联问题编号：保持链接蓝，提示可点击（普通归属文本仍用弱化灰） */
.el-button.doc-scope {
  color: var(--pms-primary);
}

.el-button.doc-scope:hover {
  color: var(--pms-primary-deep);
  text-decoration: none;
}

@media (max-width: 900px) {
  .metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 768px) {
  .filter-row > * {
    flex: 1 1 100%;
    min-width: 0;
  }

  .filter-row :deep(.f-keyword) {
    max-width: none;
  }

  .filter-actions {
    width: 100%;
    margin-left: 0;
    justify-content: flex-end;
  }

  .form-grid,
  .mode-grid {
    grid-template-columns: 1fr;
  }

  .section-note {
    display: none;
  }

  .field.span-2 {
    grid-column: auto;
  }

  .stage-draft-row {
    flex-wrap: wrap;
  }

  .stage-owner,
  .stage-date {
    flex: 1 1 100%;
  }

  .stage-draft-sep {
    display: none;
  }

  .detail {
    padding: 16px 14px 20px;
  }

  .detail-head {
    align-items: flex-start;
  }

  .detail-head-ops {
    justify-content: flex-start;
    margin-left: 0;
    gap: 6px;
  }

  .alert-item {
    flex-wrap: wrap;
  }

  .alert-ops {
    width: 100%;
    justify-content: flex-end;
  }

  .ops-select,
  .ops-select.narrow {
    flex: 1 1 100%;
    width: 100%;
    max-width: none;
  }

  /* 窄屏：三个入口各占一行，选择器吃掉剩余宽度 */
  .member-field {
    flex: 1 1 100%;
  }

  .member-field + .member-field {
    margin-left: 0;
    padding-left: 0;
    border-left: none;
  }

  .member-toolbar .pm-picker,
  .member-toolbar .director-picker,
  .member-toolbar .member-picker {
    flex: 1 1 auto;
    min-width: 0;
    max-width: none;
  }

  .weekly-week {
    width: 100%;
  }

  .weekly-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .plan-head {
    flex-direction: column;
    align-items: flex-start;
  }

  .plan-ops {
    margin-left: 0;
  }

  .list-side {
    width: 100%;
    margin-left: 0;
    justify-content: space-between;
  }

  .doc-toolbar-side {
    width: 100%;
    margin-left: 0;
    flex-wrap: wrap;
  }

  .doc-toolbar-side :deep(.doc-search) {
    flex: 1 1 auto;
    width: auto;
  }

  .doc-upload-form-row :deep(.doc-upload-target),
  .doc-upload-form-row :deep(.doc-upload-stage) {
    flex: 1 1 120px;
    width: auto;
  }

  .pager {
    justify-content: center;
  }
}

</style>
