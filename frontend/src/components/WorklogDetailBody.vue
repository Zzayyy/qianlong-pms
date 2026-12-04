<script setup lang="ts">
/**
 * 工作日志详情正文：工作日志页与项目周报共用。
 *
 * 只负责展示，不包含编辑 / 提交 / 删除等操作；这些动作由所在页面的抽屉 footer 处理。
 */
import { computed } from 'vue'

interface WorklogDetailRow {
  id?: string
  worklogNo?: string
  userId?: string
  userName?: string
  realName?: string
  logType?: string
  projectName?: string
  taskName?: string
  issueNo?: string
  issueTitle?: string
  issueType?: string
  logDate?: string
  totalHours?: number
  content?: string
  problem?: string
  plan?: string
  status?: string
  lateDays?: number
  riskFlag?: number
  submitTime?: string
  rejectReason?: string
}

interface WorklogDetailItem {
  projectName?: string
  taskName?: string
  issueNo?: string
  issueTitle?: string
  issueType?: string
  hours?: number
}

interface WorklogDetailData {
  worklog: WorklogDetailRow
  items?: WorklogDetailItem[]
}

const props = defineProps<{ detail: WorklogDetailData | null }>()

const worklog = computed(() => props.detail?.worklog || null)
const items = computed(() => props.detail?.items || [])

const LOG_TYPE_LABELS: Record<string, string> = {
  PROJECT: '项目',
  PERSONAL: '个人',
  STUDY: '学习',
  OUTING: '外出',
  MEETING: '部门会议',
  MEETING_COMPANY: '公司会议',
  MEETING_DEPT: '部门会议',
  MEETING_EXTERNAL: '对外会议',
  MEETING_PROJECT: '项目会议'
}
const LOG_TYPE_TONE: Record<string, string> = {
  PROJECT: 'is-project',
  PERSONAL: 'is-personal',
  MEETING: 'is-meeting',
  MEETING_COMPANY: 'is-meeting',
  MEETING_DEPT: 'is-meeting',
  MEETING_EXTERNAL: 'is-meeting',
  MEETING_PROJECT: 'is-meeting'
}
const STATUS_META: Record<string, { label: string }> = {
  DRAFT: { label: '草稿' },
  SUBMITTED: { label: '已提交' },
  PENDING_APPROVE: { label: '补填待审批' },
  CONFIRMED: { label: '已生效' },
  REJECTED: { label: '已驳回' }
}
const STATUS_TONE: Record<string, string> = {
  DRAFT: 'is-draft',
  SUBMITTED: 'is-submitted',
  PENDING_APPROVE: 'is-pending',
  CONFIRMED: 'is-confirmed',
  REJECTED: 'is-rejected'
}

const logTypeLabel = (value: string | undefined) =>
  LOG_TYPE_LABELS[String(value || 'PROJECT').toUpperCase()] || '项目'
const logTypeTone = (value: string | undefined) =>
  LOG_TYPE_TONE[String(value || 'PROJECT').toUpperCase()] || 'is-project'
const isProjectType = (value: string | undefined) => !value || value === 'PROJECT'
const isMeetingType = (value: string | undefined) =>
  String(value || '').toUpperCase().startsWith('MEETING')
const statusMeta = (status: string | undefined) =>
  STATUS_META[String(status || 'DRAFT').toUpperCase()] || {
    label: status || '-'
  }
const statusTone = (status: string | undefined) =>
  STATUS_TONE[String(status || 'DRAFT').toUpperCase()] || 'is-draft'

const issueLabel = (issue: {
  issueNo?: string
  title?: string
  issueTitle?: string
  issueType?: string
}) =>
  `${issue.issueType === 'PROD' ? '生产问题' : 'Bug'} ${issue.issueNo || ''} ${
    issue.title || issue.issueTitle || ''
  }`.trim()

const timeText = (value: string | undefined) =>
  value ? value.replace('T', ' ').slice(0, 16) : '—'

/** 去掉多余空行，避免连续换行把正文撑得过长。 */
const displayText = (value: unknown) => {
  const text = String(value ?? '').trim()
  return text ? text.replace(/\n{3,}/g, '\n\n') : ''
}
</script>

