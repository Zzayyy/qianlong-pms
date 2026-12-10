<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Inbox, Mail, RefreshCw, Search } from 'lucide-vue-next'
import { myMailDetail, myMails, type MyMailDetail, type MyMailItem } from '@/api'
import { useUserStore } from '@/stores/user'

defineOptions({ name: 'MyMailsPage' })

const router = useRouter()
const store = useUserStore()
const email = computed(() => String(store.profile?.email || '').trim())

const loading = ref(false)
const rows = ref<MyMailItem[]>([])
const total = ref(0)
const keyword = ref('')
const page = reactive({ pageNum: 1, pageSize: 15 })

const detailVisible = ref(false)
const detailLoading = ref(false)
const detail = ref<MyMailDetail | null>(null)

const load = async () => {
  if (!email.value) {
    rows.value = []
    total.value = 0
    return
  }
  loading.value = true
  try {
    const data = await myMails({
      pageNum: page.pageNum,
      pageSize: page.pageSize,
      keyword: keyword.value.trim() || undefined
    })
    rows.value = data.list || []
    total.value = Number(data.total || 0)
  } finally {
    loading.value = false
  }
}

const search = () => {
  page.pageNum = 1
  void load()
}

const changePage = (value: number) => {
  page.pageNum = value
  void load()
}

const openDetail = async (row: MyMailItem) => {
  detailVisible.value = true
  detailLoading.value = true
  detail.value = null
  try {
    detail.value = await myMailDetail(String(row.id))
  } finally {
    detailLoading.value = false
  }
}

type MailLinkTarget = { route: string } | { external: string } | null

/** 邮件链接可能是站内路径、hash 地址或完整 URL，统一解析成路由或外部链接。 */
const resolveMailLink = (href: string): MailLinkTarget => {
  const value = href.trim()
  if (!value || value === '#' || value.startsWith('javascript:')) return null
  let url: URL
  try {
    url = new URL(value, window.location.href)
  } catch {
    return null
  }
  if (!['http:', 'https:'].includes(url.protocol)) return null
  if (url.origin !== window.location.origin) return { external: url.toString() }
  if (url.hash.startsWith('#/')) return { route: url.hash.slice(1) || '/' }
  const route = `${url.pathname}${url.search}`
  return route ? { route } : null
}

/** iframe 内直接跳转会把整套 PMS 嵌进邮件正文，这里改走系统内部标签页。 */
const onMailFrameLoad = (event: Event) => {
  const frame = event.currentTarget as HTMLIFrameElement
  const doc = frame.contentDocument as (Document & { __pmsLinkBound?: boolean }) | null
  if (!doc || doc.__pmsLinkBound) return
  doc.__pmsLinkBound = true

  // 兼容已发送的旧邮件：把泛化的“前往系统处理”改成具体的详情入口文案
  const targetPath = detail.value?.targetPath || ''
  const legacyLabel = targetPath.startsWith('/prod-issues/')
    ? '查看生产问题详情'
    : targetPath.startsWith('/bugs/')
      ? '查看Bug详情'
      : targetPath.startsWith('/projects/')
        ? '查看项目详情'
        : ''
  if (legacyLabel) {
    doc.querySelectorAll('a').forEach((link) => {
      const text = (link.textContent || '').trim()
      if (text === '前往系统处理' || text === '前往处理') link.textContent = legacyLabel
    })
  }

  doc.addEventListener('click', (event) => {
    const anchor = (event.target as HTMLElement | null)?.closest('a')
    if (!anchor) return
    event.preventDefault()
    const target = resolveMailLink(anchor.getAttribute('href') || '')
    if (!target) return
    if ('external' in target) {
      window.open(target.external, '_blank', 'noopener,noreferrer')
      return
    }
    detailVisible.value = false
    void router.push(detail.value?.targetPath || target.route)
  })
}

onMounted(load)
</script>

