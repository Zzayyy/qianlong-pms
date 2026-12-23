<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox, type InputInstance } from 'element-plus'
import { ArrowLeft, CloudUpload, Download, PenLine, Trash2 } from 'lucide-vue-next'
import {
  addIssueComment,
  changeIssueStatus,
  deleteIssue,
  deleteIssueFile,
  downloadIssueFile,
  issueAttachmentUrl,
  issueDetail,
  updateIssue,
  uploadIssueFile,
  type IssueDetailData
} from '@/api'
import { applyImageUrls, inlineImageIds, plainToHtml } from '@/utils/richText'
import { ISSUE_REJECT_SOURCE, ISSUE_RESOLUTION, dictOf, type DictItem } from '@/utils/dict'
import { setPageTitle } from '@/utils/pageTitle'
import { goBackOr } from '@/utils/navigation'
import { useUserStore } from '@/stores/user'
import IssueRejectDialog from '@/components/IssueRejectDialog.vue'
import IssueExpectDateDialog from '@/components/IssueExpectDateDialog.vue'

defineOptions({ name: 'IssueDetailPage' })

const route = useRoute()
const router = useRouter()
const store = useUserStore()

const issueType = computed(() => String(route.meta.issueType || 'BUG').toUpperCase())
const isProd = computed(() => issueType.value === 'PROD')
const listPath = computed(() => (isProd.value ? '/prod-issues' : '/bugs'))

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

const FIELD_LABEL: Record<string, string> = {
  title: '标题',
  description: '描述',
  severity: '严重程度',
  priority: '优先级',
  ownerId: '负责人',
  projectId: '项目',
  foundDate: '发现时间',
  expectFinishDate: '预计处理完成',
  remark: '备注',
  productVersion: '版本信息',
  status: '状态',
  resolution: '关闭结论',
  rejectable: '可驳回'
}
const VALUE_LABEL: Record<string, Record<string, string>> = {
  severity: { LOW: '低', MEDIUM: '中', HIGH: '高', URGENT: '紧急' },
  priority: { LOW: '低', MEDIUM: '中', HIGH: '高' },
  // 历史日志里可能有「处理中」（状态已收敛为两态），保留映射避免显示裸编码
  status: { OPEN: '待处理', IN_PROGRESS: '处理中', CLOSED: '已关闭' },
  resolution: {
    FIXED: '已解决',
    REJECTED: '不予处理',
    DUPLICATE: '重复',
    CANNOT_REPRO: '无法复现',
    DEFERRED: '遗留'
  }
}

const issueId = computed(() => String(route.params.id || ''))
const detail = ref<IssueDetailData | null>(null)
const loading = ref(false)

/* 附件列表：描述里已经内嵌的图片不再重复列一遍（历史图片附件仍在这里可下载） */
const inlineIds = computed(() => new Set(inlineImageIds(detail.value?.description || '')))

const attachments = computed(() =>
  (detail.value?.attachments || []).filter(
    (item) => !inlineIds.value.has(String(item.fileId))
  )
)

const imageUrls = ref<Record<string, string>>({})

const revokeImageUrls = () => {
  Object.values(imageUrls.value).forEach((url) => URL.revokeObjectURL(url))
  imageUrls.value = {}
}

/** 描述（富文本）：内嵌图片按附件 ID 换成 blob 地址后渲染，历史纯文本自动转段落。 */
const descriptionHtml = computed(() =>
  applyImageUrls(plainToHtml(detail.value?.description || ''), imageUrls.value)
)

/** 图片接口需要鉴权，先转 blob URL：只处理描述里内嵌的图片，并发拉取减少等待。 */
const loadImageUrls = async () => {
  const ids = Array.from(new Set<string>(inlineImageIds(detail.value?.description || ''))).filter(
    (key) => key && !imageUrls.value[key]
  )
  if (!ids.length) return
  const results = await Promise.all(
    ids.map(async (key) => {
      try {
        return [key, await issueAttachmentUrl(issueId.value, key)] as const
      } catch {
        /* 单张失败不影响其他图片 */
        return null
      }
    })
  )
  for (const item of results) {
    if (item) imageUrls.value[item[0]] = item[1]
  }
}

/** 描述内嵌图按出现顺序收集：点击正文里的图片时用它打开大图查看器 */
const inlineImageUrls = computed(() =>
  inlineImageIds(detail.value?.description || '')
    .map((id) => imageUrls.value[id])
    .filter((url): url is string => Boolean(url))
)
const viewerVisible = ref(false)
const viewerIndex = ref(0)

const openInlineImage = (event: MouseEvent) => {
  const target = event.target as HTMLElement | null
  if (!target || target.tagName !== 'IMG') return
  const index = inlineImageUrls.value.indexOf((target as HTMLImageElement).src)
  if (index < 0) return
  viewerIndex.value = index
  viewerVisible.value = true
}

