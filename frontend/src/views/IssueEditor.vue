<script setup lang="ts">
import { computed, inject, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowLeft, ChevronDown, CloudUpload, Download } from 'lucide-vue-next'
import RichTextEditor from '@/components/RichTextEditor.vue'
import {
  createIssue,
  deleteIssueFile,
  downloadIssueFile,
  issueAttachmentUrl,
  issueDetail,
  issueOptions,
  listMembers,
  updateIssue,
  uploadIssueFile,
  type IssueAttachment,
  type IssueFormOptions
} from '@/api'
import {
  applyImageUrls,
  buildSaveHtml,
  fillPendingImages,
  inlineImageIds,
  plainToHtml,
  sanitizeHtml
} from '@/utils/richText'
import { useUserStore } from '@/stores/user'
import { goBackOr } from '@/utils/navigation'

defineOptions({ name: 'IssueEditor' })

const route = useRoute()
const router = useRouter()
const store = useUserStore()

const issueType = computed(() => String(route.meta.issueType || 'BUG'))
const isProd = computed(() => issueType.value === 'PROD')
const issueId = computed(() => String(route.params.id || ''))
const isEdit = computed(() => Boolean(issueId.value))
const listPath = computed(() => (isProd.value ? '/prod-issues' : '/bugs'))
const kindLabel = computed(() => (isProd.value ? '生产问题' : 'Bug'))
const detailPath = (id: string) => `${listPath.value}/${id}`

type Tone = 'info' | 'success' | 'warning' | 'danger'
/** 严重程度 / 优先级：颜色与列表页的标签口径保持一致 */
const SEVERITY: Record<string, { label: string; tone: Tone }> = {
  LOW: { label: '低', tone: 'info' },
  MEDIUM: { label: '中', tone: 'warning' },
  HIGH: { label: '高', tone: 'danger' },
  URGENT: { label: '紧急', tone: 'danger' }
}
const PRIORITY: Record<string, { label: string; tone: Tone }> = {
  LOW: { label: '低', tone: 'info' },
  MEDIUM: { label: '中', tone: 'warning' },
  HIGH: { label: '高', tone: 'danger' }
}
const severityTone = (value: string) => (SEVERITY[value] || SEVERITY.MEDIUM).tone
const priorityTone = (value: string) => (PRIORITY[value] || PRIORITY.MEDIUM).tone
const CLOSED_STATUSES = new Set(['CLOSED', 'TERMINATED'])

const editorRef = ref<InstanceType<typeof RichTextEditor>>()
const loading = ref(false)
const saving = ref(false)
const uploading = ref(false)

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

