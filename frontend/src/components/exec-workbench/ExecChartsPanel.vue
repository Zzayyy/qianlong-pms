<script setup lang="ts">
/** 右栏聚合图：项目健康度分布 + 近一周工时投入（ECharts 环形图）。 */
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { HeartPulse, PieChart as PieChartIcon } from 'lucide-vue-next'
import type { ExecBoardData, ExecBoardProject } from '@/api'
import ChartBox from '@/components/ChartBox.vue'

defineOptions({ name: 'ExecChartsPanel' })

const props = defineProps<{
  projects: ExecBoardProject[]
  worklog?: ExecBoardData['worklog']
}>()

const router = useRouter()
const openProject = (id: string) => void router.push(`/projects/${id}`)

const HEALTH_META: Record<string, { label: string; color: string }> = {
  GREEN: { label: '健康', color: '#18b89a' },
  YELLOW: { label: '预警', color: '#f2a541' },
  RED: { label: '风险', color: '#e65b68' }
}

const healthDistribution = computed(() => {
  const running = props.projects.filter((p) => p.status === 'IN_PROGRESS')
  const keys = ['GREEN', 'YELLOW', 'RED'] as const
  const rows = keys.map((key) => {
    const count = running.filter((p) => (HEALTH_META[p.health] ? p.health : 'GREEN') === key).length
    return { key, label: HEALTH_META[key].label, color: HEALTH_META[key].color, count }
  })
  return { total: running.length, rows }
})

const healthPieOption = computed<Record<string, unknown>>(() => ({
  tooltip: { trigger: 'item', formatter: '{b}: {c} 个 ({d}%)' },
  series: [
    {
      type: 'pie',
      radius: ['56%', '80%'],
      center: ['50%', '50%'],
      avoidLabelOverlap: true,
      itemStyle: { borderRadius: 6, borderColor: '#fff', borderWidth: 2 },
      label: { show: false },
      labelLine: { show: false },
      data: healthDistribution.value.rows.map((r) => ({
        name: r.label,
        value: r.count,
        itemStyle: { color: r.color }
      }))
    }
  ]
}))

const LOG_COLORS = ['#3b82f6', '#18b89a', '#f2a541', '#8b5cf6', '#06b6d4']
const logTotalHours = computed(() => Number(props.worklog?.hours || 0))
const logPieItems = computed(() =>
  (props.worklog?.topProjects ?? []).map((item, index) => ({
    ...item,
    color: LOG_COLORS[index % LOG_COLORS.length]
  }))
)
const logPieOption = computed<Record<string, unknown>>(() => ({
  tooltip: {
    trigger: 'item',
    formatter: (params: unknown) => {
      const p = params as { name?: string; value?: number; percent?: number }
      return `${p.name || ''}: ${p.value ?? 0} h (${p.percent ?? 0}%)`
    }
  },
  series: [
    {
      type: 'pie',
      radius: ['56%', '80%'],
      center: ['50%', '50%'],
      itemStyle: { borderRadius: 6, borderColor: '#fff', borderWidth: 2 },
      label: { show: false },
      labelLine: { show: false },
      data: logPieItems.value.map((r) => ({
        name: r.projectName,
        value: Number(r.hours.toFixed(1)),
        itemStyle: { color: r.color }
      }))
    }
  ]
}))
const formatHours = (h: number) => (Number.isInteger(h) ? String(h) : h.toFixed(1))
const manDaysText = computed(() => {
  const days = logTotalHours.value / 8
  return days >= 10 ? `${Math.round(days)} 人天` : `${days.toFixed(1)} 人天`
})
</script>

