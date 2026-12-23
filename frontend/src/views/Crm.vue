<script setup lang="ts">
defineOptions({ name: 'CrmPage' })
import { computed, nextTick, onMounted, onUnmounted, ref, watch, type Component } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Building2,
  ChevronDown,
  CircleDollarSign,
  Handshake,
  Plus,
  RefreshCw,
  Search,
  TrendingUp
} from 'lucide-vue-next'
import {
  addOppFollow,
  changeCustomerStatus,
  changeOppStatus,
  convertOpp,
  convertRequirementToProject,
  createContact,
  createCustomer,
  createOpportunity,
  createRequirement,
  crmOptions,
  crmStaff,
  crmSummary,
  customerContacts,
  customerDetail,
  deleteContact,
  deleteCustomer,
  deleteOppFollow,
  deleteOpportunity,
  deleteRequirement,
  deleteRequirementFile,
  dictItems,
  downloadRequirementFile,
  listCustomers,
  listOpportunities,
  listProducts,
  listRequirements,
  oppFollows,
  opportunityDetail,
  pushOppStage,
  requirementDetail,
  requirementFiles,
  requirementProjectSummary,
  updateContact,
  updateCustomer,
  updateOpportunity,
  updateRequirement,
  uploadRequirementFile
} from '@/api'
import { useUserStore } from '@/stores/user'
import { HEALTH_STATUS, PROJECT_STATUS, dictOf } from '@/utils/dict'
import { useKeepAliveRefresh } from '@/utils/keepAlive'

type TabKey = 'requirements' | 'opportunities' | 'customers'
type TagType = 'primary' | 'success' | 'info' | 'warning' | 'danger'

interface KpiItem {
  key: string
  label: string
  icon: Component
  tone?: string
  value: string
  title: string
}

const store = useUserStore()
const route = useRoute()
const router = useRouter()
/** 商机入口暂时整体隐藏（后端能力保留，后续可打开）。 */
const SHOW_OPPORTUNITY = false
/** 默认落在「原始需求」：需求一定要录，商机只是评估后的结果。 */
const tab = ref<TabKey>('requirements')
const canViewCustomer = computed(() => store.has('crm:customer:view'))
const canCustomer = computed(() => store.has('crm:customer:manage'))
const canOpp = computed(() => store.has('crm:opp:manage'))
/** 转项目单独授权：PMO 可转项目但不必拥有商机编辑/删除权限。 */
const canConvertOpp = computed(() => store.has('crm:opp:convert') || store.has('crm:opp:manage'))
/** 原始需求与商机共用一套权限点。 */
const canReq = canOpp
/** 原始需求全员可查看；编辑/删除/转商机等写操作看后端下发的 canManage。 */
const canManageReqRow = (row: any) => canReq.value && Boolean(row?.canManage)

const customerLoading = ref(false)
const oppLoading = ref(false)
const summaryLoading = ref(false)

/** 窄屏把行内操作收进下拉，避免按钮堆叠导致行高失控。 */
const isNarrow = ref(false)
const syncWidth = () => {
  isNarrow.value = window.innerWidth <= 768
}

/* ------------------------------ 基础数据 ------------------------------ */
const dicts = ref<Record<string, any[]>>({})
const staff = ref<any[]>([])
const summary = ref<any>({ customers: {}, opportunities: {} })
const customerOptions = ref<any[]>([])

/* 产品档案：客户「关注产品」多选的数据源；无产品查看权限时不请求、也不显示该字段 */
const productOptions = ref<any[]>([])
const canViewProducts = computed(() => store.has('crm:product:view'))
const loadProductOptions = async () => {
  if (!canViewProducts.value) {
    productOptions.value = []
    return
  }
  try {
    const data = await listProducts({ pageNum: 1, pageSize: 200 })
    productOptions.value = data.list || []
  } catch {
    productOptions.value = []
  }
}

const customerStatusFallback = [
  { value: 'POTENTIAL', label: '潜在客户' },
  { value: 'COOPERATING', label: '合作中' },
  { value: 'LOST', label: '已流失' },
  { value: 'BLACKLIST', label: '黑名单' }
]
const customerLevelFallback = [
  { value: 'A', label: '重要' },
  { value: 'B', label: '一般' },
  { value: 'C', label: '次要' }
]
const oppStageFallback = [
  { value: 'LEAD', label: '线索' },
  { value: 'CONTACT', label: '沟通' },
  { value: 'PROPOSAL', label: '方案' },
  { value: 'QUOTE', label: '报价' },
  { value: 'WON', label: '赢单' },
  { value: 'LOST', label: '输单' }
]
const oppStatusFallback = [
  { value: 'OPEN', label: '进行中' },
  { value: 'WON', label: '赢单' },
  { value: 'LOST', label: '输单' },
  { value: 'CLOSED', label: '已关闭' }
]
const reqPriorityFallback = [
  { value: 'HIGH', label: '高' },
  { value: 'MIDDLE', label: '中' },
  { value: 'LOW', label: '低' }
]
const reqStatusFallback = [
  { value: 'OPEN', label: '待评估' },
  { value: 'EVALUATING', label: '评估中' },
  { value: 'PROJECT', label: '已转项目' },
  { value: 'CLOSED', label: '已关闭' },
  { value: 'VOID', label: '作废' }
]
const followTypeOptions = [
  { value: 'PHONE', label: '电话' },
  { value: 'VISIT', label: '拜访' },
  { value: 'WECHAT', label: '微信' },
  { value: 'EMAIL', label: '邮件' },
  { value: 'MEETING', label: '会议' },
  { value: 'OTHER', label: '其他' }
]

const dictOptions = (code: string, fallback: any[]) =>
  dicts.value[code] && dicts.value[code].length ? dicts.value[code] : fallback
const dictLabel = (code: string, value: any, fallback: any[]) => {
  if (value === undefined || value === null || value === '') return '—'
  const hit = dictOptions(code, fallback).find((item: any) => item.value === value)
  return hit ? hit.label : String(value)
}
const customerStatusLabel = (value: any) =>
  dictLabel('dict_customer_status', value, customerStatusFallback)
const customerLevelLabel = (value: any) =>
  dictLabel('dict_customer_level', value, customerLevelFallback)
const oppStageLabel = (value: any) => dictLabel('dict_opp_stage', value, oppStageFallback)
const oppStatusLabel = (value: any) => dictLabel('dict_opp_status', value, oppStatusFallback)
const reqPriorityLabel = (value: any) => dictLabel('dict_req_priority', value, reqPriorityFallback)
const reqStatusLabel = (value: any) => dictLabel('dict_req_status', value, reqStatusFallback)
const priorityTagType = (priority: string): TagType =>
  priority === 'HIGH' ? 'danger' : priority === 'LOW' ? 'info' : 'warning'
const reqStatusTagType = (status: string): TagType =>
  status === 'PROJECT'
    ? 'success'
    : status === 'CLOSED' || status === 'VOID'
      ? 'info'
      : status === 'EVALUATING'
        ? 'primary'
        : 'warning'
const followTypeLabel = (value: any) =>
  followTypeOptions.find((item) => item.value === value)?.label || value || '—'

const statusTagType = (status: string): TagType =>
  status === 'COOPERATING' || status === 'WON'
    ? 'success'
    : status === 'LOST' || status === 'BLACKLIST'
      ? 'danger'
      : status === 'CLOSED'
        ? 'info'
        : 'warning'
const stageTagType = (stage: string): TagType =>
  stage === 'WON' ? 'success' : stage === 'LOST' ? 'danger' : stage === 'LEAD' ? 'info' : 'warning'
const levelTagType = (level: string): TagType =>
  level === 'A' ? 'primary' : level === 'B' ? 'success' : 'info'

const toNumber = (value: any, fallback = 0) => {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}
/** 雪花 ID 超出 JS 安全整数（后端以字符串返回），只能用字符串透传，`Number()` 会改写末位。 */
const idText = (value: any) => (value === null || value === undefined ? '' : String(value))
/** 提交给后端的 ID 字段：空值用 `'0'` 表示「未指定」，避免空串触发类型校验失败。 */
const idOrZero = (value: any) => {
  const text = idText(value).trim()
  return text === '' || text === '0' ? '0' : text
}
const money = (value: any) =>
  typeof value === 'number'
    ? value.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : String(value ?? '—')
const fullAmount = (value: any) => `¥${money(Number(value || 0))}`
/** 概览卡片金额过大时不展示完整数字，详细信息放到 title 里。 */
const amountText = (value: any) => {
  const num = Number(value || 0)
  if (!num) return '¥0'
  if (num >= 100000000) return `¥${(num / 100000000).toFixed(2)} 亿`
  if (num >= 10000) return `¥${(num / 10000).toFixed(1)} 万`
  return `¥${num.toFixed(0)}`
}
const timeText = (value: any) => String(value || '').replace('T', ' ').slice(0, 16)
const userName = (id: any) => {
  const key = idText(id)
  if (!key || key === '0') return '—'
  const hit = staff.value.find((item) => String(item.id) === key)
  // 用户已停用、删除或不在数据范围时不回退雪花 ID，展示可读占位
  return hit ? hit.realName || hit.username || '未知用户' : '未知用户'
}

const kpis = computed<KpiItem[]>(() => {
  if (!canViewCustomer.value) return []
  const customers = summary.value.customers || {}
  const opps = summary.value.opportunities || {}
  const items: KpiItem[] = [
    {
      key: 'total',
      label: '客户总数',
      icon: Building2,
      value: String(customers.total ?? 0),
      title: `潜在 ${customers.potential ?? 0} · 合作中 ${customers.cooperating ?? 0}`
    },
    {
      key: 'cooperating',
      label: '合作中客户',
      icon: Handshake,
      tone: 'primary',
      value: String(customers.cooperating ?? 0),
      title: `已流失 ${customers.lost ?? 0} · 黑名单 ${customers.blacklist ?? 0}`
    }
  ]
  if (!SHOW_OPPORTUNITY) return items
  return [
    ...items,
    {
      key: 'pipeline',
      label: '进行中商机金额',
      icon: TrendingUp,
      tone: 'warning',
      value: amountText(opps.pipelineAmount),
      title: `${opps.open ?? 0} 个进行中商机 · ${fullAmount(opps.pipelineAmount)}`
    },
    {
      key: 'won',
      label: '赢单金额',
      icon: CircleDollarSign,
      tone: 'success',
      value: amountText(opps.wonAmount),
      title: `${opps.won ?? 0} 个赢单商机 · ${fullAmount(opps.wonAmount)}`
    }
  ]
})

/** 脱敏字段不回写（用户无字段权限时保留原值）。 */
const stripMasked = (payload: Record<string, any>) => {
  const result: Record<string, any> = {}
  Object.entries(payload).forEach(([key, value]) => {
    if (typeof value === 'string' && value.includes('****')) return
    result[key] = value
  })
  return result
}

const confirmAction = async (message: string, title = '提示') => {
  try {
    await ElMessageBox.confirm(message, title, {
      type: 'warning',
      confirmButtonText: '确定',
      cancelButtonText: '取消'
    })
    return true
  } catch {
    return false
  }
}

/** 输单原因可留空，返回 null 表示用户取消。 */
const askLostReason = async () => {
  try {
    const result = await ElMessageBox.prompt('请输入输单原因（可留空）', '标记输单', {
      inputPlaceholder: '例如：价格原因 / 竞争对手',
      confirmButtonText: '确定',
      cancelButtonText: '取消'
    })
    return String(result.value ?? '')
  } catch {
    return null
  }
}

const loadDicts = async () => {
  const codes = [
    'dict_customer_level',
    'dict_customer_status',
    'dict_opp_stage',
    'dict_opp_status',
    'dict_req_priority',
    'dict_req_status'
  ]
  const rows = await Promise.all(codes.map((code) => dictItems(code).catch(() => [])))
  const map: Record<string, any[]> = {}
  codes.forEach((code, index) => {
    map[code] = (rows[index] || []) as any[]
  })
  dicts.value = map
}

const loadStaff = async () => {
  if (!canViewCustomer.value) {
    staff.value = []
    return
  }
  staff.value = await crmStaff().catch(() => [])
}

/** 赢单阶段由后台参数 `crm.opp.winStage` 决定，转项目后按该阶段自动标记。 */
const winStage = ref('WON')
/** 转项目不再强制提前改到赢单：未输单且未转化的商机可直接转，后端转化时自动标记赢单。 */
const canConvert = (row: any) =>
  Boolean(row) && !row.convertedProjectId && row.stage !== 'LOST' && row.status !== 'LOST'

const loadOptions = async () => {
  if (!canViewCustomer.value) return
  try {
    const data = await crmOptions()
    winStage.value = data.winStage || 'WON'
  } catch {
    winStage.value = 'WON'
  }
}

const loadSummary = async () => {
  if (!canViewCustomer.value) return
  summaryLoading.value = true
  try {
    summary.value = await crmSummary()
  } catch {
    summary.value = { customers: {}, opportunities: {} }
  } finally {
    summaryLoading.value = false
  }
}

const loadCustomerOptions = async () => {
  if (!canViewCustomer.value) {
    customerOptions.value = []
    return
  }
  try {
    const data = await listCustomers({ pageNum: 1, pageSize: 200 })
    customerOptions.value = data.list || []
  } catch {
    customerOptions.value = []
  }
}

/** 虚拟化下拉选项：客户可达 200+，避免一次性渲染全部 DOM。 */
const customerSelectOptions = computed(() =>
  customerOptions.value.map((item: any) => ({
    value: idText(item.id),
    label: item.customerName
  }))
)

/* ------------------------------ 客户 ------------------------------ */
const customers = ref<any[]>([])
const customerTableRef = ref<any>()
const oppTableRef = ref<any>()
const reqTableRef = ref<any>()
const customerTotal = ref(0)
const customerPage = ref({ pageNum: 1, pageSize: 10 })
const customerFilter = ref({ keyword: '', status: '', level: '' })