/** 本地日期时间（YYYY-MM-DD HH:mm:ss），发现时间默认当前时刻。 */
const nowDateTime = () => {
  const d = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

/** 后端可能返回 ISO（带 T）或旧日期，统一成 datetime 选择器需要的格式。 */
const normalizeDateTime = (value: unknown) => {
  const text = String(value || '').replace('T', ' ').trim()
  if (!text) return ''
  if (/^\d{4}-\d{2}-\d{2}$/.test(text)) return `${text} 00:00:00`
  return text.slice(0, 19)
}

const form = reactive({
  projectId: '',
  productId: '',
  productVersion: '',
  title: '',
  description: '',
  severity: 'MEDIUM',
  priority: 'MEDIUM',
  ownerId: '',
  foundDate: nowDateTime(),
  expectFinishDate: '',
  remark: '',
  rejectable: false,
  notifyOwner: true
})

/* 负责人下拉：项目成员优先，其余人员放第二组 */
const projectMembers = ref<{ id: string; name: string }[]>([])
const loadProjectMembers = async (projectId: string) => {
  if (!projectId) {
    projectMembers.value = []
    return
  }
  try {
    const rows = (await listMembers(projectId)) as unknown as Record<string, unknown>[]
    projectMembers.value = (Array.isArray(rows) ? rows : [])
      .filter((row) => row.userId && !row.userMissing)
      .map((row) => ({
        id: String(row.userId),
        name: String(row.realName || row.username || row.userId)
      }))
  } catch {
    projectMembers.value = []
  }
}
const memberIds = computed(() => new Set(projectMembers.value.map((item) => item.id)))
const otherUsers = computed(() =>
  options.value.users.filter((item) => !memberIds.value.has(String(item.id)))
)

const selectedProject = computed(
  () => options.value.projects.find((item) => String(item.id) === String(form.projectId)) || null
)
/** 选中的项目是否已结项：结项后问题归属要转到产品 */
const projectClosed = computed(
  () =>
    Boolean(selectedProject.value) &&
    CLOSED_STATUSES.has(String(selectedProject.value?.status || ''))
)
/** 生产问题的「关联产品」何时必填：没选项目，或项目已结束 */
const productRequired = computed(() => isProd.value && (!form.projectId || projectClosed.value))

/**
 * 能否修改提报内容（标题 / 描述 / 归属 / 严重程度 / 发现日期）。
 * 与后端一致：提报人和问题管理员可以，负责人只能改负责人、优先级、预计完成时间、备注。
 */
const reporterId = ref('')
const ownerId = ref('')
const issueStatus = ref('')
const canEditContent = computed(
  () =>
    !isEdit.value ||
    options.value.canManage ||
    (Boolean(reporterId.value) && reporterId.value === String(store.profile?.id || ''))
)
/** 预计完成时间由负责人填写/调整；未指派时提报人可临时填，关闭后锁定。 */
const canEditExpect = computed(() => {
  if (!isEdit.value || issueStatus.value === 'CLOSED') return false
  const me = String(store.profile?.id || '')
  if (options.value.canManage) return true
  if (ownerId.value) return ownerId.value === me
  return Boolean(reporterId.value) && reporterId.value === me
})
const projectLabel = (item: { projectName: string; projectCode: string; status?: string }) =>
  `${item.projectName}（${item.projectCode}）${
    CLOSED_STATUSES.has(String(item.status || '')) ? ' · 已结束' : ''
  }`

const isClosedProject = (item: { status?: string }) =>
  CLOSED_STATUSES.has(String(item.status || ''))
const openProjects = computed(() => options.value.projects.filter((item) => !isClosedProject(item)))
const closedProjects = computed(() => options.value.projects.filter((item) => isClosedProject(item)))

/**
 * Bug 只能挂未结束的项目（后台规则：项目已结束必须同时关联产品，而 Bug 没有产品字段），
 * 所以这里直接不给已结束的项目，避免选完保存才报错。
 * 编辑历史 Bug 时项目可能已经结束，仍然要把当前值补回来，否则下拉会显示成裸 ID。
 */
const bugProjectChoices = computed(() => {
  const current = options.value.projects.find(
    (item) => String(item.id) === String(form.projectId) && isClosedProject(item)
  )
  return current ? [current, ...openProjects.value] : openProjects.value
})

/* ------------------------------ 图片与附件 ------------------------------ */

/** 新建态还没有问题 ID：内嵌图先本地预览，占位序号对应这个待上传队列 */
interface PendingImage {
  file: File
  url: string
  index: number
}
const pendingImages = ref<PendingImage[]>([])
const pendingDocs = ref<{ file: File; name: string; size: number }[]>([])
const existingAttachments = ref<IssueAttachment[]>([])
const canUpload = ref(true)

const IMAGE_EXT = /\.(png|jpe?g|gif|webp|bmp|svg)$/i
const looksLikeImage = (file: File) =>
  String(file.type || '').startsWith('image/') || IMAGE_EXT.test(file.name || '')

const sizeText = (size: number) => {
  if (!size) return '—'
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

/**
 * 粘贴的截图浏览器一律给 image.png，落库前按时间重命名，
 * 否则项目「文档」页签里会堆满同名图片，分不清哪张是哪张。
 */
const uploadName = (file: File) => {
  const name = String(file.name || '')
  if (name && !/^image\.(png|jpe?g|gif|webp|bmp)$/i.test(name)) return name
  const ext = (name.match(/\.([a-z0-9]+)$/i)?.[1] || 'png').toLowerCase()
  const now = new Date()
  const pad = (value: number) => String(value).padStart(2, '0')
  const stamp = `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(
    now.getHours()
  )}${pad(now.getMinutes())}${pad(now.getSeconds())}`
  return `截图-${stamp}.${ext}`
}

const uploadOne = async (id: string, file: File) => {
  const data = new FormData()
  data.append('file', file, uploadName(file))
  return uploadIssueFile(id, data)
}

/** 编辑器里粘/拖/选了图片 */
const onEditorImage = async (file: File) => {
  if (!canUpload.value) {
    ElMessage.warning('仅项目成员、提报人或负责人可上传附件')
    return
  }
  if (isEdit.value) {
    uploading.value = true
    try {
      const saved = await uploadOne(issueId.value, file)
      const url = URL.createObjectURL(file)
      editorRef.value?.insertImage({ url, fileId: String(saved.fileId) })
      await refreshAttachments()
    } catch {
      /* 错误提示由请求拦截器统一弹出 */
    } finally {
      uploading.value = false
    }
    return
  }
  const index = pendingImages.value.length
  pendingImages.value.push({ file, url: URL.createObjectURL(file), index })
  editorRef.value?.insertImage({ url: pendingImages.value[index].url, pending: index })
}

/* ------------------------------ 描述模板（个人级，保存在本机浏览器） ------------------------------ */
interface DescriptionTemplate {
  id: string
  name: string
  html: string
  updatedAt: number
}

const DESC_TPL_LIMIT = 20
const BUILTIN_ISSUE_TPL: DescriptionTemplate = {
  id: 'builtin_issue_general',
  name: '通用问题模板',
  html:
    '<p><strong>问题现象</strong>：</p><p><br></p>' +
    '<p><strong>复现步骤</strong>：</p><p><br></p>' +
    '<p><strong>期望结果</strong>：</p><p><br></p>' +
    '<p><strong>影响范围</strong>：</p><p><br></p>',
  updatedAt: 0
}
const tplManageVisible = ref(false)
const descTemplates = ref<DescriptionTemplate[]>([])

/** 按账号分开存，同一浏览器切换账号不会串模板 */
const templatesKey = () => `pms_issue_desc_templates_${store.profile?.id || 'anon'}`
const seededKey = () => `pms_issue_desc_tpl_seeded_${store.profile?.id || 'anon'}`

/** 只补一次通用模板（追加在末尾，不顶掉已有模板）；用户删掉后靠标记避免刷新又复活 */
const seedBuiltinTemplate = () => {
  try {
    if (localStorage.getItem(seededKey()) === '1') return
    const exists = descTemplates.value.some(
      (item) => item.id === BUILTIN_ISSUE_TPL.id || item.name === BUILTIN_ISSUE_TPL.name
    )
    if (!exists && descTemplates.value.length < DESC_TPL_LIMIT) {
      descTemplates.value = [...descTemplates.value, { ...BUILTIN_ISSUE_TPL }]
      persistTemplates()
    }
    localStorage.setItem(seededKey(), '1')
  } catch {
    /* 本地存储不可用时仅保留当前内存展示 */
  }
}

const loadTemplates = () => {
  try {
    const raw = localStorage.getItem(templatesKey())
    const saved: unknown = raw ? JSON.parse(raw) : []
    if (!Array.isArray(saved)) {
      descTemplates.value = []
      seedBuiltinTemplate()
      return
    }
    descTemplates.value = saved
      .filter(
        (item): item is DescriptionTemplate =>
          Boolean(item) &&
          typeof item === 'object' &&
          typeof (item as DescriptionTemplate).id === 'string' &&
          typeof (item as DescriptionTemplate).name === 'string' &&
          typeof (item as DescriptionTemplate).html === 'string'
      )
      .map((item) => ({
        id: item.id,
        name: item.name,
        html: sanitizeHtml(item.html).replace(/<img\b[^>]*>/gi, ''),
        updatedAt: Number(item.updatedAt) || 0
      }))
      .sort((a, b) => b.updatedAt - a.updatedAt)
    seedBuiltinTemplate()
  } catch {
    descTemplates.value = []
  }
}

const persistTemplates = () => {
  try {
    localStorage.setItem(templatesKey(), JSON.stringify(descTemplates.value))
  } catch {
    ElMessage.warning('浏览器本地存储不可用，模板未能保存')
  }
}

const htmlText = (html: string) => {
  const box = document.createElement('div')
  box.innerHTML = html
  return (box.textContent || '').trim()
}

const descriptionHasContent = () => {
  const html = String(form.description || '')
  return /<img\b/i.test(html) || Boolean(htmlText(html))
}

const templatePreview = (html: string) => {
  const text = htmlText(html).replace(/\s+/g, ' ')
  return text.length > 42 ? `${text.slice(0, 42)}…` : text || '（空模板）'
}

/** 保存当前描述为模板：只保留文字结构，截图不随模板保存 */
const saveDescriptionTemplate = async () => {
  if (!canEditContent.value) return
  const html = sanitizeHtml(String(form.description || ''))
    .replace(/<img\b[^>]*>/gi, '')
    .trim()
  if (!htmlText(html)) {
    ElMessage.warning('请先填写描述内容（图片不会保存到模板）')
    return
  }
  let name = ''
  try {
    const result = await ElMessageBox.prompt('模板只保存文字内容，不会保存截图。', '保存为模板', {
      confirmButtonText: '保存',
      cancelButtonText: '取消',
      inputPlaceholder: '如：前端页面 Bug 通用描述',
      inputValidator: (value: string) => {
        const text = String(value || '').trim()
        if (!text) return '请输入模板名称'
        if (text.length > 30) return '模板名称不超过 30 个字'
        return true
      }
    })
    name = String(result.value || '').trim()
  } catch {
    return
  }
  const existing = descTemplates.value.find((item) => item.name === name)
  if (existing) {
    try {
      await ElMessageBox.confirm(`已有同名模板「${name}」，是否覆盖？`, '覆盖模板', {
        type: 'warning',
        confirmButtonText: '覆盖',
        cancelButtonText: '取消'
      })
    } catch {
      return
    }
  } else if (descTemplates.value.length >= DESC_TPL_LIMIT) {
    ElMessage.warning(`最多保存 ${DESC_TPL_LIMIT} 个模板，请先删除不用的模板`)
    return
  }
  const next: DescriptionTemplate = {
    id: existing?.id || `tpl_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
    name,
    html,
    updatedAt: Date.now()
  }
  descTemplates.value = [next, ...descTemplates.value.filter((item) => item.id !== next.id)]
  persistTemplates()
  ElMessage.success(existing ? `已覆盖模板「${name}」` : `已保存模板「${name}」`)
}

/** 选择模板：内容非空时先确认再整体覆盖 */
const applyDescriptionTemplate = async (command: string | number | object) => {
  if (!canEditContent.value) return
  const key = String(command)
  if (key === '__manage__') {
    tplManageVisible.value = true
    return
  }
  const template = descTemplates.value.find((item) => item.id === key)
  if (!template) return
  if (descriptionHasContent()) {
    try {
      await ElMessageBox.confirm(
        `应用模板「${template.name}」会覆盖当前描述内容，继续？`,
        '应用模板',
        { type: 'warning', confirmButtonText: '覆盖并应用', cancelButtonText: '取消' }
      )
    } catch {
      return
    }
  }
  form.description = template.html
  await nextTick()
  editorRef.value?.focusEnd()
  ElMessage.success(`已应用模板「${template.name}」`)
}

const removeDescriptionTemplate = async (template: DescriptionTemplate) => {
  try {
    await ElMessageBox.confirm(`删除模板「${template.name}」？`, '删除模板', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  descTemplates.value = descTemplates.value.filter((item) => item.id !== template.id)
  persistTemplates()
  ElMessage.success('模板已删除')
}

/** 附件（文档类）上传：编辑态立即上传，新建态暂存到保存时；图片统一走右侧描述内嵌 */
const dragDepth = ref(0)
const dragActive = computed(() => dragDepth.value > 0)
let uploadingCount = 0
let lastImageTipAt = 0

const onDragEnter = () => {
  if (uploading.value || !canUpload.value) return
  dragDepth.value += 1
}
const onDragLeave = () => {
  dragDepth.value = Math.max(dragDepth.value - 1, 0)
}
const onDrop = () => {
  dragDepth.value = 0
}

const onDocUpload = async (options: any) => {
  const file = options.file as File
  if (!canUpload.value) {
    options.onSuccess?.({})
    return
  }
  if (looksLikeImage(file)) {
    // 一次多选可能连续回调多张图片，2 秒内只提示一次
    const now = Date.now()
    if (now - lastImageTipAt > 2000) {
      lastImageTipAt = now
      ElMessage.warning('截图请粘贴或拖入右侧描述框，这里只上传日志、文档等附件')
    }
    options.onSuccess?.({})
    return
  }
  if (!isEdit.value) {
    pendingDocs.value.push({ file, name: file.name, size: file.size })
    options.onSuccess?.({})
    return
  }
  uploadingCount += 1
  uploading.value = true
  try {
    await uploadOne(issueId.value, file)
    options.onSuccess?.({})
    await refreshAttachments()
  } catch (error) {
    options.onError?.(error)
  } finally {
    uploadingCount = Math.max(0, uploadingCount - 1)
    uploading.value = uploadingCount > 0
  }
}

const removePendingDoc = (index: number) => pendingDocs.value.splice(index, 1)

const refreshAttachments = async () => {
  if (!isEdit.value) return
  try {
    const data = await issueDetail(issueId.value)
    existingAttachments.value = (data.attachments || []).filter(
      (item) => !IMAGE_EXT.test(String(item.fileName || ''))
    )
  } catch {
    /* 刷新失败保留原列表 */
  }
}

const downloadAttachment = (item: IssueAttachment) =>
  downloadIssueFile(issueId.value, String(item.fileId), item.fileName)

const removeAttachment = async (item: IssueAttachment) => {
  try {
    await ElMessageBox.confirm(`确认删除附件「${item.fileName}」？`, '删除附件', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await deleteIssueFile(issueId.value, String(item.fileId))
    await refreshAttachments()
    ElMessage.success('附件已删除')
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

/* ------------------------------ 载入与保存 ------------------------------ */

/** 编辑回显：内嵌图先把附件 ID 换成 blob 地址，编辑器才能显示出来 */
const loadDetail = async () => {
  const data = await issueDetail(issueId.value)
  form.projectId = data.projectId ? String(data.projectId) : ''
  form.productId = data.productId ? String(data.productId) : ''
  form.productVersion = data.productVersion || ''
  reporterId.value = data.reporterId ? String(data.reporterId) : ''
  form.title = data.title || ''
  form.severity = data.severity || 'MEDIUM'
  form.priority = data.priority || 'MEDIUM'
  form.ownerId = data.ownerId ? String(data.ownerId) : ''
  ownerId.value = data.ownerId ? String(data.ownerId) : ''
  issueStatus.value = String(data.status || '')
  form.foundDate = normalizeDateTime(data.foundDate) || form.foundDate
  form.expectFinishDate = data.expectFinishDate ? String(data.expectFinishDate).slice(0, 10) : ''
  form.remark = data.remark || ''
  form.rejectable = Boolean(data.rejectable)
  canUpload.value = data.canUpload !== false
  existingAttachments.value = (data.attachments || []).filter(
    (item) => !IMAGE_EXT.test(String(item.fileName || ''))
  )
  await loadProjectMembers(form.projectId)

  const html = plainToHtml(data.description || '')
  const ids = Array.from(new Set<string>(inlineImageIds(html)))
  const urls: Record<string, string> = {}
  const results = await Promise.all(
    ids.map(async (id) => {
      try {
        return [id, await issueAttachmentUrl(issueId.value, id)] as const
      } catch {
        /* 单张失败不影响其他图片 */
        return null
      }
    })
  )
  for (const item of results) {
    if (item) urls[item[0]] = item[1]
  }
  form.description = applyImageUrls(html, urls)
}

const load = async () => {
  loading.value = true
  try {
    options.value = await issueOptions()
    if (isEdit.value) {
      await loadDetail()
    } else {
      const preset = String(route.query.projectId || '')
      if (preset) {
        form.projectId = preset
        await loadProjectMembers(preset)
      }
      form.description = ''
    }
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    loading.value = false
  }
}

watch(
  () => form.projectId,
  (value) => {
    if (!loading.value) void loadProjectMembers(String(value || ''))
  }
)

const goBack = () => {
  // 编辑从详情进入：返回上一页（详情）；新建从列表/工作台进入：返回上一页，直接打开时回落列表
  goBackOr(router, isEdit.value ? detailPath(issueId.value) : listPath.value)
}

const closeCurrentTab = inject<() => void>('closeCurrentTab', goBack)

const save = async () => {
  if (saving.value) return
  if (!form.title.trim()) {
    ElMessage.warning('请填写问题标题')
    return
  }
  // Bug 必须挂项目；生产问题项目与产品二选一，项目已结束时产品也要选
  if (isProd.value) {
    if (!form.projectId && !form.productId) {
      ElMessage.warning('请选择关联项目或产品')
      return
    }
    if (projectClosed.value && !form.productId) {
      ElMessage.warning('项目已结束，请同时关联产品')
      return
    }
  } else if (!form.projectId) {
    ElMessage.warning('请选择所属项目')
    return
  }
  saving.value = true
  try {
    const description = buildSaveHtml(form.description)
    const payload: Record<string, unknown> = {
      projectId: form.projectId ? String(form.projectId) : 0,
      productId: form.productId ? String(form.productId) : 0,
      productVersion: String(form.productVersion || '').trim(),
      title: form.title.trim(),
      description,
      severity: form.severity,
      priority: form.priority,
      ownerId: form.ownerId ? String(form.ownerId) : 0,
      foundDate: form.foundDate || null,
      remark: form.remark || '',
      rejectable: form.rejectable
    }

    let targetId = issueId.value
    let mailCount = 0
    if (isEdit.value) {
      // 负责人只能改处理相关字段：只回传这些项，提报内容保持不动
      const patch: Record<string, unknown> = canEditContent.value
        ? { ...payload }
        : { ownerId: payload.ownerId, priority: payload.priority, remark: payload.remark }
      if (canEditExpect.value) patch.expectFinishDate = form.expectFinishDate || ''
      await updateIssue(targetId, patch)
      for (const item of pendingDocs.value) await uploadOne(targetId, item.file)
      pendingDocs.value = []
    } else {
      const created = await createIssue({
        ...payload,
        issueType: issueType.value,
        notifyOwner: form.notifyOwner && Boolean(form.ownerId)
      })
      targetId = String(created.id)
      mailCount = Number(created.mailCount || 0)

      for (const item of pendingDocs.value) await uploadOne(targetId, item.file)
      pendingDocs.value = []

      // 内嵌图：问题建好后才拿到 ID，逐张上传并把占位替换成真实附件 ID
      if (pendingImages.value.length) {
        const fileIds: string[] = []
        for (const item of pendingImages.value) {
          const saved = await uploadOne(targetId, item.file)
          fileIds[item.index] = String(saved.fileId)
        }
        const finalHtml = fillPendingImages(description, fileIds)
        if (finalHtml !== description) {
          await updateIssue(targetId, { description: finalHtml })
        }
      }
    }

    ElMessage.success(
      isEdit.value
        ? `${kindLabel.value}已更新`
        : mailCount > 0
          ? '已提交，稍后会邮件通知负责人'
          : '已提交'
    )
    if (isEdit.value) {
      // 编辑从详情进入：返回详情页（避免历史栈里留下重复的详情记录）
      goBackOr(router, detailPath(targetId))
    } else {
      router.replace(detailPath(targetId))
    }
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    saving.value = false
  }
}

const revokePendingUrls = () => {
  pendingImages.value.forEach((item) => URL.revokeObjectURL(item.url))
  pendingImages.value = []
}

onMounted(() => {
  loadTemplates()
  void load()
})

onBeforeUnmount(revokePendingUrls)
</script>

<template>
  <div v-loading="loading" class="pms-page issue-editor">
    <div class="pms-card editor-head">
      <el-button link :icon="ArrowLeft" @click="goBack">返回</el-button>
      <div class="head-main">
        <h2>{{ isEdit ? `编辑${kindLabel}` : `提交${kindLabel}` }}</h2>
      </div>
    </div>

    <div class="pms-card editor-card">
      <p v-if="isEdit && !canEditContent" class="edit-scope-tip">
        负责人可调整负责人、优先级、预计处理完成时间与备注；标题、描述、归属与严重程度由提报人维护
      </p>
      <div class="editor-body">
        <div class="form-grid">
          <div class="field span-full">
            <label>标题 <em>*</em></label>
            <el-input
              v-model="form.title"
              maxlength="200"
              show-word-limit
              :disabled="!canEditContent"
              placeholder="一句话说清问题，如：订单列表导出 500"
            />
          </div>
          <div class="field" :class="{ 'span-full': !isProd }">
            <label>所属项目 <em v-if="!isProd">*</em></label>
            <!-- Bug 只列未结束的项目；生产问题分「进行中 / 已结束」两组，已结束的沉到下面 -->
            <el-select
              v-model="form.projectId"
              clearable
              filterable
              :disabled="!canEditContent"
              popper-class="issue-select-popper"
              :placeholder="isProd ? '项目未结束时必选；已结束可留空' : '选择项目'"
            >
              <template v-if="isProd">
                <el-option-group v-if="openProjects.length" label="进行中">
                  <el-option
                    v-for="item in openProjects"
                    :key="item.id"
                    :label="projectLabel(item)"
                    :value="String(item.id)"
                  />
                </el-option-group>
                <el-option-group v-if="closedProjects.length" label="已结束">
                  <el-option
                    v-for="item in closedProjects"
                    :key="item.id"
                    :label="projectLabel(item)"
                    :value="String(item.id)"
                  />
                </el-option-group>
              </template>
              <template v-else>
                <el-option
                  v-for="item in bugProjectChoices"
                  :key="item.id"
                  :label="projectLabel(item)"
                  :value="String(item.id)"
                />
              </template>
            </el-select>
            <span v-if="isProd && projectClosed" class="field-tip is-warn">
              该项目已结束，请同时关联产品（问题会按产品继续跟踪）
            </span>
          </div>
          <div v-if="isProd" class="field">
            <label>关联产品 <em v-if="productRequired">*</em></label>
            <!-- 含全部历史产品（项目结项后仍可提交生产问题），输入名称或编号都能搜到 -->
            <el-select
              v-model="form.productId"
              clearable
              filterable
              :disabled="!canEditContent"
              popper-class="issue-select-popper"
              placeholder="选择产品，可输入名称 / 编号搜索"
            >
              <el-option
                v-for="item in options.products"
                :key="item.id"
                :label="`${item.productName}（${item.productCode}）`"
                :value="String(item.id)"
              />
            </el-select>
          </div>
          <div v-if="isProd" class="field">
            <label>版本信息</label>
            <el-input
              v-model="form.productVersion"
              maxlength="64"
              :disabled="!canEditContent"
              placeholder="如 V3.2.1 / 2026-12 发布版（可选）"
            />
          </div>
          <div class="field">
            <label>严重程度</label>
            <el-select v-model="form.severity" :disabled="!canEditContent" class="tone-select">
              <template #label="{ label }">
                <span class="tone-value" :class="`is-${severityTone(form.severity)}`">
                  <i class="tone-dot"></i>{{ label }}
                </span>
              </template>
              <el-option
                v-for="(meta, value) in SEVERITY"
                :key="value"
                :label="meta.label"
                :value="value"
              >
                <span class="tone-value" :class="`is-${meta.tone}`">
                  <i class="tone-dot"></i>{{ meta.label }}
                </span>
              </el-option>
            </el-select>
          </div>
          <div class="field">
            <label>优先级</label>
            <el-select v-model="form.priority" class="tone-select">
              <template #label="{ label }">
                <span class="tone-value" :class="`is-${priorityTone(form.priority)}`">
                  <i class="tone-dot"></i>{{ label }}
                </span>
              </template>
              <el-option
                v-for="(meta, value) in PRIORITY"
                :key="value"
                :label="meta.label"
                :value="value"
              >
                <span class="tone-value" :class="`is-${meta.tone}`">
                  <i class="tone-dot"></i>{{ meta.label }}
                </span>
              </el-option>
            </el-select>
          </div>
          <div class="field">
            <label>负责人</label>
            <el-select v-model="form.ownerId" clearable filterable placeholder="未指派">
              <el-option-group v-if="projectMembers.length" label="项目成员">
                <el-option
                  v-for="item in projectMembers"
                  :key="item.id"
                  :label="item.name"
                  :value="item.id"
                />
              </el-option-group>
              <el-option-group v-if="otherUsers.length" label="其他人员">
                <el-option
                  v-for="item in otherUsers"
                  :key="String(item.id)"
                  :label="item.name"
                  :value="String(item.id)"
                />
              </el-option-group>
            </el-select>
          </div>
          <div class="field">
            <label>发现时间</label>
            <el-date-picker
              v-model="form.foundDate"
              type="datetime"
              value-format="YYYY-MM-DD HH:mm:ss"
              format="YYYY-MM-DD HH:mm"
              :disabled="!canEditContent"
              placeholder="选择日期时间"
            />
          </div>
          <div v-if="isEdit" class="field">
            <label>预计处理完成</label>
            <el-date-picker
              v-model="form.expectFinishDate"
              type="date"
              value-format="YYYY-MM-DD"
              format="YYYY-MM-DD"
              :disabled="!canEditExpect"
              placeholder="选择日期"
            />
            <span v-if="issueStatus === 'CLOSED'" class="field-tip">
              问题已关闭，重开后由负责人调整
            </span>
            <span v-else-if="!canEditExpect" class="field-tip">
              仅负责人或问题管理员可填写
            </span>
            <span v-else class="field-tip">保存后通知提报人</span>
          </div>
          <div class="field">
            <label>可驳回</label>
            <div class="notify-row">
              <el-checkbox v-model="form.rejectable" :disabled="!canEditContent">
                允许驳回
              </el-checkbox>
            </div>
            <span class="field-tip">勾选后，验证方可驳回返工</span>
          </div>

          <div class="field span-full">
            <label>附件</label>
            <div
              class="doc-drop-zone"
              :class="{
                'is-dragover': dragActive,
                'is-uploading': uploading,
                'is-disabled': !canUpload
              }"
              @dragenter.prevent="onDragEnter"
              @dragover.prevent
              @dragleave.prevent="onDragLeave"
              @drop.prevent="onDrop"
            >
              <el-upload
                class="doc-drop"
                drag
                multiple
                action="#"
                :show-file-list="false"
                :disabled="uploading || !canUpload"
                :http-request="onDocUpload"
              >
                <div v-loading="uploading" class="doc-drop-text">
                  <CloudUpload :size="18" :stroke-width="1.8" />
                  <b v-if="!canUpload">仅项目成员、提报人或负责人可上传附件</b>
                  <b v-else-if="dragActive">松开鼠标即可上传</b>
                  <b v-else-if="uploading">正在上传，请稍候…</b>
                  <b v-else>拖入文件，或点击选择</b>
                  <span v-if="canUpload">
                    {{ isEdit ? '选择后立即上传' : `保存${kindLabel}后自动上传` }}
                  </span>
                </div>
              </el-upload>
            </div>
            <ul v-if="pendingDocs.length" class="doc-list">
              <li v-for="(item, index) in pendingDocs" :key="`${item.name}-${index}`">
                <span class="doc-name" :title="item.name">{{ item.name }}</span>
                <span class="doc-size">{{ sizeText(item.size) }}</span>
                <el-button link type="danger" size="small" @click="removePendingDoc(index)">
                  移除
                </el-button>
              </li>
            </ul>
            <ul v-if="existingAttachments.length" class="doc-list">
              <li v-for="item in existingAttachments" :key="String(item.fileId)">
                <span class="doc-name" :title="item.fileName">{{ item.fileName }}</span>
                <span class="doc-size">{{ sizeText(Number(item.size || 0)) }}</span>
                <el-button
                  link
                  type="primary"
                  size="small"
                  :icon="Download"
                  @click="downloadAttachment(item)"
                >
                  下载
                </el-button>
                <el-button link type="danger" size="small" @click="removeAttachment(item)">
                  删除
                </el-button>
              </li>
            </ul>
          </div>

          <div class="field span-full">
            <label>备注</label>
            <el-input
              v-model="form.remark"
              maxlength="500"
              show-word-limit
              placeholder="补充信息（可选）"
            />
          </div>

          <div v-if="!isEdit" class="field span-full">
            <label>邮件通知</label>
            <div class="notify-row">
              <el-checkbox v-model="form.notifyOwner" :disabled="!form.ownerId">
                登记后邮件通知负责人
              </el-checkbox>
            </div>
          </div>
        </div>

        <!-- 描述是填写主战场：放到右栏，滚动左侧选项时始终可见 -->
        <div class="field desc-pane">
          <label>描述 <em>*</em></label>
          <RichTextEditor
            ref="editorRef"
            v-model="form.description"
            :min-height="360"
            :disabled="!canEditContent"
            placeholder="问题：&#10;（现象、复现步骤、影响范围）&#10;&#10;期望：&#10;（期望的正确结果）&#10;&#10;可直接粘贴或拖入截图"
            @image="onEditorImage"
          >
            <template #toolbar-extra="{ disabled }">
              <span class="tpl-sep" aria-hidden="true"></span>
              <el-dropdown trigger="click" :disabled="disabled" @command="applyDescriptionTemplate">
                <button type="button" class="tpl-btn" :disabled="disabled" @mousedown.prevent>
                  应用模板
                  <ChevronDown :size="12" :stroke-width="2" />
                </button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item v-for="tpl in descTemplates" :key="tpl.id" :command="tpl.id">
                      {{ tpl.name }}
                    </el-dropdown-item>
                    <el-dropdown-item v-if="!descTemplates.length" disabled>
                      暂无已保存模板
                    </el-dropdown-item>
                    <el-dropdown-item v-if="descTemplates.length" divided command="__manage__">
                      管理模板…
                    </el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
              <button
                type="button"
                class="tpl-btn"
                :disabled="disabled"
                title="把当前描述保存为可复用模板"
                @mousedown.prevent
                @click="saveDescriptionTemplate"
              >
                保存为模板
              </button>
            </template>
          </RichTextEditor>
          <span v-if="uploading" class="field-tip">图片上传中…</span>
        </div>
      </div>

      <div class="action-bar">
        <el-button @click="closeCurrentTab">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">
          {{ isEdit ? '保存修改' : '提交' }}
        </el-button>
      </div>
    </div>

    <el-dialog
      v-model="tplManageVisible"
      title="描述模板管理"
      width="90%"
      style="max-width: 560px"
    >
      <el-empty v-if="!descTemplates.length" description="暂无已保存的描述模板" :image-size="64" />
      <ul v-else class="tpl-list">
        <li v-for="tpl in descTemplates" :key="tpl.id" class="tpl-item">
          <div class="tpl-item-main">
            <b>{{ tpl.name }}</b>
            <span>{{ templatePreview(tpl.html) }}</span>
          </div>
          <el-button link type="danger" size="small" @click="removeDescriptionTemplate(tpl)">
            删除
          </el-button>
        </li>
      </ul>
    </el-dialog>
  </div>
</template>

<style scoped>
/* 底部留一点内边距：卡片下沿要露出来，不能贴着窗口底边被裁掉 */
.issue-editor {
  padding-bottom: 18px;
}

.editor-head {
  display: flex;
  align-items: center;
  gap: 14px;
}

.head-main h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--pms-text);
}

.editor-card {
  display: flex;
  flex-direction: column;
}

/* 负责人编辑时说明可改范围，避免以为是页面卡住 */
.edit-scope-tip {
  margin: 0 0 12px;
  font-size: 12.5px;
  color: var(--pms-text-3);
}

/* 左栏填选项、右栏写描述：宽屏下把右侧空白用起来，也不用先滚到底才能填描述 */
.editor-body {
  display: grid;
  grid-template-columns: minmax(0, 5fr) minmax(0, 6fr);
  align-items: start;
  gap: 30px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  column-gap: 20px;
  row-gap: 14px;
}

/**
 * 描述区高度：固定用视口算，420 起、720 封顶。
 * 不依赖父容器的百分比，也不用 flex 拉伸——首帧就是最终高度，不会再闪一下变大；
 * 320 已经把顶栏、标题卡、底部按钮和内边距算进去，留几十像素吸收字体/内容差异。
 */
.desc-pane :deep(.rich-editor) {
  height: clamp(420px, calc(100vh - 320px), 720px);
  display: flex;
  flex-direction: column;
}

.desc-pane :deep(.rich-body-wrap) {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.desc-pane :deep(.rich-body) {
  flex: 1;
  max-height: none;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.field.span-full {
  grid-column: 1 / -1;
}

.field > label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--pms-label);
}

.field em {
  margin-left: 2px;
  font-style: normal;
  color: var(--el-color-danger);
}

/* 严重程度 / 优先级：下拉项与已选值用同一套语义色 */
.tone-value {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.tone-dot {
  flex: none;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}

.tone-value.is-info {
  color: #6b7c93;
}

.tone-value.is-success {
  color: #2f9e6e;
}

.tone-value.is-warning {
  color: #c47f17;
}

.tone-value.is-danger {
  color: #d93026;
}

.field-tip {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

/* 项目已结束却只挂了项目时提醒：这类问题要同时关联产品 */
.field-tip.is-warn {
  color: var(--pms-warn);
}

.field :deep(.el-select),
.field :deep(.el-date-editor) {
  width: 100%;
}

.doc-drop-zone {
  border: 1px dashed #cfdcf0;
  border-radius: 10px;
  background: #fafcff;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.doc-drop-zone.is-dragover {
  border-color: var(--pms-primary);
  background: #f0f6ff;
}

.doc-drop-zone.is-uploading {
  border-color: var(--pms-primary);
  background: linear-gradient(90deg, #f4f8ff 25%, #e9f2ff 50%, #f4f8ff 75%);
  background-size: 200% 100%;
  animation: doc-flow 1.2s linear infinite;
}

.doc-drop-zone.is-disabled {
  border-color: var(--pms-line-soft);
  background: var(--pms-bg-soft);
}

@keyframes doc-flow {
  from {
    background-position: 200% 0;
  }
  to {
    background-position: 0 0;
  }
}

.doc-drop {
  display: block;
  width: 100%;
}

.doc-drop :deep(.el-upload) {
  width: 100%;
}

.doc-drop :deep(.el-upload-dragger) {
  width: 100%;
  padding: 16px 12px;
  border: none;
  background: transparent;
}

.doc-drop :deep(.el-upload.is-disabled .el-upload-dragger) {
  background: transparent;
  border: none;
  cursor: not-allowed;
}

.doc-drop-text {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  color: var(--pms-text-3);
  font-size: 12px;
  line-height: 1.5;
}

.doc-drop-text b {
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
}

.is-disabled .doc-drop-text b {
  color: var(--pms-text-3);
}

.doc-drop-text span {
  max-width: 100%;
}

.doc-list {
  margin: 8px 0 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.doc-list li {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 10px;
  border: 1px solid var(--pms-line-soft);
  border-radius: 6px;
  background: var(--pms-bg-soft);
  font-size: 12.5px;
}

.doc-name {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--pms-text);
}

.doc-size {
  flex: none;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.notify-row {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}


/* 编辑器工具栏里的「应用模板 / 保存为模板」：比图标按钮多字宽，高度与工具栏一致 */
.tpl-sep {
  width: 1px;
  height: 16px;
  margin: 0 4px;
  background: var(--pms-line);
}

.tpl-btn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  height: 26px;
  margin-left: 4px;
  padding: 0 9px;
  border: 1px solid var(--pms-line);
  border-radius: 6px;
  background: var(--pms-surface);
  color: var(--pms-text-2);
  font-size: 12px;
  cursor: pointer;
  transition: border-color 0.16s ease, color 0.16s ease, background-color 0.16s ease;
}

.tpl-btn:hover:not(:disabled) {
  border-color: var(--pms-primary);
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.tpl-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.tpl-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 52vh;
  overflow-y: auto;
}

.tpl-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 10px;
  border: 1px solid var(--pms-line-soft);
  border-radius: 7px;
  background: var(--pms-bg-soft);
}

.tpl-item-main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.tpl-item-main b {
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
}

.tpl-item-main span {
  overflow: hidden;
  font-size: 12px;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.action-bar {
  position: sticky;
  bottom: 0;
  z-index: 3;
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 18px;
  padding: 14px 0 0;
  border-top: 1px solid var(--pms-line-soft);
  background: var(--pms-surface);
}

/* 窄屏放不下两栏：描述回到选项下方，恢复正常流式排版。
   阈值按「左栏两列每格不低于 250px」倒推：视口 1250 以下并排会让下拉挤到 240 以内。 */
@media (max-width: 1249px) {
  .editor-body {
    grid-template-columns: minmax(0, 1fr);
    gap: 16px;
  }
}

@media (max-width: 700px) {
  .form-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .field.span-full {
    grid-column: auto;
  }
}
</style>
