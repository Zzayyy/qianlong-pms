<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowLeft, Download, PenLine } from 'lucide-vue-next'
import {
  convertRequirementToProject,
  dictItems,
  downloadRequirementFile,
  requirementDetail,
  requirementFileObjectUrl,
  requirementFiles,
  requirementProjectSummary
} from '@/api'
import ProjectSummaryDialog from '@/components/ProjectSummaryDialog.vue'
import { PROJECT_STATUS, dictOf } from '@/utils/dict'
import { setPageTitle } from '@/utils/pageTitle'
import { goBackOr, notifyPageStale } from '@/utils/navigation'
import { applyImageUrls, inlineImageIds, plainToHtml } from '@/utils/richText'
import { useUserStore } from '@/stores/user'

defineOptions({ name: 'RequirementDetailPage' })

const route = useRoute()
const router = useRouter()
const store = useUserStore()

const reqId = computed(() => String(route.params.id || ''))
const detail = ref<any>({})
const files = ref<any[]>([])
const loading = ref(false)
const fileUrls = ref<Record<string, string>>({})

const priorityFallback = [
  { value: 'HIGH', label: '高', type: 'danger' as const },
  { value: 'MIDDLE', label: '中', type: 'warning' as const },
  { value: 'LOW', label: '低', type: 'info' as const }
]
const statusFallback: Record<string, { label: string; type: 'primary' | 'success' | 'info' | 'warning' }> = {
  OPEN: { label: '待评估', type: 'warning' },
  EVALUATING: { label: '评估中', type: 'primary' },
  PROJECT: { label: '已转项目', type: 'success' },
  CLOSED: { label: '已关闭', type: 'info' },
  VOID: { label: '作废', type: 'info' }
}
const priorityDict = ref<{ value: string; label: string }[]>([])
const statusDict = ref<{ value: string; label: string }[]>([])
const priorityLabel = computed(
  () =>
    priorityDict.value.find((item) => item.value === detail.value.priority)?.label ||
    priorityFallback.find((item) => item.value === detail.value.priority)?.label ||
    detail.value.priority ||
    '—'
)
const priorityTag = computed(() => {
  const code = String(detail.value.priority || '')
  return priorityFallback.find((item) => item.value === code)?.type || 'warning'
})
const statusLabel = computed(
  () =>
    statusDict.value.find((item) => item.value === detail.value.status)?.label ||
    statusFallback[String(detail.value.status || '')]?.label ||
    detail.value.status ||
    '—'
)
const statusTag = computed(() => statusFallback[String(detail.value.status || '')]?.type || 'info')

const IMAGE_EXT = /\.(png|jpe?g|gif|webp|bmp|svg)$/i
const isImageFile = (item: any) =>
  String(item?.mime || '').startsWith('image/') || IMAGE_EXT.test(String(item?.fileName || ''))

const inlineIds = computed(() => new Set<string>(inlineImageIds(detail.value?.requirement || '')))
const descriptionHtml = computed(() =>
  applyImageUrls(plainToHtml(detail.value?.requirement || ''), fileUrls.value)
)
/** 正文内嵌图已在上方展示，附件区只列其余文件，避免重复 */
const attachments = computed(() =>
  files.value.filter((item) => !inlineIds.value.has(String(item.fileId)))
)
const imageAttachments = computed(() => attachments.value.filter((item) => isImageFile(item)))
const docAttachments = computed(() => attachments.value.filter((item) => !isImageFile(item)))

const viewerVisible = ref(false)
const viewerUrls = ref<string[]>([])
const viewerIndex = ref(0)

const openViewer = (urls: string[], url: string) => {
  const index = urls.indexOf(url)
  if (index < 0) return
  viewerUrls.value = urls
  viewerIndex.value = index
  viewerVisible.value = true
}
const inlineUrls = computed(() =>
  inlineImageIds(detail.value?.requirement || '')
    .map((id) => fileUrls.value[id])
    .filter((url): url is string => Boolean(url))
)
const openInlineImage = (event: MouseEvent) => {
  const target = event.target as HTMLElement | null
  if (!target || target.tagName !== 'IMG') return
  openViewer(inlineUrls.value, (target as HTMLImageElement).src)
}
const openAttachmentImage = (item: any) => {
  openViewer(
    imageAttachments.value
      .map((row) => fileUrls.value[String(row.fileId)])
      .filter(Boolean),
    fileUrls.value[String(item.fileId)] || ''
  )
}

const revokeUrls = () => {
  Object.values(fileUrls.value).forEach((url) => URL.revokeObjectURL(url))
  fileUrls.value = {}
}

