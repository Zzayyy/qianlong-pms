<script lang="ts">
import type { WorkbenchActivity } from '@/api'

/** 会话内缓存全公司动态（按用户 ID 隔离）：切换工作台回来先秒显、后台静默刷新。 */
const feedSessionCache = new Map<
  string,
  { company: WorkbenchActivity[]; loadedAt: number }
>()
</script>

<script setup lang="ts">
/** 最新动态：与原版工作台「最新动态」完全一致的卡片、样式与「与我相关 / 全公司」逻辑。 */
import { computed, onActivated, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowRight, Zap } from 'lucide-vue-next'
import { workbenchActivities } from '@/api'
import { useUserStore } from '@/stores/user'
import { issueNoText } from '@/utils/issue'

defineOptions({ name: 'ExecFeedCard' })

const router = useRouter()
const now = ref(new Date())
const pad2 = (n: number) => String(n).padStart(2, '0')
const localIso = (d: Date) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`
const shortTime = (value: string) => {
  if (!value) return ''
  const current = now.value
  const [day, clock = ''] = value.split(' ')
  const yesterday = new Date(current)
  yesterday.setDate(current.getDate() - 1)
  if (day === localIso(current)) return `今天 ${clock.slice(0, 5)}`
  if (day === localIso(yesterday)) return `昨天 ${clock.slice(0, 5)}`
  const [, month, date] = day.split('-')
  return `${month}-${date} ${clock.slice(0, 5)}`
}

const store = useUserStore()
const cachedCompany = feedSessionCache.get(store.profile?.id || '')
const activityScope = ref<'mine' | 'company'>('company')
const mineActivities = ref<WorkbenchActivity[]>([])
const companyActivities = ref<WorkbenchActivity[]>(
  cachedCompany ? [...cachedCompany.company] : []
)
const mineLoaded = ref(false)
const companyLoaded = ref(Boolean(cachedCompany))
const mineLoading = ref(false)
const companyLoading = ref(false)
const feedLoading = computed(() =>
  activityScope.value === 'company' ? companyLoading.value : mineLoading.value
)
const activities = computed(() =>
  (activityScope.value === 'company' ? companyActivities.value : mineActivities.value).slice(0, 8)
)
let mineLoadedAt = 0
let companyLoadedAt = cachedCompany?.loadedAt ?? 0

// 首屏只拉默认的「全公司」；「与我相关」切到标签时再懒加载, 不占首屏聚合查询
const loadMineActivities = async (silent = false) => {
  if (mineLoading.value) return
  if (!silent) mineLoading.value = true
  try {
    mineActivities.value =
      (await workbenchActivities('mine', undefined, silent ? { silent: true } : undefined)) || []
    mineLoadedAt = Date.now()
  } catch {
    if (!silent) mineActivities.value = []
  } finally {
    mineLoaded.value = true
    if (!silent) mineLoading.value = false
  }
}

const loadCompanyActivities = async (silent = false) => {
  if (companyLoading.value) return
  if (!silent) companyLoading.value = true
  try {
    companyActivities.value =
      (await workbenchActivities('company', undefined, silent ? { silent: true } : undefined)) || []
    companyLoadedAt = Date.now()
    feedSessionCache.clear()
    feedSessionCache.set(store.profile?.id || '', {
      company: companyActivities.value,
      loadedAt: companyLoadedAt,
    })
  } catch {
    if (!silent) companyActivities.value = []
  } finally {
    companyLoaded.value = true
    if (!silent) companyLoading.value = false
  }
}

const FEED_MORE_LIMIT = 30
const feedMoreVisible = ref(false)
const feedMoreLoading = ref(false)
const feedMoreActivities = ref<WorkbenchActivity[]>([])
let feedMoreSeq = 0

const loadFeedMore = async (scope: 'mine' | 'company' = activityScope.value) => {
  const seq = ++feedMoreSeq
  feedMoreLoading.value = true
  try {
    const rows = (await workbenchActivities(scope, FEED_MORE_LIMIT)) || []
    if (seq !== feedMoreSeq) return
    feedMoreActivities.value = rows
  } catch {
    if (seq === feedMoreSeq) feedMoreActivities.value = []
  } finally {
    if (seq === feedMoreSeq) feedMoreLoading.value = false
  }
}
const switchActivityScope = (scope: 'mine' | 'company') => {
  if (scope === activityScope.value) return
  activityScope.value = scope
  now.value = new Date()
  if (scope === 'company' && !companyLoaded.value) void loadCompanyActivities()
  if (scope === 'mine' && !mineLoaded.value) void loadMineActivities()
  if (feedMoreVisible.value) void loadFeedMore(scope)
}
const openFeedMore = () => {
  feedMoreVisible.value = true
  void loadFeedMore(activityScope.value)
}
const activityPath = (activity: { issueType: string; issueId: string }) =>
  `${activity.issueType === 'PROD' ? '/prod-issues' : '/bugs'}/${activity.issueId}`
const go = (target: string) => void router.push(target)
const goFromFeedMore = (activity: WorkbenchActivity) => {
  feedMoreVisible.value = false
  go(activityPath(activity))
}

onMounted(() => {
  // 有缓存则直接展示旧数据，后台静默刷新最新动态，不转圈
  void loadCompanyActivities(Boolean(cachedCompany))
})
onActivated(() => {
  now.value = new Date()
  if (companyLoaded.value && Date.now() - companyLoadedAt >= 60_000) {
    void loadCompanyActivities(true)
  }
  if (mineLoaded.value && Date.now() - mineLoadedAt >= 60_000) {
    void loadMineActivities(true)
  }
})

const reload = () => {
  void loadCompanyActivities(true)
  if (mineLoaded.value) void loadMineActivities(true)
}
defineExpose({ reload })
</script>

<template>
  <section class="pms-card">
    <div class="pms-card-head">
      <span class="title">
        <Zap :size="15" :stroke-width="1.9" />
        最新动态
      </span>
      <div class="feed-scope">
        <button
          type="button"
          :class="{ 'is-active': activityScope === 'mine' }"
          @click="switchActivityScope('mine')"
        >
          与我相关
        </button>
        <button
          type="button"
          :class="{ 'is-active': activityScope === 'company' }"
          @click="switchActivityScope('company')"
        >
          全公司
        </button>
      </div>
    </div>

    <div v-loading="feedLoading" class="feed-box">
      <div v-if="activities.length" class="feed">
        <button
          v-for="activity in activities"
          :key="activity.id"
          type="button"
          class="feed-item"
          @click="go(activityPath(activity))"
        >
          <span class="feed-dot" :class="`is-${activity.tone}`"></span>
          <span class="feed-copy">
            <span class="feed-line">
              <b>{{ activity.operatorName }}</b>
              {{ activity.action }}
              <i :class="activity.issueType === 'PROD' ? 'is-prod' : 'is-bug'">
                {{ activity.typeLabel }}
              </i>
              <em>{{ issueNoText(activity.issueNo) }}</em>
            </span>
            <span class="feed-title">{{ activity.title }}</span>
          </span>
          <span class="feed-time">{{ shortTime(activity.time) }}</span>
        </button>
      </div>
      <p v-else-if="!feedLoading" class="card-empty">暂无动态。</p>
      <button
        v-if="activities.length >= 8 && !feedLoading"
        type="button"
        class="feed-more-btn"
        @click="openFeedMore"
      >
        查看更多
        <ArrowRight :size="12" :stroke-width="2" />
      </button>
    </div>

    <el-drawer v-model="feedMoreVisible" title="最新动态" size="min(520px, 94vw)" class="pms-drawer-flush">
      <div class="feed-more">
        <div class="feed-more-bar">
          <div class="feed-scope">
            <button
              type="button"
              :class="{ 'is-active': activityScope === 'mine' }"
              @click="switchActivityScope('mine')"
            >
              与我相关
            </button>
            <button
              type="button"
              :class="{ 'is-active': activityScope === 'company' }"
              @click="switchActivityScope('company')"
            >
              全公司
            </button>
          </div>
        </div>
        <div v-loading="feedMoreLoading" class="feed-box">
          <div v-if="feedMoreActivities.length" class="feed">
            <button
              v-for="activity in feedMoreActivities"
              :key="activity.id"
              type="button"
              class="feed-item"
              @click="goFromFeedMore(activity)"
            >
              <span class="feed-dot" :class="`is-${activity.tone}`"></span>
              <span class="feed-copy">
                <span class="feed-line">
                  <b>{{ activity.operatorName }}</b>
                  {{ activity.action }}
                  <i :class="activity.issueType === 'PROD' ? 'is-prod' : 'is-bug'">
                    {{ activity.typeLabel }}
                  </i>
                  <em>{{ issueNoText(activity.issueNo) }}</em>
                </span>
                <span class="feed-title">{{ activity.title }}</span>
              </span>
              <span class="feed-time">{{ shortTime(activity.time) }}</span>
            </button>
          </div>
          <p v-else-if="!feedMoreLoading" class="card-empty">暂无动态。</p>
        </div>
      </div>
    </el-drawer>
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

.feed-scope {
  display: inline-flex;
  gap: 2px;
  margin-left: auto;
  padding: 2px;
  border-radius: 7px;
  background: #f2f5fb;
}

.feed-scope button {
  padding: 3px 8px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--pms-text-3);
  font-family: inherit;
  font-size: 11.5px;
  line-height: 1.4;
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.feed-scope button.is-active {
  background: var(--pms-surface);
  color: var(--pms-text);
  box-shadow: 0 1px 2px rgba(29, 43, 69, 0.1);
}

.feed-box { min-height: 64px; }

.feed {
  display: grid;
  gap: 1px;
}

.feed-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  width: 100%;
  min-width: 0;
  padding: 7px 6px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.feed-item:hover { background: #f4f8ff; }

.feed-dot {
  flex: none;
  width: 6px;
  height: 6px;
  margin-top: 6px;
  border-radius: 50%;
  background: var(--pms-text-3);
}

.feed-dot.is-primary { background: var(--pms-primary); }
.feed-dot.is-success { background: var(--pms-teal); }
.feed-dot.is-warning { background: var(--pms-orange); }
.feed-dot.is-danger { background: var(--pms-red); }
.feed-dot.is-purple { background: var(--pms-purple); }

.feed-copy {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.feed-line {
  overflow: hidden;
  font-size: 12px;
  color: var(--pms-text-2);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.feed-line b {
  font-weight: 600;
  color: var(--pms-text);
}

.feed-line i {
  margin: 0 3px;
  padding: 1px 5px;
  border-radius: 4px;
  font-size: 10.5px;
  font-style: normal;
}

.feed-line i.is-bug {
  background: var(--pms-danger-weak);
  color: var(--pms-danger);
}

.feed-line i.is-prod {
  background: var(--pms-warn-weak);
  color: var(--pms-warn);
}

.feed-line em {
  color: var(--pms-text-3);
  font-size: 11px;
  font-style: normal;
  font-variant-numeric: tabular-nums;
}

.feed-title {
  overflow: hidden;
  font-size: 11px;
  color: var(--pms-primary);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.feed-time {
  flex: none;
  padding-top: 2px;
  font-size: 10.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.feed-more-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  width: 100%;
  margin-top: 4px;
  padding: 7px 4px 2px;
  border: 0;
  border-top: 1px solid var(--pms-line-soft);
  background: transparent;
  color: var(--pms-text-2);
  font-family: inherit;
  font-size: 12px;
  cursor: pointer;
  transition: color 0.15s ease;
}

.feed-more-btn:hover { color: var(--pms-primary-deep); }

.feed-more { padding: 4px 20px 20px; }

.feed-more-bar {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 12px;
}

.feed-more-bar .feed-scope { margin-left: 0; }
.feed-more .feed-item { padding: 9px 6px; }

.feed-more .feed-title {
  white-space: normal;
  line-height: 1.5;
}

.card-empty {
  margin: 4px 0 2px;
  padding: 10px 0;
  font-size: 12.5px;
  color: var(--pms-text-3);
}
</style>
