<script setup lang="ts">
/**
 * 周报详情（独立页面）。
 *
 * 正文较长且需要反复编辑、确认，抽屉里空间受限且刷新即丢，所以改成路由页：
 * 可刷新、可复制链接、可多标签并存；返回列表时列表页被 keep-alive 缓存，
 * 周次筛选与分页原样保留。
 */
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowLeft } from 'lucide-vue-next'
import { confirmWeekly, generateWeekly, updateWeekly, weeklyDetail, type WeeklyItem } from '@/api'
import WeeklyEditor from '@/components/WeeklyEditor.vue'
import { useUserStore } from '@/stores/user'
import { setPageTitle } from '@/utils/pageTitle'
import { goBackOr } from '@/utils/navigation'
import { renderMarkdown, stripLeadingTitle } from '@/utils/markdown'
import { confirmWeeklyOverwrite } from '@/utils/weekly'

defineOptions({ name: 'WeeklyDetailPage' })

interface WeeklyStats {
  totalHours?: number
  logCount?: number
  memberCount?: number
  riskLogCount?: number
  dateFrom?: string
  dateTo?: string
  members?: { name: string; hours: number; logCount: number }[]
  byProject?: { name: string; hours: number; logCount: number }[]
  /** 生成时使用的提示词模板名称（部门模板会带上部门） */
  promptName?: string
}

const STATUS_LABEL: Record<string, string> = { GENERATED: '待确认', CONFIRMED: '已确认' }
const SOURCE_LABEL: Record<string, string> = { AUTO: '自动生成', MANUAL: '手动生成' }

const route = useRoute()
const router = useRouter()
/** 从汇总页进入时回到原视图（个人周总结看完仍回个人视图）。 */
const listPath = computed(() => {
  if (route.query.from !== 'summary') return '/weeklies'
  return route.query.mode === 'personal'
    ? { path: '/weekly-summary', query: { mode: 'personal' } }
    : '/weekly-summary'
})

const weeklyId = computed(() => String(route.params.id || ''))
const detail = ref<WeeklyItem | null>(null)
const loading = ref(false)
const generating = ref(false)
const saving = ref(false)
const confirming = ref(false)
const editing = ref(false)
/** 编辑期间是否有未保存改动（标题或正文任一变化即置脏） */
const dirty = ref(false)
const form = reactive({ title: '', content: '' })

const stats = computed<WeeklyStats>(() => (detail.value?.stats as WeeklyStats) || {})
const store = useUserStore()
const isPersonal = computed(() => detail.value?.scope === 'PERSONAL')
/** 是否本人：个人周总结只有本人能编辑 / 确认 / 重新生成。 */
const isOwner = computed(
  () => String(detail.value?.userId || '') === String(store.profile?.id || '')
)
/** 管理层查阅他人个人周总结时只读（后端仍会校验权限并写审计）。 */
const canOperate = computed(
  () => detail.value?.canManage !== false && (!isPersonal.value || isOwner.value)
)
/** 重新生成：项目周报仅项目经理/PMO/管理员，个人周总结仅本人且需要日志填报权限（后端下发）。 */
const canRegenerate = computed(
  () => detail.value?.canGenerate !== false && (!isPersonal.value || isOwner.value)
)
/** 确认前可编辑；确认后归档只读 */
const canEdit = computed(() => detail.value?.status === 'GENERATED' && canOperate.value)
/** 正文去掉首行一级标题（标题已在页面头部展示，避免重复） */
const bodyText = computed(() => stripLeadingTitle(detail.value?.content || ''))
const rendered = computed(() => renderMarkdown(bodyText.value))

const markDirty = () => {
  dirty.value = true
}

const load = async () => {
  const id = weeklyId.value
  if (!id) {
    await router.replace(listPath.value)
    return
  }
  loading.value = true
  try {
    const data = await weeklyDetail(id)
    detail.value = data
    form.title = data.title
    form.content = data.content || ''
    editing.value = false
    dirty.value = false
    // 标签栏与面包屑显示周次 + 标题，同时打开多份周报时能区分
    setPageTitle(route.path, data.title || data.weekLabel)
  } catch {
    await router.replace(listPath.value)
  } finally {
    loading.value = false
  }
}

const backToList = () => goBackOr(router, listPath.value)

const toggleEdit = () => {
  if (!editing.value) {
    dirty.value = false
    editing.value = true
    return
  }
  if (dirty.value) {
    form.title = detail.value?.title || ''
    form.content = detail.value?.content || ''
  }
  dirty.value = false
  editing.value = false
}

/**
 * 保存正文：原样提交（不重排段落、不补写标题），
 * 自定义提示词产出的任意结构都不会被改动。
 */
const save = async () => {
  if (!detail.value) return false
  if (!form.content.trim()) {
    ElMessage.warning('周报正文不能为空')
    return false
  }
  saving.value = true
  try {
    detail.value = await updateWeekly(detail.value.id, {
      title: form.title.trim(),
      content: form.content
    })
    form.title = detail.value.title
    form.content = detail.value.content || ''
    dirty.value = false
    editing.value = false
    setPageTitle(route.path, detail.value.title || detail.value.weekLabel)
    ElMessage.success('已保存')
    return true
  } finally {
    saving.value = false
  }
}

