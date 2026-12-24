<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { RefreshCw } from 'lucide-vue-next'
import {
  listAuditModules,
  listLoginLogs,
  listOperateLogs
} from '@/api'

interface OperateLog {
  id: string
  module: string
  operation: string
  method: string
  url: string
  params: string
  result: string
  ip: string
  userId: string
  userName: string
  realName: string
  costMs: number
  traceId: string
  createTime: string
}

interface LoginLog {
  id: string
  username: string
  ip: string
  userAgent: string
  status: string
  message: string
  traceId: string
  createTime: string
}

type TagType = 'success' | 'warning' | 'info' | 'danger'

/** 窄屏精简分页控件，避免页码与每页条数挤在一行重叠。 */
const isNarrow = ref(false)
const syncWidth = () => {
  isNarrow.value = window.innerWidth <= 768
}

const MODULE_LABELS: Record<string, string> = {
  project: '项目',
  change: '变更',
  worklog: '工作日志',
  report: '统计看板',
  crm: '客户商机',
  org: '组织权限',
  system: '系统管理',
  auth: '认证登录',
  file: '文件'
}
const moduleLabel = (code: string) => MODULE_LABELS[code] || code || 'system'

const RESULT_META: Record<string, { label: string; type: TagType }> = {
  SUCCESS: { label: '成功', type: 'success' },
  DENIED: { label: '拒绝', type: 'danger' },
  FAIL: { label: '失败', type: 'warning' },
  ERROR: { label: '错误', type: 'danger' }
}
const resultMeta = (result: string) =>
  RESULT_META[result] || { label: result || '-', type: 'info' as TagType }

const LOGIN_META: Record<string, { label: string; type: TagType }> = {
  SUCCESS: { label: '成功', type: 'success' },
  FAIL: { label: '失败', type: 'danger' },
  LOGOUT: { label: '登出', type: 'info' }
}
const loginMeta = (status: string) =>
  LOGIN_META[status] || { label: status || '-', type: 'info' as TagType }

const timeText = (value: string) => (value ? value.replace('T', ' ').slice(0, 19) : '-')

/* ------------------------------ 操作审计 ------------------------------ */
const tab = ref('operate')
const modules = ref<string[]>([])
const operateRows = ref<OperateLog[]>([])
const operateTotal = ref(0)
const operateLoading = ref(false)
const operateLoaded = ref(false)
const operatePage = reactive({ pageNum: 1, pageSize: 10 })
const operateFilter = reactive({
  module: '',
  result: '',
  userId: undefined as number | undefined,
  keyword: '',
  dateRange: [] as string[] | null
})

const loadOperate = async () => {
  operateLoading.value = true
  try {
    const [dateFrom, dateTo] = operateFilter.dateRange || []
    const data = await listOperateLogs({
      pageNum: operatePage.pageNum,
      pageSize: operatePage.pageSize,
      module: operateFilter.module || undefined,
      result: operateFilter.result || undefined,
      user_id: operateFilter.userId || undefined,
      keyword: operateFilter.keyword.trim() || undefined,
      dateFrom,
      dateTo
    })
    operateRows.value = (data.list || []) as unknown as OperateLog[]
    operateTotal.value = data.total || 0
    operateLoaded.value = true
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    operateLoading.value = false
  }
}

const searchOperate = () => {
  operatePage.pageNum = 1
  loadOperate()
}

const resetOperate = () => {
  operateFilter.module = ''
  operateFilter.result = ''
  operateFilter.userId = undefined
  operateFilter.keyword = ''
  operateFilter.dateRange = []
  searchOperate()
}

/* ------------------------------ 登录日志 ------------------------------ */
const loginRows = ref<LoginLog[]>([])
const loginTotal = ref(0)
const loginLoading = ref(false)
const loginLoaded = ref(false)
const loginPage = reactive({ pageNum: 1, pageSize: 10 })
const loginFilter = reactive({
  username: '',
  status: '',
  dateRange: [] as string[] | null
})

const loadLogin = async () => {
  loginLoading.value = true
  try {
    const [dateFrom, dateTo] = loginFilter.dateRange || []
    const data = await listLoginLogs({
      pageNum: loginPage.pageNum,
      pageSize: loginPage.pageSize,
      username: loginFilter.username.trim() || undefined,
      status: loginFilter.status || undefined,
      dateFrom,
      dateTo
    })
    loginRows.value = (data.list || []) as unknown as LoginLog[]
    loginTotal.value = data.total || 0
    loginLoaded.value = true
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    loginLoading.value = false
  }
}

const searchLogin = () => {
  loginPage.pageNum = 1
  loadLogin()
}

