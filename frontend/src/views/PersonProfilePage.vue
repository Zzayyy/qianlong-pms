<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft, RefreshCw, UserRound } from 'lucide-vue-next'
import PersonProfilePanel from '@/components/PersonProfilePanel.vue'
import { setPageTitle } from '@/utils/pageTitle'

const route = useRoute()
const router = useRouter()

const userId = computed(() => String(route.params.userId || ''))
const refreshKey = ref(0)

const isoDate = (value: Date) =>
  `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, '0')}-${String(
    value.getDate()
  ).padStart(2, '0')}`

const rangeOfDays = (span: number) => {
  const end = new Date()
  const start = new Date(end)
  start.setDate(end.getDate() - Math.max(span, 1) + 1)
  return { from: isoDate(start), to: isoDate(end) }
}

const spanDays = (from: string, to: string) => {
  const start = Date.parse(from)
  const end = Date.parse(to)
  if (!Number.isFinite(start) || !Number.isFinite(end) || end < start) return 0
  return Math.round((end - start) / 86_400_000) + 1
}

const fallback = rangeOfDays(30)
const asDateText = (value: unknown) => {
  const text = String(value || '')
  return Number.isFinite(Date.parse(text)) ? text : ''
}
const initialFrom = asDateText(route.query.dateFrom) || fallback.from
const initialTo = asDateText(route.query.dateTo) || fallback.to
const initialSpan = spanDays(initialFrom, initialTo)
const days = ref([30, 90, 180, 365].includes(initialSpan) ? initialSpan : 30)

const dateFrom = ref(initialFrom)
const dateTo = ref(initialTo)

const onDaysChange = () => {
  const span = rangeOfDays(days.value)
  dateFrom.value = span.from
  dateTo.value = span.to
  void router.replace({
    query: { ...route.query, dateFrom: span.from, dateTo: span.to }
  })
}

const refresh = () => {
  refreshKey.value += 1
}

const onLoaded = (name: string) => {
  setPageTitle(route.path, `${name} · 工作画像`)
}

const goBack = () => {
  if (window.history.length > 1) router.back()
  else router.push('/person-board')
}
</script>

<template>
  <div class="pms-page">
    <div class="pms-card page-head">
      <div class="head-main">
        <el-button class="back-btn" text @click="goBack">
          <ArrowLeft :size="15" :stroke-width="1.9" />
          返回
        </el-button>
        <span class="head-divider"></span>
        <span class="head-icon">
          <UserRound :size="20" :stroke-width="1.8" />
        </span>
        <div class="head-copy">
          <h2>工作画像</h2>
          <p>成员工作画像 · {{ dateFrom }} ~ {{ dateTo }}</p>
        </div>
      </div>
      <div class="head-ops">
        <el-select v-model="days" class="days-select" @change="onDaysChange">
          <el-option :value="30" label="近 30 天" />
          <el-option :value="90" label="近 90 天" />
          <el-option :value="180" label="近 180 天" />
          <el-option :value="365" label="近一年" />
        </el-select>
        <el-button circle :icon="RefreshCw" title="刷新" @click="refresh" />
      </div>
    </div>

    <div class="pms-card">
      <PersonProfilePanel
        :user-id="userId"
        :date-from="dateFrom"
        :date-to="dateTo"
        :refresh-token="refreshKey"
        @loaded="onLoaded"
      />
    </div>
  </div>
</template>

<style scoped>
.page-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 16px;
  padding: 16px 20px;
  border-color: #e3ebf8;
  background: linear-gradient(120deg, #f7faff 0%, #ffffff 58%);
}

.head-main {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.back-btn.el-button {
  flex: none;
  gap: 4px;
  height: 30px;
  padding: 0 10px;
  border: 1px solid #dfe9fb;
  border-radius: 8px;
  background: #f4f8ff;
  color: var(--pms-primary-deep);
  font-size: 12.5px;
  white-space: nowrap;
}

.back-btn.el-button:hover {
  border-color: #c9dbfb;
  background: #eaf2ff;
  color: var(--pms-primary-deep);
}

.head-divider {
  flex: none;
  width: 1px;
  height: 24px;
  background: var(--pms-line);
}

.head-icon {
  flex: none;
  width: 40px;
  height: 40px;
  display: grid;
  place-items: center;
  border: 1px solid #dfeaff;
  border-radius: 12px;
  color: var(--pms-primary);
  background: linear-gradient(135deg, #eaf2ff, #f9fbff);
}

.head-copy {
  min-width: 0;
}

.head-copy h2 {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  line-height: 1.3;
  color: var(--pms-text);
}

.head-copy p {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--pms-text-3);
}

.head-ops {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.days-select {
  width: 118px;
}

@media (max-width: 900px) {
  .page-head {
    align-items: flex-start;
  }

  .head-ops {
    width: 100%;
    margin-left: 0;
  }

  .days-select {
    flex: 1;
    width: auto;
  }
}

@media (max-width: 600px) {
  .head-divider {
    display: none;
  }

  .head-icon {
    width: 34px;
    height: 34px;
    border-radius: 10px;
  }

  .back-btn.el-button {
    padding: 0 8px;
  }
}
</style>
