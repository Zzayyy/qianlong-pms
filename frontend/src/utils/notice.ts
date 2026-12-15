import type { RouteLocationRaw } from 'vue-router'
import type { NoticeItem } from '@/api'

/** 通知点击后的落点：顶栏铃铛与消息列表共用，避免两处映射不一致。 */
export const noticeRouteOf = (
  item: Pick<NoticeItem, 'bizType' | 'bizId'>
): RouteLocationRaw | null => {
  const bizType = String(item.bizType || '')
  const bizId = item.bizId ? String(item.bizId) : ''
  if (bizType === 'WORKLOG') {
    return bizId ? { path: '/worklogs', query: { worklogId: bizId } } : '/worklogs'
  }
  if (bizType === 'WORKLOG_REMINDER') return { path: '/worklogs', query: { reminders: '1' } }
  if (bizType === 'CHANGE') return '/changes'
  if (bizType === 'PROJECT' && bizId) return `/projects/${bizId}`
  if (bizType === 'ISSUE_BUG' && bizId) return `/bugs/${bizId}`
  if (bizType === 'ISSUE_PROD' && bizId) return `/prod-issues/${bizId}`
  return null
}