const severityMeta = (value: string) => SEVERITY[value] || SEVERITY.MEDIUM
/** 预计完成超期天数：仅未关闭且预计完成日早于今天的按天计。 */
const expectOverdueDays = computed(() => {
  const row = detail.value
  if (!row || row.status === 'CLOSED' || !row.expectFinishDate) return 0
  const due = Date.parse(`${String(row.expectFinishDate).slice(0, 10)}T23:59:59`)
  if (!Number.isFinite(due)) return 0
  const diff = Date.now() - due
  return diff > 0 ? Math.ceil(diff / 86400000) : 0
})
const statusMeta = (value: string): DictItem =>
  STATUS[value] || { label: value || '—', type: 'info' }
/** 已关闭问题的关闭结论；未关闭或旧数据为空时返回 null。 */
const resolutionMeta = computed(() =>
  detail.value?.status === 'CLOSED' && detail.value?.resolution
    ? dictOf(ISSUE_RESOLUTION, detail.value.resolution)
    : null
)

const me = computed(() => String(store.profile?.id || ''))
const canManage = computed(() => store.has('issue:manage'))
const canEdit = computed(() => {
  const row = detail.value
  if (!row) return false
  return (
    canManage.value ||
    String(row.reporterId || '') === me.value ||
    String(row.ownerId || '') === me.value
  )
})
/** 预计处理完成时间：负责人 / 问题管理员可设，未指派时提报人可临时填；关闭后锁定。 */
const canEditExpect = computed(() => {
  const row = detail.value
  if (!row || row.status === 'CLOSED') return false
  if (canManage.value) return true
  if (row.ownerId) return String(row.ownerId) === me.value
  return String(row.reporterId || '') === me.value
})

/** 被驳回待返工：状态仍是待处理，靠驳回来源单独标记。 */
const rejected = computed(
  () => detail.value?.status !== 'CLOSED' && Boolean(detail.value?.rejectSource)
)
const rejectMeta = computed(() =>
  rejected.value ? dictOf(ISSUE_REJECT_SOURCE, detail.value?.rejectSource) : null
)
const rejectVisible = ref(false)
/** 驳回记录单独成块；通用历史里不再重复展示 */
const rejectLogs = computed(() => detail.value?.rejectLogs || [])
const historyLogs = computed(() =>
  (detail.value?.logs || []).filter((log) => log.action !== 'REJECT')
)
/** 驳回只给提报人 / 问题管理员：负责人不能自己交付、自己验收。 */
const canReject = computed(() => {
  const row = detail.value
  if (!row || !row.rejectable) return false
  if (canManage.value) return true
  return String(row.reporterId || '') === me.value && String(row.ownerId || '') !== me.value
})

const load = async () => {
  const id = issueId.value
  if (!id) {
    await router.replace(listPath.value)
    return
  }
  loading.value = true
  try {
    const data = await issueDetail(id)
    detail.value = data
    // 图片附件重新生成预览地址（旧的 objectURL 先释放）
    revokeImageUrls()
    await loadImageUrls()
    // 标签栏与面包屑显示问题编号，同时打开多条时能区分
    setPageTitle(route.path, `${data.issueNo} ${data.title}`)
  } catch {
    await router.replace(listPath.value)
  } finally {
    loading.value = false
  }
}

/** 返回上一页（列表 / 工作台 / 看板等）；直接打开详情时回落到对应问题列表。 */
const backToList = () => goBackOr(router, listPath.value)
/** 编辑走独立页面：描述要能放大贴图标注 */
const goEdit = () => router.push(`${listPath.value}/${issueId.value}/edit`)

const timeText = (value: string) => {
  const text = String(value || '').replace('T', ' ')
  return text.length >= 19 ? text.slice(0, 19) : text || '—'
}

const valueText = (field: string, value: string) => {
  const text = String(value ?? '')
  return VALUE_LABEL[field]?.[text] ?? (text || '空')
}

/** 历史记录一句话文案：谁、什么时候、做了什么。 */
const logText = (log: IssueDetailData['logs'][number]) => {
  if (log.action === 'CREATE') return '创建了问题'
  if (log.action === 'DELETE') return '删除了问题'
  if (log.action === 'COMMENT') return '发表了评论'
  if (log.action === 'REJECT') {
    // 新日志来源写在 oldValue，旧日志是「测试驳回：原因」整段
    const label = ISSUE_REJECT_SOURCE[String(log.oldValue || '').toUpperCase()]?.label
    return label ? `发起了${label}` : `发起了${log.newValue}`
  }
  if (log.action === 'STATUS' && (!log.field || log.field === 'status')) {
    return `将状态从「${valueText('status', log.oldValue)}」改为「${valueText('status', log.newValue)}」`
  }
  if (log.field === 'resolution') {
    return log.newValue
      ? `关闭结论设为「${valueText('resolution', log.newValue)}」`
      : '重开问题，清除关闭结论'
  }
  const label = FIELD_LABEL[log.field] || log.field || '字段'
  if (log.field === 'ownerId') {
    return `将负责人从「${log.oldValue || '未指派'}」指派给「${log.newValue || '未指派'}」`
  }
  if (log.field === 'confirmed') return '确认了问题'
  if (log.field === 'description') return '修改了问题描述'
  if (!log.field && log.action === 'UPDATE') return '修改了问题'
  return `将${label}从「${valueText(log.field, log.oldValue)}」改为「${valueText(log.field, log.newValue)}」`
}