const resetLogin = () => {
  loginFilter.username = ''
  loginFilter.status = ''
  loginFilter.dateRange = []
  searchLogin()
}

const onTabChange = (name: string | number) => {
  if (name === 'login' && !loginLoaded.value) loadLogin()
}

const refresh = () => (tab.value === 'login' ? loadLogin() : loadOperate())

/* ------------------------------ 详情抽屉 ------------------------------ */
const operateDetailVisible = ref(false)
const operateDetail = ref<OperateLog | null>(null)
const loginDetailVisible = ref(false)
const loginDetail = ref<LoginLog | null>(null)

const openOperate = (raw: unknown) => {
  operateDetail.value = raw as OperateLog
  operateDetailVisible.value = true
}

const openLogin = (raw: unknown) => {
  loginDetail.value = raw as LoginLog
  loginDetailVisible.value = true
}

const userLabel = (raw: unknown) => {
  const row = raw as OperateLog
  if (!row.userId || row.userId === '0') return '匿名 / 系统'
  return row.realName || row.userName || `用户 ${row.userId}`
}

/** 入参统一脱敏后存库，这里尽量格式化为可读 JSON。 */
const prettyParams = computed(() => {
  const raw = operateDetail.value?.params || ''
  if (!raw) return '（无入参）'
  try {
    return JSON.stringify(JSON.parse(raw), null, 2)
  } catch {
    return raw
  }
})

const loadModules = async () => {
  try {
    modules.value = (await listAuditModules()) || []
  } catch {
    /* 模块下拉加载失败不影响查询 */
  }
}

onMounted(() => {
  syncWidth()
  window.addEventListener('resize', syncWidth)
  loadOperate()
  loadModules()
})

onUnmounted(() => window.removeEventListener('resize', syncWidth))
</script>

