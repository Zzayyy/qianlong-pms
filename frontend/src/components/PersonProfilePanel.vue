<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { personProfile } from '@/api'
import { HEALTH_STATUS, PROJECT_STATUS, dictOf } from '@/utils/dict'

interface PersonUser {
  id: number
  username: string
  realName: string
  deptId: number
  deptName: string
  postName: string
  employeeNo: string
  status: string
  managerName: string
}

interface PersonProject {
  projectId: number
  projectName: string
  projectCode: string
  role: string[]
  roleText: string
  allocation: number
  joinDate: string
  leaveDate: string
  status: string
  health: string
  progress: number
  isPm: boolean
  hours: number
  ratio: number
}

interface PersonIssue {
  id: number
  issueNo: string
  title: string
  projectId: number
  projectName: string
  severity: string
  priority: string
  status: string
  foundDate: string
  closeDate: string
  resolvedAt: string
  hours: number
}

interface PersonIssueBlock {
  owned: number
  open: number
  closed: number
  resolved: number
  resolvedInRange: number
  hours: number
  resolvedHours: number
  items: PersonIssue[]
  resolvedItems: PersonIssue[]
}

interface PersonProfile {
  user: PersonUser
  range: { dateFrom: string; dateTo: string; days: number; workdays: number }
  summary: {
    projectCount: number
    inProgressProjects: number
    bugOwned: number
    bugOpen: number
    bugClosed: number
    bugResolved: number
    bugResolvedInRange: number
    prodOwned: number
    prodOpen: number
    prodClosed: number
    prodResolved: number
    prodResolvedInRange: number
    hours: number
    issueHours: number
    fillRate: number
    onTimeRate: number
  }
  projects: PersonProject[]
  bugs: PersonIssueBlock
  prodIssues: PersonIssueBlock
  logQuality: {
    requiredDays: number
    submittedDays: number
    confirmedDays: number
    fillRate: number
    onTimeRate: number
    confirmedRatio: number
  }
  trend: { month: string; hours: number; bugClosed: number; prodClosed: number }[]
}

type IssueSection = { key: string; label: string; block: PersonIssueBlock }
type RecentIssue = PersonIssue & { type: 'BUG' | 'PROD' }

const props = withDefaults(
  defineProps<{
    userId: string
    dateFrom: string
    dateTo: string
    /** 抽屉摘要模式：只保留指标卡与最近问题 */
    compact?: boolean
  }>(),
  { compact: false }
)

const emit = defineEmits<{ loaded: [name: string] }>()

const loading = ref(false)
const data = ref<PersonProfile | null>(null)
let requestSeq = 0

const ISSUE_STATUS_META: Record<
  string,
  { label: string; type: 'primary' | 'success' | 'warning' | 'info' | 'danger' }
> = {
  OPEN: { label: '待处理', type: 'warning' },
  IN_PROGRESS: { label: '处理中', type: 'primary' },
  CLOSED: { label: '已关闭', type: 'info' }
}
const SEVERITY_META: Record<
  string,
  { label: string; type: 'primary' | 'success' | 'warning' | 'info' | 'danger' }
> = {
  LOW: { label: '低', type: 'info' },
  MEDIUM: { label: '中', type: 'primary' },
  HIGH: { label: '高', type: 'warning' },
  URGENT: { label: '紧急', type: 'danger' }
}

const issueStatusMeta = (status: string) =>
  ISSUE_STATUS_META[status] || { label: status || '-', type: 'info' as const }
const severityMeta = (severity: string) =>
  SEVERITY_META[severity] || { label: severity || '-', type: 'info' as const }

const num = (value: unknown, digits = 0) => {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) return '0'
  return digits > 0 ? parsed.toFixed(digits) : String(Math.round(parsed))
}

const shortDate = (value: string) => {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value || ''))
  if (!match) return ''
  const [, year, month, day] = match
  return year === String(new Date().getFullYear())
    ? `${month}-${day}`
    : `${year}-${month}-${day}`
}

const load = async () => {
  if (!props.userId) return
  const current = ++requestSeq
  loading.value = true
  try {
    const result = (await personProfile(props.userId, {
      dateFrom: props.dateFrom,
      dateTo: props.dateTo
    })) as unknown as PersonProfile
    if (current === requestSeq) {
      data.value = result
      emit('loaded', result.user.realName || result.user.username)
    }
  } catch {
    if (current === requestSeq) data.value = null
  } finally {
    if (current === requestSeq) loading.value = false
  }
}

watch(
  () => [props.userId, props.dateFrom, props.dateTo] as const,
  () => {
    if (props.userId) load()
  },
  { immediate: true }
)