<template>
  <div class="pms-page my-mail-page">
    <section class="pms-card">
      <div class="mail-head">
        <div class="head-main">
          <span class="head-icon"><Mail :size="18" :stroke-width="1.9" /></span>
          <div>
            <h2>我的邮件</h2>
            <p>系统发送给你的通知邮件，按发送时间倒序展示，仅本人可见</p>
          </div>
        </div>
        <span v-if="email" class="mail-account">{{ email }}</span>
      </div>

      <div class="mail-toolbar">
        <el-input
          v-model="keyword"
          class="mail-search"
          placeholder="搜索邮件主题"
          clearable
          @keyup.enter="search"
          @clear="search"
        >
          <template #prefix>
            <Search :size="14" :stroke-width="1.9" />
          </template>
        </el-input>
        <el-button type="primary" :icon="Search" @click="search">查询</el-button>
        <el-button circle :icon="RefreshCw" :loading="loading" title="刷新" @click="load" />
        <span class="mail-total">共 {{ total }} 封</span>
      </div>

      <el-alert
        v-if="!email"
        type="warning"
        :closable="false"
        show-icon
        title="当前账号未维护邮箱，无法接收和查看系统邮件"
        description="请联系管理员在人员管理中补充邮箱。"
      />

      <template v-else>
        <div v-loading="loading" class="mail-list">
          <div class="mail-list-head">
            <span>发件人</span>
            <span>主题</span>
            <span>发送时间</span>
          </div>
          <button
            v-for="row in rows"
            :key="String(row.id)"
            type="button"
            class="mail-row"
            @click="openDetail(row)"
          >
            <span class="mail-sender">{{ row.fromName || 'PMS 项目管理' }}</span>
            <span class="mail-subject">
              <b>{{ row.subject }}</b>
              <em>{{ row.eventName }}</em>
            </span>
            <span class="mail-time">{{ row.sentAt || '—' }}</span>
          </button>
          <div v-if="!loading && !rows.length" class="mail-empty">
            <Inbox :size="30" :stroke-width="1.5" />
            <p>{{ keyword ? '没有匹配的邮件' : '暂时没有收到系统邮件' }}</p>
          </div>
        </div>

        <div v-if="total > page.pageSize" class="mail-pager">
          <el-pagination
            background
            layout="prev, pager, next"
            :current-page="page.pageNum"
            :page-size="page.pageSize"
            :total="total"
            @current-change="changePage"
          />
        </div>
      </template>
    </section>

    <el-dialog v-model="detailVisible" title="邮件详情" width="min(860px, 96vw)" align-center>
      <div v-loading="detailLoading" class="mail-detail">
        <template v-if="detail">
          <h3>{{ detail.subject }}</h3>
          <div class="mail-meta">
            <span>发件人</span>
            <b>{{ detail.fromName || 'PMS 项目管理' }}</b>
            <span>收件人</span>
            <b>{{ detail.recipient }}</b>
            <span>发送时间</span>
            <b>{{ detail.sentAt || '—' }}</b>
            <span>邮件类型</span>
            <b>{{ detail.eventName }}</b>
          </div>
          <iframe
            class="mail-frame"
            :srcdoc="detail.body"
            title="邮件正文"
            @load="onMailFrameLoad"
          />
        </template>
      </div>
      <template #footer>
        <el-button @click="detailVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.mail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 14px;
  padding-bottom: 14px;
  border-bottom: 1px dashed var(--pms-line-soft);
}

.head-main {
  display: flex;
  align-items: center;
  gap: 10px;
}

.head-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  border-radius: 9px;
  background: var(--pms-primary-weak);
  color: var(--pms-primary);
}

.head-main h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
  color: var(--pms-text);
}

.head-main p {
  margin: 3px 0 0;
  font-size: 12.5px;
  color: var(--pms-text-3);
}

.mail-account {
  padding: 4px 9px;
  border-radius: 999px;
  background: var(--pms-bg-soft);
  font-size: 12px;
  color: var(--pms-text-3);
}

.mail-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}

.mail-search {
  width: min(360px, 100%);
}

.mail-total {
  margin-left: auto;
  font-size: 12px;
  color: var(--pms-text-3);
}

.mail-list {
  min-height: 180px;
  border: 1px solid var(--pms-line-soft);
  border-radius: 10px;
  overflow: hidden;
}

.mail-list-head,
.mail-row {
  display: grid;
  grid-template-columns: 150px minmax(0, 1fr) 150px;
  align-items: center;
  gap: 16px;
  padding: 10px 14px;
}

.mail-list-head {
  border-bottom: 1px solid var(--pms-line-soft);
  background: var(--pms-bg-soft);
  font-size: 11.5px;
  font-weight: 600;
  color: var(--pms-text-3);
}

/* 「发送时间」列的值是右对齐的，表头跟着右对齐才对得上 */
.mail-list-head span:last-child {
  text-align: right;
}

.mail-row {
  width: 100%;
  border: 0;
  border-bottom: 1px solid var(--pms-line-soft);
  background: var(--pms-surface);
  text-align: left;
  font-family: inherit;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.mail-row:last-child {
  border-bottom: 0;
}

.mail-row:hover {
  background: var(--pms-primary-weak);
}

.mail-sender {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12.5px;
  color: var(--pms-text-2);
}

.mail-subject {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.mail-subject b {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
  font-weight: 500;
  color: var(--pms-text);
}

.mail-subject em {
  flex: none;
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--pms-primary-weak);
  font-style: normal;
  font-size: 10.5px;
  color: var(--pms-primary);
}

.mail-time {
  text-align: right;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  color: var(--pms-text-3);
}

.mail-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 46px 0;
  color: var(--pms-text-3);
}

.mail-empty p {
  margin: 0;
  font-size: 13px;
}

.mail-pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 14px;
}

.mail-detail {
  min-height: 220px;
}

.mail-detail h3 {
  margin: 0 0 12px;
  font-size: 17px;
  line-height: 1.5;
  color: var(--pms-text);
}

.mail-meta {
  display: grid;
  grid-template-columns: 68px minmax(0, 1fr);
  gap: 6px 10px;
  margin-bottom: 14px;
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--pms-bg-soft);
  font-size: 12.5px;
}

.mail-meta span {
  color: var(--pms-text-3);
}

.mail-meta b {
  min-width: 0;
  font-weight: 500;
  word-break: break-all;
  color: var(--pms-text-2);
}

.mail-frame {
  width: 100%;
  height: 480px;
  border: 1px solid var(--pms-line);
  border-radius: 10px;
  background: #f4f6fb;
}

@media (max-width: 720px) {
  .mail-head {
    align-items: flex-start;
    flex-direction: column;
  }

  .mail-list-head {
    display: none;
  }

  .mail-row {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 6px 12px;
  }

  .mail-sender {
    display: none;
  }

  .mail-subject {
    align-items: flex-start;
    flex-direction: column;
    gap: 4px;
  }

  .mail-time {
    align-self: start;
  }
}
</style>