const loadCustomers = async () => {
  if (!canViewCustomer.value) {
    customers.value = []
    customerTotal.value = 0
    return
  }
  customerLoading.value = true
  try {
    const params: Record<string, any> = { ...customerPage.value }
    if (customerFilter.value.keyword) params.keyword = customerFilter.value.keyword
    if (customerFilter.value.status) params.status = customerFilter.value.status
    if (customerFilter.value.level) params.level = customerFilter.value.level
    const data = await listCustomers(params)
    customers.value = data.list || []
    customerTotal.value = data.total || 0
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    customerLoading.value = false
  }
}

const searchCustomers = () => {
  customerPage.value.pageNum = 1
  loadCustomers()
}

const resetCustomerFilter = () => {
  customerFilter.value = { keyword: '', status: '', level: '' }
  searchCustomers()
}

/** 每页条数变化：回到第一页。 */
const onCustomerSizeChange = () => {
  customerPage.value.pageNum = 1
  loadCustomers()
}

const customerDialog = ref(false)
const customerEditingId = ref('')
const customerForm = ref<any>({})

const emptyCustomer = () => ({
  customerName: '',
  customerLevel: 'B',
  industry: '',
  ownerUserId: idText(store.profile?.id),
  ownerName: store.profile?.realName || '',
  ownerDeptId: idText(store.profile?.deptId),
  contactName: '',
  contactMobile: '',
  contactEmail: '',
  province: '',
  city: '',
  address: '',
  status: 'POTENTIAL',
  remark: '',
  productIds: [] as string[]
})

const openCustomer = async (row?: any) => {
  customerEditingId.value = row ? String(row.id) : ''
  if (row) {
    const detail = await customerDetail(String(row.id))
    // 详情返回的是产品对象数组，表单里只维护 id 列表
    const products = (detail.products || []) as any[]
    customerForm.value = {
      ...emptyCustomer(),
      ...detail,
      productIds: products.map((item) => String(item.id))
    }
  } else {
    customerForm.value = emptyCustomer()
  }
  customerDialog.value = true
}

const saveCustomer = async () => {
  if (!customerForm.value.customerName?.trim()) {
    ElMessage.warning('请填写客户名称')
    return
  }
  if (!customerForm.value.contactName?.trim()) {
    ElMessage.warning('请填写联系人')
    return
  }
  const payload = stripMasked({
    customerName: customerForm.value.customerName.trim(),
    customerLevel: customerForm.value.customerLevel,
    industry: customerForm.value.industry,
    // 负责人不再手选：新增由后端取当前登录账号，编辑不传则保持原负责人
    contactName: customerForm.value.contactName.trim(),
    contactMobile: customerForm.value.contactMobile,
    contactEmail: customerForm.value.contactEmail,
    province: customerForm.value.province,
    city: customerForm.value.city,
    address: customerForm.value.address,
    status: customerForm.value.status,
    remark: customerForm.value.remark,
    // 无产品查看权限时不带该字段，避免把已有产品关联误清空
    ...(canViewProducts.value
      ? { productIds: (customerForm.value.productIds || []).map(String) }
      : {})
  })
  if (customerEditingId.value) {
    await updateCustomer(customerEditingId.value, payload)
    ElMessage.success('客户已更新')
  } else {
    await createCustomer(payload)
    ElMessage.success('客户已创建')
  }
  customerDialog.value = false
  await Promise.all([loadCustomers(), loadCustomerOptions(), loadSummary()])
}

const quickCustomerStatus = async (row: any, status: string) => {
  if (!status || status === row.status) return
  await changeCustomerStatus(String(row.id), status)
  ElMessage.success(`客户状态已改为 ${customerStatusLabel(status)}`)
  await Promise.all([loadCustomers(), loadSummary()])
}

const removeCustomer = async (row: any) => {
  if (!(await confirmAction(`确认删除客户「${row.customerName}」？删除后联系人一并移除。`, '删除客户'))) {
    return
  }
  await deleteCustomer(String(row.id))
  ElMessage.success('客户已删除')
  await Promise.all([loadCustomers(), loadCustomerOptions(), loadSummary()])
}

/* ------------------------------ 联系人 ------------------------------ */
const contactDrawer = ref(false)
const contactCustomer = ref<any>({})
const contactLoading = ref(false)
const contacts = ref<any[]>([])
const contactDialog = ref(false)
const contactEditingId = ref('')
const contactForm = ref<any>({})

const loadContacts = async () => {
  contactLoading.value = true
  try {
    contacts.value = await customerContacts(String(contactCustomer.value.id))
  } catch {
    contacts.value = []
  } finally {
    contactLoading.value = false
  }
}

const openContacts = async (row: any) => {
  contactCustomer.value = row
  contacts.value = []
  contactDrawer.value = true
  await loadContacts()
}

const emptyContact = () => ({
  name: '',
  title: '',
  mobile: '',
  email: '',
  wechat: '',
  isPrimary: false,
  remark: ''
})

const openContact = (row?: any) => {
  contactEditingId.value = row ? String(row.id) : ''
  contactForm.value = row ? { ...row, isPrimary: Boolean(row.isPrimary) } : emptyContact()
  contactDialog.value = true
}

const saveContact = async () => {
  if (!contactForm.value.name?.trim()) {
    ElMessage.warning('请填写联系人姓名')
    return
  }
  const payload = stripMasked({
    name: contactForm.value.name.trim(),
    title: contactForm.value.title,
    mobile: contactForm.value.mobile,
    email: contactForm.value.email,
    wechat: contactForm.value.wechat,
    isPrimary: Boolean(contactForm.value.isPrimary),
    remark: contactForm.value.remark
  })
  if (contactEditingId.value) {
    await updateContact(contactEditingId.value, payload)
  } else {
    await createContact(String(contactCustomer.value.id), payload)
  }
  contactDialog.value = false
  ElMessage.success('联系人已保存')
  await loadContacts()
}

const setPrimaryContact = async (row: any) => {
  await updateContact(String(row.id), { isPrimary: true })
  ElMessage.success('已设为主联系人')
  await loadContacts()
}

const removeContact = async (row: any) => {
  if (!(await confirmAction(`确认删除联系人「${row.name}」？`, '删除联系人'))) return
  await deleteContact(String(row.id))
  ElMessage.success('联系人已删除')
  await loadContacts()
}

/* ------------------------------ 商机 ------------------------------ */
const opportunities = ref<any[]>([])
const oppTotal = ref(0)
const oppPage = ref({ pageNum: 1, pageSize: 10 })
const oppFilter = ref({ keyword: '', customerId: '', stage: '', status: '' })

const loadOpps = async () => {
  oppLoading.value = true
  try {
    const params: Record<string, any> = { ...oppPage.value }
    if (oppFilter.value.keyword) params.keyword = oppFilter.value.keyword
    if (oppFilter.value.customerId) params.customerId = oppFilter.value.customerId
    if (oppFilter.value.stage) params.stage = oppFilter.value.stage
    if (oppFilter.value.status) params.status = oppFilter.value.status
    const data = await listOpportunities(params)
    opportunities.value = data.list || []
    oppTotal.value = data.total || 0
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    oppLoading.value = false
  }
}

const searchOpps = () => {
  oppPage.value.pageNum = 1
  loadOpps()
}

const resetOppFilter = () => {
  oppFilter.value = { keyword: '', customerId: '', stage: '', status: '' }
  searchOpps()
}

/** 每页条数变化：回到第一页。 */
const onOppSizeChange = () => {
  oppPage.value.pageNum = 1
  loadOpps()
}

const oppDialog = ref(false)
const oppEditingId = ref('')
const oppForm = ref<any>({})

/** 产品线固定兜底项：产品档案里没有的（如纯驻场服务）统一选「其他」。 */
const OTHER_PRODUCT_LINE = '其他'
/**
 * 产品线候选：与产品档案对齐（取产品名称），末尾固定补「其他」。
 * 历史数据里的自定义产品线也并进来，避免编辑时回显成空。
 */
const productLineOptions = computed(() => {
  const names = new Set<string>()
  productOptions.value.forEach((item: any) => {
    const name = String(item.productName || '').trim()
    if (name) names.add(name)
  })
  ;(oppForm.value.productLines || []).forEach((item: any) => {
    const name = String(item || '').trim()
    if (name) names.add(name)
  })
  names.add(OTHER_PRODUCT_LINE)
  return Array.from(names)
})

const emptyOpp = () => ({
  oppName: '',
  customerId: null,
  expectAmount: 0,
  expectSignDate: '',
  stage: 'LEAD',
  winRate: 0,
  source: '',
  competitor: '',
  bidDate: '',
  launchDate: '',
  advantage: '',
  productLines: [] as string[],
  status: 'OPEN',
  lostReason: '',
  ownerUserId: idText(store.profile?.id),
  ownerName: store.profile?.realName || '',
  ownerDeptId: idText(store.profile?.deptId),
  remark: ''
})

const openOpp = async (row?: any) => {
  oppEditingId.value = row ? String(row.id) : ''
  if (row) {
    const detail = await opportunityDetail(String(row.id))
    oppForm.value = {
      ...emptyOpp(),
      ...detail,
      // 产品线在库里是逗号分隔的字符串，表单用多选数组
      productLines: String(detail.productLine || '')
        .split(',')
        .map((item: string) => item.trim())
        .filter(Boolean)
    }
    // 客户 / 负责人 ID 保持字符串（雪花 ID 转数字会改写末位）
    const customerId = idText(oppForm.value.customerId)
    oppForm.value.customerId = customerId && customerId !== '0' ? customerId : null
    oppForm.value.ownerUserId = idText(oppForm.value.ownerUserId)
    oppForm.value.ownerDeptId = idText(oppForm.value.ownerDeptId)
    // 表单按「万元」录入，库里存元
    oppForm.value.expectAmount = toNumber(oppForm.value.expectAmount) / 10000
    oppForm.value.winRate = toNumber(oppForm.value.winRate)
    oppForm.value.expectSignDate = oppForm.value.expectSignDate || ''
    oppForm.value.bidDate = oppForm.value.bidDate || ''
    oppForm.value.launchDate = oppForm.value.launchDate || ''
    oppForm.value.advantage = oppForm.value.advantage || ''
  } else {
    oppForm.value = emptyOpp()
  }
  oppDialog.value = true
}

const saveOpp = async () => {
  if (!oppForm.value.oppName?.trim()) {
    ElMessage.warning('请填写商机名称')
    return
  }
  if (!oppForm.value.customerId) {
    ElMessage.warning('请选择客户')
    return
  }
  // 后端产品线字段上限 500 字：选太多产品时提前提示，避免 422
  const productLine = (oppForm.value.productLines || []).map(String).join(',')
  if (productLine.length > 500) {
    ElMessage.warning('产品线选择过多，请精简后再保存')
    return
  }
  const payload = {
    oppName: oppForm.value.oppName.trim(),
    customerId: idText(oppForm.value.customerId),
    // 表单按「万元」录入，落库换算成元（保留两位小数）
    expectAmount: Math.round(Number(oppForm.value.expectAmount || 0) * 1000000) / 100,
    expectSignDate: oppForm.value.expectSignDate || '',
    stage: oppForm.value.stage,
    winRate: Number(oppForm.value.winRate || 0),
    source: oppForm.value.source,
    competitor: oppForm.value.competitor || '',
    bidDate: oppForm.value.bidDate || null,
    launchDate: oppForm.value.launchDate || null,
    advantage: oppForm.value.advantage || '',
    productLine,
    // 负责人不再手选：新增由后端取当前登录账号，编辑不传则保持原负责人
    remark: oppForm.value.remark
  }
  if (oppEditingId.value) {
    await updateOpportunity(oppEditingId.value, {
      ...payload,
      status: oppForm.value.status,
      lostReason: oppForm.value.lostReason
    })
    ElMessage.success('商机已更新')
  } else {
    await createOpportunity(payload)
    ElMessage.success('商机已创建')
  }
  oppDialog.value = false
  await Promise.all([loadOpps(), loadSummary()])
}

/** 商机弹窗内快捷建客户：只收名称，创建后刷新下拉并自动选中。 */
const quickCreateCustomer = async () => {
  try {
    const result = await ElMessageBox.prompt('输入客户名称，创建后自动选中', '新建客户', {
      confirmButtonText: '创建',
      cancelButtonText: '取消',
      inputPlaceholder: '客户公司全称',
      inputValidator: (value: string) => (value && value.trim() ? true : '请填写客户名称')
    })
    const name = String(result.value || '').trim()
    if (!name) return
    // 联系人必填：快捷建客户也补一步，避免创建后才被后端拒绝
    const contactResult = await ElMessageBox.prompt('填写该客户的联系人', '新建客户 · 联系人', {
      confirmButtonText: '创建',
      cancelButtonText: '取消',
      inputPlaceholder: '如 张经理',
      inputValidator: (value: string) => (value && value.trim() ? true : '请填写联系人')
    })
    const contactName = String(contactResult.value || '').trim()
    const created = await createCustomer({ customerName: name, contactName, customerLevel: 'B' })
    await loadCustomerOptions()
    await loadSummary()
    oppForm.value.customerId = String(created.id)
    oppForm.value.customerName = name
    ElMessage.success('客户已创建并选中')
  } catch {
    /* 取消或创建失败：错误提示由请求拦截器统一弹出 */
  }
}

const quickOppStage = async (row: any, stage: string) => {
  if (!stage || stage === row.stage) return
  let lostReason = ''
  if (stage === 'LOST') {
    const reason = await askLostReason()
    if (reason === null) return
    lostReason = reason
  }
  await pushOppStage(String(row.id), stage, lostReason)
  ElMessage.success(`商机阶段已推进到 ${oppStageLabel(stage)}`)
  await Promise.all([loadOpps(), loadSummary()])
}

const quickOppStatus = async (row: any, status: string) => {
  if (!status || status === row.status) return
  let lostReason = ''
  if (status === 'LOST') {
    const reason = await askLostReason()
    if (reason === null) return
    lostReason = reason
  }
  await changeOppStatus(String(row.id), status, lostReason)
  ElMessage.success(`商机状态已改为 ${oppStatusLabel(status)}`)
  await Promise.all([loadOpps(), loadSummary()])
}