const metrics = computed(() => {
  const current = data.value
  if (!current) return []
  const summary = current.summary
  const items = [
    {
      key: 'project',
      label: '参与项目',
      value: num(summary.projectCount),
      note: `进行中 ${summary.inProgressProjects}`
    },
    {
      key: 'bug',
      label: '负责 Bug',
      value: num(summary.bugOwned),
      note: `未闭 ${summary.bugOpen} · 解决 ${summary.bugResolved}`
    },
    {
      key: 'prod',
      label: '生产问题',
      value: num(summary.prodOwned),
      note: `未闭 ${summary.prodOpen} · 解决 ${summary.prodResolved}`
    },
    {
      key: 'hours',
      label: '已确认工时',
      value: `${num(summary.hours, 1)}h`,
      note: `问题投入 ${num(summary.issueHours, 1)}h`
    },
    {
      key: 'fill',
      label: '日志填写率',
      value: `${num(summary.fillRate, 1)}%`,
      note: `及时率 ${num(summary.onTimeRate, 1)}%`
    }
  ]
  if (!props.compact) return items
  const compactKeys = new Set(['project', 'bug', 'prod', 'hours'])
  return items.filter((item) => compactKeys.has(item.key))
})

const issueSections = computed(() => {
  const current = data.value
  if (!current) return [] as IssueSection[]
  return [
    { key: 'bug', label: 'Bug', block: current.bugs },
    { key: 'prod', label: '生产问题', block: current.prodIssues }
  ]
})

const issueView = ref<Record<string, 'owned' | 'resolved'>>({
  bug: 'owned',
  prod: 'owned'
})

const issueRows = (section: IssueSection) =>
  issueView.value[section.key] === 'resolved'
    ? section.block.resolvedItems
    : section.block.items

const issueEmptyText = (section: IssueSection) =>
  issueView.value[section.key] === 'resolved'
    ? '该区间内没有由我解决的问题'
    : '该区间内没有负责的问题'

/** 抽屉摘要：把 Bug 与生产问题合并，按发现日期取最近 5 条。 */
const recentIssues = computed<RecentIssue[]>(() => {
  const current = data.value
  if (!current) return []
  return [
    ...current.bugs.items.map((item) => ({ ...item, type: 'BUG' as const })),
    ...current.prodIssues.items.map((item) => ({ ...item, type: 'PROD' as const }))
  ]
    .sort((a, b) =>
      String(b.foundDate || '').localeCompare(String(a.foundDate || ''))
    )
    .slice(0, 5)
})
</script>