type HistoryLog = IssueDetailData['logs'][number]

/** 历史记录左侧圆点：创建/编辑灰，状态流转蓝，关闭/结论按结果着色。 */
const logDotTone = (log: HistoryLog) => {
  if (log.action === 'DELETE') return 'is-danger'
  if (log.action === 'CREATE') return 'is-create'
  if (log.action === 'COMMENT') return 'is-info'
  if (log.field === 'resolution') {
    // 结论为空 = 重开并清除结论
    if (!log.newValue) return 'is-reopen'
    const tone = ISSUE_RESOLUTION[String(log.newValue)]?.type
    if (tone === 'warning') return 'is-defer'
    return tone === 'success' ? 'is-fixed' : 'is-info'
  }
  if (log.action === 'STATUS') {
    return String(log.newValue) === 'CLOSED' ? 'is-close' : 'is-status'
  }
  return 'is-edit'
}

/** 关闭结论（遗留、重复…）单独渲染成小标签，其余日志仍是一句话。 */
const logResolutionTag = (log: HistoryLog) => {
  if (log.field !== 'resolution' || !log.newValue) return null
  const meta = ISSUE_RESOLUTION[String(log.newValue)]
  return meta ? { label: meta.label, tone: meta.type } : null
}

const historyViews = computed(() =>
  historyLogs.value.map((log) => ({
    log,
    tone: logDotTone(log),
    tag: logResolutionTag(log)
  }))
)

/** 历史备注正文较长时默认折叠，点「展开全部」查看 */
const noteExpanded = ref<Record<string, boolean>>({})
const LONG_NOTE_LEN = 180
const isLongNote = (content: string) =>
  content.length > LONG_NOTE_LEN || content.split('\n').length > 4
const toggleNote = (id: string) => {
  noteExpanded.value[id] = !noteExpanded.value[id]
}

/** 评论输入：默认收起为「写评论」入口，展开后纯文本输入；不修改问题描述 */
const commentText = ref('')
const commentSubmitting = ref(false)
const commentEditing = ref(false)
const commentInputRef = ref<InputInstance | null>(null)
/** 点开「写评论」后直接把光标放进输入框，已有草稿不选中，避免误删 */
const openComment = async () => {
  commentEditing.value = true
  await nextTick()
  commentInputRef.value?.focus()
}
const cancelComment = () => {
  if (commentSubmitting.value) return
  commentEditing.value = false
  commentText.value = ''
}
const submitComment = async () => {
  const content = commentText.value.trim()
  const id = String(detail.value?.id || '')
  if (!content || !id || commentSubmitting.value) return
  commentSubmitting.value = true
  try {
    await addIssueComment(id, content)
    commentText.value = ''
    commentEditing.value = false
    ElMessage.success('评论已发表')
    await load()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    commentSubmitting.value = false
  }
}