const loadFileUrls = async () => {
  const ids = new Set<string>()
  inlineImageIds(detail.value?.requirement || '').forEach((id) => ids.add(String(id)))
  files.value.forEach((item) => {
    if (isImageFile(item)) ids.add(String(item.fileId))
  })
  const results = await Promise.all(
    Array.from(ids).map(async (id) => {
      if (fileUrls.value[id]) return [id, fileUrls.value[id]] as const
      try {
        return [id, await requirementFileObjectUrl(id)] as const
      } catch {
        return null
      }
    })
  )
  const next = { ...fileUrls.value }
  for (const item of results) {
    if (item) next[item[0]] = item[1]
  }
  fileUrls.value = next
}

const load = async () => {
  if (!reqId.value) {
    await router.replace('/crm')
    return
  }
  loading.value = true
  try {
    const [data, fileRows] = await Promise.all([
      requirementDetail(reqId.value),
      requirementFiles(reqId.value).catch(() => [])
    ])
    detail.value = data || {}
    files.value = Array.isArray(fileRows) ? fileRows : []
    revokeUrls()
    await loadFileUrls()
    setPageTitle(route.path, `${detail.value.reqCode || ''} ${detail.value.reqName || '原始需求'}`)
  } catch {
    await router.replace('/crm')
  } finally {
    loading.value = false
  }
}

const goBack = () => goBackOr(router, '/crm')
const goEdit = () => router.push(`/crm/requirements/${reqId.value}/edit`)

const canConvert = computed(() => {
  const row = detail.value
  if (!row?.id || !row.canManage) return false
  if (!(store.has('crm:opp:convert') || store.has('crm:opp:manage'))) return false
  if (row.projectId || row.status === 'PROJECT') return false
  return row.status !== 'CLOSED' && row.status !== 'VOID'
})

const convertVisible = ref(false)
const convertName = ref('')
const converting = ref(false)
const openConvert = () => {
  if (!canConvert.value) return
  convertName.value = [detail.value.customerName, detail.value.reqName].filter(Boolean).join('-')
  convertVisible.value = true
}
const doConvert = async () => {
  const projectName = String(convertName.value || '').trim()
  if (!projectName) {
    ElMessage.warning('请填写项目名称')
    return
  }
  converting.value = true
  try {
    const result = await convertRequirementToProject(reqId.value, { projectName })
    convertVisible.value = false
    const projectId = String(result.projectId || '')
    ElMessage.success(
      String(result.status || '') === 'APPROVING'
        ? `已生成项目 ${result.projectCode || projectId}，已提交立项审批`
        : `已生成项目 ${result.projectCode || projectId}，请在项目详情完善阶段与成员`
    )
    notifyPageStale('/crm')
    if (projectId) await router.push({ path: `/projects/${projectId}`, query: { tab: 'plan' } })
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    converting.value = false
  }
}

/* 关联项目摘要 */
const projectVisible = ref(false)
const projectDetail = ref<any>(null)
const projectLoading = ref(false)
const openProject = async (item: any) => {
  const projectId = String(item?.id || '')
  if (!projectId) return
  projectDetail.value = null
  projectVisible.value = true
  projectLoading.value = true
  try {
    projectDetail.value = await requirementProjectSummary(reqId.value, projectId)
  } catch {
    projectVisible.value = false
  } finally {
    projectLoading.value = false
  }
}
const projectStatusMeta = (value: string) => dictOf(PROJECT_STATUS, value)
const clampPercent = (value: unknown) => Math.min(Math.max(Number(value) || 0, 0), 100)
const fixed1 = (value: unknown) => {
  const num = Number(value)
  return Number.isFinite(num) ? num.toFixed(1) : '0.0'
}