<template>
  <div
    v-loading="loading"
    class="profile-panel"
    :class="{ 'is-compact': compact }"
  >
    <template v-if="data">
      <div class="pd-head">
        <div>
          <h3>{{ data.user.realName || data.user.username }}</h3>
          <p class="pd-meta">
            {{ data.user.deptName || '未分配部门' }}
            <template v-if="data.user.postName"> · {{ data.user.postName }}</template>
            <template v-if="data.user.managerName">
              · 直属上级 {{ data.user.managerName }}
            </template>
          </p>
        </div>
        <div class="pd-tags">
          <el-tag type="primary" size="small" effect="plain">
            {{ data.user.status === 'ENABLED' ? '在职' : '停用' }}
          </el-tag>
        </div>
      </div>

      <p class="profile-range">
        {{ data.range.dateFrom }} ~ {{ data.range.dateTo }} · 工作日
        {{ data.range.workdays }} 天 · 已确认日志
        {{ data.logQuality.confirmedDays }}/{{ data.logQuality.submittedDays }} 天
      </p>

      <div class="pd-metrics">
        <div
          v-for="item in metrics"
          :key="item.key"
          class="pd-metric"
          :class="`metric-${item.key}`"
        >
          <span>{{ item.label }}</span>
          <b>{{ item.value }}</b>
          <small>{{ item.note }}</small>
        </div>
      </div>

      <template v-if="compact">
        <section class="pd-section">
          <h4>
            最近问题
            <span class="card-note">负责的 Bug / 生产问题</span>
          </h4>
          <el-table
            v-if="recentIssues.length"
            :data="recentIssues"
            size="small"
            max-height="230"
          >
            <el-table-column label="类型" width="66">
              <template #default="{ row }">
                <el-tag
                  :type="row.type === 'BUG' ? 'warning' : 'danger'"
                  size="small"
                  effect="plain"
                >
                  {{ row.type === 'BUG' ? 'Bug' : '生产' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="问题" min-width="170" show-overflow-tooltip>
              <template #default="{ row }">
                <div class="profile-issue-title">{{ row.title }}</div>
                <div class="profile-project-meta">{{ row.issueNo }}</div>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="82">
              <template #default="{ row }">
                <el-tag :type="issueStatusMeta(row.status).type" size="small">
                  {{ issueStatusMeta(row.status).label }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="投入" width="64" align="right">
              <template #default="{ row }">{{ num(row.hours, 1) }}h</template>
            </el-table-column>
          </el-table>
          <el-empty v-else description="区间内没有负责的问题" :image-size="50" />
        </section>

        <p class="profile-note">
          完整项目和负责 / 解决明细请在独立画像页查看。
        </p>
      </template>

      <template v-else>
        <div class="profile-split">
          <section class="profile-block block-project">
            <header class="block-head">
              <h4>项目投入</h4>
              <span class="block-count">{{ data.projects.length }} 个</span>
            </header>
            <div v-if="data.projects.length" class="block-list">
              <div
                v-for="project in data.projects"
                :key="project.projectId"
                class="list-row"
              >
                <div class="row-top">
                  <span class="row-title" :title="project.projectName">
                    {{ project.projectName }}
                  </span>
                  <span class="row-hours">{{ num(project.hours, 1) }}h</span>
                </div>
                <div class="row-bottom">
                  <span class="row-tags">
                    <el-tag
                      :type="dictOf(PROJECT_STATUS, project.status).type"
                      size="small"
                      effect="plain"
                    >
                      {{ dictOf(PROJECT_STATUS, project.status).label }}
                    </el-tag>
                    <el-tag
                      :type="dictOf(HEALTH_STATUS, project.health).type"
                      size="small"
                      effect="plain"
                    >
                      {{ dictOf(HEALTH_STATUS, project.health).label }}
                    </el-tag>
                  </span>
                  <span class="row-sub">
                    {{ project.roleText || '成员' }}
                    <template v-if="project.isPm"> · PM</template>
                  </span>
                  <span class="row-side">{{ num(project.ratio, 0) }}%</span>
                </div>
              </div>
            </div>
            <el-empty v-else description="区间内没有参与项目" :image-size="46" />
          </section>

          <section
            v-for="section in issueSections"
            :key="section.key"
            class="profile-block"
            :class="`block-${section.key}`"
          >
            <header class="block-head">
              <h4>{{ section.label }}</h4>
              <span class="block-count">
                负责 {{ section.block.owned }} · 解决 {{ section.block.resolved }}
              </span>
            </header>
            <el-radio-group
              v-model="issueView[section.key]"
              size="small"
              class="block-switch"
            >
              <el-radio-button value="owned">负责</el-radio-button>
              <el-radio-button value="resolved">解决</el-radio-button>
            </el-radio-group>
            <div v-if="issueRows(section).length" class="block-list">
              <div v-for="issue in issueRows(section)" :key="issue.id" class="list-row">
                <div class="row-top">
                  <span class="row-title" :title="issue.title">{{ issue.title }}</span>
                  <span class="row-hours">{{ num(issue.hours, 1) }}h</span>
                </div>
                <div class="row-bottom">
                  <span class="row-tags">
                    <el-tag
                      :type="severityMeta(issue.severity).type"
                      size="small"
                      effect="plain"
                    >
                      {{ severityMeta(issue.severity).label }}
                    </el-tag>
                    <el-tag :type="issueStatusMeta(issue.status).type" size="small">
                      {{ issueStatusMeta(issue.status).label }}
                    </el-tag>
                  </span>
                  <span class="row-sub">
                    {{ issue.issueNo }}
                    <template v-if="issue.projectName"> · {{ issue.projectName }}</template>
                  </span>
                  <span class="row-side">
                    {{ shortDate(issue.resolvedAt || issue.closeDate || issue.foundDate) }}
                  </span>
                </div>
              </div>
            </div>
            <el-empty v-else :description="issueEmptyText(section)" :image-size="46" />
          </section>
        </div>

        <p class="profile-note">
          提示：工时仅统计已确认日志；负责 / 未关闭为当前快照；解决按关闭时负责人归集
          （历史取关闭操作人），重开清除；填写率不含请假。
        </p>
      </template>
    </template>
    <el-empty
      v-else-if="!loading"
      description="暂无画像数据或无权查看"
      :image-size="60"
    />
  </div>
</template>

<style scoped>
.pd-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.pd-head h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}

.pd-meta {
  margin: 5px 0 0;
  font-size: 12px;
  color: var(--pms-text-3);
}

.pd-tags {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: none;
}

.pd-metrics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 10px;
  margin: 16px 0;
}

.profile-panel.is-compact .pd-metrics {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.pd-metric {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 10px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
}

.pd-metric span {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.pd-metric b {
  font-size: 15px;
  font-weight: 600;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.pd-metric small {
  font-size: 11px;
  color: var(--pms-text-3);
}

/* 指标卡淡色底：按语义区分，避免整页都是同一种灰白 */
.pd-metric.metric-project {
  background: #f4f8ff;
  border-color: #e2ebfb;
}

.pd-metric.metric-bug {
  background: #fffaf4;
  border-color: #f7ead9;
}

.pd-metric.metric-prod {
  background: #fff7f7;
  border-color: #f6e3e3;
}

.pd-metric.metric-hours {
  background: #f4fbf8;
  border-color: #dcefe6;
}

.pd-metric.metric-fill {
  background: #f8f7ff;
  border-color: #e8e4fa;
}

.pd-section {
  margin-top: 18px;
}

.pd-section h4 {
  margin: 0 0 10px;
  font-size: 13px;
  font-weight: 600;
}

.profile-range {
  margin: 10px 0 0;
  font-size: 12px;
  color: var(--pms-text-3);
}

.profile-issue-title {
  font-size: 12.5px;
  line-height: 1.45;
  color: var(--pms-text);
}

.profile-project-meta {
  margin-top: 2px;
  font-size: 11px;
  color: var(--pms-text-3);
}

/* ---------------- 三栏：项目投入 / Bug / 生产问题 ---------------- */
.profile-split {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin-top: 18px;
}

.profile-block {
  display: flex;
  flex-direction: column;
  height: 410px;
  padding: 13px 14px 8px;
  border: 1px solid var(--pms-line);
  border-radius: 10px;
  background: #fbfcff;
}

.block-project {
  background: #f8fbff;
  border-color: #e6eefc;
}

.block-bug {
  background: #fffaf5;
  border-color: #f7ead9;
}

.block-prod {
  background: #fff8f8;
  border-color: #f6e1e1;
}

.block-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.block-head h4 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
}

.block-count {
  flex: none;
  font-size: 11px;
  color: var(--pms-text-3);
  white-space: nowrap;
}

.block-switch {
  margin: 9px 0 4px;
}

.block-switch :deep(.el-radio-button__inner) {
  padding: 4px 10px;
  font-size: 11.5px;
}

.block-list {
  flex: 1;
  overflow: auto;
  margin-top: 2px;
  padding-right: 2px;
}

.list-row {
  padding: 5px 0;
  border-bottom: 1px dashed var(--pms-line);
}

.list-row:last-child {
  border-bottom: 0;
}

.row-top {
  display: flex;
  align-items: center;
  gap: 5px;
}

.row-title {
  flex: 0 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--pms-text);
}

.row-tags {
  display: flex;
  align-items: center;
  gap: 3px;
  flex: none;
}

.row-hours {
  margin-left: auto;
  flex: none;
  padding-left: 4px;
  font-size: 12px;
  color: var(--pms-text);
  font-variant-numeric: tabular-nums;
}

.row-bottom {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 3px;
  min-width: 0;
}

.row-sub {
  flex: 0 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 11px;
  color: var(--pms-text-3);
}

.row-side {
  flex: none;
  margin-left: auto;
  padding-left: 6px;
  font-size: 11px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.profile-block :deep(.el-tag) {
  flex: none;
  height: 19px;
  padding: 0 5px;
  font-size: 11px;
  line-height: 17px;
}

.profile-block :deep(.el-empty) {
  flex: 1;
  padding: 0;
}

/* 蓝底标签统一加深描边：在职 / 进行中 / 负责 等 */
:deep(.el-tag.el-tag--primary) {
  border-color: var(--pms-primary);
  color: var(--pms-primary-deep);
  background-color: #f2f6ff;
}

.profile-note {
  margin: 18px 0 0;
  padding-top: 12px;
  border-top: 1px dashed var(--pms-line);
  font-size: 11.5px;
  line-height: 1.7;
  color: var(--pms-text-3);
}

.card-note {
  margin-left: 8px;
  font-size: 11.5px;
  font-weight: 400;
  color: var(--pms-text-3);
}

.danger-text {
  color: var(--pms-danger);
  font-weight: 500;
}

@media (max-width: 900px) {
  .profile-split {
    grid-template-columns: 1fr;
  }

  .profile-block {
    height: auto;
    min-height: 300px;
    max-height: 420px;
  }
}

@media (max-width: 768px) {
  .pd-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