const removeOpp = async (row: any) => {
  if (!(await confirmAction(`确认删除商机「${row.oppName}」？`, '删除商机'))) return
  await deleteOpportunity(String(row.id))
  ElMessage.success('商机已删除')
  await Promise.all([loadOpps(), loadSummary()])
}

/* ------------------------------ 原始需求 ------------------------------ */
const requirements = ref<any[]>([])
const reqTotal = ref(0)
const reqPage = ref({ pageNum: 1, pageSize: 10 })
const reqFilter = ref({ keyword: '', customerId: '', priority: '', status: '' })
const reqLoading = ref(false)

/** 列表右上角计数（跟随当前页签）。 */
const currentTotal = computed(() =>
  tab.value === 'customers'
    ? customerTotal.value
    : tab.value === 'opportunities'
      ? oppTotal.value
      : reqTotal.value
)

const loadRequirements = async () => {
  reqLoading.value = true
  try {
    const params: Record<string, any> = { ...reqPage.value }
    if (reqFilter.value.keyword) params.keyword = reqFilter.value.keyword
    if (reqFilter.value.customerId) params.customerId = reqFilter.value.customerId
    if (reqFilter.value.priority) params.priority = reqFilter.value.priority
    if (reqFilter.value.status) params.status = reqFilter.value.status
    const data = await listRequirements(params)
    requirements.value = data.list || []
    reqTotal.value = data.total || 0
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    reqLoading.value = false
  }
}

const searchRequirements = () => {
  reqPage.value.pageNum = 1
  loadRequirements()
}

/** 列表状态标签快捷切换：只提交状态字段，不触发整张表单保存。 */
const quickReqStatus = async (row: any, status: string) => {
  if (!status || status === row.status || !canManageReqRow(row)) return
  await updateRequirement(String(row.id), { status })
  ElMessage.success(`需求状态已改为 ${reqStatusLabel(status)}`)
  await loadRequirements()
}

const resetReqFilter = () => {
  reqFilter.value = { keyword: '', customerId: '', priority: '', status: '' }
  searchRequirements()
}

const onReqSizeChange = () => {
  reqPage.value.pageNum = 1
  loadRequirements()
}

const reqDialog = ref(false)
const reqEditingId = ref('')
const reqForm = ref<any>({})
/** 已上传的附件（编辑态展示） */
const reqFiles = ref<any[]>([])
/** 新增态先选的附件：保存拿到需求 ID 后再逐个上传 */
const reqPendingFiles = ref<File[]>([])
const reqFileLoading = ref(false)
const reqUploading = ref(false)

const emptyReq = () => ({
  reqName: '',
  customerId: null,
  source: '',
  priority: 'MIDDLE',
  expectFinishDate: '',
  expectLaunchDate: '',
  expectAmount: 0,
  requirement: '',
  status: 'OPEN',
  ownerUserId: idText(store.profile?.id),
  ownerDeptId: idText(store.profile?.deptId)
})

const loadReqFiles = async () => {
  if (!reqEditingId.value) {
    reqFiles.value = []
    return
  }
  reqFileLoading.value = true
  try {
    reqFiles.value = await requirementFiles(reqEditingId.value)
  } catch {
    reqFiles.value = []
  } finally {
    reqFileLoading.value = false
  }
}

const openReq = async (row?: any) => {
  if (row && !canManageReqRow(row)) return
  reqEditingId.value = row ? String(row.id) : ''
  reqFiles.value = []
  reqPendingFiles.value = []
  if (row) {
    const detail = await requirementDetail(String(row.id))
    reqForm.value = { ...emptyReq(), ...detail }
    const customerId = idText(reqForm.value.customerId)
    reqForm.value.customerId = customerId && customerId !== '0' ? customerId : null
    reqForm.value.ownerUserId = idText(reqForm.value.ownerUserId)
    reqForm.value.ownerDeptId = idText(reqForm.value.ownerDeptId)
    // 表单按「万元」录入，库里存元
    reqForm.value.expectAmount = toNumber(reqForm.value.expectAmount) / 10000
    reqForm.value.expectFinishDate = reqForm.value.expectFinishDate || ''
    reqForm.value.expectLaunchDate = reqForm.value.expectLaunchDate || ''
    reqForm.value.requirement = reqForm.value.requirement || ''
    await loadReqFiles()
  } else {
    reqForm.value = emptyReq()
  }
  reqDialog.value = true
}

/* ------------------------------ 原始需求只读详情 ------------------------------ */
const reqDetailVisible = ref(false)
const reqDetailLoading = ref(false)
const reqDetail = ref<any>({})
const reqDetailFiles = ref<any[]>([])
const reqDetailProjects = ref<any[]>([])

/** 只读详情抽屉：点列表行或「查看」打开，编辑入口按权限显示。 */
const openReqDetail = async (row: any) => {
  if (!row?.id) return
  reqDetail.value = { ...row }
  reqDetailFiles.value = []
  reqDetailProjects.value = []
  reqDetailVisible.value = true
  reqDetailLoading.value = true
  try {
    const detail = (await requirementDetail(String(row.id))) as any
    reqDetail.value = { ...row, ...detail }
    reqDetailProjects.value = detail?.projects || []
    reqDetailFiles.value = (await requirementFiles(String(row.id))) as any[]
  } catch {
    /* 详情接口失败时保留列表行已有字段，避免抽屉空白 */
  } finally {
    reqDetailLoading.value = false
  }
}

const projectStatusMeta = (value: string) => dictOf(PROJECT_STATUS, value)
const healthMeta = (value: string) => dictOf(HEALTH_STATUS, value)
const clampPercent = (value: any) => Math.min(Math.max(Number(value) || 0, 0), 100)

/* ------------------------------ 关联项目摘要弹窗 ------------------------------ */
const reqProjectVisible = ref(false)
const reqProjectLoading = ref(false)
const reqProjectDetail = ref<any>(null)

const openReqProject = async (item: any) => {
  const requirementId = idText(reqDetail.value?.id)
  const projectId = idText(item?.id)
  if (!requirementId || !projectId) return
  reqProjectDetail.value = null
  reqProjectVisible.value = true
  reqProjectLoading.value = true
  try {
    reqProjectDetail.value = await requirementProjectSummary(requirementId, projectId)
  } catch {
    reqProjectVisible.value = false
  } finally {
    reqProjectLoading.value = false
  }
}

const editReqFromDetail = () => {
  const detail = reqDetail.value
  if (!detail?.id || !canManageReqRow(detail)) return
  reqDetailVisible.value = false
  openReq(detail)
}

const isReqConvertedToProject = (row: any) =>
  Boolean(row?.projectId) || row?.status === 'PROJECT'
const isReqTerminal = (row: any) => row?.status === 'CLOSED' || row?.status === 'VOID'
const reqConvertLabel = (row: any) =>
  isReqConvertedToProject(row) ? '已转项目' : '转项目'
const canConvertReq = (row: any) =>
  canConvertOpp.value &&
  Boolean(row?.canManage) &&
  !isReqConvertedToProject(row) &&
  !isReqTerminal(row)

const uploadOneReqFile = async (file: File, requirementId: string) => {
  const form = new FormData()
  form.append('file', file)
  form.append('requirementId', requirementId)
  await uploadRequirementFile(form)
}

/** 需求附件拖拽区反馈：拖入高亮 / 松手上传，上传中显示流动进度 */
const reqDragActive = ref(false)
const reqDragDepth = ref(0)
const onReqDragEnter = () => {
  if (reqUploading.value) return
  reqDragDepth.value += 1
  reqDragActive.value = true
}
const onReqDragLeave = () => {
  reqDragDepth.value = Math.max(reqDragDepth.value - 1, 0)
  if (reqDragDepth.value === 0) reqDragActive.value = false
}
const onReqDrop = () => {
  reqDragDepth.value = 0
  reqDragActive.value = false
}

/** el-upload 自定义上传：编辑态立即上传，新增态先排队，保存后补传。 */
const doReqUpload = async (options: any) => {
  if (!reqEditingId.value) {
    reqPendingFiles.value = [...reqPendingFiles.value, options.file]
    options.onSuccess?.({})
    return
  }
  reqUploading.value = true
  try {
    await uploadOneReqFile(options.file, reqEditingId.value)
    ElMessage.success('附件已上传')
    await loadReqFiles()
    options.onSuccess?.({})
  } catch (error) {
    options.onError?.(error)
  } finally {
    reqUploading.value = false
  }
}

const removePendingReqFile = (index: number) => {
  reqPendingFiles.value.splice(index, 1)
}

const removeReqFile = async (item: any) => {
  if (!(await confirmAction(`确认删除附件「${item.fileName}」？`, '删除附件'))) return
  await deleteRequirementFile(String(item.fileId))
  ElMessage.success('附件已删除')
  await loadReqFiles()
}

const downloadReqFile = (item: any) =>
  downloadRequirementFile(String(item.fileId), String(item.fileName || '附件'))

const fileSizeText = (size: any) => {
  const num = Number(size || 0)
  if (num >= 1024 * 1024) return `${(num / 1024 / 1024).toFixed(1)} MB`
  if (num >= 1024) return `${(num / 1024).toFixed(0)} KB`
  return `${num} B`
}

const saveReq = async () => {
  if (!reqForm.value.reqName?.trim()) {
    ElMessage.warning('请填写需求名称')
    return
  }
  const payload = {
    reqName: reqForm.value.reqName.trim(),
    // 客户可空：原始需求来自口头/内部转达时先不挂客户
    customerId: idOrZero(reqForm.value.customerId),
    source: reqForm.value.source || '',
    priority: reqForm.value.priority || 'MIDDLE',
    // 传空串而不是 null：后端用「字段为 null 表示不修改」，空串才能清空日期
    expectFinishDate: reqForm.value.expectFinishDate || '',
    expectLaunchDate: reqForm.value.expectLaunchDate || '',
    expectAmount: Math.round(Number(reqForm.value.expectAmount || 0) * 1000000) / 100,
    requirement: reqForm.value.requirement || ''
  }
  let requirementId = reqEditingId.value
  if (requirementId) {
    await updateRequirement(requirementId, { ...payload, status: reqForm.value.status })
    ElMessage.success('原始需求已更新')
  } else {
    const created = await createRequirement(payload)
    requirementId = String(created.id)
    // 先记住 ID：后续附件上传失败重试时不会再建一条
    reqEditingId.value = requirementId
    ElMessage.success('原始需求已创建')
  }
  if (reqPendingFiles.value.length) {
    reqUploading.value = true
    try {
      // 逐个上传并即时出队：中途失败重试时不会重复上传已成功的文件
      for (const file of [...reqPendingFiles.value]) {
        await uploadOneReqFile(file, requirementId)
        reqPendingFiles.value = reqPendingFiles.value.filter((item) => item !== file)
      }
    } finally {
      reqUploading.value = false
    }
  }
  reqDialog.value = false
  await loadRequirements()
}

const removeReq = async (row: any) => {
  if (!(await confirmAction(`确认删除原始需求「${row.reqName}」？`, '删除原始需求'))) return
  await deleteRequirement(String(row.id))
  ElMessage.success('原始需求已删除')
  await loadRequirements()
}

/* ------------------------------ 转项目 ------------------------------ */
const convertDialog = ref(false)
const convertRow = ref<any>({})
const convertSource = ref<'opportunity' | 'requirement'>('opportunity')
const convertForm = ref<any>({ projectName: '' })
const convertTitle = computed(() =>
  convertSource.value === 'requirement' ? '原始需求转项目' : '商机转项目'
)
const convertAlert = computed(() =>
  convertSource.value === 'requirement'
    ? '生成项目，原始需求自动标记为「已转项目」'
    : '生成项目，商机自动标记为赢单'
)

const openConvert = (row: any) => {
  convertSource.value = 'opportunity'
  convertRow.value = row
  convertForm.value = {
    projectName: [row.customerName, row.oppName].filter(Boolean).join('-')
  }
  convertDialog.value = true
}

const openConvertRequirement = (row: any) => {
  if (!row?.id || !canConvertReq(row)) return
  convertSource.value = 'requirement'
  convertRow.value = row
  convertForm.value = {
    projectName: [row.customerName, row.reqName].filter(Boolean).join('-')
  }
  reqDetailVisible.value = false
  convertDialog.value = true
}

/**
 * 历史数据的负责人/客户可能已停用或不在当前数据范围，补一个回显项，
 * 避免虚拟下拉找不到选项时直接展示雪花 ID。
 */
const withSelectedOption = (
  options: { value: string; label: string }[],
  value: unknown,
  label?: string,
  fallbackLabel = '未知用户'
) => {
  const key = idText(value)
  if (!key || key === '0' || options.some((item) => item.value === key)) return options
  return [{ value: key, label: label || fallbackLabel }, ...options]
}

const oppCustomerOptions = computed(() =>
  withSelectedOption(
    customerSelectOptions.value,
    oppForm.value.customerId,
    oppForm.value.customerName,
    '未知客户'
  )
)
const reqCustomerOptions = computed(() =>
  withSelectedOption(
    customerSelectOptions.value,
    reqForm.value.customerId,
    reqForm.value.customerName,
    '未知客户'
  )
)

const doConvert = async () => {
  const projectName = String(convertForm.value.projectName || '').trim()
  if (!projectName) {
    ElMessage.warning('请填写项目名称')
    return
  }
  const fromRequirement = convertSource.value === 'requirement'
  const result = fromRequirement
    ? await convertRequirementToProject(String(convertRow.value.id), { projectName })
    : await convertOpp(String(convertRow.value.id), { projectName })
  convertDialog.value = false
  const convertedStatus = String((result as any).status || '')
  const projectId = String((result as any).projectId || '')
  ElMessage.success(
    convertedStatus === 'APPROVING'
      ? `已生成项目 ${result.projectCode || projectId}，已提交立项审批`
      : `已生成项目 ${result.projectCode || projectId}，请在项目详情完善阶段与成员`
  )
  const refreshTasks = [loadCustomers(), loadSummary()]
  if (fromRequirement) refreshTasks.push(loadRequirements())
  else if (SHOW_OPPORTUNITY) refreshTasks.push(loadOpps())
  await Promise.all(refreshTasks)
  if (projectId) {
    await router.push({ path: `/projects/${projectId}`, query: { tab: 'plan' } })
  }
}

