<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowLeft, ChevronDown, CloudUpload, Download, Trash2 } from 'lucide-vue-next'
import RichTextEditor from '@/components/RichTextEditor.vue'
import {
  createRequirement,
  deleteRequirementFile,
  dictItems,
  downloadRequirementFile,
  listCustomers,
  requirementDetail,
  requirementFileObjectUrl,
  requirementFiles,
  updateRequirement,
  uploadRequirementFile
} from '@/api'
import { setPageTitle } from '@/utils/pageTitle'
import { goBackOr, notifyPageStale } from '@/utils/navigation'
import {
  applyImageUrls,
  buildSaveHtml,
  fillPendingImages,
  inlineImageIds,
  plainToHtml,
  sanitizeHtml
} from '@/utils/richText'
import { useUserStore } from '@/stores/user'

defineOptions({ name: 'RequirementEditorPage' })

const route = useRoute()
const router = useRouter()
const store = useUserStore()

const reqId = computed(() => String(route.params.id || ''))
const isEdit = computed(() => Boolean(reqId.value))
const detailPath = (id: string) => `/crm/requirements/${id}`

const priorityFallback = [
  { value: 'HIGH', label: '高' },
  { value: 'MIDDLE', label: '中' },
  { value: 'LOW', label: '低' }
]
const statusFallback = [
  { value: 'OPEN', label: '待评估' },
  { value: 'EVALUATING', label: '评估中' },
  { value: 'PROJECT', label: '已转项目' },
  { value: 'CLOSED', label: '已关闭' },
  { value: 'VOID', label: '作废' }
]
const priorityDict = ref<{ value: string; label: string }[]>([])
const statusDict = ref<{ value: string; label: string }[]>([])
const priorityOptions = computed(() =>
  priorityDict.value.length ? priorityDict.value : priorityFallback
)
const statusOptions = computed(() => (statusDict.value.length ? statusDict.value : statusFallback))

const loading = ref(false)
const saving = ref(false)
const uploading = ref(false)

const form = reactive({
  reqName: '',
  customerId: '',
  customerName: '',
  source: '',
  priority: 'MIDDLE',
  expectFinishDate: '',
  expectLaunchDate: '',
  freeMaintenanceEndDate: '',
  expectAmount: 0,
  requirement: '',
  status: 'OPEN'
})

const idText = (value: unknown) =>
  value === null || value === undefined ? '' : String(value)
const idOrZero = (value: unknown) => {
  const text = idText(value).trim()
  return text === '' || text === '0' ? '0' : text
}

const customerOptions = ref<{ value: string; label: string }[]>([])
const customerSelectOptions = computed(() => {
  const key = idText(form.customerId)
  if (!key || customerOptions.value.some((item) => item.value === key)) return customerOptions.value
  return [
    { value: key, label: form.customerName || '未知客户' },
    ...customerOptions.value
  ]
})

const loadDicts = async () => {
  const [p, s] = await Promise.all([
    dictItems('dict_req_priority').catch(() => []),
    dictItems('dict_req_status').catch(() => [])
  ])
  priorityDict.value = (p || []) as any[]
  statusDict.value = (s || []) as any[]
}

const loadCustomers = async () => {
  if (!store.has('crm:customer:view')) {
    customerOptions.value = []
    return
  }
  try {
    const data = await listCustomers({ pageNum: 1, pageSize: 200 })
    customerOptions.value = ((data.list || []) as any[]).map((item) => ({
      value: idText(item.id),
      label: String(item.customerName || '未命名客户')
    }))
  } catch {
    customerOptions.value = []
  }
}

/* ------------------------------ 附件与内嵌图 ------------------------------ */
interface PendingImage {
  file: File
  url: string
  index: number
}
const editorRef = ref<InstanceType<typeof RichTextEditor>>()
const pendingImages = ref<PendingImage[]>([])
const pendingDocs = ref<File[]>([])
const files = ref<any[]>([])
const dragDepth = ref(0)
const dragActive = computed(() => dragDepth.value > 0)
const localUrls: string[] = []