const sizeText = (size: unknown) => {
  const value = Number(size || 0)
  if (value <= 0) return '—'
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${(value / 1024 / 1024).toFixed(1)} MB`
}
const money = (value: unknown) =>
  Number(value || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

const loadDicts = async () => {
  const [p, s] = await Promise.all([
    dictItems('dict_req_priority').catch(() => []),
    dictItems('dict_req_status').catch(() => [])
  ])
  priorityDict.value = (p || []) as any[]
  statusDict.value = (s || []) as any[]
}

watch(reqId, () => {
  void load()
})
onMounted(() => {
  void loadDicts()
  void load()
})
onBeforeUnmount(revokeUrls)
</script>

<template>
  <div v-loading="loading" class="pms-page req-detail-page">
    <div class="pms-card top-bar">
      <div class="top-main">
        <el-button link type="primary" class="back-btn" :icon="ArrowLeft" @click="goBack">返回</el-button>
        <span class="top-divider"></span>
        <span class="req-code">{{ detail.reqCode || '—' }}</span>
        <h2 class="req-title">{{ detail.reqName || '原始需求' }}</h2>
        <span class="top-tags">
          <el-tag :type="priorityTag" size="small" effect="plain">{{ priorityLabel }}</el-tag>
          <el-tag :type="statusTag" size="small">{{ statusLabel }}</el-tag>
        </span>
      </div>
      <div class="top-actions">
        <el-button v-if="detail.canManage" plain size="small" :icon="PenLine" @click="goEdit">
          编辑
        </el-button>
        <el-button v-if="canConvert" type="primary" size="small" @click="openConvert">
          转项目
        </el-button>
      </div>
    </div>

    <div class="detail-layout">
      <div class="detail-main">
        <div class="pms-card block-card">
          <div class="block-head">
            <h4>需求说明</h4>
            <el-button v-if="detail.canManage" link type="primary" size="small" @click="goEdit">
              编辑
            </el-button>
          </div>
          <div
            v-if="descriptionHtml"
            class="rich-desc"
            v-html="descriptionHtml"
            @click="openInlineImage"
          ></div>
          <p v-else class="empty-line">暂无需求说明</p>

          <!-- 附件跟需求说明同卡片展示，与 Bug / 生产问题详情保持一致 -->
          <div class="attach-block">
            <div class="block-head">
              <h4>附件<span class="block-count">{{ attachments.length }}</span></h4>
            </div>
            <template v-if="attachments.length">
              <div v-if="imageAttachments.length" class="image-grid">
                <button
                  v-for="item in imageAttachments"
                  :key="String(item.fileId)"
                  type="button"
                  class="image-cell"
                  :title="item.fileName"
                  @click="openAttachmentImage(item)"
                >
                  <img
                    v-if="fileUrls[String(item.fileId)]"
                    :src="fileUrls[String(item.fileId)]"
                    :alt="item.fileName"
                  />
                  <span v-else class="image-loading">加载中…</span>
                </button>
              </div>
              <ul v-if="docAttachments.length" class="attach-list">
                <li v-for="item in docAttachments" :key="String(item.fileId)">
                  <span class="attach-name" :title="item.fileName">{{ item.fileName }}</span>
                  <span class="attach-meta">{{ sizeText(item.size) }} · {{ item.uploader || '—' }}</span>
                  <el-button
                    link
                    type="primary"
                    size="small"
                    :icon="Download"
                    @click="downloadRequirementFile(String(item.fileId), String(item.fileName || '附件'))"
                  >
                    下载
                  </el-button>
                </li>
              </ul>
            </template>
            <p v-else class="empty-line">暂无附件</p>
          </div>
        </div>
      </div>

      <aside class="detail-side">
        <div class="pms-card block-card">
          <div class="block-head">
            <h4>关联项目<span class="block-count">{{ detail.projects?.length || 0 }}</span></h4>
          </div>
          <div v-if="detail.projects?.length" class="req-projects">
            <button
              v-for="item in detail.projects"
              :key="String(item.id)"
              type="button"
              class="req-project-row"
              @click="openProject(item)"
            >
              <div class="project-row-top">
                <span class="project-row-name" :title="item.projectName">
                  {{ item.projectName || '未命名项目' }}
                </span>
                <el-tag size="small" :type="projectStatusMeta(item.status).type">
                  {{ projectStatusMeta(item.status).label }}
                </el-tag>
              </div>
              <div class="project-row-sub">
                <span class="project-row-code">{{ item.projectCode || '—' }}</span>
                <span class="project-row-pm">负责人 {{ item.pmName || '—' }}</span>
              </div>
              <div class="project-row-progress">
                <el-progress
                  :percentage="clampPercent(item.progress)"
                  :stroke-width="6"
                  :show-text="false"
                />
                <span>{{ fixed1(item.progress) }}%</span>
              </div>
            </button>
          </div>
          <p v-else class="empty-line">暂未关联项目</p>
        </div>

        <div class="pms-card block-card">
          <div class="block-head"><h4>基本信息</h4></div>
          <dl class="meta-list">
            <div>
              <dt>预估金额</dt>
              <dd class="amount">¥{{ money(detail.expectAmount) }}</dd>
            </div>
            <div>
              <dt>客户</dt>
              <dd :title="detail.customerName">{{ detail.customerName || '未关联' }}</dd>
            </div>
            <div>
              <dt>来源</dt>
              <dd :title="detail.source">{{ detail.source || '—' }}</dd>
            </div>
            <div>
              <dt>负责人</dt>
              <dd>{{ detail.ownerName || '—' }}</dd>
            </div>
            <div>
              <dt>创建时间</dt>
              <dd>{{ detail.createTime || '—' }}</dd>
            </div>
          </dl>
        </div>

        <div class="pms-card block-card">
          <div class="block-head"><h4>时间节点</h4></div>
          <div class="time-grid">
            <div class="time-item">
              <span>期望完成</span>
              <b :class="{ 'is-empty': !detail.expectFinishDate }">
                {{ detail.expectFinishDate || '未设置' }}
              </b>
            </div>
            <div class="time-item">
              <span>期望上线</span>
              <b :class="{ 'is-empty': !detail.expectLaunchDate }">
                {{ detail.expectLaunchDate || '未设置' }}
              </b>
            </div>
            <div class="time-item">
              <span>免费维护截止日</span>
              <b :class="{ 'is-empty': !detail.freeMaintenanceEndDate }">
                {{ detail.freeMaintenanceEndDate || '未设置' }}
              </b>
            </div>
          </div>
        </div>
      </aside>
    </div>

    <el-image-viewer
      v-if="viewerVisible"
      :url-list="viewerUrls"
      :initial-index="viewerIndex"
      teleported
      @close="viewerVisible = false"
    />

    <ProjectSummaryDialog
      v-model="projectVisible"
      :detail="projectDetail"
      :loading="projectLoading"
      drawer
    />

    <el-dialog
      v-model="convertVisible"
      title="原始需求转项目"
      width="min(520px, 94vw)"
      align-center
    >
      <el-alert
        type="info"
        :closable="false"
        title="生成项目，原始需求自动标记为「已转项目」"
        style="margin-bottom: 16px"
      />
      <el-form label-width="88px">
        <el-form-item label="项目名称">
          <el-input v-model="convertName" maxlength="50" show-word-limit />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="convertVisible = false">取消</el-button>
        <el-button type="primary" :loading="converting" @click="doConvert">生成项目</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.top-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  padding: 12px 16px;
}

.top-main {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  min-width: 0;
}

.top-divider {
  width: 1px;
  height: 18px;
  background: var(--pms-line);
}

.req-code {
  font-size: 12px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.req-title {
  margin: 0;
  font-size: 17px;
  font-weight: 600;
  color: var(--pms-text);
}

.top-tags {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.top-actions {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.detail-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 330px;
  gap: 12px;
  margin-top: 12px;
  align-items: start;
}

.detail-main,
.detail-side {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}

.block-card {
  padding: 14px 16px;
}

.block-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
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

/* 标题左侧短竖条：与 Bug / 生产问题详情保持同一套区块标题样式 */
.block-head h4::before {
  content: '';
  width: 3px;
  height: 14px;
  border-radius: 2px;
  background: var(--pms-primary);
}

.attach-block {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--pms-line-soft, #e9eef6);
}

.block-count {
  margin-left: 6px;
  font-size: 12px;
  font-weight: 500;
  color: var(--pms-text-3);
}

.rich-desc {
  font-size: 13px;
  line-height: 1.7;
  color: var(--pms-text);
  word-break: break-word;
}

.rich-desc :deep(p) {
  margin: 0 0 8px;
}

.rich-desc :deep(p:last-child) {
  margin-bottom: 0;
}

.rich-desc :deep(img) {
  display: block;
  max-width: 100%;
  height: auto;
  margin: 6px 0;
  border-radius: 6px;
  cursor: zoom-in;
}

.empty-line {
  margin: 0;
  font-size: 12px;
  color: var(--pms-text-3);
}

.meta-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0;
}

.meta-list > div {
  display: flex;
  align-items: baseline;
  gap: 10px;
  min-width: 0;
}

.meta-list dt {
  flex: none;
  width: 64px;
  font-size: 12px;
  color: var(--pms-text-3);
}

.meta-list dd {
  flex: 1 1 auto;
  margin: 0;
  overflow: hidden;
  font-size: 12.5px;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.meta-list dd.amount {
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.time-grid {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.time-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.time-item span {
  font-size: 12px;
  color: var(--pms-text-3);
}

.time-item b {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.time-item b.is-empty {
  font-weight: 400;
  color: var(--pms-text-3);
}

.req-projects {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.req-project-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
  text-align: left;
  cursor: pointer;
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease;
}

.req-project-row:hover {
  border-color: #bfd4ff;
  background: #f3f8ff;
}

.project-row-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.project-row-name {
  flex: 1 1 auto;
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.project-row-sub {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.project-row-code {
  flex: none;
  font-size: 11.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.project-row-pm {
  overflow: hidden;
  font-size: 12px;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.project-row-progress {
  display: flex;
  align-items: center;
  gap: 8px;
}

.project-row-progress :deep(.el-progress) {
  flex: 1 1 auto;
}

.project-row-progress > span {
  flex: none;
  font-size: 11.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.image-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: 10px;
  margin-bottom: 10px;
}

.image-cell {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 110px;
  overflow: hidden;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #f7f9fc;
  cursor: zoom-in;
}

.image-cell img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.image-loading {
  font-size: 11px;
  color: var(--pms-text-3);
}

.attach-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.attach-list li {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.attach-name {
  flex: 1 1 auto;
  overflow: hidden;
  font-size: 12.5px;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.attach-meta {
  flex: none;
  font-size: 11.5px;
  color: var(--pms-text-3);
}

@media (max-width: 960px) {
  .detail-layout {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