/* ------------------------------ 跟进 ------------------------------ */
const followDrawer = ref(false)
const followOpp = ref<any>({})
const follows = ref<any[]>([])
const followLoading = ref(false)
const followSaving = ref(false)
const followForm = ref<any>({ content: '', followType: 'PHONE', nextPlan: '', followTime: '' })

const loadFollows = async () => {
  followLoading.value = true
  try {
    follows.value = await oppFollows(String(followOpp.value.id))
  } catch {
    follows.value = []
  } finally {
    followLoading.value = false
  }
}

const openFollows = async (row: any) => {
  followOpp.value = row
  followForm.value = { content: '', followType: 'PHONE', nextPlan: '', followTime: '' }
  follows.value = []
  followDrawer.value = true
  await loadFollows()
}

const saveFollow = async () => {
  if (!followForm.value.content?.trim()) {
    ElMessage.warning('请填写跟进内容')
    return
  }
  followSaving.value = true
  try {
    await addOppFollow(String(followOpp.value.id), {
      content: followForm.value.content.trim(),
      followType: followForm.value.followType,
      nextPlan: followForm.value.nextPlan,
      followTime: followForm.value.followTime || null
    })
    ElMessage.success('跟进记录已添加')
    followForm.value = { content: '', followType: 'PHONE', nextPlan: '', followTime: '' }
    await loadFollows()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    followSaving.value = false
  }
}

const removeFollow = async (row: any) => {
  if (!(await confirmAction('确认删除该跟进记录？', '删除跟进'))) return
  await deleteOppFollow(String(row.id))
  ElMessage.success('跟进记录已删除')
  await loadFollows()
}

/* ------------------------------ 交互 ------------------------------ */
const switchTab = (key: TabKey) => {
  if (tab.value === key) return
  tab.value = key
  // 多个表格常驻后用 v-show 切换，显示时需要重算列宽
  nextTick(() => {
    const table =
      key === 'customers'
        ? customerTableRef.value
        : key === 'opportunities'
          ? oppTableRef.value
          : reqTableRef.value
    table?.doLayout?.()
  })
}

const refreshAll = async () => {
  const tasks: Promise<unknown>[] = [loadRequirements()]
  if (canViewCustomer.value) {
    tasks.push(loadSummary(), loadCustomers(), loadCustomerOptions())
  }
  if (SHOW_OPPORTUNITY) tasks.push(loadOpps())
  await Promise.all(tasks)
  markLoaded()
}

const { markLoaded } = useKeepAliveRefresh(refreshAll)

const onCustomerCommand = (command: string, row: any) => {
  if (command === 'edit') openCustomer(row)
  else if (command === 'contacts') openContacts(row)
  else if (command === 'delete') removeCustomer(row)
}

const onReqCommand = (command: string, row: any) => {
  if (command === 'view') openReqDetail(row)
  else if (command === 'edit') openReq(row)
  else if (command === 'convert') openConvertRequirement(row)
  else if (command === 'delete') removeReq(row)
}

const onOppCommand = (command: string, row: any) => {
  if (command === 'edit') openOpp(row)
  else if (command === 'follows') openFollows(row)
  else if (command === 'convert') openConvert(row)
  else if (command === 'delete') removeOpp(row)
}

/** 工作台快捷操作直达新增弹窗：`?create=customer|opportunity|requirement`。 */
const openCreateFromQuery = async () => {
  if (route.path !== '/crm') return
  const create = String(route.query.create || '')
  if (!create) return
  if (create === 'customer' && canCustomer.value) {
    tab.value = 'customers'
    await openCustomer()
  } else if (SHOW_OPPORTUNITY && create === 'opportunity' && canOpp.value) {
    tab.value = 'opportunities'
    await openOpp()
  } else if (create === 'requirement' && canReq.value) {
    tab.value = 'requirements'
    await openReq()
  }
  const { create: _create, ...rest } = route.query
  void router.replace({ query: rest })
}

watch(
  () => route.query.create,
  () => {
    void openCreateFromQuery()
  }
)

onMounted(async () => {
  syncWidth()
  window.addEventListener('resize', syncWidth)
  await Promise.all([
    loadDicts(),
    canViewCustomer.value ? loadStaff() : Promise.resolve(),
    canViewCustomer.value ? loadOptions() : Promise.resolve(),
    loadProductOptions()
  ])
  await refreshAll()
  await openCreateFromQuery()
})

onUnmounted(() => window.removeEventListener('resize', syncWidth))
</script>