const IMAGE_EXT = /\.(png|jpe?g|gif|webp|bmp|svg)$/i
const isImageFile = (item: any) =>
  String(item?.mime || '').startsWith('image/') || IMAGE_EXT.test(String(item?.fileName || ''))
const inlineIds = computed(() => new Set<string>(inlineImageIds(form.requirement || '')))
const attachments = computed(() =>
  files.value.filter((item) => !inlineIds.value.has(String(item.fileId)))
)

const uploadOne = async (file: File, requirementId: string) => {
  const data = new FormData()
  data.append('file', file, file.name)
  data.append('requirementId', requirementId)
  return uploadRequirementFile(data)
}

const refreshFiles = async () => {
  if (!reqId.value) {
    files.value = []
    return
  }
  try {
    files.value = (await requirementFiles(reqId.value)) as any[]
  } catch {
    files.value = []
  }
}

const onEditorImage = async (file: File) => {
  if (isEdit.value) {
    uploading.value = true
    try {
      const saved = await uploadOne(file, reqId.value)
      const url = URL.createObjectURL(file)
      localUrls.push(url)
      editorRef.value?.insertImage({ url, fileId: String(saved.fileId) })
      await refreshFiles()
    } catch {
      /* 错误提示由请求拦截器统一弹出 */
    } finally {
      uploading.value = false
    }
    return
  }
  const index = pendingImages.value.length
  const url = URL.createObjectURL(file)
  pendingImages.value.push({ file, url, index })
  editorRef.value?.insertImage({ url, pending: index })
}

const onDropUpload = async (options: any) => {
  const file = options.file as File
  if (!isEdit.value) {
    pendingDocs.value = [...pendingDocs.value, file]
    options.onSuccess?.({})
    return
  }
  uploading.value = true
  try {
    await uploadOne(file, reqId.value)
    ElMessage.success('附件已上传')
    await refreshFiles()
    options.onSuccess?.({})
  } catch (error) {
    options.onError?.(error)
  } finally {
    uploading.value = false
  }
}

const onDragEnter = () => {
  if (uploading.value) return
  dragDepth.value += 1
}
const onDragLeave = () => {
  dragDepth.value = Math.max(dragDepth.value - 1, 0)
}
const onDrop = () => {
  dragDepth.value = 0
}

const removePendingDoc = (index: number) => {
  pendingDocs.value.splice(index, 1)
}