<template>
  <div class="detail">
    <template v-if="worklog">
      <div class="detail-head">
        <div>
          <h3>
            {{
              isProjectType(worklog.logType)
                ? worklog.projectName || '非项目'
                : logTypeLabel(worklog.logType)
            }}
          </h3>
          <p class="detail-meta">
            {{ worklog.logDate }} · {{ worklog.worklogNo }}
            <template v-if="worklog.userId">
              · {{ worklog.realName || worklog.userName }}
            </template>
          </p>
        </div>
        <div class="detail-tags">
          <span
            v-if="!isProjectType(worklog.logType)"
            class="type-chip"
            :class="logTypeTone(worklog.logType)"
          >
            {{ logTypeLabel(worklog.logType) }}
          </span>
          <span class="status-badge" :class="statusTone(worklog.status)">
            <i aria-hidden="true"></i>{{ statusMeta(worklog.status).label }}
          </span>
          <span v-if="worklog.riskFlag" class="risk-badge">风险</span>
        </div>
      </div>

      <div class="metrics">
        <div class="metric is-date">
          <span>日期</span>
          <b>{{ worklog.logDate }}</b>
        </div>
        <div class="metric is-hours">
          <span>工时</span>
          <b>{{ worklog.totalHours }}h</b>
        </div>
        <div class="metric is-linked">
          <span>关联</span>
          <b>{{
            worklog.taskName ||
            (worklog.issueNo
              ? issueLabel({
                  issueNo: worklog.issueNo,
                  issueTitle: worklog.issueTitle,
                  issueType: worklog.issueType
                })
              : '无')
          }}</b>
        </div>
        <div class="metric" :class="Number(worklog.lateDays || 0) > 0 ? 'is-late' : 'is-submit'">
          <span>{{ Number(worklog.lateDays || 0) > 0 ? '补填' : '提交时间' }}</span>
          <b>
            {{
              Number(worklog.lateDays || 0) > 0
                ? `${worklog.lateDays} 天`
                : timeText(worklog.submitTime)
            }}
          </b>
        </div>
      </div>

      <el-alert
        v-if="worklog.rejectReason"
        type="error"
        :closable="false"
        show-icon
        :title="`驳回原因：${worklog.rejectReason}`"
        style="margin-bottom: 4px"
      />

      <section class="detail-section">
        <h4>{{ isMeetingType(worklog.logType) ? '会议内容' : '工作内容' }}</h4>
        <p class="detail-text">{{ displayText(worklog.content) || '—' }}</p>
      </section>
      <section v-if="!isMeetingType(worklog.logType)" class="detail-section">
        <h4>明日计划</h4>
        <p class="detail-text">{{ displayText(worklog.plan) || '—' }}</p>
      </section>
      <section v-if="displayText(worklog.problem)" class="detail-section is-problem">
        <h4>问题与阻塞</h4>
        <p class="detail-text">{{ displayText(worklog.problem) }}</p>
      </section>

      <section v-if="items.length > 1" class="detail-section">
        <h4>关联明细</h4>
        <el-table :data="items" size="small">
          <el-table-column prop="projectName" label="项目" min-width="150">
            <template #default="{ row }">{{ row.projectName || '非项目' }}</template>
          </el-table-column>
          <el-table-column prop="taskName" label="关联对象" min-width="150">
            <template #default="{ row }">
              {{
                row.taskName ||
                (row.issueNo
                  ? issueLabel({
                      issueNo: row.issueNo,
                      issueTitle: row.issueTitle,
                      issueType: row.issueType
                    })
                  : '无')
              }}
            </template>
          </el-table-column>
          <el-table-column label="工时" width="84" align="right">
            <template #default="{ row }">{{ row.hours }}h</template>
          </el-table-column>
        </el-table>
      </section>
    </template>
  </div>
</template>

<style scoped>
.detail {
  padding: 4px 20px 24px;
}

.detail-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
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
}

.detail-tags {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: none;
}

.type-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 22px;
  padding: 0 8px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: #f4f7fc;
  color: var(--pms-text-2);
  font-size: 11.5px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}

.type-chip::before {
  content: '';
  flex: none;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--pms-text-3);
}

.type-chip.is-project {
  border-color: var(--pms-brand-line);
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.type-chip.is-project::before {
  background: var(--pms-primary);
}

.type-chip.is-personal {
  border-color: var(--pms-purple-line);
  background: var(--pms-purple-weak);
  color: var(--pms-purple-text);
}

.type-chip.is-personal::before {
  background: var(--pms-purple);
}

.type-chip.is-meeting {
  border-color: var(--pms-teal-line);
  background: var(--pms-ok-weak);
  color: var(--pms-ok);
}

.type-chip.is-meeting::before {
  background: var(--pms-teal);
}

.status-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 22px;
  padding: 0 8px;
  border: 1px solid transparent;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
}

.status-badge i {
  flex: none;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: currentColor;
  opacity: 0.85;
}

.status-badge.is-draft {
  border-color: #e4e9f1;
  background: #f3f5f9;
  color: #5b6b80;
}

.status-badge.is-submitted {
  border-color: var(--pms-warn-line);
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.status-badge.is-pending {
  border-color: var(--pms-purple-line);
  background: var(--pms-purple-weak);
  color: var(--pms-purple-text);
}

.status-badge.is-confirmed {
  border-color: var(--pms-teal-line);
  background: var(--pms-ok-weak);
  color: var(--pms-ok);
}

.status-badge.is-rejected {
  border-color: var(--pms-danger-line);
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
}

.risk-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 20px;
  margin-left: 6px;
  padding: 0 7px;
  border: 1px solid var(--pms-danger-line);
  border-radius: 6px;
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
  font-size: 11px;
  font-weight: 500;
  line-height: 1;
}

.risk-badge::before {
  content: '';
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: currentColor;
}

.metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin: 16px 0 14px;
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

.metric.is-date {
  border-color: var(--pms-brand-line);
  background: #f5f9ff;
}

.metric.is-hours {
  border-color: var(--pms-teal-line);
  background: #f4fcf8;
}

.metric.is-linked {
  border-color: var(--pms-purple-line);
  background: #f8f5ff;
}

.metric.is-submit {
  border-color: var(--pms-line);
  background: var(--pms-bg-soft);
}

.metric.is-late {
  border-color: var(--pms-warn-line);
  background: #fff8ec;
}

.metric.is-late span {
  color: var(--pms-warn);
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

.metric.is-linked b {
  overflow: visible;
  line-height: 1.45;
  text-overflow: clip;
  white-space: normal;
  word-break: break-word;
}

.detail-section {
  margin-top: 14px;
}

.detail-section h4 {
  margin: 0 0 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
}

.detail-section.is-problem {
  padding: 0;
  border: 0;
  background: transparent;
}

.detail-section.is-problem h4 {
  color: var(--pms-warn);
}

.detail-section.is-problem .detail-text {
  border-color: var(--pms-warn-line);
  background: #fffdf8;
}

.detail-text {
  margin: 0;
  max-height: 280px;
  padding: 10px 12px;
  overflow-y: auto;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
  font-size: 13px;
  line-height: 1.7;
  color: var(--pms-text-2);
  white-space: pre-wrap;
  word-break: break-word;
}

@media (max-width: 768px) {
  .detail {
    padding: 4px 14px 20px;
  }

  .metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