<template>
  <div class="pms-page">
    <section
      v-if="kpis.length"
      class="kpi-board"
      :class="{ 'is-two': !SHOW_OPPORTUNITY }"
      v-loading="summaryLoading"
    >
      <article
        v-for="item in kpis"
        :key="item.key"
        class="kpi"
        :class="`tone-${item.tone || 'default'}`"
        :title="item.title"
      >
        <span class="kpi-icon">
          <component :is="item.icon" :size="16" :stroke-width="1.75" />
        </span>
        <span class="kpi-value">{{ item.value }}</span>
        <span class="kpi-label">{{ item.label }}</span>
      </article>
    </section>

    <div class="pms-card list-card">
      <div class="list-head">
        <div class="seg">
          <button
            type="button"
            :class="{ 'is-active': tab === 'requirements' }"
            @click="switchTab('requirements')"
          >
            原始需求<i>{{ reqTotal }}</i>
          </button>
          <button
            v-if="SHOW_OPPORTUNITY"
            type="button"
            :class="{ 'is-active': tab === 'opportunities' }"
            @click="switchTab('opportunities')"
          >
            商机<i>{{ oppTotal }}</i>
          </button>
          <button
            v-if="canViewCustomer"
            type="button"
            :class="{ 'is-active': tab === 'customers' }"
            @click="switchTab('customers')"
          >
            客户<i>{{ customerTotal }}</i>
          </button>
        </div>
        <div class="list-side">
          <span class="list-total">共 {{ currentTotal }} 条</span>
          <el-button
            circle
            size="small"
            :icon="RefreshCw"
            :loading="customerLoading || oppLoading || reqLoading || summaryLoading"
            title="刷新"
            @click="refreshAll"
          />
          <el-button
            v-if="tab === 'requirements' && canReq"
            type="primary"
            :icon="Plus"
            class="pms-create-btn"
            @click="openReq()"
          >
            新增原始需求
          </el-button>
          <el-button
            v-if="tab === 'customers' && canCustomer"
            type="primary"
            :icon="Plus"
            class="pms-create-btn"
            @click="openCustomer()"
          >
            新增客户
          </el-button>
          <el-button
            v-if="SHOW_OPPORTUNITY && tab === 'opportunities' && canOpp"
            type="primary"
            :icon="Plus"
            class="pms-create-btn"
            @click="openOpp()"
          >
            新增商机
          </el-button>
        </div>
      </div>

      <!-- 客户筛选 -->
      <div v-if="canViewCustomer && tab === 'customers'" class="filter-row">
        <el-select
          v-model="customerFilter.status"
          class="f-status"
          placeholder="客户状态"
          clearable
          @change="searchCustomers"
        >
          <el-option
            v-for="item in dictOptions('dict_customer_status', customerStatusFallback)"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
        <el-select
          v-model="customerFilter.level"
          class="f-level"
          placeholder="客户等级"
          clearable
          @change="searchCustomers"
        >
          <el-option
            v-for="item in dictOptions('dict_customer_level', customerLevelFallback)"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
        <el-input
          v-model="customerFilter.keyword"
          class="f-keyword"
          placeholder="名称 / 编码 / 联系人 / 手机"
          :prefix-icon="Search"
          clearable
          @keyup.enter="searchCustomers"
          @clear="searchCustomers"
        />
        <div class="filter-actions">
          <el-button type="primary" :loading="customerLoading" @click="searchCustomers">
            查询
          </el-button>
          <el-button @click="resetCustomerFilter">重置</el-button>
        </div>
      </div>

      <!-- 商机筛选 -->
      <div v-else-if="SHOW_OPPORTUNITY && tab === 'opportunities'" class="filter-row">
        <el-select-v2
          v-model="oppFilter.customerId"
          class="f-customer"
          :options="customerSelectOptions"
          placeholder="全部客户"
          clearable
          filterable
          @change="searchOpps"
        />
        <el-select
          v-model="oppFilter.stage"
          class="f-status"
          placeholder="全部阶段"
          clearable
          @change="searchOpps"
        >
          <el-option
            v-for="item in dictOptions('dict_opp_stage', oppStageFallback)"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
        <el-select
          v-model="oppFilter.status"
          class="f-status"
          placeholder="全部状态"
          clearable
          @change="searchOpps"
        >
          <el-option
            v-for="item in dictOptions('dict_opp_status', oppStatusFallback)"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
        <el-input
          v-model="oppFilter.keyword"
          class="f-keyword"
          placeholder="商机名称 / 编号"
          :prefix-icon="Search"
          clearable
          @keyup.enter="searchOpps"
          @clear="searchOpps"
        />
        <div class="filter-actions">
          <el-button type="primary" :loading="oppLoading" @click="searchOpps">查询</el-button>
          <el-button @click="resetOppFilter">重置</el-button>
        </div>
      </div>

      <!-- 原始需求筛选 -->
      <div v-else class="filter-row">
        <el-select-v2
          v-if="canViewCustomer"
          v-model="reqFilter.customerId"
          class="f-customer"
          :options="customerSelectOptions"
          placeholder="全部客户"
          clearable
          filterable
          @change="searchRequirements"
        />
        <el-select
          v-model="reqFilter.priority"
          class="f-status"
          placeholder="全部优先级"
          clearable
          @change="searchRequirements"
        >
          <el-option
            v-for="item in dictOptions('dict_req_priority', reqPriorityFallback)"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
        <el-select
          v-model="reqFilter.status"
          class="f-status"
          placeholder="全部状态"
          clearable
          @change="searchRequirements"
        >
          <el-option
            v-for="item in dictOptions('dict_req_status', reqStatusFallback)"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
        <el-input
          v-model="reqFilter.keyword"
          class="f-keyword"
          placeholder="需求名称 / 编号"
          :prefix-icon="Search"
          clearable
          @keyup.enter="searchRequirements"
          @clear="searchRequirements"
        />
        <div class="filter-actions">
          <el-button type="primary" :loading="reqLoading" @click="searchRequirements">
            查询
          </el-button>
          <el-button @click="resetReqFilter">重置</el-button>
        </div>
      </div>

      <!-- 客户列表 -->
      <el-table
        v-if="canViewCustomer"
        v-show="tab === 'customers'"
        ref="customerTableRef"
        v-loading="customerLoading"
        :data="customers"
        size="small"
        empty-text="暂无客户"
      >
        <el-table-column label="客户名称" min-width="200">
          <template #default="{ row }">
            <div class="cell-stack">
              <span class="cell-main" :title="row.customerName">{{ row.customerName }}</span>
              <span class="cell-sub">{{ row.customerCode || '—' }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="等级" width="86">
          <template #default="{ row }">
            <el-tag :type="levelTagType(row.customerLevel)" size="small" effect="plain">
              {{ customerLevelLabel(row.customerLevel) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="行业" min-width="110" class-name="pms-mobile-hide">
          <template #default="{ row }">
            <span :class="{ 'cell-muted': !row.industry }">{{ row.industry || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="116">
          <template #default="{ row }">
            <el-dropdown
              v-if="canCustomer"
              trigger="click"
              placement="bottom-start"
              @command="(value) => quickCustomerStatus(row, value)"
            >
              <el-tag
                :type="statusTagType(row.status)"
                size="small"
                class="tag-trigger"
                title="点击切换客户状态"
              >
                {{ customerStatusLabel(row.status) }}
                <ChevronDown :size="11" class="tag-caret" />
              </el-tag>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item
                    v-for="item in dictOptions('dict_customer_status', customerStatusFallback)"
                    :key="item.value"
                    :command="item.value"
                    :disabled="item.value === row.status"
                  >
                    {{ item.label }}
                  </el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            <el-tag v-else :type="statusTagType(row.status)" size="small">
              {{ customerStatusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="联系人" min-width="150" class-name="pms-mobile-hide">
          <template #default="{ row }">
            <div class="cell-stack">
              <span class="cell-main">{{ row.contactName || '—' }}</span>
              <span v-if="row.contactMobile" class="cell-sub">{{ row.contactMobile }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="产品" width="86" align="center" class-name="pms-mobile-hide">
          <template #default="{ row }">
            <el-tag v-if="row.productCount" size="small" effect="plain">
              {{ row.productCount }} 个
            </el-tag>
            <span v-else class="cell-muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="负责人" width="96" class-name="pms-mobile-hide">
          <template #default="{ row }">{{ row.ownerName || userName(row.ownerUserId) }}</template>
        </el-table-column>
        <el-table-column label="创建时间" width="140" class-name="pms-mobile-hide">
          <template #default="{ row }">
            <span class="cell-muted">{{ timeText(row.createTime) || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" :width="isNarrow ? 92 : 186" fixed="right">
          <template #default="{ row }">
            <el-dropdown
              v-if="isNarrow"
              trigger="click"
              placement="bottom-end"
              @command="(command) => onCustomerCommand(command, row)"
            >
              <el-button size="small">操作</el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="contacts">联系人</el-dropdown-item>
                  <el-dropdown-item command="edit" :disabled="!canCustomer">编辑客户</el-dropdown-item>
                  <el-dropdown-item v-if="canCustomer" command="delete" divided>
                    删除客户
                  </el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            <div v-else class="op-actions">
              <el-button link type="primary" size="small" :disabled="!canCustomer" @click="openCustomer(row)">
                编辑
              </el-button>
              <el-button link type="primary" size="small" @click="openContacts(row)">
                联系人
              </el-button>
              <el-button
                v-if="canCustomer"
                link
                type="danger"
                size="small"
                @click="removeCustomer(row)"
              >
                删除
              </el-button>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <!-- 原始需求列表 -->
      <el-table
        v-show="tab === 'requirements'"
        ref="reqTableRef"
        v-loading="reqLoading"
        :data="requirements"
        size="small"
        class="req-table"
        empty-text="暂无原始需求"
        @row-click="openReqDetail"
      >
        <el-table-column label="需求名称" min-width="220">
          <template #default="{ row }">
            <div class="cell-stack">
              <span class="cell-main" :title="row.reqName">{{ row.reqName }}</span>
              <span class="cell-sub">
                {{ row.reqCode || '—' }}
                <template v-if="row.source"> · {{ row.source }}</template>
              </span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="客户" min-width="140" class-name="pms-mobile-hide">
          <template #default="{ row }">
            <span class="cell-ellipsis" :title="row.customerName">{{ row.customerName || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="优先级" width="86">
          <template #default="{ row }">
            <el-tag :type="priorityTagType(row.priority)" size="small" effect="plain">
              {{ reqPriorityLabel(row.priority) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="期望完成 / 上线" width="160" class-name="pms-mobile-hide">
          <template #default="{ row }">
            <div v-if="row.expectFinishDate || row.expectLaunchDate" class="cell-stack">
              <span
                class="date-line"
                :class="{ 'is-empty': !row.expectFinishDate }"
              >
                <em>完成</em>{{ row.expectFinishDate || '—' }}
              </span>
              <span
                class="date-line"
                :class="{ 'is-empty': !row.expectLaunchDate }"
              >
                <em>上线</em>{{ row.expectLaunchDate || '—' }}
              </span>
            </div>
            <span v-else class="cell-muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="预估金额" width="132" align="right">
          <template #default="{ row }">
            <span class="amount-cell">¥{{ money(row.expectAmount) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="附件" width="72" align="center" class-name="pms-mobile-hide">
          <template #default="{ row }">
            <span v-if="row.fileCount" class="cell-muted">{{ row.fileCount }} 个</span>
            <span v-else class="cell-muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <span v-if="canManageReqRow(row)" @click.stop>
              <el-dropdown
                trigger="click"
                placement="bottom-start"
                @command="(value) => quickReqStatus(row, value)"
              >
                <el-tag
                  :type="reqStatusTagType(row.status)"
                  size="small"
                  class="tag-trigger"
                  title="点击切换需求状态"
                >
                  {{ reqStatusLabel(row.status) }}
                  <ChevronDown :size="11" class="tag-caret" />
                </el-tag>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item
                      v-for="item in dictOptions('dict_req_status', reqStatusFallback)"
                      :key="item.value"
                      :command="item.value"
                      :disabled="item.value === row.status"
                    >
                      {{ item.label }}
                    </el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </span>
            <el-tag v-else :type="reqStatusTagType(row.status)" size="small">
              {{ reqStatusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="负责人" width="96" class-name="pms-mobile-hide">
          <template #default="{ row }">{{ row.ownerName || userName(row.ownerUserId) }}</template>
        </el-table-column>
        <el-table-column label="操作" :width="isNarrow ? 92 : 210" fixed="right">
          <template #default="{ row }">
            <div class="op-actions" @click.stop>
              <el-dropdown
                v-if="isNarrow"
                trigger="click"
                placement="bottom-end"
                @command="(command) => onReqCommand(command, row)"
              >
                <el-button size="small" @click.stop>操作</el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="view">查看详情</el-dropdown-item>
                    <el-dropdown-item command="edit" :disabled="!canManageReqRow(row)">编辑需求</el-dropdown-item>
                    <el-dropdown-item
                      v-if="canConvertOpp && !isReqTerminal(row)"
                      command="convert"
                      :disabled="!canConvertReq(row)"
                    >
                      {{ reqConvertLabel(row) }}
                    </el-dropdown-item>
                    <el-dropdown-item v-if="canManageReqRow(row)" command="delete" divided>
                      删除需求
                    </el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
              <template v-else>
                <el-button link type="primary" size="small" @click="openReqDetail(row)">
                  查看
                </el-button>
                <el-button link type="primary" size="small" :disabled="!canManageReqRow(row)" @click="openReq(row)">编辑</el-button>
                <el-button
                  v-if="canConvertOpp && !isReqTerminal(row)"
                  link
                  type="primary"
                  size="small"
                  :disabled="!canConvertReq(row)"
                  @click="openConvertRequirement(row)"
                >
                  {{ reqConvertLabel(row) }}
                </el-button>
                <el-button v-if="canManageReqRow(row)" link type="danger" size="small" @click="removeReq(row)">
                  删除
                </el-button>
              </template>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <!-- 商机列表 -->
      <el-table
        v-if="SHOW_OPPORTUNITY"
        v-show="tab === 'opportunities'"
        ref="oppTableRef"
        v-loading="oppLoading"
        :data="opportunities"
        size="small"
        empty-text="暂无商机"
      >
        <el-table-column label="商机名称" min-width="200">
          <template #default="{ row }">
            <div class="cell-stack">
              <span class="cell-main" :title="row.oppName">{{ row.oppName }}</span>
              <span class="cell-sub" :title="row.productLine || ''">
                {{ row.oppCode || '—' }}
                <template v-if="row.productLine"> · {{ row.productLine }}</template>
              </span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="客户" min-width="140" class-name="pms-mobile-hide">
          <template #default="{ row }">
            <span class="cell-ellipsis" :title="row.customerName">{{ row.customerName || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="阶段" width="110">
          <template #default="{ row }">
            <el-dropdown
              v-if="canOpp"
              trigger="click"
              placement="bottom-start"
              @command="(value) => quickOppStage(row, value)"
            >
              <el-tag
                :type="stageTagType(row.stage)"
                size="small"
                class="tag-trigger"
                title="点击推进商机阶段"
              >
                {{ oppStageLabel(row.stage) }}
              </el-tag>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item
                    v-for="item in dictOptions('dict_opp_stage', oppStageFallback)"
                    :key="item.value"
                    :command="item.value"
                    :disabled="item.value === row.stage"
                  >
                    {{ item.label }}
                  </el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            <el-tag v-else :type="stageTagType(row.stage)" size="small">
              {{ oppStageLabel(row.stage) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="招标金额" width="132" align="right">
          <template #default="{ row }">
            <span class="amount-cell">¥{{ money(row.expectAmount) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="赢率" width="82" align="right" class-name="pms-mobile-hide">
          <template #default="{ row }">
            <span class="cell-muted">{{ Number(row.winRate || 0) }}%</span>
          </template>
        </el-table-column>
        <el-table-column label="招标 / 上线" width="150" class-name="pms-mobile-hide">
          <template #default="{ row }">
            <div v-if="row.bidDate || row.launchDate" class="cell-stack">
              <span class="date-line" :class="{ 'is-empty': !row.bidDate }">
                <em>招标</em>{{ row.bidDate || '—' }}
              </span>
              <span class="date-line" :class="{ 'is-empty': !row.launchDate }">
                <em>上线</em>{{ row.launchDate || '—' }}
              </span>
            </div>
            <span v-else class="cell-muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="116">
          <template #default="{ row }">
            <el-dropdown
              v-if="canOpp"
              trigger="click"
              placement="bottom-start"
              @command="(value) => quickOppStatus(row, value)"
            >
              <el-tag
                :type="statusTagType(row.status)"
                size="small"
                class="tag-trigger"
                title="点击切换商机状态"
              >
                {{ oppStatusLabel(row.status) }}
                <ChevronDown :size="11" class="tag-caret" />
              </el-tag>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item
                    v-for="item in dictOptions('dict_opp_status', oppStatusFallback)"
                    :key="item.value"
                    :command="item.value"
                    :disabled="item.value === row.status"
                  >
                    {{ item.label }}
                  </el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            <el-tag v-else :type="statusTagType(row.status)" size="small">
              {{ oppStatusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="负责人" width="96" class-name="pms-mobile-hide">
          <template #default="{ row }">{{ row.ownerName || userName(row.ownerUserId) }}</template>
        </el-table-column>
        <el-table-column label="操作" :width="isNarrow ? 92 : 238" fixed="right">
          <template #default="{ row }">
            <el-dropdown
              v-if="isNarrow"
              trigger="click"
              placement="bottom-end"
              @command="(command) => onOppCommand(command, row)"
            >
              <el-button size="small">操作</el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="follows">跟进记录</el-dropdown-item>
                  <el-dropdown-item command="edit" :disabled="!canOpp">编辑商机</el-dropdown-item>
                  <el-dropdown-item
                    v-if="canConvertOpp"
                    command="convert"
                    :disabled="!canConvert(row)"
                  >
                    {{ row.convertedProjectId ? '已转项目' : '转为项目' }}
                  </el-dropdown-item>
                  <el-dropdown-item v-if="canOpp" command="delete" divided>删除商机</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            <div v-else class="op-actions">
              <el-button link type="primary" size="small" :disabled="!canOpp" @click="openOpp(row)">编辑</el-button>
              <el-button link type="primary" size="small" @click="openFollows(row)">
                跟进
              </el-button>
              <el-button
                v-if="canConvertOpp"
                link
                type="primary"
                size="small"
                :disabled="!canConvert(row)"
                @click="openConvert(row)"
              >
                {{ row.convertedProjectId ? '已转项目' : '转项目' }}
              </el-button>
              <el-button v-if="canOpp" link type="danger" size="small" @click="removeOpp(row)">
                删除
              </el-button>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <el-pagination
        v-if="canViewCustomer && tab === 'customers'"
        v-model:current-page="customerPage.pageNum"
        v-model:page-size="customerPage.pageSize"
        :total="customerTotal"
        :page-sizes="[10, 20, 50]"
        :layout="isNarrow ? 'prev, pager, next' : 'total, sizes, prev, pager, next'"
        class="pager"
        @current-change="loadCustomers"
        @size-change="onCustomerSizeChange"
      />
      <el-pagination
        v-else-if="tab === 'opportunities'"
        v-model:current-page="oppPage.pageNum"
        v-model:page-size="oppPage.pageSize"
        :total="oppTotal"
        :page-sizes="[10, 20, 50]"
        :layout="isNarrow ? 'prev, pager, next' : 'total, sizes, prev, pager, next'"
        class="pager"
        @current-change="loadOpps"
        @size-change="onOppSizeChange"
      />
      <el-pagination
        v-else
        v-model:current-page="reqPage.pageNum"
        v-model:page-size="reqPage.pageSize"
        :total="reqTotal"
        :page-sizes="[10, 20, 50]"
        :layout="isNarrow ? 'prev, pager, next' : 'total, sizes, prev, pager, next'"
        class="pager"
        @current-change="loadRequirements"
        @size-change="onReqSizeChange"
      />
    </div>

    <!-- 客户编辑 -->
    <el-dialog
      v-model="customerDialog"
      :title="customerEditingId ? '编辑客户' : '新增客户'"
      width="min(720px, 94vw)"
      :close-on-click-modal="false"
    >
      <div v-if="customerEditingId" class="dialog-id">
        <span class="dialog-avatar" aria-hidden="true">
          {{ (customerForm.customerName || '客').slice(0, 1) }}
        </span>
        <div class="dialog-id-meta">
          <div class="dialog-id-line">
            <span class="dialog-id-name">{{ customerForm.customerName || '未命名' }}</span>
            <el-tag :type="statusTagType(customerForm.status)" size="small">
              {{ customerStatusLabel(customerForm.status) }}
            </el-tag>
          </div>
          <div class="dialog-id-sub">
            {{ customerForm.customerCode || '暂无编码' }}
            <span class="dot">·</span>{{ customerLevelLabel(customerForm.customerLevel) }}
            <span class="dot">·</span>{{ userName(customerForm.ownerUserId) }}
          </div>
        </div>
      </div>

      <div class="form-section-title">基本信息</div>
      <el-form :model="customerForm" label-width="92px" class="form-grid">
        <el-form-item label="客户名称">
          <el-input v-model="customerForm.customerName" placeholder="公司全称" />
        </el-form-item>
        <el-form-item label="行业">
          <el-input v-model="customerForm.industry" placeholder="如 制造业 / 互联网" />
        </el-form-item>
        <el-form-item label="客户等级">
          <el-select v-model="customerForm.customerLevel" placeholder="选择等级">
            <el-option
              v-for="item in dictOptions('dict_customer_level', customerLevelFallback)"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="客户状态">
          <el-select v-model="customerForm.status" placeholder="选择状态">
            <el-option
              v-for="item in dictOptions('dict_customer_status', customerStatusFallback)"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item v-if="canViewProducts" label="关注产品" class="span-2">
          <el-select
            v-model="customerForm.productIds"
            multiple
            filterable
            collapse-tags
            :max-collapse-tags="3"
            collapse-tags-tooltip
            placeholder="选择客户关注 / 在用的产品（可多选）"
          >
            <el-option
              v-for="item in productOptions"
              :key="item.id"
              :label="`${item.productName}${item.spec ? ` · ${item.spec}` : ''}`"
              :value="String(item.id)"
            />
          </el-select>
        </el-form-item>
      </el-form>

      <div class="form-section-title">联系方式</div>
      <el-form :model="customerForm" label-width="92px" class="form-grid">
        <el-form-item label="联系人" required>
          <el-input v-model="customerForm.contactName" maxlength="64" placeholder="必填，如 张经理" />
        </el-form-item>
        <el-form-item label="联系电话">
          <el-input v-model="customerForm.contactMobile" placeholder="选填" />
        </el-form-item>
        <el-form-item label="邮箱" class="span-2">
          <el-input v-model="customerForm.contactEmail" placeholder="选填" />
        </el-form-item>
        <el-form-item label="省份">
          <el-input v-model="customerForm.province" placeholder="选填" />
        </el-form-item>
        <el-form-item label="城市">
          <el-input v-model="customerForm.city" placeholder="选填" />
        </el-form-item>
        <el-form-item label="详细地址" class="span-2">
          <el-input v-model="customerForm.address" placeholder="选填" />
        </el-form-item>
        <el-form-item label="备注" class="span-2">
          <el-input v-model="customerForm.remark" type="textarea" :rows="2" maxlength="500" />
        </el-form-item>
      </el-form>

      <template #footer>
        <div class="dialog-footer">
          <span class="form-tip">客户名称、联系人必填；新增客户默认归属当前登录账号，数据可见范围按你所在部门判断。</span>
          <div class="dialog-actions">
            <el-button @click="customerDialog = false">取消</el-button>
            <el-button type="primary" @click="saveCustomer">保存</el-button>
          </div>
        </div>
      </template>
    </el-dialog>

    <!-- 联系人 -->
    <el-drawer
      v-model="contactDrawer"
      :title="`联系人 · ${contactCustomer.customerName || ''}`"
      size="min(1080px, 96vw)"
    >
      <div class="detail">
        <div class="detail-head">
          <div>
            <h3>{{ contactCustomer.customerName || '未命名客户' }}</h3>
            <p class="detail-meta">
              {{ contactCustomer.customerCode || '暂无编码' }}
              <span class="dot">·</span>{{ customerLevelLabel(contactCustomer.customerLevel) }}
              <span class="dot">·</span>负责人
              {{ contactCustomer.ownerName || userName(contactCustomer.ownerUserId) }}
            </p>
          </div>
          <div class="detail-tags">
            <el-tag :type="statusTagType(contactCustomer.status)" size="small">
              {{ customerStatusLabel(contactCustomer.status) }}
            </el-tag>
          </div>
        </div>

        <div class="list-head">
          <span class="list-total">共 {{ contacts.length }} 位联系人</span>
          <el-button
            v-if="canCustomer"
            type="primary"
            :icon="Plus"
            class="pms-create-btn"
            @click="openContact()"
          >
            新增联系人
          </el-button>
        </div>

        <el-table
          v-loading="contactLoading"
          :data="contacts"
          size="small"
          empty-text="暂无联系人"
        >
          <el-table-column label="姓名" width="110">
            <template #default="{ row }">
              <div class="cell-stack">
                <span class="cell-main">{{ row.name }}</span>
                <span v-if="row.title" class="cell-sub">{{ row.title }}</span>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="手机" width="124">
            <template #default="{ row }">
              <span :class="{ 'cell-muted': !row.mobile }">{{ row.mobile || '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="邮箱" min-width="150">
            <template #default="{ row }">
              <span class="cell-ellipsis" :class="{ 'cell-muted': !row.email }">
                {{ row.email || '—' }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="微信" width="110" class-name="pms-mobile-hide">
            <template #default="{ row }">
              <span :class="{ 'cell-muted': !row.wechat }">{{ row.wechat || '—' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="主联系人" width="84">
            <template #default="{ row }">
              <el-tag v-if="row.isPrimary" type="success" size="small" effect="plain">是</el-tag>
              <span v-else class="cell-muted">—</span>
            </template>
          </el-table-column>
          <el-table-column label="备注" min-width="120" class-name="pms-mobile-hide">
            <template #default="{ row }">
              <span class="cell-ellipsis" :class="{ 'cell-muted': !row.remark }">
                {{ row.remark || '—' }}
              </span>
            </template>
          </el-table-column>
          <el-table-column
            v-if="canCustomer"
            label="操作"
            :width="isNarrow ? 92 : 168"
            fixed="right"
          >
            <template #default="{ row }">
              <el-dropdown
                v-if="isNarrow"
                trigger="click"
                placement="bottom-end"
                @command="(command) => command === 'edit' ? openContact(row) : removeContact(row)"
              >
                <el-button size="small">操作</el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="edit">编辑</el-dropdown-item>
                    <el-dropdown-item command="delete" divided>删除</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
              <div v-else class="op-actions">
                <el-button link type="primary" size="small" @click="openContact(row)">编辑</el-button>
                <el-button v-if="!row.isPrimary" link type="primary" size="small" @click="setPrimaryContact(row)">
                  设为主
                </el-button>
                <el-button link type="danger" size="small" @click="removeContact(row)">删除</el-button>
              </div>
            </template>
          </el-table-column>
        </el-table>
      </div>
      <template #footer>
        <div class="drawer-footer">
          <span class="footer-tip">主联系人默认用于合同与通知送达</span>
          <span class="footer-spacer"></span>
          <el-button @click="contactDrawer = false">关闭</el-button>
        </div>
      </template>
    </el-drawer>

    <el-dialog
      v-model="contactDialog"
      :title="contactEditingId ? '编辑联系人' : '新增联系人'"
      width="min(520px, 94vw)"
      :close-on-click-modal="false"
    >
      <el-form :model="contactForm" label-width="80px">
        <el-form-item label="姓名">
          <el-input v-model="contactForm.name" placeholder="联系人姓名" />
        </el-form-item>
        <el-form-item label="职务">
          <el-input v-model="contactForm.title" placeholder="选填" />
        </el-form-item>
        <el-form-item label="手机">
          <el-input v-model="contactForm.mobile" placeholder="选填" />
        </el-form-item>
        <el-form-item label="邮箱">
          <el-input v-model="contactForm.email" placeholder="选填" />
        </el-form-item>
        <el-form-item label="微信">
          <el-input v-model="contactForm.wechat" placeholder="选填" />
        </el-form-item>
        <el-form-item label="主联系人">
          <el-switch v-model="contactForm.isPrimary" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="contactForm.remark" type="textarea" :rows="2" maxlength="200" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="contactDialog = false">取消</el-button>
        <el-button type="primary" @click="saveContact">保存</el-button>
      </template>
    </el-dialog>

    <!-- 原始需求编辑 -->
    <el-dialog
      v-model="reqDialog"
      :title="reqEditingId ? '编辑原始需求' : '新增原始需求'"
      width="min(720px, 94vw)"
      align-center
      :close-on-click-modal="false"
    >
      <div v-if="reqEditingId" class="dialog-id">
        <span class="dialog-avatar" aria-hidden="true">
          {{ (reqForm.reqName || '需').slice(0, 1) }}
        </span>
        <div class="dialog-id-meta">
          <div class="dialog-id-line">
            <span class="dialog-id-name">{{ reqForm.reqName || '未命名' }}</span>
            <el-tag :type="priorityTagType(reqForm.priority)" size="small" effect="plain">
              {{ reqPriorityLabel(reqForm.priority) }}
            </el-tag>
            <el-tag :type="reqStatusTagType(reqForm.status)" size="small">
              {{ reqStatusLabel(reqForm.status) }}
            </el-tag>
          </div>
          <div class="dialog-id-sub">
            {{ reqForm.reqCode || '暂无编码' }}
            <span class="dot">·</span>{{ userName(reqForm.ownerUserId) }}
          </div>
        </div>
      </div>

      <div class="form-section-title">基本信息</div>
      <!-- 标签比商机长（期望完成时间/期望上线时间），加宽标签避免折行 -->
      <el-form :model="reqForm" label-width="112px" class="form-grid">
        <el-form-item label="需求名称">
          <el-input v-model="reqForm.reqName" maxlength="200" placeholder="如 客户要求增加移动端审批" />
        </el-form-item>
        <el-form-item label="所属客户">
          <el-select
            v-model="reqForm.customerId"
            filterable
            clearable
            placeholder="可空，先记需求后补客户"
          >
            <template #prefix>
              <el-icon><Search :size="14" /></el-icon>
            </template>
            <el-option
              v-for="item in reqCustomerOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="需求来源">
          <el-input v-model="reqForm.source" placeholder="如 客户直接提出 / 招标 / 内部规划" />
        </el-form-item>
        <el-form-item label="优先级">
          <el-select v-model="reqForm.priority" placeholder="选择优先级">
            <el-option
              v-for="item in dictOptions('dict_req_priority', reqPriorityFallback)"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="期望完成时间">
          <el-date-picker
            v-model="reqForm.expectFinishDate"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="客户期望完成日期"
          />
        </el-form-item>
        <el-form-item label="期望上线时间">
          <el-date-picker
            v-model="reqForm.expectLaunchDate"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="客户期望上线日期"
          />
        </el-form-item>
        <el-form-item label="预估金额">
          <el-input-number
            v-model="reqForm.expectAmount"
            :min="0"
            :precision="2"
            :step="1"
            controls-position="right"
          >
            <template #suffix>
              <span class="amount-unit">万元</span>
            </template>
          </el-input-number>
        </el-form-item>
        <el-form-item v-if="reqEditingId" label="当前状态">
          <el-select v-model="reqForm.status" placeholder="选择状态">
            <el-option
              v-for="item in dictOptions('dict_req_status', reqStatusFallback)"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="需求" class="span-2">
          <el-input
            v-model="reqForm.requirement"
            type="textarea"
            :rows="8"
            maxlength="1000"
            show-word-limit
            placeholder="客户原话、功能范围、交付要求、关键时间节点…"
          />
        </el-form-item>
      </el-form>

      <div class="form-section-title">需求文件</div>
      <div
        class="req-drop-zone"
        :class="{ 'is-dragover': reqDragActive, 'is-uploading': reqUploading }"
        @dragenter.prevent="onReqDragEnter"
        @dragover.prevent
        @dragleave.prevent="onReqDragLeave"
        @drop.prevent="onReqDrop"
      >
        <el-upload
          class="req-drop"
          drag
          multiple
          action="#"
          :show-file-list="false"
          :disabled="reqUploading"
          :http-request="doReqUpload"
        >
          <div v-loading="reqUploading" class="req-drop-text">
            <b v-if="reqDragActive">松开鼠标即可上传</b>
            <b v-else-if="reqUploading">正在上传，请稍候…</b>
            <b v-else>把需求文件拖到这里，或点击选择</b>
            <span v-if="!reqDragActive && !reqUploading">
              {{
                reqEditingId
                  ? '支持 pdf / word / excel / 图片 / 压缩包，单文件 ≤ 20MB'
                  : '先选好文件，保存需求后自动上传'
              }}
            </span>
          </div>
        </el-upload>
      </div>
      <ul v-if="reqPendingFiles.length" class="req-file-list">
        <li v-for="(file, index) in reqPendingFiles" :key="`${file.name}-${index}`">
          <span class="req-file-name" :title="file.name">{{ file.name }}</span>
          <span class="req-file-meta">{{ fileSizeText(file.size) }} · 待上传</span>
          <el-button link type="danger" size="small" @click="removePendingReqFile(index)">
            移除
          </el-button>
        </li>
      </ul>
      <ul v-if="reqFiles.length" v-loading="reqFileLoading" class="req-file-list">
        <li v-for="item in reqFiles" :key="item.fileId">
          <span class="req-file-name" :title="item.fileName">{{ item.fileName }}</span>
          <span class="req-file-meta">{{ fileSizeText(item.size) }} · {{ item.uploader || '—' }}</span>
          <el-button link type="primary" size="small" @click="downloadReqFile(item)">下载</el-button>
          <el-button v-if="canReq" link type="danger" size="small" @click="removeReqFile(item)">
            删除
          </el-button>
        </li>
      </ul>

      <template #footer>
        <div class="dialog-footer">
          <span class="form-tip">需求名称必填；客户可以后补，附件保存后仍可继续上传。</span>
          <div class="dialog-actions">
            <el-button @click="reqDialog = false">取消</el-button>
            <el-button type="primary" :loading="reqUploading" @click="saveReq">保存</el-button>
          </div>
        </div>
      </template>
    </el-dialog>

    <!-- 原始需求只读详情 -->
    <el-drawer v-model="reqDetailVisible" title="原始需求详情" size="min(560px, 94vw)">
      <div v-loading="reqDetailLoading" class="detail">
        <div class="detail-head">
          <div>
            <h3>{{ reqDetail.reqName || '未命名需求' }}</h3>
            <p class="detail-meta">
              {{ reqDetail.reqCode || '暂无编码' }}
              <span class="dot">·</span>{{ reqDetail.ownerName || userName(reqDetail.ownerUserId) }}
            </p>
          </div>
          <div class="detail-tags">
            <el-tag :type="priorityTagType(reqDetail.priority)" size="small" effect="plain">
              {{ reqPriorityLabel(reqDetail.priority) }}
            </el-tag>
            <el-tag :type="reqStatusTagType(reqDetail.status)" size="small">
              {{ reqStatusLabel(reqDetail.status) }}
            </el-tag>
          </div>
        </div>

        <div class="metrics">
          <div class="metric">
            <span>预估金额</span>
            <b>¥{{ money(Number(reqDetail.expectAmount || 0)) }}</b>
          </div>
          <div class="metric">
            <span>客户</span>
            <b :title="reqDetail.customerName">{{ reqDetail.customerName || '未关联' }}</b>
          </div>
          <div class="metric">
            <span>来源</span>
            <b :title="reqDetail.source">{{ reqDetail.source || '—' }}</b>
          </div>
          <div class="metric">
            <span>负责人</span>
            <b>{{ reqDetail.ownerName || userName(reqDetail.ownerUserId) }}</b>
          </div>
        </div>

        <section class="detail-section">
          <h4>期望时间</h4>
          <div class="req-time-grid">
            <div class="req-time-item">
              <span>期望完成</span>
              <b :class="{ 'is-empty': !reqDetail.expectFinishDate }">
                {{ reqDetail.expectFinishDate || '未设置' }}
              </b>
            </div>
            <div class="req-time-item">
              <span>期望上线</span>
              <b :class="{ 'is-empty': !reqDetail.expectLaunchDate }">
                {{ reqDetail.expectLaunchDate || '未设置' }}
              </b>
            </div>
          </div>
        </section>

        <section class="detail-section">
          <h4>需求说明</h4>
          <p class="detail-text" :class="{ 'is-empty': !reqDetail.requirement }">
            {{ reqDetail.requirement || '暂无需求说明' }}
          </p>
        </section>

        <section class="detail-section">
          <h4>关联项目（{{ reqDetailProjects.length }}）</h4>
          <div v-if="reqDetailProjects.length" class="req-projects">
            <div
              v-for="item in reqDetailProjects"
              :key="String(item.id)"
              class="req-project-row"
              @click="openReqProject(item)"
            >
              <div class="project-row-main">
                <span class="project-row-name">{{ item.projectName || '未命名项目' }}</span>
                <span class="project-row-code">{{ item.projectCode }}</span>
              </div>
              <div class="project-row-meta">
                <el-tag size="small" :type="projectStatusMeta(item.status).type">
                  {{ projectStatusMeta(item.status).label }}
                </el-tag>
                <span class="project-row-pm">负责人 {{ item.pmName || '—' }}</span>
              </div>
            </div>
          </div>
          <p v-else class="detail-empty">暂无关联项目</p>
        </section>

        <section class="detail-section">
          <h4>附件</h4>
          <ul v-if="reqDetailFiles.length" class="req-file-list">
            <li v-for="item in reqDetailFiles" :key="item.fileId">
              <span class="req-file-name" :title="item.fileName">{{ item.fileName }}</span>
              <span class="req-file-meta">
                {{ fileSizeText(item.size) }} · {{ item.uploader || '—' }}
              </span>
              <el-button link type="primary" size="small" @click="downloadReqFile(item)">
                下载
              </el-button>
            </li>
          </ul>
          <p v-else class="detail-empty">暂无附件</p>
        </section>
      </div>
      <template v-if="canManageReqRow(reqDetail) || canConvertReq(reqDetail)" #footer>
        <el-button v-if="canManageReqRow(reqDetail)" @click="editReqFromDetail">编辑</el-button>
        <el-button v-if="canConvertReq(reqDetail)" type="primary" @click="openConvertRequirement(reqDetail)">
          转项目
        </el-button>
      </template>
    </el-drawer>

    <!-- 关联项目摘要（只读弹窗：阶段 + 成员） -->
    <el-dialog
      v-model="reqProjectVisible"
      title="项目摘要"
      width="min(640px, 94vw)"
      append-to-body
    >
      <div v-loading="reqProjectLoading" class="req-project-summary">
        <template v-if="reqProjectDetail">
          <div class="rps-head">
            <div class="rps-head-main">
              <h3>{{ reqProjectDetail.projectName || '未命名项目' }}</h3>
              <span class="project-row-code">{{ reqProjectDetail.projectCode }}</span>
            </div>
            <div class="rps-tags">
              <el-tag size="small" :type="projectStatusMeta(reqProjectDetail.status).type">
                {{ projectStatusMeta(reqProjectDetail.status).label }}
              </el-tag>
              <el-tag
                size="small"
                :type="healthMeta(reqProjectDetail.health).type"
                effect="plain"
              >
                {{ healthMeta(reqProjectDetail.health).label }}
              </el-tag>
            </div>
          </div>
          <div class="rps-meta">
            <span>负责人 {{ reqProjectDetail.pmName || '—' }}</span>
            <span>整体进度 {{ toNumber(reqProjectDetail.progress).toFixed(1) }}%</span>
            <span v-if="reqProjectDetail.planStart || reqProjectDetail.planEnd">
              计划 {{ reqProjectDetail.planStart || '—' }} ~ {{ reqProjectDetail.planEnd || '—' }}
            </span>
          </div>
          <el-progress
            :percentage="clampPercent(reqProjectDetail.progress)"
            :stroke-width="8"
            :show-text="false"
          />

          <section class="rps-section">
            <h4>阶段进度（{{ reqProjectDetail.stages?.length || 0 }}）</h4>
            <div v-if="reqProjectDetail.stages?.length" class="rps-stages">
              <div
                v-for="stage in reqProjectDetail.stages"
                :key="String(stage.id)"
                class="rps-stage"
              >
                <div class="rps-stage-top">
                  <b :title="stage.stageName">{{ stage.stageName || '未命名阶段' }}</b>
                  <span>
                    {{ stage.ownerName || '未指定负责人' }} ·
                    {{ toNumber(stage.progress).toFixed(1) }}%
                  </span>
                </div>
                <el-progress
                  :percentage="clampPercent(stage.progress)"
                  :stroke-width="6"
                  :show-text="false"
                />
                <p class="rps-stage-date">
                  {{ stage.planStart || '—' }} ~ {{ stage.planEnd || '—' }}
                </p>
              </div>
            </div>
            <el-empty v-else description="暂无阶段" :image-size="50" />
          </section>

          <section class="rps-section">
            <h4>项目成员（{{ reqProjectDetail.members?.length || 0 }}）</h4>
            <div v-if="reqProjectDetail.members?.length" class="rps-members">
              <span
                v-for="member in reqProjectDetail.members"
                :key="String(member.userId)"
                class="rps-member"
              >
                <b :title="member.realName">{{ member.realName || '未知成员' }}</b>
                <small>{{ member.roleText || '成员' }}</small>
              </span>
            </div>
            <p v-else class="detail-empty">暂无项目成员</p>
          </section>
        </template>
      </div>
      <template #footer>
        <el-button @click="reqProjectVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <!-- 商机编辑 -->
    <el-dialog
      v-model="oppDialog"
      :title="oppEditingId ? '编辑商机' : '新增商机'"
      width="min(720px, 94vw)"
      top="5vh"
      :close-on-click-modal="false"
    >
      <div v-if="oppEditingId" class="dialog-id">
        <span class="dialog-avatar" aria-hidden="true">
          {{ (oppForm.oppName || '商').slice(0, 1) }}
        </span>
        <div class="dialog-id-meta">
          <div class="dialog-id-line">
            <span class="dialog-id-name">{{ oppForm.oppName || '未命名' }}</span>
            <el-tag :type="stageTagType(oppForm.stage)" size="small">
              {{ oppStageLabel(oppForm.stage) }}
            </el-tag>
            <el-tag :type="statusTagType(oppForm.status)" size="small">
              {{ oppStatusLabel(oppForm.status) }}
            </el-tag>
          </div>
          <div class="dialog-id-sub">
            {{ oppForm.oppCode || '暂无编码' }}
            <span class="dot">·</span>{{ userName(oppForm.ownerUserId) }}
          </div>
        </div>
      </div>

      <div class="form-section-title">基本信息</div>
      <el-form :model="oppForm" label-width="92px" class="form-grid">
        <el-form-item label="商机名称">
          <el-input v-model="oppForm.oppName" placeholder="如 XX 公司 PMS 实施" />
        </el-form-item>
        <el-form-item label="所属客户">
          <div class="customer-picker">
            <el-select
              v-model="oppForm.customerId"
              class="customer-picker-select"
              filterable
              clearable
              placeholder="搜索客户名称"
            >
              <template #prefix>
                <el-icon><Search :size="14" /></el-icon>
              </template>
              <el-option
                v-for="item in oppCustomerOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
            <el-button
              v-if="canCustomer"
              link
              type="primary"
              :icon="Plus"
              class="customer-picker-create"
              @click="quickCreateCustomer"
            >
              新建
            </el-button>
          </div>
        </el-form-item>
        <el-form-item label="来源">
          <el-input v-model="oppForm.source" placeholder="如 官网 / 转介绍 / 展会" />
        </el-form-item>
        <el-form-item label="竞争对手">
          <el-input
            v-model="oppForm.competitor"
            maxlength="200"
            placeholder="如 A 公司、B 公司（可写多家）"
          />
        </el-form-item>
        <el-form-item label="备注" class="span-2">
          <el-input
            v-model="oppForm.remark"
            type="textarea"
            :rows="3"
            maxlength="500"
            show-word-limit
            placeholder="如 需驻场 2 人 6 个月、客户要求 12 月上线、关键决策人态度…"
          />
        </el-form-item>
      </el-form>

      <div class="form-section-title">招标与产品</div>
      <el-form :model="oppForm" label-width="92px" class="form-grid">
        <el-form-item label="招标时间">
          <el-date-picker
            v-model="oppForm.bidDate"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="选择招标日期"
          />
        </el-form-item>
        <el-form-item label="上线时间">
          <el-date-picker
            v-model="oppForm.launchDate"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="计划上线日期"
          />
        </el-form-item>
        <el-form-item label="招标金额">
          <!-- 录入单位是万元：步进 1 就是「加 1 万」，落库时 ×10000 换算成元 -->
          <el-input-number
            v-model="oppForm.expectAmount"
            :min="0"
            :precision="2"
            :step="1"
            controls-position="right"
          >
            <template #suffix>
              <!-- 悬停「万元」看折合元，避免多一行提示把表单行高撑歪 -->
              <el-tooltip
                :content="`折合 ${Math.round(Number(oppForm.expectAmount || 0) * 10000).toLocaleString('zh-CN')} 元`"
                :disabled="!Number(oppForm.expectAmount)"
                placement="top"
              >
                <span class="amount-unit">万元</span>
              </el-tooltip>
            </template>
          </el-input-number>
        </el-form-item>
        <el-form-item label="赢率(%)">
          <el-input-number
            v-model="oppForm.winRate"
            :min="0"
            :max="100"
            :precision="1"
            controls-position="right"
          />
        </el-form-item>
        <el-form-item label="当前阶段">
          <el-select v-model="oppForm.stage" placeholder="选择阶段">
            <el-option
              v-for="item in dictOptions('dict_opp_stage', oppStageFallback)"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item v-if="oppEditingId" label="当前状态">
          <el-select v-model="oppForm.status" placeholder="选择状态">
            <el-option
              v-for="item in dictOptions('dict_opp_status', oppStatusFallback)"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="产品线" class="span-2">
          <el-select
            v-model="oppForm.productLines"
            multiple
            filterable
            collapse-tags
            :max-collapse-tags="3"
            collapse-tags-tooltip
            placeholder="选择产品线（来自产品列表，可多选；没有对应产品选「其他」）"
          >
            <el-option
              v-for="item in productLineOptions"
              :key="item"
              :label="item"
              :value="item"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="钱龙优势" class="span-2">
          <el-input
            v-model="oppForm.advantage"
            type="textarea"
            :rows="2"
            maxlength="1000"
            show-word-limit
            placeholder="相对竞品的差异化优势、客户认可点、可复用的标杆案例…"
          />
        </el-form-item>
        <el-form-item
          v-if="oppEditingId && oppForm.status === 'LOST'"
          label="输单原因"
          class="span-2"
        >
          <el-input v-model="oppForm.lostReason" placeholder="记录丢单原因，便于复盘" />
        </el-form-item>
      </el-form>

      <template #footer>
        <div class="dialog-footer">
          <span class="form-tip">
            未输单、未转化的商机可直接转为项目，转化后自动标记为「{{ oppStageLabel(winStage) }}」。
          </span>
          <div class="dialog-actions">
            <el-button @click="oppDialog = false">取消</el-button>
            <el-button type="primary" @click="saveOpp">保存</el-button>
          </div>
        </div>
      </template>
    </el-dialog>

    <!-- 转项目 -->
    <el-dialog
      v-model="convertDialog"
      :title="convertTitle"
      width="min(540px, 94vw)"
      :close-on-click-modal="false"
    >
      <el-alert
        type="info"
        :closable="false"
        show-icon
        :title="convertAlert"
        style="margin-bottom: 16px"
      />
      <el-form :model="convertForm" label-width="88px" class="form-grid">
        <el-form-item label="项目名称" class="span-2">
          <el-input v-model="convertForm.projectName" maxlength="50" show-word-limit />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="convertDialog = false">取消</el-button>
        <el-button type="primary" @click="doConvert">生成项目</el-button>
      </template>
    </el-dialog>

    <!-- 跟进 -->
    <el-drawer
      v-model="followDrawer"
      :title="`跟进 · ${followOpp.oppName || ''}`"
      size="min(620px, 94vw)"
    >
      <div class="detail">
        <div class="detail-head">
          <div>
            <h3>{{ followOpp.oppName || '未命名商机' }}</h3>
            <p class="detail-meta">
              {{ followOpp.oppCode || '暂无编码' }}
              <span class="dot">·</span>{{ followOpp.customerName || '未关联客户' }}
            </p>
          </div>
          <div class="detail-tags">
            <el-tag :type="stageTagType(followOpp.stage)" size="small">
              {{ oppStageLabel(followOpp.stage) }}
            </el-tag>
            <el-tag :type="statusTagType(followOpp.status)" size="small">
              {{ oppStatusLabel(followOpp.status) }}
            </el-tag>
          </div>
        </div>

        <div class="metrics">
          <div class="metric">
            <span>招标金额</span>
            <b>¥{{ money(followOpp.expectAmount) }}</b>
          </div>
          <div class="metric">
            <span>赢率</span>
            <b>{{ Number(followOpp.winRate || 0) }}%</b>
          </div>
          <div class="metric">
            <span>上线时间</span>
            <b>{{ followOpp.launchDate || '未设置' }}</b>
          </div>
          <div class="metric">
            <span>负责人</span>
            <b>{{ followOpp.ownerName || userName(followOpp.ownerUserId) }}</b>
          </div>
        </div>

        <section v-if="canOpp" class="detail-section">
          <h4>记录跟进</h4>
          <div class="field-grid">
            <div class="field">
              <label>跟进方式</label>
              <el-select v-model="followForm.followType" placeholder="选择方式">
                <el-option
                  v-for="item in followTypeOptions"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </el-select>
            </div>
            <div class="field">
              <label>跟进日期</label>
              <el-date-picker
                v-model="followForm.followTime"
                type="date"
                value-format="YYYY-MM-DD"
                placeholder="选择日期"
              />
            </div>
            <div class="field span-2">
              <label>下一步计划</label>
              <el-input v-model="followForm.nextPlan" placeholder="选填，例如：下周发送报价" />
            </div>
            <div class="field span-2">
              <label>跟进内容 <em>*</em></label>
              <el-input
                v-model="followForm.content"
                type="textarea"
                :rows="3"
                maxlength="500"
                show-word-limit
                placeholder="记录沟通要点、客户反馈与关键结论"
              />
            </div>
          </div>
          <div class="follow-actions">
            <el-button type="primary" :loading="followSaving" @click="saveFollow">
              添加跟进
            </el-button>
          </div>
        </section>

        <section class="detail-section">
          <h4>跟进记录</h4>
          <div v-loading="followLoading" class="timeline">
            <el-timeline v-if="follows.length">
              <el-timeline-item
                v-for="item in follows"
                :key="item.id"
                :timestamp="`${item.followTime || ''} ${item.creatorName || ''}`"
                placement="top"
              >
                <div class="follow-item">
                  <el-tag size="small" type="info" effect="plain">
                    {{ followTypeLabel(item.followType) }}
                  </el-tag>
                  <span class="follow-text">{{ item.content }}</span>
                </div>
                <div v-if="item.nextPlan" class="follow-next">下一步：{{ item.nextPlan }}</div>
                <el-button
                  v-if="canOpp"
                  link
                  type="danger"
                  size="small"
                  @click="removeFollow(item)"
                >
                  删除
                </el-button>
              </el-timeline-item>
            </el-timeline>
            <el-empty v-else description="暂无跟进记录" :image-size="64" />
          </div>
        </section>
      </div>
      <template #footer>
        <div class="drawer-footer">
          <span class="footer-spacer"></span>
          <el-button @click="followDrawer = false">关闭</el-button>
        </div>
      </template>
    </el-drawer>
  </div>
</template>

<style scoped>
/* ---------------- 概览 ---------------- */
/* 与人员看板 / 统计看板一致：四张独立卡片，各自描边圆角，不再拼成一条分隔线 */
.kpi-board {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}

.kpi-board.is-two {
  grid-template-columns: repeat(2, minmax(0, 1fr));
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

.tone-primary .kpi-icon {
  background: var(--pms-primary-weak);
  color: var(--pms-primary);
}

.tone-warning .kpi-icon {
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.tone-success .kpi-icon {
  background: var(--pms-ok-weak);
  color: var(--pms-ok);
}

/* ---------------- 列表 ---------------- */
/* 列表右上角：计数 + 刷新 + 新增（随页签切换） */
.list-side {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-left: auto;
}

.list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 14px;
}

.seg {
  display: inline-flex;
  gap: 2px;
  padding: 3px;
  border: 1px solid #e3e9f4;
  border-radius: 10px;
  background: #eef2f8;
}

.seg button {
  height: 30px;
  padding: 0 16px;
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

/* 页签上的条数：小一号、不抢主标题 */
.seg button i {
  margin-left: 6px;
  font-style: normal;
  font-size: 11.5px;
  font-variant-numeric: tabular-nums;
  color: var(--pms-text-3);
}

.seg button.is-active i {
  color: inherit;
  opacity: 0.7;
}

.list-total {
  font-size: 12.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.filter-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
}

/* Element Plus 组件根节点不带 scoped 属性，尺寸规则需用 :deep 命中 */
.filter-row :deep(.f-keyword) {
  flex: 1 1 240px;
  min-width: 180px;
  max-width: 360px;
}

.filter-row :deep(.f-customer) {
  flex: 0 0 200px;
}

.filter-row :deep(.f-status) {
  flex: 0 0 140px;
}

.filter-row :deep(.f-level) {
  flex: 0 0 130px;
}

.filter-row :deep(.el-select),
.filter-row :deep(.el-input) {
  width: 100%;
}

.filter-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  white-space: nowrap;
}

.pager {
  flex-wrap: wrap;
  row-gap: 8px;
  margin-top: 14px;
  justify-content: flex-end;
}

/* ---------------- 表格单元格 ---------------- */
.cell-stack {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.cell-main {
  overflow: hidden;
  font-size: 13px;
  line-height: 1.45;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cell-sub {
  overflow: hidden;
  font-size: 11.5px;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.cell-muted {
  color: var(--pms-text-3);
  font-size: 12.5px;
}

/* 双日期单元格：标签 + 日期两行等高，两个都为空时只留一个「—」 */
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

.cell-ellipsis {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.amount-cell {
  font-variant-numeric: tabular-nums;
  font-weight: 500;
}

/* 商机金额：输入框内标单位，折合元放悬停提示，不额外占行高 */
.amount-unit {
  margin-left: 4px;
  color: var(--pms-text-3);
  font-size: 12px;
  white-space: nowrap;
  cursor: help;
}

/* 状态标签可点开下拉直接切换 */
.tag-trigger {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  cursor: pointer;
}

.tag-trigger:hover {
  filter: brightness(0.96);
}

.tag-caret {
  opacity: 0.65;
  flex: none;
}

/* ---------------- 行内操作：统一文字按钮，和列表页保持一致 ---------------- */
.op-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 2px 6px;
}

.op-actions :deep(.el-button) {
  margin-left: 0;
}

.op-actions :deep(.el-button.is-link) {
  height: 24px;
  padding: 0 4px;
  /* 文字按钮不加任何投影/描边，避免出现淡淡的“轮廓” */
  box-shadow: none;
  background: transparent;
  border-color: transparent;
}

/* 表格里字号小，危险/成功色需要比默认再深一档才够清晰 */
.op-actions :deep(.el-button.is-link.el-button--danger:not(.is-disabled)) {
  color: #d64545;
}

.op-actions :deep(.el-button.is-link.el-button--success:not(.is-disabled)) {
  color: #3a9e5f;
}

/* 禁用态统一收敛为灰色，比淡粉更易读，也不会误认为可点 */
.op-actions :deep(.el-button.is-link.is-disabled) {
  color: #b6bcc6;
}

/* ---------------- 弹窗表单 ---------------- */
.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 18px;
}

.form-grid .span-2 {
  grid-column: 1 / -1;
}

/* 商机弹窗的客户选择：搜索图标走 el-select 的 prefix 插槽，右侧放快捷新建 */
.customer-picker {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
}

.customer-picker-select {
  flex: 1 1 auto;
  min-width: 0;
}

.customer-picker-create {
  flex: none;
}

.form-grid :deep(.el-form-item) {
  margin-bottom: 18px;
}

.form-grid :deep(.el-select),
.form-grid :deep(.el-input-number),
.form-grid :deep(.el-date-editor) {
  width: 100%;
}

.form-tip {
  margin: 2px 0 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--pms-text-3);
}

/* 需求附件：拖拽区 + 文件清单（沿用项目文档的交互习惯） */
.req-drop-zone {
  position: relative;
  border-radius: 10px;
}

.req-drop-zone :deep(.el-upload-dragger) {
  transition:
    border-color 0.18s ease,
    background 0.18s ease,
    box-shadow 0.18s ease,
    transform 0.18s ease;
}

.req-drop-zone:not(.is-uploading):hover :deep(.el-upload-dragger) {
  border-color: var(--pms-primary, #2f6bff);
  background: #f2f6ff;
}

.req-drop-zone.is-dragover :deep(.el-upload-dragger),
.req-drop-zone .req-drop :deep(.el-upload-dragger.is-dragover) {
  border-style: solid;
  border-color: var(--pms-primary, #2f6bff);
  background: #edf3ff;
  box-shadow: 0 0 0 3px rgba(53, 109, 243, 0.12);
  transform: translateY(-1px);
}

.req-drop-zone.is-dragover .req-drop-text b {
  color: var(--pms-primary-deep, #285edb);
  animation: req-drop-bounce 0.7s ease-in-out infinite alternate;
}

@keyframes req-drop-bounce {
  from {
    transform: translateY(0);
  }
  to {
    transform: translateY(-3px);
  }
}

.req-drop-zone.is-uploading :deep(.el-upload-dragger) {
  border-color: var(--pms-primary, #2f6bff);
  background: #f5f8ff;
  cursor: progress;
}

.req-drop-zone.is-uploading::after {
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
  animation: req-drop-progress 1.1s linear infinite;
  pointer-events: none;
}

@keyframes req-drop-progress {
  from {
    background-position: -60% 0;
  }
  to {
    background-position: 160% 0;
  }
}

.req-drop :deep(.el-upload) {
  display: block;
  width: 100%;
}

.req-drop :deep(.el-upload-dragger) {
  padding: 18px 16px;
  border-radius: 10px;
}

.req-drop-text {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  font-size: 12.5px;
  color: var(--pms-text-3);
}

.req-drop-text b {
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text-2);
}

.req-file-list {
  margin: 10px 0 0;
  padding: 0;
  list-style: none;
  border: 1px solid var(--pms-line);
  border-radius: 10px;
  overflow: hidden;
}

.req-file-list li {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  font-size: 12.5px;
}

.req-file-list li + li {
  border-top: 1px solid var(--pms-line);
}

.req-file-name {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--pms-text);
}

.req-file-meta {
  flex: none;
  font-variant-numeric: tabular-nums;
  color: var(--pms-text-3);
}

.form-section-title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 14px;
  font-size: 12.5px;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--pms-text-2);
}

.form-section-title::after {
  content: '';
  flex: 1;
  height: 1px;
  background: var(--pms-line);
}

.dialog-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.dialog-actions {
  display: flex;
  gap: 8px;
}

/* 编辑弹窗：顶部身份摘要 */
.dialog-id {
  display: flex;
  align-items: center;
  gap: 12px;
  padding-bottom: 16px;
  margin-bottom: 18px;
  border-bottom: 1px dashed var(--pms-line);
}

.dialog-avatar {
  flex: none;
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border-radius: 12px;
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
  font-size: 17px;
  font-weight: 600;
}

.dialog-id-meta {
  min-width: 0;
}

.dialog-id-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.dialog-id-name {
  font-size: 15px;
  font-weight: 600;
  color: var(--pms-text);
}

.dialog-id-sub {
  margin-top: 3px;
  overflow: hidden;
  font-size: 12px;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dialog-id-sub .dot {
  margin: 0 5px;
  color: #c3c9d4;
}

/* ---------------- 抽屉 ---------------- */
.detail {
  padding: 4px 20px 24px;
}

/* 原始需求列表：整行可打开只读详情 */
.req-table :deep(.el-table__row) {
  cursor: pointer;
}

/* 原始需求只读详情：与日志详情保持一致的单层排布 */
.req-time-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.req-time-item {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  padding: 10px 12px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
}

.req-time-item span {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.req-time-item b {
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.req-time-item b.is-empty {
  font-weight: 500;
  color: var(--pms-text-3);
}

.detail-text {
  margin: 0;
  padding: 10px 12px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
  font-size: 13px;
  line-height: 1.7;
  color: var(--pms-text-2);
  white-space: pre-wrap;
  word-break: break-word;
}

.detail-text.is-empty {
  color: var(--pms-text-3);
}

.detail-empty {
  margin: 0;
  font-size: 13px;
  color: var(--pms-text-3);
}

.req-projects {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.req-project-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease;
}

.req-project-row:hover {
  border-color: var(--pms-primary);
  background: #f7faff;
}

.project-row-main {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.project-row-name {
  overflow: hidden;
  font-size: 13px;
  font-weight: 500;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.project-row-code {
  flex: none;
  font-size: 11.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.project-row-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: none;
}

.project-row-pm {
  font-size: 12px;
  color: var(--pms-text-2);
}

/* 关联项目摘要弹窗 */
.req-project-summary {
  min-height: 120px;
  max-height: min(68vh, 640px);
  overflow-y: auto;
  padding-right: 4px;
}

.rps-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.rps-head-main {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}

.rps-head h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--pms-text);
}

.rps-tags {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: none;
}

.rps-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  margin: 8px 0 10px;
  font-size: 12px;
  color: var(--pms-text-3);
}

.rps-section {
  margin-top: 16px;
}

.rps-section h4 {
  margin: 0 0 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
}

.rps-stages {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.rps-stage {
  padding: 9px 11px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
}

.rps-stage-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
  font-size: 12.5px;
}

.rps-stage-top b {
  overflow: hidden;
  font-weight: 600;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rps-stage-top span {
  flex: none;
  font-size: 12px;
  color: var(--pms-text-3);
}

.rps-stage-date {
  margin: 6px 0 0;
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.rps-members {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
  gap: 8px;
}

.rps-member {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 10px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
}

.rps-member b {
  overflow: hidden;
  font-size: 13px;
  font-weight: 500;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rps-member small {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.detail-section .req-file-list {
  margin-top: 0;
}

.detail-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}

.detail-head > div:first-child {
  min-width: 0;
}

.detail-head h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--pms-text);
}

.detail-meta {
  margin: 5px 0 0;
  font-size: 12px;
  color: var(--pms-text-3);
}

.detail-meta .dot {
  margin: 0 6px;
  color: #c3c9d4;
}

.detail-tags {
  flex: none;
  display: flex;
  align-items: center;
  gap: 6px;
}

.metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin: 0 0 18px;
}

.metric {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  padding: 10px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
}

.metric span {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.metric b {
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.detail-section {
  margin-top: 18px;
}

.detail-section h4 {
  margin: 0 0 10px;
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
}

.field-grid {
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

.field.span-2 {
  grid-column: span 2;
}

.field > label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--pms-label);
}

.field > label em {
  margin-left: 2px;
  font-style: normal;
  color: var(--el-color-danger);
}

.field :deep(.el-select),
.field :deep(.el-date-editor) {
  width: 100%;
}

.follow-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 14px;
}

.timeline {
  min-height: 80px;
}

.follow-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-size: 13px;
  line-height: 1.65;
  color: var(--pms-text-2);
}

.follow-text {
  word-break: break-word;
}

.follow-next {
  margin-top: 4px;
  font-size: 12px;
  color: var(--pms-text-3);
}

.drawer-footer {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  width: 100%;
}

.footer-tip {
  font-size: 12px;
  color: var(--pms-text-3);
}

.footer-spacer {
  flex: 1;
}

@media (max-width: 900px) {
  .kpi-board {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 768px) {
  .list-side {
    width: 100%;
    margin-left: 0;
    flex-wrap: wrap;
  }

  .filter-row > * {
    flex: 1 1 100%;
    min-width: 0;
  }

  .filter-row :deep(.f-keyword),
  .filter-row :deep(.f-customer),
  .filter-row :deep(.f-status),
  .filter-row :deep(.f-level) {
    flex: 1 1 100%;
    min-width: 0;
    max-width: none;
  }

  .filter-actions {
    width: 100%;
    margin-left: 0;
    justify-content: flex-end;
  }

  .form-grid,
  .field-grid {
    grid-template-columns: 1fr;
  }

  .form-grid .span-2,
  .field.span-2 {
    grid-column: auto;
  }

  .metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .detail {
    padding: 4px 14px 20px;
  }

  .detail-head {
    flex-direction: column;
  }

  .dialog-footer {
    flex-direction: column;
    align-items: stretch;
    gap: 10px;
  }

  .dialog-actions {
    justify-content: flex-end;
  }

  .req-time-grid {
    grid-template-columns: 1fr;
  }

  .pager {
    justify-content: center;
  }
}
</style>
