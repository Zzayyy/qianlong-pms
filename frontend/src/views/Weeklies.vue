<script setup lang="ts">
import { computed, onActivated, onDeactivated, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { RefreshCw, Sparkles } from 'lucide-vue-next'
import {
  confirmWeekly,
  generateWeekly,
  listWeeklies,
  projectWeeklyBoard,
  weeklyOptions,
  weeklyPreview,
  type WeeklyBoardRow,
  type WeeklyItem,
  type WeeklyOptions,
  type WeeklyPreview
} from '@/api'
import { useUserStore } from '@/stores/user'
import { confirmWeeklyOverwrite, toWeekStart, weekLabelOf } from '@/utils/weekly'

defineOptions({ name: 'WeekliesPage' })

const route = useRoute()
const router = useRouter()
const store = useUserStore()

const tab = ref<'project' | 'personal'>('project')
const options = ref<WeeklyOptions>({
  weekStart: '',
  weekEnd: '',
  weekLabel: '',
  prevWeekStart: '',
  today: '',
  projects: [],
  autoEnabled: true,
  aiConfigured: false,
  canViewProjectWeekly: false
})

/**
 * 项目周报页签的可见性以后端下发为准：领导层 / 有汇总权限 / 本人是任一项目的项目经理。
 * 之前用 `project:edit` 代理“项目经理”，会漏掉没有该功能权限的项目经理。
 */
const canViewProjectWeekly = computed(
  () => options.value.canViewProjectWeekly || store.has('weekly:project:view')
)

const loading = ref(false)
const generating = ref(false)
/** 项目视图是「应报项目 + 周报状态」台账（含未生成），个人视图仍是本人周总结列表。 */
const projectRows = ref<WeeklyBoardRow[]>([])
const personalRows = ref<WeeklyItem[]>([])
const rows = computed<any[]>(() =>
  tab.value === 'project' ? projectRows.value : personalRows.value
)
const total = ref(0)
const page = reactive({ pageNum: 1, pageSize: 10 })
const projectFilters = reactive({ weekStart: '', projectId: '', status: '' })
const personalFilters = reactive({ weekStart: '' })

/** 已选项目能否生成：只有该项目的项目经理 / PMO / 管理员可以（后端下发 canGenerate） */
const selectedProject = computed(() =>
  options.value.projects.find((item) => String(item.id) === String(projectFilters.projectId))
)
const canGenerate = computed(
  () => Boolean(selectedProject.value) && selectedProject.value?.canGenerate !== false
)

const SOURCE_LABEL: Record<string, string> = { AUTO: '自动生成', MANUAL: '手动生成' }

/** 台账状态标签：未生成且尚未到自动生成时间时显示「待自动生成」。 */
const statusTag = (row: any): {
  type: 'success' | 'warning' | 'info' | 'danger'
  label: string
} => {
  if (row.status === 'CONFIRMED') return { type: 'success', label: '已确认' }
  if (row.status === 'GENERATED') return { type: 'warning', label: '待确认' }
  if (row.autoPending) return { type: 'info', label: '待自动生成' }
  return { type: 'danger', label: '未生成' }
}

/** 依据日志的提示：未选项目说明去哪选，已选则说明这是只读预览。 */
const previewHint = computed(() =>
  projectFilters.projectId
    ? '预览该项目本周生成周报所依据的日志（只读，不生成、不调用 AI）'
    : '请先在左侧选择项目，再预览生成周报依据的日志'
)

/** 空列表原因：项目视图是应报台账，和「没有周报记录」区分开。 */
const emptyText = computed(() => {
  if (tab.value !== 'project') return '本周还没有生成周报'
  if (projectFilters.projectId || projectFilters.status) {
    return '当前筛选下没有符合条件的项目'
  }
  return '所选周没有应报项目'
})

const loadOptions = async () => {
  const data = await weeklyOptions()
  options.value = data
  if (!projectFilters.weekStart) projectFilters.weekStart = data.weekStart
  if (!personalFilters.weekStart) personalFilters.weekStart = data.weekStart
}

const loadList = async () => {
  loading.value = true
  try {
    const isProject = tab.value === 'project'
    if (isProject) {
      const data = await projectWeeklyBoard({
        weekStart: projectFilters.weekStart || undefined,
        projectId: projectFilters.projectId || undefined,
        status: projectFilters.status || undefined,
        pageNum: page.pageNum,
        pageSize: page.pageSize
      })
      projectRows.value = data.list || []
      total.value = Number(data.total || 0)
      return
    }
    const data = await listWeeklies({
      scope: 'PERSONAL',
      weekStart: personalFilters.weekStart || undefined,
      pageNum: page.pageNum,
      pageSize: page.pageSize
    })
    personalRows.value = data.list || []
    total.value = Number(data.total || 0)
  } finally {
    loading.value = false
  }
}

/**
 * 详情页里保存 / 确认 / 重新生成后返回：keep-alive 不会重跑 onMounted。
 * 用 deactivated → activated 判断「确实是离开过再回来」，首次挂载不重复请求。
 */
let deactivated = false
onDeactivated(() => {
  deactivated = true
})
onActivated(() => {
  if (!deactivated) return
  deactivated = false
  loadList()
})

const search = () => {
  page.pageNum = 1
  loadList()
}

/**
 * 周选择器拿到的值是「周日」（dayjs 未注册中文包，周首日是周日），
 * 这里统一换算成后端使用的 ISO 周一，否则按周过滤会查不到数据。
 */
const onProjectWeekChange = (value: any) => {
  projectFilters.weekStart = toWeekStart(String(value || '')) || options.value.weekStart
  search()
}

const onPersonalWeekChange = (value: any) => {
  personalFilters.weekStart = toWeekStart(String(value || '')) || options.value.weekStart
  search()
}

const reset = () => {
  projectFilters.projectId = ''
  projectFilters.status = ''
  projectFilters.weekStart = options.value.weekStart
  search()
}

const switchTab = () => {
  page.pageNum = 1
  loadList()
}

/** 详情独立成页：跳转后列表页被 keep-alive 缓存，周次筛选与分页原样保留。 */
const openDetail = async (row: any) => {
  await router.push(`/weeklies/${String(row.id)}`)
}

/** 项目名直达项目详情：未生成的行也能先看项目背景再决定是否补生成。 */
const openProject = (row: any) => {
  if (!row.projectId) return
  void router.push(`/projects/${String(row.projectId)}`)
}

/** 生成完成后收起表格刷新，并直接打开详情便于确认。 */
const afterGenerate = async (item: WeeklyItem, weekStart: string) => {
  if (tab.value === 'project') projectFilters.weekStart = weekStart
  else personalFilters.weekStart = weekStart
  await loadList()
  await openDetail(item)
}

const notifyAiHint = () => {
  if (!options.value.aiConfigured) {
    ElMessage.warning('AI 密钥未配置，将生成纯数据模板')
    return
  }
  ElMessage.info('AI 正在汇总本周日志，通常需要 10~30 秒')
}

/* ------------------------------ 依据日志预览 ------------------------------ */
const preview = reactive({
  visible: false,
  loading: false,
  data: null as WeeklyPreview | null
})

/** 生成前先看依据日志：口径与生成完全一致，避免生成完才发现数据不对。 */
const openPreview = async () => {
  if (!projectFilters.projectId) {
    ElMessage.warning('请先选择项目')
    return
  }
  preview.visible = true
  preview.loading = true
  preview.data = null
  try {
    preview.data = await weeklyPreview({
      projectId: projectFilters.projectId,
      weekStart: projectFilters.weekStart || undefined
    })
  } catch {
    preview.visible = false
  } finally {
    preview.loading = false
  }
}

const generateProject = async () => {
  if (!projectFilters.projectId) {
    ElMessage.warning('请先选择项目')
    return
  }
  if (
    !(await confirmWeeklyOverwrite({
      scope: 'PROJECT',
      projectId: projectFilters.projectId,
      weekStart: projectFilters.weekStart
    }))
  ) {
    return
  }
  notifyAiHint()
  generating.value = true
  try {
    const item = await generateWeekly({
      scope: 'PROJECT',
      projectId: projectFilters.projectId,
      weekStart: projectFilters.weekStart
    })
    ElMessage.success('项目周报已生成，请核对后确认')
    await afterGenerate(item, item.weekStart)
  } finally {
    generating.value = false
  }
}

/** 预览抽屉里直接生成：关闭抽屉后走同一套生成逻辑（含覆盖确认）。 */
const generateFromPreview = async () => {
  preview.visible = false
  await generateProject()
}

/** 行内补生成：只出现在未生成的项目行，作用范围就是这一行。 */
const generateRow = async (row: any) => {
  const weekStart = row.weekStart || projectFilters.weekStart
  if (
    !(await confirmWeeklyOverwrite({
      scope: 'PROJECT',
      projectId: row.projectId,
      weekStart
    }))
  ) {
    return
  }
  notifyAiHint()
  generating.value = true
  try {
    const item = await generateWeekly({
      scope: 'PROJECT',
      projectId: row.projectId,
      weekStart
    })
    ElMessage.success('项目周报已生成，请核对后确认')
    await afterGenerate(item, item.weekStart)
  } finally {
    generating.value = false
  }
}

const generatePersonal = async () => {
  if (
    !(await confirmWeeklyOverwrite({
      scope: 'PERSONAL',
      weekStart: personalFilters.weekStart
    }))
  ) {
    return
  }
  notifyAiHint()
  generating.value = true
  try {
    const item = await generateWeekly({
      scope: 'PERSONAL',
      weekStart: personalFilters.weekStart
    })
    ElMessage.success('个人周总结已生成')
    await afterGenerate(item, item.weekStart)
  } finally {
    generating.value = false
  }
}

/* ------------------------------ 批量生成项目周报 ------------------------------ */
const genDialog = reactive({
  visible: false,
  weekStart: '',
  projectIds: [] as string[],
  running: false,
  done: 0,
  total: 0,
  currentName: ''
})

/** 批量生成只列有权限的项目，避免选到「仅可查看」的被后端拒绝。 */
const genProjects = computed(() =>
  options.value.projects.filter((item) => item.canGenerate !== false)
)

const openGenerateDialog = () => {
  if (!genProjects.value.length) {
    ElMessage.warning('当前没有可生成周报的项目')
    return
  }
  genDialog.weekStart = projectFilters.weekStart || options.value.weekStart
  genDialog.projectIds =
    projectFilters.projectId &&
    genProjects.value.some((item) => String(item.id) === String(projectFilters.projectId))
      ? [String(projectFilters.projectId)]
      : []
  genDialog.running = false
  genDialog.done = 0
  genDialog.total = 0
  genDialog.currentName = ''
  genDialog.visible = true
}

const onGenWeekChange = (value: any) => {
  genDialog.weekStart = toWeekStart(String(value || '')) || options.value.weekStart
}

const selectAllGenProjects = () => {
  genDialog.projectIds = genProjects.value.map((item) => String(item.id))
}

/** 查本周已生成的周报，用于批量生成前一次性提示覆盖范围。 */
const existingByProject = async (weekStart: string) => {
  try {
    const data = await listWeeklies({
      scope: 'PROJECT',
      weekStart,
      pageNum: 1,
      pageSize: 200
    })
    return new Map(
      (data.list || []).map((row: WeeklyItem) => [String(row.projectId), row])
    )
  } catch {
    // 查询失败不拦生成，后端仍会校验覆盖
    return new Map<string, WeeklyItem>()
  }
}

const runBatchGenerate = async () => {
  if (genDialog.running || !genDialog.projectIds.length) return
  const weekStart = toWeekStart(genDialog.weekStart) || options.value.weekStart
  const ids = [...genDialog.projectIds]
  const names = new Map(options.value.projects.map((item) => [String(item.id), item.projectName]))

  const existing = await existingByProject(weekStart)
  const overwrite = ids
    .map((id) => existing.get(id))
    .filter((row): row is WeeklyItem => Boolean(row))
  if (overwrite.length) {
    const labels = overwrite
      .slice(0, 6)
      .map((row) => row.projectName)
      .join('、')
    const more = overwrite.length > 6 ? ` 等 ${overwrite.length} 个项目` : ''
    try {
      await ElMessageBox.confirm(
        `以下项目本周已有周报：${labels}${more}。重新生成会覆盖正文并升版本，是否继续？`,
        '覆盖确认',
        { type: 'warning', confirmButtonText: '继续生成', cancelButtonText: '取消' }
      )
    } catch {
      return
    }
  }

  if (!options.value.aiConfigured) {
    ElMessage.warning('AI 密钥未配置，将生成纯数据模板')
  } else if (ids.length > 1) {
    ElMessage.info(`AI 将逐个生成 ${ids.length} 份周报，每份约 10~30 秒`)
  } else {
    ElMessage.info('AI 正在汇总本周日志，通常需要 10~30 秒')
  }
  genDialog.running = true
  genDialog.total = ids.length
  genDialog.done = 0
  let success = 0
  let firstItem: WeeklyItem | null = null
  const failures: string[] = []
  for (const id of ids) {
    genDialog.currentName = names.get(id) || ''
    try {
      const item = await generateWeekly({ scope: 'PROJECT', projectId: id, weekStart })
      success += 1
      if (!firstItem) firstItem = item
    } catch (err) {
      failures.push(`${genDialog.currentName}：${(err as Error)?.message || '生成失败'}`)
    }
    genDialog.done += 1
  }
  genDialog.running = false
  genDialog.currentName = ''
  genDialog.visible = false
  projectFilters.weekStart = weekStart
  await loadList()
  if (success) ElMessage.success(`已生成 ${success} 份项目周报`)
  if (failures.length) {
    await ElMessageBox.alert(failures.join('；'), `${failures.length} 个项目生成失败`, {
      type: 'warning'
    })
  } else if (success === 1 && firstItem) {
    // 只生成一份时沿用原来的习惯，直接打开详情
    await openDetail(firstItem)
  }
}

/** 列表行内快速确认：不打开详情，确认后原地刷新状态 */
const quickConfirm = async (row: any) => {
  try {
    await ElMessageBox.confirm(
      `确认后「${row.title || row.weekLabel}」归档，不再随日志变化，正文也不能再编辑。确认提交？`,
      '确认周报',
      { type: 'warning', confirmButtonText: '确认归档', cancelButtonText: '再看看' }
    )
  } catch {
    return
  }
  try {
    await confirmWeekly(String(row.id))
    ElMessage.success('周报已确认归档')
    await loadList()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

/** 工作台快捷操作直达：`?generate=personal` 生成周总结，`?generate=project` 打开批量生成周报。 */
const openGenerateFromQuery = async () => {
  if (route.path !== '/weeklies') return
  const mode = String(route.query.generate || '')
  if (!mode) return
  const { generate: _generate, ...rest } = route.query
  void router.replace({ query: rest })
  if (mode === 'personal') {
    tab.value = 'personal'
    await loadList()
    await generatePersonal()
  } else if (mode === 'project' && canViewProjectWeekly.value) {
    tab.value = 'project'
    await loadList()
    openGenerateDialog()
  }
}

watch(
  () => route.query.generate,
  () => {
    void openGenerateFromQuery()
  }
)

onMounted(async () => {
  // 页签可见性依赖后端下发，先取初始化数据再决定默认页签
  await loadOptions()
  if (!canViewProjectWeekly.value) tab.value = 'personal'
  await loadList()
  await openGenerateFromQuery()
})
</script>

<template>
  <div class="pms-page weekly-page">
    <div class="pms-card">
      <div class="head-card">
        <div class="head-main">
          <span class="head-icon"><Sparkles :size="18" /></span>
          <div>
            <h2>周报总结</h2>
            <p>按周汇总工作日志，AI 生成后由项目经理确认，确认前可自由编辑</p>
          </div>
        </div>
        <div class="head-tags">
          <el-tag :type="options.aiConfigured ? 'success' : 'warning'" effect="plain" size="small">
            {{ options.aiConfigured ? 'AI 已就绪' : 'AI 未配置（降级为数据模板）' }}
          </el-tag>
          <el-tag type="info" effect="plain" size="small">
            {{ options.autoEnabled ? '每周五 12:00 自动生成项目周报' : '自动生成已关闭' }}
          </el-tag>
          <el-button
            v-if="store.has('weekly:prompt:manage')"
            link
            type="primary"
            size="small"
            @click="router.push('/weekly-prompts')"
          >
            提示词配置
          </el-button>
        </div>
      </div>

      <el-tabs v-model="tab" @tab-change="switchTab">
        <el-tab-pane v-if="canViewProjectWeekly" label="项目周报" name="project">
          <div class="toolbar">
            <el-date-picker
              v-model="projectFilters.weekStart"
              type="week"
              format="YYYY 第 ww 周"
              value-format="YYYY-MM-DD"
              :first-day-of-week="1"
              :clearable="false"
              placeholder="选择周"
              style="width: 170px"
              @change="onProjectWeekChange"
            />
            <el-select
              v-model="projectFilters.projectId"
              placeholder="全部项目"
              clearable
              filterable
              style="width: 240px"
              @change="search"
            >
              <el-option
                v-for="item in options.projects"
                :key="item.id"
                :label="`${item.projectName}（${item.projectCode}）${
                  item.canGenerate === false ? ' · 仅可查看' : ''
                }`"
                :value="item.id"
              />
            </el-select>
            <el-select
              v-model="projectFilters.status"
              placeholder="全部状态"
              clearable
              style="width: 130px"
              @change="search"
            >
              <el-option label="待确认" value="GENERATED" />
              <el-option label="已确认" value="CONFIRMED" />
              <el-option label="未生成" value="MISSING" />
            </el-select>
            <el-button @click="reset">重置</el-button>
            <span class="spacer"></span>
            <el-button :icon="RefreshCw" circle :loading="loading" aria-label="刷新" @click="loadList" />
            <el-tooltip :content="previewHint" placement="top">
              <span>
                <el-button :disabled="!projectFilters.projectId" @click="openPreview">
                  依据日志
                </el-button>
              </span>
            </el-tooltip>
            <el-tooltip
              content="可一次选择多个项目批量生成；同一项目同一周已有周报会覆盖并升版本"
              placement="top"
            >
              <el-button
                type="primary"
                :icon="Sparkles"
                :disabled="!genProjects.length"
                @click="openGenerateDialog"
              >
                批量生成
              </el-button>
            </el-tooltip>
          </div>
        </el-tab-pane>

        <el-tab-pane label="我的周总结" name="personal">
          <div class="toolbar">
            <el-date-picker
              v-model="personalFilters.weekStart"
              type="week"
              format="YYYY 第 ww 周"
              value-format="YYYY-MM-DD"
              :first-day-of-week="1"
              :clearable="false"
              placeholder="选择周"
              style="width: 170px"
              @change="onPersonalWeekChange"
            />
            <span class="hint">不限周五，任意时间都可生成本周总结；想补写上周也可切换周次</span>
            <span class="spacer"></span>
            <el-button :icon="RefreshCw" circle :loading="loading" aria-label="刷新" @click="loadList" />
            <el-tooltip
              :content="`按所选周次（${weekLabelOf(personalFilters.weekStart)}）汇总本人日志生成周总结；已有则覆盖并升版本`"
              placement="top"
            >
              <el-button type="primary" :icon="Sparkles" :loading="generating" @click="generatePersonal">
                生成我的周总结
              </el-button>
            </el-tooltip>
          </div>
        </el-tab-pane>
      </el-tabs>

      <el-table v-loading="loading" :data="rows" size="small">
        <el-table-column
          v-if="tab === 'personal'"
          label="周次"
          width="110"
          prop="weekLabel"
        />
        <el-table-column v-if="tab === 'project'" label="项目" min-width="180">
          <template #default="{ row }">
            <span
              class="project-link"
              role="link"
              tabindex="0"
              :title="`查看项目详情：${row.projectName}`"
              @click="openProject(row)"
              @keydown.enter="openProject(row)"
            >
              {{ row.projectName }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="标题" min-width="240" show-overflow-tooltip>
          <template #default="{ row }">
            <el-button
              v-if="row.id"
              link
              type="primary"
              class="title-link"
              title="查看周报详情"
              @click="openDetail(row)"
            >
              {{ row.title || '未命名周报' }}
            </el-button>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="statusTag(row).type" size="small">
              {{ statusTag(row).label }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="生成" width="110">
          <template #default="{ row }">
            <span v-if="row.status === 'MISSING'" class="muted">—</span>
            <span v-else class="source-text">
              {{ SOURCE_LABEL[row.source] || row.source }}
              <em v-if="!row.aiUsed">（模板）</em>
            </span>
          </template>
        </el-table-column>
        <el-table-column label="版本" width="70">
          <template #default="{ row }">
            {{ row.status === 'MISSING' ? '—' : `v${row.revision}` }}
          </template>
        </el-table-column>
        <el-table-column label="确认人" width="110" prop="confirmName">
          <template #default="{ row }">{{ row.confirmName || '—' }}</template>
        </el-table-column>
        <el-table-column label="生成时间" width="160">
          <template #default="{ row }">{{ row.createTime || '—' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="150">
          <template #default="{ row }">
            <template v-if="row.id">
              <el-button link type="primary" @click="openDetail(row)">查看</el-button>
              <el-button
                v-if="row.status === 'GENERATED'"
                link
                type="primary"
                @click="quickConfirm(row)"
              >
                确认
              </el-button>
            </template>
            <el-button
              v-else
              link
              type="primary"
              :loading="generating"
              :disabled="generating"
              @click="generateRow(row)"
            >
              生成
            </el-button>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty :description="emptyText" :image-size="72" />
        </template>
      </el-table>

      <el-pagination
        v-model:current-page="page.pageNum"
        v-model:page-size="page.pageSize"
        :total="total"
        :page-sizes="[10, 20, 50]"
        layout="total, sizes, prev, pager, next"
        class="pager"
        @current-change="loadList"
        @size-change="search"
      />
    </div>

    <!-- 生成前的依据日志：先核对数据，再点生成 -->
    <el-drawer
      v-model="preview.visible"
      :title="
        preview.data
          ? `依据日志 · ${preview.data.projectName} · ${preview.data.weekLabel}`
          : '依据日志'
      "
      size="min(1280px, 96vw)"
      class="weekly-drawer"
      :close-on-click-modal="false"
      destroy-on-close
    >
      <div v-loading="preview.loading" class="preview-body">
        <template v-if="preview.data">
          <div class="preview-head">
            <el-tag size="small" effect="plain">{{ preview.data.projectName }}</el-tag>
            <el-tag size="small" effect="plain">{{ preview.data.weekLabel }}</el-tag>
            <span class="preview-range">{{ preview.data.dateFrom }} ~ {{ preview.data.dateTo }}</span>
          </div>

          <div class="stats-row">
            <div class="stat">
              <span class="stat-label">日志</span>
              <span class="stat-value"><b>{{ preview.data.logCount }}</b> 条</span>
            </div>
            <div class="stat">
              <span class="stat-label">工时</span>
              <span class="stat-value"><b>{{ preview.data.totalHours }}</b> h</span>
            </div>
            <div class="stat">
              <span class="stat-label">参与人</span>
              <span class="stat-value"><b>{{ preview.data.memberCount }}</b> 人</span>
            </div>
            <div class="stat">
              <span class="stat-label">问题 / 风险</span>
              <span class="stat-value"><b>{{ preview.data.riskLogCount }}</b> 条</span>
            </div>
          </div>

          <el-alert
            type="info"
            :closable="false"
            show-icon
            class="preview-tip"
            title="只统计已生效日志（提交 / 待确认 / 已确认），草稿与已驳回不计入；多项目日志按本项目的明细工时统计。"
          />

          <el-table :data="preview.data.entries" size="small" max-height="56vh">
            <el-table-column label="日期" width="104" prop="date" />
            <el-table-column label="提交人" width="120" prop="user" show-overflow-tooltip />
            <el-table-column label="工时" width="80" align="right">
              <template #default="{ row }">{{ row.hours }}h</template>
            </el-table-column>
            <el-table-column label="工作内容" min-width="220" show-overflow-tooltip>
              <template #default="{ row }">
                <el-tag
                  v-if="row.relatedProjects?.length"
                  size="small"
                  type="warning"
                  effect="plain"
                  class="rel-tag"
                  :title="`同一条日志还涉及：${row.relatedProjects.join('、')}`"
                >
                  涉 {{ row.relatedProjects.length + 1 }} 项目
                </el-tag>
                {{ row.content || '—' }}
              </template>
            </el-table-column>
            <el-table-column label="问题与阻塞" min-width="160" show-overflow-tooltip>
              <template #default="{ row }">{{ row.problem || '—' }}</template>
            </el-table-column>
            <el-table-column label="明日计划" min-width="160" show-overflow-tooltip>
              <template #default="{ row }">{{ row.plan || '—' }}</template>
            </el-table-column>
            <template #empty>
              <el-empty
                description="该周没有已生效日志，生成会得到纯数据模板"
                :image-size="64"
              />
            </template>
          </el-table>
        </template>
      </div>

      <template #footer>
        <div class="drawer-footer">
          <el-button @click="preview.visible = false">关闭</el-button>
          <span class="spacer"></span>
          <span v-if="!canGenerate" class="gen-hint">仅该项目的项目经理 / PMO 可生成</span>
          <el-button
            v-else
            type="primary"
            :icon="Sparkles"
            :loading="generating"
            @click="generateFromPreview"
          >
            生成周报
          </el-button>
        </div>
      </template>
    </el-drawer>

    <el-dialog
      v-model="genDialog.visible"
      title="生成项目周报"
      width="min(620px, 94vw)"
      align-center
      :close-on-click-modal="false"
      :close-on-press-escape="!genDialog.running"
      :show-close="!genDialog.running"
    >
      <div class="gen-form">
        <div class="gen-field">
          <label>周次 <em>*</em></label>
          <el-date-picker
            v-model="genDialog.weekStart"
            type="week"
            format="YYYY 第 ww 周"
            value-format="YYYY-MM-DD"
            :first-day-of-week="1"
            :clearable="false"
            :disabled="genDialog.running"
            placeholder="选择周"
            style="width: 200px"
            @change="onGenWeekChange"
          />
          <p class="gen-tip">汇总 {{ weekLabelOf(genDialog.weekStart) }} 这一周已生效的工作日志</p>
        </div>
        <div class="gen-field">
          <div class="gen-field-head">
            <label>项目 <em>*</em></label>
            <span class="gen-ops">
              <el-button
                link
                type="primary"
                :disabled="genDialog.running"
                @click="selectAllGenProjects"
              >
                全选
              </el-button>
              <el-button
                link
                :disabled="genDialog.running || !genDialog.projectIds.length"
                @click="genDialog.projectIds = []"
              >
                清空
              </el-button>
            </span>
          </div>
          <el-select
            v-model="genDialog.projectIds"
            multiple
            filterable
            collapse-tags
            collapse-tags-tooltip
            :max-collapse-tags="3"
            :disabled="genDialog.running"
            placeholder="选择要生成周报的项目（可多选）"
            style="width: 100%"
          >
            <el-option
              v-for="item in genProjects"
              :key="String(item.id)"
              :label="`${item.projectName}（${item.projectCode}）`"
              :value="String(item.id)"
            />
          </el-select>
          <p class="gen-tip">
            仅列出你有权生成的项目；同一项目同一周再次生成会覆盖正文并升版本。
            多选时会逐个生成，项目越多耗时越长。
          </p>
        </div>
        <p v-if="genDialog.running" class="gen-progress">
          正在生成 {{ Math.min(genDialog.done + 1, genDialog.total) }} /
          {{ genDialog.total }}：{{ genDialog.currentName }}
        </p>
      </div>
      <template #footer>
        <el-button :disabled="genDialog.running" @click="genDialog.visible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="genDialog.running"
          :disabled="!genDialog.projectIds.length"
          @click="runBatchGenerate"
        >
          {{ genDialog.projectIds.length ? `生成 ${genDialog.projectIds.length} 份` : '生成周报' }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.head-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 12px;
  padding-bottom: 14px;
  border-bottom: 1px dashed var(--pms-line-soft);
}

.head-main {
  display: flex;
  align-items: center;
  gap: 12px;
}

.head-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border-radius: 10px;
  background: var(--pms-primary-weak, #eef2ff);
  color: var(--pms-primary-deep, #4338ca);
}

.head-main h2 {
  margin: 0;
  font-size: 17px;
  font-weight: 600;
}

.head-main p {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--pms-text-3, #8b93a7);
}

.head-tags {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin: 4px 0 12px;
}

.spacer {
  flex: 1;
}

/* 生成按钮置灰的原因直接写出来，避免用户以为按钮坏了 */
.gen-hint {
  font-size: 12px;
  color: var(--pms-text-3, #8b93a7);
}

.hint {
  font-size: 12px;
  color: var(--pms-text-3, #8b93a7);
}

.title-link {
  font-weight: 500;
  text-align: left;
}

/* 项目名：次级链接（深色、hover 变主色），和蓝色标题区分开 */
.project-link {
  display: block;
  max-width: 100%;
  overflow: hidden;
  font-weight: 500;
  line-height: 1.5;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: pointer;
  transition: color 0.16s ease;
}

.project-link:hover {
  color: var(--pms-primary-deep);
  text-decoration: underline;
}

.project-link:focus-visible {
  outline: 2px solid var(--pms-primary-weak);
  outline-offset: 2px;
  border-radius: 2px;
}

.source-text em {
  font-style: normal;
  color: var(--pms-warn, #9a5b00);
}

/* 未生成行里没有内容的列统一用弱化色 */
.muted {
  color: var(--pms-text-3);
}

.pager {
  margin-top: 12px;
  justify-content: flex-end;
}

/* ---------------- 依据日志抽屉（teleport 到 body，需全局选择器） ---------------- */
:global(.weekly-drawer .el-drawer__header) {
  margin-bottom: 0;
  padding: 18px 28px;
  border-bottom: 1px solid var(--pms-line, #e8edf6);
  font-size: 15px;
  font-weight: 600;
  color: var(--pms-text, #111827);
}

:global(.weekly-drawer .el-drawer__body) {
  padding: 0;
  background: var(--pms-bg, #f7f8fb);
}

:global(.weekly-drawer .el-drawer__footer) {
  padding: 12px 28px;
  border-top: 1px solid var(--pms-line, #e8edf6);
  background: #fff;
}

.stats-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
  gap: 10px;
}

/* 依据日志预览（全局把 drawer body 的 padding 归零了，这里补回来） */
.preview-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 20px 28px;
}

.preview-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.preview-range {
  font-size: 12.5px;
  color: var(--pms-text-3, #8b93a7);
  font-variant-numeric: tabular-nums;
}

.preview-tip {
  margin: 0;
}

/* 多项目日志标记：提醒 PM 生成前核对是否串项 */
.rel-tag {
  margin-right: 6px;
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

.drawer-footer {
  display: flex;
  align-items: center;
  gap: 8px;
}

/* ---------------- 批量生成周报弹窗 ---------------- */
.gen-form {
  display: grid;
  gap: 16px;
}

.gen-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.gen-field > label,
.gen-field-head label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--pms-label);
}

.gen-field em {
  margin-left: 2px;
  font-style: normal;
  color: var(--el-color-danger);
}

.gen-field-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.gen-ops {
  display: flex;
  align-items: center;
  gap: 4px;
}

.gen-tip {
  margin: 0;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--pms-text-3);
}

.gen-progress {
  margin: 0;
  padding: 8px 10px;
  border: 1px solid var(--pms-brand-line);
  border-radius: 8px;
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
  font-size: 12.5px;
}
</style>