const removeFile = async (item: any) => {
  try {
    await ElMessageBox.confirm(`确认删除附件「${item.fileName}」？`, '删除附件', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  await deleteRequirementFile(String(item.fileId))
  ElMessage.success('附件已删除')
  await refreshFiles()
}

const sizeText = (size: unknown) => {
  const value = Number(size || 0)
  if (value <= 0) return '—'
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${(value / 1024 / 1024).toFixed(1)} MB`
}

/* ------------------------------ 需求说明模板（个人级，保存在本机浏览器） ------------------------------ */
interface RequirementTemplate {
  id: string
  name: string
  html: string
  updatedAt: number
}

const REQ_TPL_LIMIT = 20
const DEFAULT_REQ_TEMPLATES: RequirementTemplate[] = [
  {
    id: 'builtin_req_general',
    name: '通用原始需求提纲',
    html:
      '<p><strong>一、背景与客户原话</strong></p>' +
      '<p>（客户原话 / 业务痛点 / 期望达到的效果）</p>' +
      '<p><strong>二、功能范围</strong></p>' +
      '<p>1. 要做：</p>' +
      '<p>2. 不做（范围边界）：</p>' +
      '<p><strong>三、交付物与验收标准</strong></p>' +
      '<p>（交付形式、验收口径）</p>' +
      '<p><strong>四、关键时间节点</strong></p>' +
      '<p>（期望上线时间 / 硬性截止节点 / 关联事项）</p>',
    updatedAt: 0
  }
]
const tplManageVisible = ref(false)
const reqTemplates = ref<RequirementTemplate[]>([])
const applyTplVisible = ref(false)
const pendingTemplate = ref<RequirementTemplate | null>(null)

/** 按账号分开存，同一浏览器切换账号不会串模板 */
const templatesKey = () => `pms_req_desc_templates_${store.profile?.id || 'anon'}`

const persistTemplates = () => {
  try {
    localStorage.setItem(templatesKey(), JSON.stringify(reqTemplates.value))
  } catch {
    ElMessage.warning('浏览器本地存储不可用，模板未能保存')
  }
}

const loadTemplates = () => {
  try {
    const raw = localStorage.getItem(templatesKey())
    // 首次使用预置一套通用提纲并落盘；之后用户删掉存的是 []，刷新不会再次自动塞回
    if (raw === null) {
      reqTemplates.value = DEFAULT_REQ_TEMPLATES.map((item) => ({
        ...item,
        updatedAt: Date.now()
      }))
      persistTemplates()
      return
    }
    const saved: unknown = JSON.parse(raw)
    if (!Array.isArray(saved)) {
      reqTemplates.value = []
      return
    }
    reqTemplates.value = saved
      .filter(
        (item): item is RequirementTemplate =>
          Boolean(item) &&
          typeof item === 'object' &&
          typeof (item as RequirementTemplate).id === 'string' &&
          typeof (item as RequirementTemplate).name === 'string' &&
          typeof (item as RequirementTemplate).html === 'string'
      )
      .map((item) => ({
        id: item.id,
        name: item.name,
        html: sanitizeHtml(item.html).replace(/<img\b[^>]*>/gi, ''),
        updatedAt: Number(item.updatedAt) || 0
      }))
      .sort((a, b) => b.updatedAt - a.updatedAt)
  } catch {
    reqTemplates.value = []
  }
}

const htmlText = (html: string) => {
  const box = document.createElement('div')
  box.innerHTML = html
  return (box.textContent || '').trim()
}

const requirementHasContent = () => {
  const html = String(form.requirement || '')
  return /<img\b/i.test(html) || Boolean(htmlText(html))
}

const templatePreview = (html: string) => {
  const text = htmlText(html).replace(/\s+/g, ' ')
  return text.length > 42 ? `${text.slice(0, 42)}…` : text || '（空模板）'
}

/** 保存当前需求说明为模板：只保留文字结构，截图不随模板保存 */
const saveRequirementTemplate = async () => {
  const html = sanitizeHtml(String(form.requirement || ''))
    .replace(/<img\b[^>]*>/gi, '')
    .trim()
  if (!htmlText(html)) {
    ElMessage.warning('请先填写需求说明内容（图片不会保存到模板）')
    return
  }
  let name = ''
  try {
    const result = await ElMessageBox.prompt('模板只保存文字内容，不会保存截图。', '保存为模板', {
      confirmButtonText: '保存',
      cancelButtonText: '取消',
      inputPlaceholder: '如：客户新功能通用提纲',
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
  const existing = reqTemplates.value.find((item) => item.name === name)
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
  } else if (reqTemplates.value.length >= REQ_TPL_LIMIT) {
    ElMessage.warning(`最多保存 ${REQ_TPL_LIMIT} 个模板，请先删除不用的模板`)
    return
  }
  const next: RequirementTemplate = {
    id: existing?.id || `tpl_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
    name,
    html,
    updatedAt: Date.now()
  }
  reqTemplates.value = [next, ...reqTemplates.value.filter((item) => item.id !== next.id)]
  persistTemplates()
  ElMessage.success(existing ? `已覆盖模板「${name}」` : `已保存模板「${name}」`)
}

const runApplyTemplate = async (template: RequirementTemplate, mode: 'append' | 'overwrite') => {
  if (mode === 'append') {
    form.requirement = `${String(form.requirement || '').trim()}<p><br></p>${template.html}`
  } else {
    form.requirement = template.html
  }
  applyTplVisible.value = false
  pendingTemplate.value = null
  await nextTick()
  editorRef.value?.focusEnd()
  ElMessage.success(`已应用模板「${template.name}」`)
}

/** 选择模板：内容为空直接填入；已有内容时由用户选择追加到末尾还是覆盖替换 */
const applyRequirementTemplate = async (command: string | number | object) => {
  const key = String(command)
  if (key === '__manage__') {
    tplManageVisible.value = true
    return
  }
  const template = reqTemplates.value.find((item) => item.id === key)
  if (!template) return
  if (!requirementHasContent()) {
    await runApplyTemplate(template, 'overwrite')
    return
  }
  pendingTemplate.value = template
  applyTplVisible.value = true
}

const removeRequirementTemplate = async (template: RequirementTemplate) => {
  try {
    await ElMessageBox.confirm(`删除模板「${template.name}」？`, '删除模板', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  reqTemplates.value = reqTemplates.value.filter((item) => item.id !== template.id)
  persistTemplates()
  ElMessage.success('模板已删除')
}

/* ------------------------------ 载入与保存 ------------------------------ */
const loadDetail = async () => {
  const data = (await requirementDetail(reqId.value)) as any
  if (data.canManage === false) {
    ElMessage.warning('当前账号无权编辑该需求')
    await router.replace(detailPath(reqId.value))
    return
  }
  form.reqName = data.reqName || ''
  form.customerId = data.customerId && String(data.customerId) !== '0' ? String(data.customerId) : ''
  form.customerName = data.customerName || ''
  form.source = data.source || ''
  form.priority = data.priority || 'MIDDLE'
  form.expectFinishDate = String(data.expectFinishDate || '').slice(0, 10)
  form.expectLaunchDate = String(data.expectLaunchDate || '').slice(0, 10)
  form.freeMaintenanceEndDate = String(data.freeMaintenanceEndDate || '').slice(0, 10)
  form.expectAmount = Number(data.expectAmount || 0) / 10000
  form.status = data.status || 'OPEN'
  files.value = ((await requirementFiles(reqId.value).catch(() => [])) as any[]) || []

  const html = plainToHtml(data.requirement || '')
  const ids = Array.from(new Set<string>(inlineImageIds(html)))
  const urls: Record<string, string> = {}
  const results = await Promise.all(
    ids.map(async (id) => {
      try {
        return [id, await requirementFileObjectUrl(id)] as const
      } catch {
        return null
      }
    })
  )
  for (const item of results) {
    if (!item) continue
    urls[item[0]] = item[1]
    localUrls.push(item[1])
  }
  form.requirement = applyImageUrls(html, urls)
}

const load = async () => {
  loading.value = true
  try {
    await Promise.all([loadDicts(), loadCustomers()])
    if (isEdit.value) {
      await loadDetail()
      setPageTitle(route.path, `编辑原始需求 · ${form.reqName}`)
    } else {
      setPageTitle(route.path, '新增原始需求')
    }
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    loading.value = false
  }
}

const save = async () => {
  if (saving.value) return
  if (!form.reqName.trim()) {
    ElMessage.warning('请填写需求名称')
    return
  }
  saving.value = true
  try {
    const description = buildSaveHtml(form.requirement)
    const payload = {
      reqName: form.reqName.trim(),
      customerId: idOrZero(form.customerId),
      source: form.source || '',
      priority: form.priority || 'MIDDLE',
      expectFinishDate: form.expectFinishDate || '',
      expectLaunchDate: form.expectLaunchDate || '',
      freeMaintenanceEndDate: form.freeMaintenanceEndDate || '',
      expectAmount: Math.round(Number(form.expectAmount || 0) * 1000000) / 100,
      requirement: description
    }
    let targetId = reqId.value
    if (isEdit.value) {
      await updateRequirement(targetId, { ...payload, status: form.status })
      ElMessage.success('原始需求已更新')
    } else {
      const created = await createRequirement(payload)
      targetId = String(created.id)
      ElMessage.success('原始需求已创建')
    }
    if (pendingDocs.value.length) {
      uploading.value = true
      try {
        for (const file of [...pendingDocs.value]) {
          await uploadOne(file, targetId)
          pendingDocs.value = pendingDocs.value.filter((item) => item !== file)
        }
      } finally {
        uploading.value = false
      }
    }
    if (pendingImages.value.length) {
      uploading.value = true
      try {
        const fileIds: string[] = []
        for (const item of pendingImages.value) {
          const saved = await uploadOne(item.file, targetId)
          fileIds[item.index] = String(saved.fileId)
        }
        const finalHtml = fillPendingImages(description, fileIds)
        if (finalHtml !== description) {
          await updateRequirement(targetId, { requirement: finalHtml })
        }
      } finally {
        uploading.value = false
      }
    }
    notifyPageStale('/crm')
    if (isEdit.value) goBackOr(router, detailPath(targetId))
    else await router.replace(detailPath(targetId))
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    saving.value = false
  }
}

const cancel = () => goBackOr(router, isEdit.value ? detailPath(reqId.value) : '/crm')

onMounted(() => {
  loadTemplates()
  void load()
})
onBeforeUnmount(() => {
  pendingImages.value.forEach((item) => URL.revokeObjectURL(item.url))
  pendingImages.value = []
  localUrls.forEach((url) => URL.revokeObjectURL(url))
  localUrls.length = 0
})
</script>

<template>
  <div v-loading="loading" class="pms-page req-editor-page">
    <div class="pms-card editor-head">
      <el-button link type="primary" :icon="ArrowLeft" @click="cancel">返回</el-button>
      <div class="head-main">
        <h2>{{ isEdit ? '编辑原始需求' : '新增原始需求' }}</h2>
        <span v-if="isEdit && form.reqName" class="head-name">{{ form.reqName }}</span>
      </div>
    </div>

    <div class="pms-card editor-card">
      <div class="editor-body">
        <div class="form-grid">
          <div class="field span-full">
            <label>需求名称 <em>*</em></label>
            <el-input
              v-model="form.reqName"
              maxlength="200"
              show-word-limit
              placeholder="如 客户要求增加移动端审批"
            />
          </div>
          <div class="field">
            <label>所属客户</label>
            <el-select
              v-model="form.customerId"
              filterable
              clearable
              placeholder="可空，先记需求后补客户"
            >
              <el-option
                v-for="item in customerSelectOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </div>
          <div class="field">
            <label>需求来源</label>
            <el-input v-model="form.source" placeholder="如 客户直接提出 / 招标 / 内部规划" />
          </div>
          <div class="field">
            <label>期望完成时间</label>
            <el-date-picker
              v-model="form.expectFinishDate"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="客户期望完成日期"
            />
          </div>
          <div class="field">
            <label>期望上线时间</label>
            <el-date-picker
              v-model="form.expectLaunchDate"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="客户期望上线日期"
            />
          </div>
          <div class="field">
            <label>免费维护截止日</label>
            <el-date-picker
              v-model="form.freeMaintenanceEndDate"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="免费维护截止日期"
            />
          </div>
          <div class="field">
            <label>优先级</label>
            <el-select v-model="form.priority" placeholder="选择优先级">
              <el-option
                v-for="item in priorityOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </div>
          <div v-if="isEdit" class="field">
            <label>当前状态</label>
            <el-select v-model="form.status" placeholder="选择状态">
              <el-option
                v-for="item in statusOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </div>
          <div class="field">
            <label>预估金额</label>
            <el-input-number
              v-model="form.expectAmount"
              :min="0"
              :precision="2"
              :step="1"
              controls-position="right"
            >
              <template #suffix>
                <span class="amount-unit">万元</span>
              </template>
            </el-input-number>
          </div>

          <div class="field span-full">
            <label>需求文件</label>
            <div
              class="req-drop-zone"
              :class="{ 'is-dragover': dragActive, 'is-uploading': uploading }"
              @dragenter.prevent="onDragEnter"
              @dragover.prevent
              @dragleave.prevent="onDragLeave"
              @drop.prevent="onDrop"
            >
              <el-upload
                class="req-drop"
                drag
                multiple
                action="#"
                :show-file-list="false"
                :disabled="uploading"
                :http-request="onDropUpload"
              >
                <div v-loading="uploading" class="req-drop-text">
                  <CloudUpload :size="18" :stroke-width="1.8" />
                  <b v-if="dragActive">松开鼠标即可上传</b>
                  <b v-else-if="uploading">正在上传，请稍候…</b>
                  <b v-else>把需求文件拖到这里，或点击选择</b>
                  <span>
                    {{
                      isEdit
                        ? '支持 pdf / word / excel / 图片 / 压缩包，单文件 ≤ 20MB'
                        : '先选好文件，保存需求后自动上传'
                    }}
                  </span>
                </div>
              </el-upload>
            </div>
            <ul v-if="pendingDocs.length" class="file-list">
              <li v-for="(file, index) in pendingDocs" :key="`${file.name}-${index}`">
                <span class="file-name" :title="file.name">{{ file.name }}</span>
                <span class="file-meta">{{ sizeText(file.size) }} · 待上传</span>
                <el-button link type="danger" size="small" @click="removePendingDoc(index)">移除</el-button>
              </li>
            </ul>
            <ul v-if="attachments.length" class="file-list">
              <li v-for="item in attachments" :key="String(item.fileId)">
                <span class="file-name" :title="item.fileName">{{ item.fileName }}</span>
                <span class="file-meta">{{ sizeText(item.size) }} · {{ item.uploader || '—' }}</span>
                <el-button
                  link
                  type="primary"
                  size="small"
                  :icon="Download"
                  @click="downloadRequirementFile(String(item.fileId), String(item.fileName || '附件'))"
                >
                  下载
                </el-button>
                <el-button
                  link
                  type="danger"
                  size="small"
                  :icon="Trash2"
                  @click="removeFile(item)"
                >
                  删除
                </el-button>
              </li>
            </ul>
          </div>
        </div>

        <!-- 需求说明是填写主战场：放到右栏，滚动左侧字段时始终可见（与提交 Bug 一致） -->
        <div class="field desc-pane">
          <label>需求说明</label>
          <RichTextEditor
            ref="editorRef"
            v-model="form.requirement"
            :min-height="360"
            placeholder="客户原话、功能范围、交付要求、关键时间节点…&#10;可直接粘贴或拖入截图"
            @image="onEditorImage"
          >
            <template #toolbar-extra="{ disabled }">
              <span class="tpl-sep" aria-hidden="true"></span>
              <el-dropdown trigger="click" :disabled="disabled" @command="applyRequirementTemplate">
                <button type="button" class="tpl-btn" :disabled="disabled" @mousedown.prevent>
                  应用模板
                  <ChevronDown :size="12" :stroke-width="2" />
                </button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item v-for="tpl in reqTemplates" :key="tpl.id" :command="tpl.id">
                      {{ tpl.name }}
                    </el-dropdown-item>
                    <el-dropdown-item v-if="!reqTemplates.length" disabled>
                      暂无已保存模板
                    </el-dropdown-item>
                    <el-dropdown-item divided command="__manage__">管理模板…</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
              <button
                type="button"
                class="tpl-btn"
                :disabled="disabled"
                title="把当前需求说明保存为可复用模板"
                @mousedown.prevent
                @click="saveRequirementTemplate"
              >
                保存为模板
              </button>
            </template>
          </RichTextEditor>
          <span v-if="uploading" class="field-tip">正在上传，请稍候…</span>
        </div>
      </div>

      <div class="action-bar">
        <span class="form-tip">需求名称必填；客户可以后补，附件保存后仍可继续上传。</span>
        <div class="action-btns">
          <el-button @click="cancel">取消</el-button>
          <el-button type="primary" :loading="saving || uploading" @click="save">
            {{ isEdit ? '保存修改' : '保存' }}
          </el-button>
        </div>
      </div>
    </div>

    <el-dialog v-model="applyTplVisible" title="应用模板" width="440px">
      <p class="apply-tpl-tip">
        当前需求说明已有内容。应用「{{ pendingTemplate?.name }}」时，选择追加到现有内容末尾，还是覆盖替换？
      </p>
      <template #footer>
        <el-button @click="applyTplVisible = false">取消</el-button>
        <el-button type="danger" plain @click="pendingTemplate && runApplyTemplate(pendingTemplate, 'overwrite')">
          覆盖替换
        </el-button>
        <el-button type="primary" @click="pendingTemplate && runApplyTemplate(pendingTemplate, 'append')">
          追加到末尾
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="tplManageVisible" title="需求说明模板管理" width="90%" style="max-width: 560px">
      <el-empty v-if="!reqTemplates.length" description="暂无已保存的模板" :image-size="64" />
      <ul v-else class="tpl-list">
        <li v-for="tpl in reqTemplates" :key="tpl.id" class="tpl-item">
          <div class="tpl-item-main">
            <b>{{ tpl.name }}</b>
            <span>{{ templatePreview(tpl.html) }}</span>
          </div>
          <el-button link type="danger" size="small" @click="removeRequirementTemplate(tpl)">
            删除
          </el-button>
        </li>
      </ul>
    </el-dialog>
  </div>
</template>

<style scoped>
.req-editor-page {
  padding-bottom: 18px;
}

.editor-head {
  display: flex;
  align-items: center;
  gap: 14px;
}

.head-main {
  display: flex;
  align-items: baseline;
  gap: 10px;
  min-width: 0;
}

.head-main h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--pms-text);
}

.head-name {
  overflow: hidden;
  max-width: 520px;
  font-size: 12.5px;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.editor-card {
  display: flex;
  flex-direction: column;
}

/* 左栏填基本信息与附件、右栏写需求说明：与提交 Bug / 生产问题保持同一套排版 */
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

.field-tip {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.field :deep(.el-select),
.field :deep(.el-date-editor),
.field :deep(.el-input-number) {
  width: 100%;
}

.amount-unit {
  margin-right: 4px;
  font-size: 12px;
  color: var(--pms-text-3);
}

/* 右侧编辑区高度与 Bug 提交页一致：固定按视口算，首帧不闪动 */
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

.req-drop-zone {
  border: 1px dashed #cfdcf0;
  border-radius: 10px;
  background: #fafcff;
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease;
}

.req-drop-zone.is-dragover {
  border-color: var(--pms-primary);
  background: #f0f6ff;
}

.req-drop-zone.is-uploading {
  border-color: var(--pms-primary);
  background: linear-gradient(90deg, #f4f8ff 25%, #e9f2ff 50%, #f4f8ff 75%);
  background-size: 200% 100%;
  animation: req-flow 1.2s linear infinite;
}

@keyframes req-flow {
  from {
    background-position: 200% 0;
  }
  to {
    background-position: 0 0;
  }
}

.req-drop :deep(.el-upload-dragger) {
  padding: 16px 12px;
  border: none;
  background: transparent;
}

.req-drop-text {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  color: var(--pms-text-3);
  font-size: 12px;
}

.req-drop-text b {
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
}

.file-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 8px 0 0;
  padding: 0;
  list-style: none;
}

.file-list li {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 10px;
  border: 1px solid var(--pms-line-soft, #e9eef6);
  border-radius: 6px;
  background: #fbfcfe;
}

.file-name {
  flex: 1 1 auto;
  overflow: hidden;
  font-size: 12.5px;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.file-meta {
  flex: none;
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.action-bar {
  position: sticky;
  bottom: 0;
  z-index: 3;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  width: 100%;
  margin-top: 18px;
  padding: 14px 0 0;
  border-top: 1px solid var(--pms-line-soft);
  background: var(--pms-surface);
}

.form-tip {
  font-size: 12px;
  color: var(--pms-text-3);
}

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

.apply-tpl-tip {
  margin: 0;
  font-size: 13.5px;
  line-height: 1.6;
  color: var(--pms-text-2);
}

.tpl-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 52vh;
  margin: 0;
  padding: 0;
  overflow-y: auto;
  list-style: none;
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

.action-btns {
  display: inline-flex;
  gap: 8px;
  margin-left: auto;
}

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
