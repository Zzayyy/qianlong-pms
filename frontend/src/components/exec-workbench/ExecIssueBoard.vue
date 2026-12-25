<script setup lang="ts">
/** 问题进行中：与原版工作台「我负责的问题」相同样式，口径为全公司未关闭、严重度优先。 */
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowRight, Bug } from 'lucide-vue-next'
import type { ExecBoardIssue } from '@/api'

defineOptions({ name: 'ExecIssueBoard' })

const props = defineProps<{
  bugOpen: number
  prodOpen: number
  topBugs: ExecBoardIssue[]
  topProdIssues: ExecBoardIssue[]
}>()

const router = useRouter()
const issueTab = ref<'BUG' | 'PROD'>('BUG')
const activeIssues = computed(() =>
  (issueTab.value === 'BUG' ? props.topBugs : props.topProdIssues).slice(0, 8)
)

const go = (target: string) => {
  const [path, search] = target.split('?')
  if (!search) {
    void router.push(path)
    return
  }
  void router.push({ path, query: Object.fromEntries(new URLSearchParams(search)) })
}
const goOpenIssues = (type: 'BUG' | 'PROD') => {
  go(`${type === 'PROD' ? '/prod-issues' : '/bugs'}?scope=ALL&status=OPEN&sort=severity`)
}
const openIssue = (item: ExecBoardIssue) => {
  go(`${item.issueType === 'PROD' ? '/prod-issues' : '/bugs'}/${item.id}`)
}

const issueStatusLabel: Record<string, string> = { OPEN: '待处理', CLOSED: '已关闭' }
const issueStatusTone: Record<string, string> = { OPEN: 'primary', CLOSED: 'success' }

const pad2 = (n: number) => String(n).padStart(2, '0')
const localIso = (d: Date) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`
const shortTime = (value: string) => {
  if (!value) return ''
  const current = new Date()
  const [day, clock = ''] = value.split(' ')
  const yesterday = new Date(current)
  yesterday.setDate(current.getDate() - 1)
  if (day === localIso(current)) return `今天 ${clock.slice(0, 5)}`
  if (day === localIso(yesterday)) return `昨天 ${clock.slice(0, 5)}`
  const [, month, date] = day.split('-')
  return `${month}-${date} ${clock.slice(0, 5)}`
}
</script>

<template>
  <section class="pms-card">
    <div class="pms-card-head">
      <span class="title">
        <Bug :size="15" :stroke-width="1.9" />
        问题进行中
      </span>
      <span class="pms-note">按严重程度排序，只看未关闭</span>
    </div>

    <div class="issue-toolbar">
      <div class="seg">
        <button type="button" :class="{ 'is-active': issueTab === 'BUG' }" @click="issueTab = 'BUG'">
          <span class="seg-dot is-bug"></span>
          Bug <b>{{ bugOpen }}</b>
        </button>
        <button type="button" :class="{ 'is-active': issueTab === 'PROD' }" @click="issueTab = 'PROD'">
          <span class="seg-dot is-prod"></span>
          生产问题 <b>{{ prodOpen }}</b>
        </button>
      </div>
      <button
        class="head-link"
        type="button"
        title="查看全部未关闭问题（按严重度优先排序，可切换排序或筛选严重度）"
        @click="goOpenIssues(issueTab)"
      >
        查看全部
        <ArrowRight :size="13" :stroke-width="1.9" />
      </button>
    </div>

    <div v-if="activeIssues.length" class="issue-list">
      <button
        v-for="issue in activeIssues"
        :key="issue.id"
        type="button"
        class="issue-row"
        @click="openIssue(issue)"
      >
        <span class="sev-dot" :class="`is-${issue.severity.toLowerCase()}`"></span>
        <span class="issue-copy">
          <b :title="`${issue.issueNo} · ${issue.title}`">{{ issue.issueNo }} · {{ issue.title }}</b>
          <span>
            {{ issue.projectName || '未关联项目' }}
            <template v-if="issue.updateTime"> · 更新 {{ shortTime(issue.updateTime) }}</template>
          </span>
        </span>
        <span class="issue-tags">
          <span v-if="Number(issue.overdueDays || 0) > 0" class="issue-overdue">
            超期 {{ issue.overdueDays }} 天
          </span>
          <span class="mini-tag" :class="`is-${issueStatusTone[issue.status]}`">
            {{ issueStatusLabel[issue.status] || issue.status }}
          </span>
        </span>
      </button>
    </div>
    <p v-else class="card-empty">
      当前没有未关闭的{{ issueTab === 'BUG' ? ' Bug' : '生产问题' }}。
    </p>
  </section>
</template>

<style scoped>
.title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 14px;
  font-weight: 600;
  color: var(--pms-text);
}

.head-link {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  margin-left: auto;
  padding: 2px 4px;
  border: none;
  background: transparent;
  color: var(--pms-primary);
  font-size: 12px;
  cursor: pointer;
}

.issue-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}

.seg {
  display: inline-flex;
  padding: 2px;
  border-radius: 8px;
  background: #f2f5fb;
}

.seg button {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 10px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--pms-text-3);
  font-family: inherit;
  font-size: 12px;
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.seg button b {
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.seg-dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
}

.seg-dot.is-bug { background: var(--pms-red); }
.seg-dot.is-prod { background: var(--pms-orange); }

.seg button.is-active {
  background: var(--pms-surface);
  color: var(--pms-text);
  box-shadow: 0 1px 3px rgba(29, 43, 69, 0.12);
}

.issue-list {
  display: grid;
  gap: 2px;
}

.issue-row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-width: 0;
  padding: 10px 8px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.issue-row:hover { background: #f4f8ff; }

.sev-dot {
  flex: none;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--pms-text-3);
}

.sev-dot.is-urgent,
.sev-dot.is-high { background: var(--pms-red); }
.sev-dot.is-medium { background: var(--pms-orange); }

.issue-copy {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.issue-copy b {
  overflow: hidden;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.issue-copy span {
  overflow: hidden;
  font-size: 11.5px;
  color: var(--pms-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.issue-tags {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.issue-overdue {
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1.5;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.mini-tag {
  flex: none;
  padding: 2px 7px;
  border: 1px solid var(--pms-line);
  border-radius: 999px;
  background: #f7f9fc;
  color: var(--pms-text-3);
  font-size: 11px;
  line-height: 1.4;
  white-space: nowrap;
}

.mini-tag.is-primary {
  border-color: var(--pms-brand-line);
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.mini-tag.is-success {
  border-color: var(--pms-teal-line);
  background: var(--pms-ok-weak);
  color: var(--pms-ok);
}

.card-empty {
  margin: 4px 0 2px;
  padding: 10px 0;
  font-size: 12.5px;
  color: var(--pms-text-3);
}
</style>