const confirm = async () => {
  if (!detail.value) return
  try {
    await ElMessageBox.confirm(
      '确认后周报归档，不再随日志自动变化，正文也不能再编辑。确认提交？',
      '确认周报',
      { type: 'warning', confirmButtonText: '确认归档', cancelButtonText: '再看看' }
    )
  } catch {
    return
  }
  confirming.value = true
  try {
    if (editing.value && dirty.value && !(await save())) return
    detail.value = await confirmWeekly(detail.value.id)
    editing.value = false
    dirty.value = false
    ElMessage.success('周报已确认归档')
  } finally {
    confirming.value = false
  }
}

const regenerate = async () => {
  if (!detail.value) return
  // 重新生成会覆盖正文，编辑中的草稿先提醒一次
  if (editing.value && dirty.value) {
    try {
      await ElMessageBox.confirm(
        '当前有未保存的修改，重新生成会丢弃这些修改，是否继续？',
        '未保存的修改',
        { type: 'warning', confirmButtonText: '继续生成', cancelButtonText: '取消' }
      )
    } catch {
      return
    }
  }
  if (
    !(await confirmWeeklyOverwrite({
      scope: detail.value.scope,
      projectId: detail.value.projectId,
      weekStart: detail.value.weekStart
    }))
  ) {
    return
  }
  ElMessage.info('AI 正在汇总本周日志，通常需要 10~30 秒')
  generating.value = true
  try {
    const item = await generateWeekly({
      scope: detail.value.scope,
      projectId: detail.value.scope === 'PROJECT' ? detail.value.projectId : undefined,
      weekStart: detail.value.weekStart
    })
    detail.value = item
    form.title = item.title
    form.content = item.content || ''
    editing.value = false
    dirty.value = false
    setPageTitle(route.path, item.title || item.weekLabel)
    ElMessage.success('已重新生成')
  } finally {
    generating.value = false
  }
}

watch(weeklyId, () => {
  load()
})

onMounted(load)

/** 页面内联编辑，离开前拦一下，避免误触标签栏把正文改动丢掉。 */
onBeforeRouteLeave(async () => {
  if (!editing.value || !dirty.value) return true
  try {
    await ElMessageBox.confirm('正文还有未保存的修改，确定离开？', '未保存的修改', {
      type: 'warning',
      confirmButtonText: '离开',
      cancelButtonText: '继续编辑'
    })
    return true
  } catch {
    return false
  }
})
</script>

<template>
  <div v-loading="loading" class="pms-page weekly-detail-page">
    <!-- 顶部条：返回 + 标题 + 操作 -->
    <div class="pms-card top-bar">
      <div class="top-main">
        <el-button link type="primary" class="back-btn" :icon="ArrowLeft" @click="backToList">
          返回
        </el-button>
        <span class="top-divider"></span>
        <h2 class="page-title">{{ detail?.title || '周报详情' }}</h2>
      </div>
      <div class="top-actions">
        <el-tag :type="detail?.status === 'CONFIRMED' ? 'success' : 'warning'" effect="light">
          {{ STATUS_LABEL[detail?.status || ''] || '—' }}
        </el-tag>
        <el-tag v-if="isPersonal && !isOwner" size="small" type="info" effect="plain">
          只读查阅
        </el-tag>
        <el-button v-if="canRegenerate" size="small" :loading="generating" @click="regenerate">
          重新生成
        </el-button>
        <template v-if="canEdit">
          <el-button size="small" @click="toggleEdit">
            {{ editing ? '取消编辑' : '编辑' }}
          </el-button>
          <el-button v-if="editing" type="primary" size="small" :loading="saving" @click="save">
            保存修改
          </el-button>
          <el-button type="primary" size="small" :loading="confirming" @click="confirm">
            确认周报
          </el-button>
        </template>
      </div>
    </div>

    <template v-if="detail">
      <div class="pms-card meta-card">
        <div class="meta-row">
          <el-tag size="small" effect="plain">{{ detail.weekLabel }}</el-tag>
          <el-tag size="small" effect="plain">
            {{ detail.scope === 'PROJECT' ? detail.projectName : '个人周总结' }}
          </el-tag>
          <el-tag size="small" type="info" effect="plain">
            {{ SOURCE_LABEL[detail.source] || detail.source }}
          </el-tag>
          <el-tag size="small" type="info" effect="plain">v{{ detail.revision }}</el-tag>
          <!-- 生成本条周报所用的提示词模板（含部门定制） -->
          <el-tooltip v-if="stats.promptName" content="本次生成使用的提示词模板" placement="top">
            <el-tag size="small" type="info" effect="plain">提示词：{{ stats.promptName }}</el-tag>
          </el-tooltip>
          <span v-if="stats.dateFrom" class="meta-text">{{ stats.dateFrom }} ~ {{ stats.dateTo }}</span>
          <span v-if="detail.confirmTime" class="meta-text">
            {{ detail.confirmName }} 于 {{ detail.confirmTime }} 确认
          </span>
        </div>

        <el-alert
          v-if="!detail.aiUsed"
          type="warning"
          :closable="false"
          show-icon
          :title="detail.aiMessage || 'AI 生成不可用，已降级为数据模板，请人工补充'"
          class="ai-alert"
        />

        <div v-if="stats.totalHours !== undefined" class="stats-row">
          <div class="stat">
            <span class="stat-label">日志</span>
            <span class="stat-value"><b>{{ stats.logCount ?? 0 }}</b> 条</span>
          </div>
          <div class="stat">
            <span class="stat-label">工时</span>
            <span class="stat-value"><b>{{ stats.totalHours ?? 0 }}</b> h</span>
          </div>
          <div v-if="detail.scope === 'PROJECT'" class="stat">
            <span class="stat-label">参与人</span>
            <span class="stat-value"><b>{{ stats.memberCount ?? 0 }}</b> 人</span>
          </div>
          <div class="stat">
            <span class="stat-label">问题 / 风险</span>
            <span class="stat-value"><b>{{ stats.riskLogCount ?? 0 }}</b> 条</span>
          </div>
        </div>

        <div v-if="stats.byProject?.length" class="project-row">
          <span v-for="item in stats.byProject.slice(0, 8)" :key="item.name" class="project-chip">
            {{ item.name }} · {{ item.hours }}h
          </span>
        </div>
      </div>

      <div class="pms-card body-card">
        <template v-if="editing">
          <WeeklyEditor
            v-model:title="form.title"
            v-model:content="form.content"
            :saving="saving"
            @update:title="markDirty"
            @update:content="markDirty"
            @save="save"
            @cancel="toggleEdit"
          />
        </template>
        <div v-else class="markdown-body" v-html="rendered"></div>
      </div>
    </template>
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