const setStatus = async (status: string, resolution = '') => {
  if (!detail.value) return
  try {
    await changeIssueStatus(String(detail.value.id), status, resolution)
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

/* ------------------------------ 预计处理完成时间 ------------------------------ */

const expectVisible = ref(false)
const expectSaving = ref(false)
const expectDialogTitle = computed(() =>
  detail.value?.expectFinishDate ? '修改预计处理完成时间' : '设置预计处理完成时间'
)
const expectDialogHint = '保存或调整后将通知提报人；仅负责人或问题管理员可修改。'

const openExpectDialog = () => {
  if (!canEditExpect.value) {
    ElMessage.warning('仅负责人或问题管理员可修改预计处理完成时间')
    return
  }
  expectVisible.value = true
}

const saveExpectDate = async (date: string) => {
  const row = detail.value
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

const remove = async () => {
  if (!detail.value) return
  try {
    await ElMessageBox.confirm(`确认删除「${detail.value.title}」？`, '删除问题', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await deleteIssue(String(detail.value.id))
    ElMessage.success('问题已删除')
    await backToList()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

/* 附件上传：上传后刷新列表，下载走统一鉴权下载 */
const uploading = ref(false)

const uploadRequest = async (options: any, label = '附件') => {
  if (!detail.value) return
  uploading.value = true
  try {
    const data = new FormData()
    data.append('file', options.file)
    await uploadIssueFile(String(detail.value.id), data)
    ElMessage.success(`${label}已上传`)
    options.onSuccess?.({})
    await load()
  } catch (error) {
    options.onError?.(error)
  } finally {
    uploading.value = false
  }
}

/** 拖拽上传：文件统一进附件列表（图片请在描述里粘贴，直接内嵌到正文） */
const dropRef = ref<any>()
const dragActive = ref(false)
const dragDepth = ref(0)
const onDropDragEnter = () => {
  if (uploading.value) return
  dragDepth.value += 1
  dragActive.value = true
}
const onDropDragLeave = () => {
  dragDepth.value = Math.max(dragDepth.value - 1, 0)
  if (dragDepth.value === 0) dragActive.value = false
}
const onDropDrop = () => {
  dragDepth.value = 0
  dragActive.value = false
}
const dropUploadRequest = async (options: any) => {
  await uploadRequest(options, '附件')
  dropRef.value?.clearFiles()
}

const removeAttachment = async (row: any) => {
  if (!detail.value) return
  try {
    await ElMessageBox.confirm(`确认删除附件「${row.fileName}」？`, '删除附件', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await deleteIssueFile(String(detail.value.id), String(row.fileId))
    ElMessage.success('附件已删除')
    await load()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

const sizeText = (size: unknown) => {
  const value = Number(size || 0)
  if (value <= 0) return '—'
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${(value / 1024 / 1024).toFixed(1)} MB`
}

watch(issueId, () => {
  load()
})

onMounted(load)

onBeforeUnmount(revokeImageUrls)
</script>

<template>
  <div v-loading="loading" class="pms-page">
    <!-- 顶部条：左边只放编号/标题/状态，右边只放操作按钮，避免状态和按钮混在一起 -->
    <div class="pms-card top-bar">
      <div class="top-main">
        <el-button link type="primary" class="back-btn" :icon="ArrowLeft" @click="backToList">
          返回
        </el-button>
        <span class="top-divider"></span>
        <span class="issue-no">{{ detail?.issueNo || '—' }}</span>
        <h2 class="issue-title">{{ detail?.title || '' }}</h2>
        <span class="top-tags">
          <el-tag :type="statusMeta(detail?.status || '').type">
            {{ statusMeta(detail?.status || '').label }}
          </el-tag>
          <el-tag v-if="resolutionMeta" :type="resolutionMeta.type">
            {{ resolutionMeta.label }}
          </el-tag>
          <el-tag v-if="rejectMeta" :type="rejectMeta.type">
            {{ rejectMeta.label }}
          </el-tag>
        </span>
      </div>
      <div class="top-actions">
        <template v-if="canEdit">
          <el-button plain size="small" @click="goEdit">编辑</el-button>
          <el-button
            v-if="detail?.status === 'OPEN' && !detail?.expectFinishDate && canEditExpect"
            type="primary"
            size="small"
            @click="openExpectDialog()"
          >
            设置预计时间
          </el-button>
          <el-dropdown
            v-if="detail?.status === 'OPEN'"
            trigger="click"
            @command="(value) => setStatus('CLOSED', value)"
          >
            <el-button type="primary" plain size="small">关闭</el-button>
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
          <template v-else>
            <el-button
              v-if="canReject"
              type="danger"
              plain
              size="small"
              @click="rejectVisible = true"
            >
              驳回
            </el-button>
            <el-button type="primary" plain size="small" @click="setStatus('OPEN')">
              重开
            </el-button>
          </template>
          <el-button v-if="detail?.canDelete" type="danger" plain size="small" @click="remove">
            删除
          </el-button>
        </template>
      </div>
    </div>

    <div class="detail-layout">
      <!-- 左栏：正文与过程记录 -->
      <div class="detail-main">
        <div class="pms-card">
          <div class="block-head">
            <h4>问题描述</h4>
            <div class="head-tools">
              <el-button v-if="canEdit" link type="primary" @click="goEdit">
                编辑
              </el-button>
            </div>
          </div>
          <div
            v-if="descriptionHtml"
            class="text rich-desc"
            v-html="descriptionHtml"
            @click="openInlineImage"
          ></div>
          <p v-else class="text">暂无描述</p>
          <!-- 点正文图片看大图：图片墙去掉后，预览能力保留在这里 -->
          <el-image-viewer
            v-if="viewerVisible"
            :url-list="inlineImageUrls"
            :initial-index="viewerIndex"
            teleported
            @close="viewerVisible = false"
          />
          <template v-if="detail?.remark">
            <div class="block-head is-sub">
              <h4>备注</h4>
            </div>
            <p class="text">{{ detail.remark }}</p>
          </template>

          <!-- 附件一般很少：压缩成描述卡底部的一条，没有附件时只占一行 -->
          <div class="attach-block">
            <div class="block-head">
              <h4>附件<span class="block-count">{{ attachments.length }}</span></h4>
            </div>
            <ul v-if="attachments.length" class="attach-list">
              <li v-for="item in attachments" :key="String(item.fileId)">
                <span class="attach-name" :title="item.fileName">{{ item.fileName }}</span>
                <span class="attach-meta">
                  {{ sizeText(item.size) }} · {{ item.uploader || '—' }} ·
                  {{ timeText(item.uploadTime) }}
                </span>
                <span class="attach-ops">
                  <el-button
                    link
                    type="primary"
                    :icon="Download"
                    @click="downloadIssueFile(String(detail?.id || ''), String(item.fileId), item.fileName)"
                  >
                    下载
                  </el-button>
                  <el-button link type="danger" :icon="Trash2" @click="removeAttachment(item)">
                    删除
                  </el-button>
                </span>
              </li>
            </ul>
            <p v-else class="empty-line">暂无附件</p>
            <div
              v-if="detail?.canUpload"
              class="drop-zone"
              :class="{ 'is-dragover': dragActive, 'is-uploading': uploading }"
              @dragenter.prevent="onDropDragEnter"
              @dragover.prevent
              @dragleave.prevent="onDropDragLeave"
              @drop.prevent="onDropDrop"
            >
              <el-upload
                ref="dropRef"
                drag
                multiple
                :show-file-list="false"
                :http-request="dropUploadRequest"
                :disabled="uploading"
                class="drop-upload"
              >
                <div class="drop-inner">
                  <CloudUpload class="drop-icon" :size="18" :stroke-width="1.8" />
                  <span v-if="uploading">正在上传，请稍候…</span>
                  <span v-else-if="dragActive">松开鼠标即可上传</span>
                  <span v-else>拖拽附件到这里，或 <em>点击选择</em></span>
                </div>
              </el-upload>
            </div>
          </div>
        </div>

        <div v-if="rejectLogs.length" class="pms-card">
          <div class="block-head">
            <h4>驳回记录<span class="block-count">{{ rejectLogs.length }}</span></h4>
          </div>
          <ol class="reject-list">
            <li v-for="(item, index) in rejectLogs" :key="String(item.id)">
              <div class="reject-head">
                <el-tag size="small" type="danger" effect="plain">
                  {{ ISSUE_REJECT_SOURCE[item.source]?.label || item.source || '驳回' }}
                </el-tag>
                <span class="reject-round">第 {{ rejectLogs.length - index }} 次</span>
                <span class="reject-meta">
                  {{ timeText(item.createTime) }} · {{ item.operatorName || '未知用户' }}
                </span>
              </div>
              <p class="reject-reason">{{ item.reason || '未填写原因' }}</p>
            </li>
          </ol>
        </div>

        <div class="pms-card">
          <div class="block-head">
            <h4>历史记录<span class="block-count">{{ historyLogs.length }}</span></h4>
            <el-button
              v-if="detail?.canComment && !commentEditing"
              class="comment-trigger"
              link
              type="primary"
              size="small"
              :icon="PenLine"
              @click="openComment"
            >
              写评论
            </el-button>
          </div>
          <div v-if="detail?.canComment && commentEditing" class="comment-box">
            <el-input
              ref="commentInputRef"
              v-model="commentText"
              type="textarea"
              :rows="3"
              resize="none"
              maxlength="2000"
              placeholder="补充处理说明、验证结果或讨论意见；评论不会修改问题描述"
            />
            <div class="comment-actions">
              <span v-if="commentText.length" class="comment-tip">
                {{ commentText.length }} / 2000
              </span>
              <span class="comment-btns">
                <el-button size="small" :disabled="commentSubmitting" @click="cancelComment">
                  取消
                </el-button>
                <el-button
                  type="primary"
                  size="small"
                  :loading="commentSubmitting"
                  :disabled="!commentText.trim()"
                  @click="submitComment"
                >
                  发表评论
                </el-button>
              </span>
            </div>
          </div>
          <ol v-if="historyViews.length" class="log-list">
            <li v-for="(item, index) in historyViews" :key="String(item.log.id)">
              <span class="log-dot" :class="item.tone"></span>
              <span class="log-line">
                {{ timeText(item.log.createTime) }}，由
                <b>{{ item.log.operatorName || '未知用户' }}</b>
                <template v-if="item.tag">
                  关闭结论设为
                  <span class="log-tag" :class="`is-${item.tag.tone}`">{{ item.tag.label }}</span>
                </template>
                <template v-else>{{ logText(item.log) }}</template>
                <span v-if="index === 0" class="log-new">最新</span>
              </span>
              <div
                v-if="item.log.content"
                class="log-note"
                :class="{
                  'is-clamped': isLongNote(item.log.content) && !noteExpanded[String(item.log.id)]
                }"
              >
                <span class="log-note-text">{{ item.log.content }}</span>
                <button
                  v-if="isLongNote(item.log.content)"
                  type="button"
                  class="log-note-toggle"
                  @click="toggleNote(String(item.log.id))"
                >
                  {{ noteExpanded[String(item.log.id)] ? '收起' : '展开全部' }}
                </button>
              </div>
            </li>
          </ol>
          <p v-else class="empty-line">暂无历史记录</p>
        </div>
      </div>

      <!-- 右栏：基本信息与操作 -->
      <aside class="detail-side">
        <div class="pms-card">
          <div class="block-head">
            <h4>基本信息</h4>
          </div>
          <dl class="info-list">
            <div>
              <dt>项目</dt>
              <dd>{{ detail?.projectName || '—' }}</dd>
            </div>
            <div v-if="detail?.issueType === 'PROD'">
              <dt>产品</dt>
              <dd>{{ detail?.productName || '—' }}</dd>
            </div>
            <div v-if="detail?.issueType === 'PROD'">
              <dt>版本信息</dt>
              <dd>{{ detail?.productVersion || '—' }}</dd>
            </div>
            <div>
              <dt>严重程度</dt>
              <dd>
                <el-tag size="small" :type="severityMeta(detail?.severity || '').type" effect="plain">
                  {{ severityMeta(detail?.severity || '').label }}
                </el-tag>
              </dd>
            </div>
            <div>
              <dt>优先级</dt>
              <dd>{{ PRIORITY[detail?.priority || ''] || '—' }}</dd>
            </div>
            <div>
              <dt>状态</dt>
              <dd>
                <el-tag size="small" :type="statusMeta(detail?.status || '').type">
                  {{ statusMeta(detail?.status || '').label }}
                </el-tag>
              </dd>
            </div>
            <div>
              <dt>负责人</dt>
              <dd>{{ detail?.ownerName || '未指派' }}</dd>
            </div>
            <div>
              <dt>提报人</dt>
              <dd>{{ detail?.reporterName || '—' }}</dd>
            </div>
            <div>
              <dt>可驳回</dt>
              <dd>{{ detail?.rejectable ? '是' : '否' }}</dd>
            </div>
            <div>
              <dt>发现时间</dt>
              <dd>{{ timeText(detail?.foundDate || '') }}</dd>
            </div>
            <div>
              <dt>预计处理完成</dt>
              <dd>
                <span
                  v-if="detail?.expectFinishDate"
                  :class="{ 'is-overdue': expectOverdueDays > 0 }"
                >
                  {{ detail.expectFinishDate }}
                </span>
                <span v-else class="field-empty">未设置</span>
                <el-button
                  v-if="canEditExpect"
                  link
                  type="primary"
                  size="small"
                  class="expect-edit-btn"
                  @click="openExpectDialog()"
                >
                  {{ detail?.expectFinishDate ? '修改' : '设置' }}
                </el-button>
                <span v-if="expectOverdueDays > 0" class="overdue-tag">
                  超期 {{ expectOverdueDays }} 天
                </span>
              </dd>
            </div>
            <div>
              <dt>关闭时间</dt>
              <dd>{{ timeText(detail?.closeDate || '') }}</dd>
            </div>
            <div v-if="detail?.status === 'CLOSED'">
              <dt>关闭结论</dt>
              <dd>{{ resolutionMeta?.label || '—' }}</dd>
            </div>
            <div v-if="rejectMeta">
              <dt>驳回</dt>
              <dd>
                {{ rejectMeta.label }} · 待返工
                <span v-if="Number(detail?.rejectCount || 0) > 1" class="reject-count">
                  累计 {{ detail?.rejectCount }} 次
                </span>
              </dd>
            </div>
            <div v-if="rejectMeta && detail?.rejectReason">
              <dt>驳回原因</dt>
              <dd>{{ detail?.rejectReason }}</dd>
            </div>
            <div>
              <dt>累计工时</dt>
              <dd>{{ detail?.actualHours ? `${detail.actualHours} h` : '—' }}</dd>
            </div>
            <div>
              <dt>附件</dt>
              <dd>{{ attachments.length }}</dd>
            </div>
          </dl>
        </div>

      </aside>
    </div>

    <IssueExpectDateDialog
      v-model="expectVisible"
      :date="detail?.expectFinishDate || ''"
      :title="expectDialogTitle"
      :hint="expectDialogHint"
      :loading="expectSaving"
      @confirm="saveExpectDate"
    />

    <IssueRejectDialog
      v-model="rejectVisible"
      :issue-id="issueId"
      :issue-type="issueType"
      :issue-no="detail?.issueNo"
      @success="load"
    />
  </div>
</template>

<style scoped>
.top-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px 12px;
}

/* 状态属于信息，收在左侧信息区；右侧只剩操作按钮 */
.top-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  flex: none;
  gap: 8px;
}

.top-main {
  display: flex;
  align-items: center;
  flex: 1 1 auto;
  flex-wrap: wrap;
  gap: 6px 10px;
  min-width: 0;
}

.top-tags {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.back-btn {
  flex: none;
}

.top-divider {
  width: 1px;
  height: 16px;
  background: var(--pms-line);
}

.issue-no {
  flex: none;
  font-size: 12.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.issue-title {
  overflow: hidden;
  min-width: 0;
  margin: 0;
  font-size: 15.5px;
  font-weight: 600;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 左右两栏：左正文、右属性；窄屏自动堆叠 */
.detail-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
  align-items: start;
  gap: 0 14px;
}

.detail-main,
.detail-side {
  min-width: 0;
}

.block-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.block-head.is-sub {
  margin-top: 16px;
}

.head-tools {
  display: flex;
  align-items: center;
  gap: 8px;
}

.block-head h4 {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  font-size: 14.5px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--pms-primary-deep);
}

/* 标题左侧短竖条：与正文拉开层级，扫读时一眼定位各区块 */
.block-head h4::before {
  content: '';
  width: 3px;
  height: 14px;
  border-radius: 2px;
  background: var(--pms-primary);
}

.block-count {
  margin-left: 6px;
  font-size: 12px;
  font-weight: 400;
  color: var(--pms-text-3);
}

.text {
  margin: 0;
  font-size: 13px;
  line-height: 1.8;
  color: var(--pms-text-2);
  white-space: pre-wrap;
  word-break: break-word;
}

/* 描述正文（富文本）：段落不再吃预格式化空白，图片限宽并保留块间距 */
.rich-desc {
  white-space: normal;
}

.rich-desc :deep(p) {
  margin: 0 0 8px;
}

.rich-desc :deep(p:last-child) {
  margin-bottom: 0;
}

.rich-desc :deep(ul),
.rich-desc :deep(ol) {
  margin: 0 0 8px;
  padding-left: 22px;
}

.rich-desc :deep(blockquote) {
  margin: 0 0 8px;
  padding: 4px 10px;
  border-left: 3px solid var(--pms-line);
  color: var(--pms-text-2);
}

.rich-desc :deep(img) {
  display: block;
  max-width: 100%;
  margin: 10px 0;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  cursor: zoom-in;
}

/* 信息栏：属性名固定宽度，值自动换行 */
.info-list {
  display: grid;
  gap: 9px;
  margin: 0;
  font-size: 12.5px;
}

.info-list > div {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.info-list dt {
  flex: none;
  width: 76px;
  color: var(--pms-text-3);
}

.info-list dd {
  flex: 1;
  min-width: 0;
  margin: 0;
  color: var(--pms-text);
  word-break: break-all;
}

.reject-count {
  margin-left: 6px;
  font-size: 12px;
  color: var(--pms-danger);
}

.field-empty {
  color: var(--pms-text-3);
}

.expect-edit-btn {
  margin-left: 6px;
  padding: 0;
  font-size: 12px;
  vertical-align: baseline;
}

.is-overdue {
  color: var(--pms-danger);
  font-weight: 600;
}

.overdue-tag {
  display: inline-block;
  margin-left: 6px;
  padding: 0 6px;
  border-radius: 999px;
  font-size: 11px;
  line-height: 18px;
  color: var(--pms-danger);
  background: rgba(217, 48, 38, 0.1);
}

/* 评论入口：藏在历史记录标题右侧，点开后再展开输入区，平时不占时间线空间 */
.comment-trigger {
  padding: 0;
  font-weight: 500;
}

.comment-box {
  margin-bottom: 12px;
  padding: 8px 10px 7px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: var(--pms-surface);
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease;
}

.comment-box:focus-within {
  border-color: var(--pms-primary);
  box-shadow: 0 0 0 3px rgba(53, 109, 243, 0.08);
}

.comment-box :deep(.el-textarea__inner) {
  padding: 0;
  border: none;
  background: transparent;
  box-shadow: none !important;
  color: var(--pms-text);
  font-size: 13px;
  line-height: 1.65;
}

.comment-box :deep(.el-textarea__inner::placeholder) {
  color: var(--pms-text-3);
}

.comment-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 10px;
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--pms-line-soft);
}

.comment-tip {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.comment-btns {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

/* 历史记录：倒序时间线，最新一条右侧标「最新」 */
.log-list {
  position: relative;
  margin: 0;
  padding: 0 0 0 16px;
  list-style: none;
}

/* 贯穿圆点的时间轴 */
.log-list::before {
  content: '';
  position: absolute;
  left: 3px;
  top: 14px;
  bottom: 14px;
  width: 1px;
  background: var(--pms-line-soft);
}

.log-list li {
  position: relative;
  padding: 9px 0;
  font-size: 12.8px;
  line-height: 1.6;
  color: var(--pms-text-2);
  border-bottom: 1px dashed var(--pms-line-soft);
}

.log-list li:last-child {
  padding-bottom: 0;
  border-bottom: none;
}

.log-dot {
  position: absolute;
  left: -16px;
  top: 15px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--pms-text-3);
  box-shadow: 0 0 0 2px var(--pms-surface);
}

.log-dot.is-create,
.log-dot.is-edit,
.log-dot.is-info {
  background: #b6bcc6;
}

.log-dot.is-status {
  background: var(--pms-primary);
}

.log-dot.is-close,
.log-dot.is-defer,
.log-dot.is-reopen {
  background: var(--el-color-warning);
}

.log-dot.is-fixed {
  background: var(--el-color-success);
}

.log-dot.is-danger {
  background: var(--el-color-danger);
}

/* 关键结论的小标签：遗留橙色、已解决绿色、其余中性 */
.log-tag {
  display: inline-flex;
  align-items: center;
  height: 18px;
  padding: 0 6px;
  border-radius: 4px;
  font-size: 11.5px;
  font-weight: 500;
  line-height: 1;
  background: #f1f4f9;
  color: var(--pms-text-2);
  vertical-align: 1px;
}

.log-tag.is-success {
  background: #eaf7ef;
  color: #2f8a52;
}

.log-tag.is-warning {
  background: #fdf3e2;
  color: #a86700;
}

.log-tag.is-danger {
  background: #fdeeee;
  color: #c53f3f;
}

/* 最新一条的标记：跟着记录走，不依赖列表顺序提示 */
.log-new {
  display: inline-flex;
  align-items: center;
  height: 17px;
  margin-left: 6px;
  padding: 0 5px;
  border-radius: 4px;
  background: var(--pms-primary-weak);
  font-size: 11px;
  line-height: 1;
  color: var(--pms-primary-deep);
  vertical-align: 1px;
}

.log-line b {
  color: var(--pms-text);
  font-weight: 600;
}

/* 历史备注正文：纯文本保留换行，长内容折叠 */
.log-note {
  margin-top: 5px;
  padding: 6px 10px;
  border: 1px solid var(--pms-line-soft);
  border-radius: 6px;
  background: var(--pms-bg-soft);
  color: var(--pms-text-2);
  font-size: 12.5px;
  line-height: 1.65;
}

.log-note-text {
  display: block;
  white-space: pre-wrap;
  word-break: break-word;
}

.log-note.is-clamped .log-note-text {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 4;
  overflow: hidden;
}

.log-note-toggle {
  margin-top: 2px;
  padding: 0;
  border: none;
  background: none;
  color: var(--pms-primary);
  font-size: 12px;
  line-height: 1.6;
  cursor: pointer;
}

.log-note-toggle:hover {
  color: var(--pms-primary-deep);
}

/* 驳回记录：来源 + 第几次 + 时间、操作人，原因单独一行 */
.reject-list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.reject-list li {
  padding: 10px 0;
  border-bottom: 1px dashed var(--pms-line-soft);
}

.reject-list li:last-child {
  padding-bottom: 0;
  border-bottom: none;
}

.reject-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 12.5px;
}

.reject-round {
  font-weight: 600;
  color: var(--pms-text);
}

.reject-meta {
  margin-left: auto;
  font-size: 12px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.reject-reason {
  margin: 6px 0 0;
  font-size: 12.8px;
  line-height: 1.7;
  color: var(--pms-text-2);
  white-space: pre-wrap;
  word-break: break-word;
}

/* 附件：描述卡底部的紧凑列表，没有附件时只占一行 */
.attach-block {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px dashed var(--pms-line-soft);
}

.attach-list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.attach-list li {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 0;
  font-size: 12.8px;
}

.attach-name {
  flex: 1 1 auto;
  overflow: hidden;
  min-width: 0;
  color: var(--pms-text-2);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.attach-meta {
  flex: none;
  font-size: 12px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.attach-ops {
  display: flex;
  flex: none;
  align-items: center;
  gap: 2px;
}

.empty-line {
  margin: 0;
  font-size: 12.5px;
  color: var(--pms-text-3);
}

/* 拖拽上传：悬停 / 拖入高亮并轻跳，上传中显示流动进度条 */
.drop-zone {
  position: relative;
  margin-top: 10px;
  border-radius: 8px;
}

.drop-upload {
  display: block;
  margin-top: 0;
}

.drop-upload :deep(.el-upload) {
  width: 100%;
}

.drop-upload :deep(.el-upload-dragger) {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 62px;
  padding: 0 12px;
  border: 1px dashed var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
  transition:
    border-color 0.18s ease,
    background 0.18s ease,
    box-shadow 0.18s ease,
    transform 0.18s ease;
}

.drop-zone:not(.is-uploading):hover :deep(.el-upload-dragger) {
  border-color: var(--pms-primary, #2f6bff);
  background: #f2f6ff;
}

/* Element Plus 自己也会给拖拽中的 dragger 加 is-dragover，这里统一成同一套视觉效果 */
.drop-zone.is-dragover :deep(.el-upload-dragger),
.drop-upload :deep(.el-upload-dragger.is-dragover) {
  border-style: solid;
  border-color: var(--pms-primary, #2f6bff);
  background: #edf3ff;
  box-shadow: 0 0 0 3px rgba(53, 109, 243, 0.12);
  transform: translateY(-1px);
}

.drop-zone.is-dragover .drop-inner {
  color: var(--pms-primary-deep, #285edb);
  font-weight: 500;
}

.drop-zone.is-dragover .drop-icon {
  color: var(--pms-primary, #2f6bff);
  animation: drop-bounce 0.7s ease-in-out infinite alternate;
}

@keyframes drop-bounce {
  from {
    transform: translateY(0);
  }
  to {
    transform: translateY(-3px);
  }
}

.drop-zone.is-uploading :deep(.el-upload-dragger) {
  border-color: var(--pms-primary, #2f6bff);
  background: #f5f8ff;
  cursor: progress;
}

.drop-zone.is-uploading::after {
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
  animation: drop-progress 1.1s linear infinite;
}

@keyframes drop-progress {
  from {
    background-position: -60% 0;
  }
  to {
    background-position: 160% 0;
  }
}

.drop-inner {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
  color: var(--pms-text-3);
  transition: color 0.18s ease;
}

.drop-icon {
  transition:
    color 0.18s ease,
    transform 0.18s ease;
}

.drop-inner em {
  font-style: normal;
  color: var(--pms-primary, #2f6bff);
}

@media (max-width: 1100px) {
  .detail-layout {
    grid-template-columns: minmax(0, 1fr);
  }

  .detail-side {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
    gap: 14px;
  }

  .detail-side .pms-card {
    margin-bottom: 0;
  }
}

@media (max-width: 768px) {
  .issue-title {
    white-space: normal;
  }
}
</style>
