import type { RouteLocationRaw, Router } from 'vue-router'

/** 当前历史栈里的上一个应用内页面地址（直接打开/刷新首屏时为空串）。 */
export const previousPagePath = (): string => {
  const state = window.history.state as { back?: unknown } | null
  return typeof state?.back === 'string' ? state.back : ''
}

/**
 * 动态返回：有上一页就按浏览器历史返回（例如从工作台/看板点进详情再返回），
 * 直接打开或刷新详情页没有上一页时，回落到业务兜底路径。
 */
export const goBackOr = (router: Router, fallback: RouteLocationRaw) => {
  if (previousPagePath()) {
    router.back()
    return
  }
  void router.push(fallback)
}

/** 通知指定被缓存的页面数据已过期（例如在详情里审批通过后返回审批列表）。 */
export const PAGE_STALE_EVENT = 'pms:page-stale'

export const notifyPageStale = (path: string) => {
  window.dispatchEvent(new CustomEvent(PAGE_STALE_EVENT, { detail: { path } }))
}