.top-main {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.back-btn {
  flex: none;
}

.top-divider {
  width: 1px;
  height: 16px;
  background: var(--pms-line, #e8edf6);
}

.page-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  line-height: 1.5;
  color: var(--pms-text, #111827);
}

.top-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.meta-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.meta-row {
  display: flex;
  align-items: center;
  gap: 8px;
  row-gap: 8px;
  flex-wrap: wrap;
}

.meta-text {
  font-size: 12px;
  color: var(--pms-text-3, #8b93a7);
  font-variant-numeric: tabular-nums;
}

.ai-alert {
  margin: 0;
}

.stats-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
  gap: 10px;
}

.stat {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 10px 14px;
  border-radius: 10px;
  background: var(--pms-bg, #f4f6fa);
}

.stat-label {
  font-size: 11px;
  color: var(--pms-text-3, #8b93a7);
}

.stat-value {
  font-size: 12px;
  color: var(--pms-text-2, #4b5563);
}

.stat-value b {
  margin-right: 2px;
  font-size: 18px;
  font-weight: 600;
  color: var(--pms-text, #111827);
}

.project-row {
  display: flex;
  gap: 8px;
  row-gap: 8px;
  flex-wrap: wrap;
}

.project-chip {
  padding: 3px 12px;
  font-size: 12px;
  border-radius: 999px;
  background: var(--pms-bg, #f4f6fa);
  color: var(--pms-text-2, #4b5563);
}

.body-card {
  min-height: 320px;
}

.markdown-body {
  max-width: 1080px;
  font-size: 13.5px;
  line-height: 1.95;
  color: var(--pms-text, #111827);
  word-break: break-word;
  overflow-wrap: anywhere;
}

.markdown-body :deep(h2),
.markdown-body :deep(h3),
.markdown-body :deep(h4) {
  margin: 24px 0 10px;
  padding-left: 10px;
  border-left: 3px solid var(--pms-primary, #4f46e5);
  font-size: 14.5px;
  font-weight: 600;
  line-height: 1.6;
  color: var(--pms-text, #111827);
}

.markdown-body :deep(h2:first-child),
.markdown-body :deep(h3:first-child) {
  margin-top: 0;
}

.markdown-body :deep(p) {
  margin: 8px 0;
}

.markdown-body :deep(ul),
.markdown-body :deep(ol) {
  margin: 8px 0;
  padding-left: 22px;
}

.markdown-body :deep(li) {
  margin: 5px 0;
}

.markdown-body :deep(li::marker) {
  color: var(--pms-primary, #4f46e5);
}

.markdown-body :deep(blockquote) {
  margin: 10px 0;
  padding: 8px 14px;
  border-left: 3px solid var(--pms-primary, #4f46e5);
  border-radius: 0 8px 8px 0;
  background: var(--pms-bg, #f4f6fa);
  color: var(--pms-text-2, #4b5563);
  font-size: 12.5px;
}
</style>