<template>
  <div class="pms-page">
    <el-tabs v-model="tab" @tab-change="onTabChange">
      <el-tab-pane label="操作审计" name="operate">
        <div class="pms-card list-card">
          <div class="table-head">
            <span>共 {{ operateTotal }} 条记录</span>
            <div class="table-actions">
              <el-button circle size="small" :icon="RefreshCw" title="刷新" @click="refresh" />
            </div>
          </div>
          <div class="filter-grid">
            <el-select
              v-model="operateFilter.module"
              class="f-module"
              placeholder="全部模块"
              clearable
              filterable
              allow-create
            >
              <el-option
                v-for="item in modules"
                :key="item"
                :label="`${moduleLabel(item)}（${item}）`"
                :value="item"
              />
            </el-select>
            <el-select
              v-model="operateFilter.result"
              class="f-result"
              placeholder="全部结果"
              clearable
            >
              <el-option label="成功" value="SUCCESS" />
              <el-option label="拒绝" value="DENIED" />
              <el-option label="失败" value="FAIL" />
              <el-option label="错误" value="ERROR" />
            </el-select>
            <el-input-number
              v-model="operateFilter.userId"
              class="f-user"
              :min="1"
              :controls="false"
              placeholder="操作人 ID"
            />
            <el-input
              v-model="operateFilter.keyword"
              class="f-keyword"
              placeholder="关键字：操作 / URL / 参数 / traceId"
              clearable
              @keyup.enter="searchOperate"
            />
            <el-date-picker
              v-model="operateFilter.dateRange"
              class="f-date"
              type="daterange"
              unlink-panels
              range-separator="至"
              start-placeholder="开始日期"
              end-placeholder="结束日期"
              value-format="YYYY-MM-DD"
            />
            <div class="filter-actions">
              <el-button type="primary" :loading="operateLoading" @click="searchOperate">
                查询
              </el-button>
              <el-button @click="resetOperate">重置</el-button>
            </div>
          </div>
          <el-table v-loading="operateLoading" :data="operateRows" size="small">
            <el-table-column label="时间" width="170">
              <template #default="{ row }">{{ timeText(row.createTime) }}</template>
            </el-table-column>
            <el-table-column label="模块" width="110">
              <template #default="{ row }">
                <el-tag size="small" effect="plain">{{ moduleLabel(row.module) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" min-width="240">
              <template #default="{ row }">
                <el-button link type="primary" class="op-link" @click="openOperate(row)">
                  {{ row.operation }}
                </el-button>
              </template>
            </el-table-column>
            <el-table-column label="结果" width="90">
              <template #default="{ row }">
                <el-tag size="small" :type="resultMeta(row.result).type">
                  {{ resultMeta(row.result).label }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作人" width="140">
              <template #default="{ row }">
                <span class="user-cell">{{ userLabel(row) }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="ip" label="IP" width="130" class-name="pms-mobile-hide" />
            <el-table-column label="耗时" width="90" class-name="pms-mobile-hide">
              <template #default="{ row }">{{ row.costMs }} ms</template>
            </el-table-column>
            <el-table-column label="详情" width="72">
              <template #default="{ row }">
                <el-button link type="primary" @click="openOperate(row)">查看</el-button>
              </template>
            </el-table-column>
            <template #empty>
              <el-empty description="没有匹配的操作审计" :image-size="72" />
            </template>
          </el-table>
          <el-pagination
            v-model:current-page="operatePage.pageNum"
            v-model:page-size="operatePage.pageSize"
            :total="operateTotal"
            :page-sizes="[10, 20, 50]"
            :layout="isNarrow ? 'prev, pager, next' : 'total, sizes, prev, pager, next'"
            class="pager"
            @current-change="loadOperate"
            @size-change="searchOperate"
          />
        </div>
      </el-tab-pane>

      <el-tab-pane label="登录日志" name="login">
        <div class="pms-card list-card">
          <div class="table-head">
            <span>共 {{ loginTotal }} 条记录</span>
            <div class="table-actions">
              <el-button circle size="small" :icon="RefreshCw" title="刷新" @click="refresh" />
            </div>
          </div>
          <div class="filter-grid">
            <el-input
              v-model="loginFilter.username"
              class="f-username"
              placeholder="账号（支持模糊）"
              clearable
              @keyup.enter="searchLogin"
            />
            <el-select
              v-model="loginFilter.status"
              class="f-result"
              placeholder="全部状态"
              clearable
            >
              <el-option label="成功" value="SUCCESS" />
              <el-option label="失败" value="FAIL" />
              <el-option label="登出" value="LOGOUT" />
            </el-select>
            <el-date-picker
              v-model="loginFilter.dateRange"
              class="f-date"
              type="daterange"
              unlink-panels
              range-separator="至"
              start-placeholder="开始日期"
              end-placeholder="结束日期"
              value-format="YYYY-MM-DD"
            />
            <div class="filter-actions">
              <el-button type="primary" :loading="loginLoading" @click="searchLogin">
                查询
              </el-button>
              <el-button @click="resetLogin">重置</el-button>
            </div>
          </div>
          <el-table v-loading="loginLoading" :data="loginRows" size="small">
            <el-table-column label="时间" width="170">
              <template #default="{ row }">{{ timeText(row.createTime) }}</template>
            </el-table-column>
            <el-table-column prop="username" label="账号" width="150" />
            <el-table-column label="状态" width="90">
              <template #default="{ row }">
                <el-tag size="small" :type="loginMeta(row.status).type">
                  {{ loginMeta(row.status).label }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="ip" label="IP" width="140" />
            <el-table-column prop="message" label="说明" min-width="180" show-overflow-tooltip />
            <el-table-column label="详情" width="72">
              <template #default="{ row }">
                <el-button link type="primary" @click="openLogin(row)">查看</el-button>
              </template>
            </el-table-column>
            <template #empty>
              <el-empty description="没有匹配的登录日志" :image-size="72" />
            </template>
          </el-table>
          <el-pagination
            v-model:current-page="loginPage.pageNum"
            v-model:page-size="loginPage.pageSize"
            :total="loginTotal"
            :page-sizes="[10, 20, 50]"
            :layout="isNarrow ? 'prev, pager, next' : 'total, sizes, prev, pager, next'"
            class="pager"
            @current-change="loadLogin"
            @size-change="searchLogin"
          />
        </div>
      </el-tab-pane>
    </el-tabs>

    <el-drawer v-model="operateDetailVisible" title="操作详情" size="min(560px, 92vw)" class="pms-drawer-flush">
      <div v-if="operateDetail" class="detail">
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="时间">
            {{ timeText(operateDetail.createTime) }}
          </el-descriptions-item>
          <el-descriptions-item label="模块">
            {{ moduleLabel(operateDetail.module) }}
          </el-descriptions-item>
          <el-descriptions-item label="操作">{{ operateDetail.operation }}</el-descriptions-item>
          <el-descriptions-item label="方法">
            <el-tag size="small" effect="plain">{{ operateDetail.method || '-' }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="结果">
            <el-tag size="small" :type="resultMeta(operateDetail.result).type">
              {{ resultMeta(operateDetail.result).label }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="操作人">{{ userLabel(operateDetail) }}</el-descriptions-item>
          <el-descriptions-item label="IP">{{ operateDetail.ip || '-' }}</el-descriptions-item>
          <el-descriptions-item label="耗时">{{ operateDetail.costMs }} ms</el-descriptions-item>
          <el-descriptions-item label="URL">
            <span class="mono">{{ operateDetail.url || '-' }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="traceId">
            <span class="mono">{{ operateDetail.traceId || '-' }}</span>
          </el-descriptions-item>
        </el-descriptions>
        <div class="params-block">
          <div class="params-title">请求入参（敏感字段已脱敏）</div>
          <pre class="params-pre">{{ prettyParams }}</pre>
        </div>
      </div>
    </el-drawer>

    <el-drawer v-model="loginDetailVisible" title="登录详情" size="min(520px, 92vw)" class="pms-drawer-flush">
      <div v-if="loginDetail" class="detail">
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="时间">
            {{ timeText(loginDetail.createTime) }}
          </el-descriptions-item>
          <el-descriptions-item label="账号">{{ loginDetail.username || '-' }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag size="small" :type="loginMeta(loginDetail.status).type">
              {{ loginMeta(loginDetail.status).label }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="IP">{{ loginDetail.ip || '-' }}</el-descriptions-item>
          <el-descriptions-item label="说明">{{ loginDetail.message || '-' }}</el-descriptions-item>
          <el-descriptions-item label="traceId">
            <span class="mono">{{ loginDetail.traceId || '-' }}</span>
          </el-descriptions-item>
        </el-descriptions>
        <div class="params-block">
          <div class="params-title">User-Agent</div>
          <pre class="params-pre">{{ loginDetail.userAgent || '（未记录）' }}</pre>
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<style scoped>
/* 列表右上角的操作（刷新），与「共 N 条记录」同一行 */
.table-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

/* 筛选区用弹性换行布局：控件保持自身宽度，空间不足时整体换行，避免互相挤压重叠 */
.filter-grid {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
}

/* Element Plus 组件根节点不带 scoped 属性，尺寸规则需用 :deep 命中 */
.filter-grid :deep(.f-module) {
  flex: 0 0 176px;
}

.filter-grid :deep(.f-result) {
  flex: 0 0 132px;
}

.filter-grid :deep(.f-user) {
  flex: 0 0 128px;
}

.filter-grid :deep(.f-username) {
  flex: 0 0 190px;
}

.filter-grid :deep(.f-keyword) {
  flex: 1 1 240px;
  min-width: 200px;
}

.filter-grid :deep(.f-date) {
  flex: 0 0 270px;
}

.filter-grid :deep(.el-date-editor),
.filter-grid :deep(.el-input-number),
.filter-grid :deep(.el-select),
.filter-grid :deep(.el-input) {
  width: 100%;
}

.filter-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
  white-space: nowrap;
}

.table-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
  font-size: 12.5px;
  color: var(--pms-text-3);
}

.op-link {
  display: inline-block;
  max-width: 100%;
  overflow: hidden;
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: bottom;
}

.user-cell {
  display: inline-block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pager {
  flex-wrap: wrap;
  row-gap: 8px;
  margin-top: 14px;
  justify-content: flex-end;
}

/* ---------------- 详情抽屉 ---------------- */
.detail {
  padding: 16px 20px 24px;
}

.detail :deep(.el-descriptions__label) {
  width: 96px;
  color: var(--pms-text-3);
  white-space: nowrap;
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Consolas, 'Liberation Mono', monospace;
  font-size: 12px;
  word-break: break-all;
}

.params-block {
  margin-top: 16px;
}

.params-title {
  margin-bottom: 8px;
  font-size: 12.5px;
  color: var(--pms-text-3);
}

.params-pre {
  max-height: 340px;
  margin: 0;
  padding: 12px 14px;
  overflow: auto;
  border: 1px solid var(--pms-line);
  border-radius: var(--pms-radius-sm);
  background: #fafbfe;
  color: var(--pms-text-2);
  font-family: ui-monospace, SFMono-Regular, Consolas, 'Liberation Mono', monospace;
  font-size: 12px;
  line-height: 1.65;
  white-space: pre-wrap;
  word-break: break-all;
}

@media (max-width: 768px) {
  .filter-grid :deep(.f-module),
  .filter-grid :deep(.f-result),
  .filter-grid :deep(.f-user),
  .filter-grid :deep(.f-username),
  .filter-grid :deep(.f-keyword),
  .filter-grid :deep(.f-date) {
    flex: 1 1 100%;
    min-width: 0;
  }

  .filter-actions {
    width: 100%;
    margin-left: 0;
    justify-content: flex-end;
  }

  .pager {
    justify-content: center;
  }

  .pager :deep(.el-pagination__sizes) {
    margin-left: 0;
  }

  .detail {
    padding: 12px 14px 20px;
  }
}
</style>
