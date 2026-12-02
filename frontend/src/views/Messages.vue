<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRouter } from 'vue-router'
import { CheckCheck } from 'lucide-vue-next'
import {
  deleteNotice,
  listNotices,
  readAllNotices,
  readNotices,
  type NoticeItem
} from '@/api'

const router = useRouter()

const rows = ref<NoticeItem[]>([])
const loading = ref(false)
const markingAll = ref(false)
const total = ref(0)
const page = reactive({ pageNum: 1, pageSize: 10 })
const filters = reactive({ unreadOnly: false, noticeType: '', keyword: '' })

const TYPE_LABEL: Record<string, string> = {
  SYSTEM: '系统',
  REMINDER: '日志催办',
  COMMENT: '评论回复',
  ASSIGN: '指派'
}
const typeLabel = (type: string) => TYPE_LABEL[type] || type || '系统'

/** 类型筛选直接做成可点的胶囊，按「需要处理 + 出现频率」排序：
    日志催办最高频、每天要处理；指派低频但优先级高；评论回复是互动；系统多为周报等通知。 */
const TYPE_TABS = [
  { value: '', label: '全部' },
  { value: 'REMINDER', label: '日志催办' },
  { value: 'ASSIGN', label: '指派' },
  { value: 'COMMENT', label: '评论回复' },
  { value: 'SYSTEM', label: '系统' }
]

const selectType = (value: string) => {
  if (filters.noticeType === value) return
  filters.noticeType = value
  search()
}

const formatTime = (value: string) => (value ? value.replace('T', ' ').slice(0, 16) : '—')

const load = async () => {
  loading.value = true
  try {
    const data = await listNotices({
      pageNum: page.pageNum,
      pageSize: page.pageSize,
      unreadOnly: filters.unreadOnly || undefined,
      noticeType: filters.noticeType || undefined,
      keyword: filters.keyword.trim() || undefined
    })
    rows.value = data.list || []
    total.value = Number(data.total || 0)
  } finally {
    loading.value = false
  }
}

const search = () => {
  page.pageNum = 1
  load()
}

const markRead = async (row: any) => {
  await readNotices([String(row.id)])
  row.readStatus = 1
}

const openNotice = async (row: any) => {
  if (!row.readStatus) await markRead(row)
  const bizType = String(row.bizType || '')
  if (bizType === 'WORKLOG' || bizType === 'WORKLOG_REMINDER') router.push('/worklogs')
  else if (bizType === 'CHANGE') router.push('/changes')
  else if (bizType === 'PROJECT' && row.bizId) router.push(`/projects/${row.bizId}`)
  else if (bizType === 'ISSUE_BUG' && row.bizId) router.push(`/bugs/${row.bizId}`)
  else if (bizType === 'ISSUE_PROD' && row.bizId) router.push(`/prod-issues/${row.bizId}`)
}

const markAll = async () => {
  if (markingAll.value) return
  markingAll.value = true
  try {
    const result = await readAllNotices()
    ElMessage.success(`已标记 ${result.count} 条已读`)
    await load()
  } finally {
    markingAll.value = false
  }
}

const remove = async (row: any) => {
  try {
    await ElMessageBox.confirm('确认删除这条消息？', '删除消息', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  await deleteNotice(String(row.id))
  ElMessage.success('已删除')
  await load()
}

onMounted(load)
</script>

<template>
  <div class="pms-page message-page">
    <div class="pms-card">
      <div class="type-tabs">
        <button
          v-for="item in TYPE_TABS"
          :key="item.value || 'ALL'"
          type="button"
          :class="{ 'is-active': filters.noticeType === item.value }"
          @click="selectType(item.value)"
        >
          {{ item.label }}
        </button>
      </div>

      <div class="toolbar">
        <el-switch v-model="filters.unreadOnly" active-text="只看未读" @change="search" />
        <el-input
          v-model="filters.keyword"
          class="search-input"
          placeholder="搜索标题 / 内容"
          clearable
          @keyup.enter="search"
        />
        <el-button type="primary" @click="search">查询</el-button>
        <span class="spacer"></span>
        <el-button
          type="primary"
          plain
          :icon="CheckCheck"
          :loading="markingAll"
          @click="markAll"
        >
          全部已读
        </el-button>
      </div>

      <el-table v-loading="loading" :data="rows" size="small">
        <el-table-column label="标题" min-width="240">
          <template #default="{ row }">
            <span class="notice-title" :class="{ 'is-unread': !row.readStatus }" @click="openNotice(row)">
              {{ row.title }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="内容" min-width="320" show-overflow-tooltip>
          <template #default="{ row }">{{ row.content }}</template>
        </el-table-column>
        <el-table-column label="类型" width="100">
          <template #default="{ row }">
            <el-tag size="small" effect="plain">{{ typeLabel(row.noticeType) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="时间" width="150">
          <template #default="{ row }">{{ formatTime(row.createTime) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="130">
          <template #default="{ row }">
            <el-button v-if="!row.readStatus" link type="primary" @click="markRead(row)">标为已读</el-button>
            <el-button link type="danger" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty description="还没有收到消息" :image-size="72" />
        </template>
      </el-table>

      <el-pagination
        v-model:current-page="page.pageNum"
        v-model:page-size="page.pageSize"
        :total="total"
        :page-sizes="[10, 20, 50]"
        layout="total, sizes, prev, pager, next"
        class="pager"
        @current-change="load"
        @size-change="search"
      />
    </div>
  </div>
</template>

<style scoped>
/* 类型筛选：胶囊按钮，一屏点选，不再用下拉 */
.type-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 12px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--pms-line-soft);
}

.type-tabs button {
  height: 30px;
  padding: 0 12px;
  border: 1px solid transparent;
  border-radius: 999px;
  background: transparent;
  color: var(--pms-text-2);
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  transition:
    background-color 0.16s ease,
    border-color 0.16s ease,
    color 0.16s ease;
}

.type-tabs button:hover {
  background: #f3f6fb;
  color: var(--pms-text);
}

.type-tabs button.is-active {
  border-color: var(--pms-brand-line);
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.search-input {
  width: 240px;
}

.spacer {
  flex: 1;
}

.notice-title {
  cursor: pointer;
  color: var(--pms-text-2);
}

.notice-title.is-unread {
  font-weight: 600;
  color: var(--pms-text);
}

.notice-title:hover {
  color: var(--pms-primary-deep);
}

.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
</style>