<template>
  <section class="pms-card chart-card">
    <div class="pms-card-head">
      <span class="title">
        <HeartPulse :size="15" :stroke-width="1.9" />
        项目健康度分布
      </span>
      <span class="pms-note">进行中项目</span>
    </div>
    <div class="chart-body">
      <div class="chart-wrap">
        <ChartBox :option="healthPieOption" height="150px" />
        <div class="chart-center">
          <b>{{ healthDistribution.total }}</b>
          <span>项目</span>
        </div>
      </div>
      <div class="chart-legend">
        <button
          v-for="row in healthDistribution.rows"
          :key="row.key"
          type="button"
          class="legend-row"
          @click="router.push('/projects?status=IN_PROGRESS')"
        >
          <i class="legend-dot" :style="{ background: row.color }"></i>
          <span class="legend-label">{{ row.label }}</span>
          <b class="legend-val">{{ row.count }}</b>
          <small class="legend-pct">
            {{ healthDistribution.total ? Math.round((row.count / healthDistribution.total) * 100) : 0 }}%
          </small>
        </button>
      </div>
    </div>
  </section>

  <section class="pms-card chart-card">
    <div class="pms-card-head">
      <span class="title">
        <PieChartIcon :size="15" :stroke-width="1.9" />
        近一周工时投入
      </span>
      <span class="sync-note">
        {{ worklog?.lastSubmitAt ? `最近提交 ${worklog.lastSubmitAt.slice(5)}` : '' }}
      </span>
    </div>
    <div class="log-top-metrics">
      <span><b>{{ worklog?.count ?? 0 }}</b> 份</span>
      <i></i>
      <span><b>{{ worklog?.users ?? 0 }}</b> 人</span>
      <i></i>
      <span><b>{{ formatHours(logTotalHours) }}h</b>（{{ manDaysText }}）</span>
    </div>
    <div v-if="logPieItems.length" class="chart-body">
      <div class="chart-wrap">
        <ChartBox :option="logPieOption" height="150px" />
        <div class="chart-center">
          <b>{{ formatHours(logTotalHours) }}</b>
          <span>小时</span>
        </div>
      </div>
      <div class="chart-legend">
        <button
          v-for="row in logPieItems.slice(0, 4)"
          :key="row.projectId"
          type="button"
          class="legend-row"
          :title="row.projectName"
          @click="openProject(row.projectId)"
        >
          <i class="legend-dot" :style="{ background: row.color }"></i>
          <span class="legend-label is-text">{{ row.projectName }}</span>
          <b class="legend-val">{{ formatHours(row.hours) }}h</b>
        </button>
      </div>
    </div>
    <div v-else class="mini-empty">近 7 天暂无已提交的项目工时</div>
  </section>
</template>

<style scoped>
.title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 14px;
  font-weight: 600;
  color: var(--pms-text, #1e293b);
}

.chart-card {
  display: flex;
  flex-direction: column;
}

.chart-body {
  display: grid;
  grid-template-columns: 140px minmax(0, 1fr);
  gap: 8px;
  align-items: center;
  flex: 1;
  margin-top: 4px;
}

.chart-wrap {
  position: relative;
  width: 140px;
}

.chart-center {
  position: absolute;
  top: 50%;
  left: 50%;
  display: flex;
  flex-direction: column;
  align-items: center;
  pointer-events: none;
  transform: translate(-50%, -50%);
}

.chart-center b {
  font-size: 18px;
  font-weight: 700;
  color: var(--pms-text, #0f172a);
}

.chart-center span {
  font-size: 10.5px;
  color: var(--pms-text-3, #94a3b8);
}

.chart-legend {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
}

.legend-row {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 6px;
  border: none;
  border-radius: 6px;
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.legend-row:hover { background: var(--pms-bg-soft, #f8fafc); }

.legend-dot {
  flex: none;
  width: 7px;
  height: 7px;
  border-radius: 2px;
}

.legend-label {
  overflow: hidden;
  min-width: 0;
  font-size: 12px;
  color: var(--pms-text-2, #475569);
  white-space: nowrap;
}

.legend-label.is-text {
  flex: 1;
  text-overflow: ellipsis;
}

.legend-val {
  margin-left: auto;
  font-size: 12px;
  font-weight: 600;
  color: var(--pms-text, #1e293b);
  font-variant-numeric: tabular-nums;
}

.legend-pct {
  width: 30px;
  text-align: right;
  font-size: 11px;
  color: var(--pms-text-3, #94a3b8);
}

.log-top-metrics {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 2px;
  font-size: 11.5px;
  color: var(--pms-text-3, #94a3b8);
}

.log-top-metrics b {
  color: var(--pms-text, #1e293b);
  font-size: 12.5px;
}

.log-top-metrics i {
  width: 1px;
  height: 10px;
  background: var(--pms-line-soft, #e2e8f0);
}

.sync-note {
  margin-left: auto;
  font-size: 11px;
  color: var(--pms-text-3, #94a3b8);
}

.mini-empty {
  padding: 22px 12px;
  text-align: center;
  font-size: 12.5px;
  color: var(--pms-text-3, #94a3b8);
}
</style>
