import axios, {
  type AxiosError,
  type AxiosRequestConfig,
  type InternalAxiosRequestConfig
} from 'axios'
import { ElLoading, ElMessage } from 'element-plus'

declare module 'axios' {
  export interface AxiosRequestConfig {
    /** 后台静默请求：失败时不弹全局错误提示，由调用方自行兜底 */
    silent?: boolean
  }
}

/** 统一响应体（设计稿 09 §1.1）。 */
export interface ApiEnvelope<T> {
  code: number
  message: string
  data: T
  traceId: string
  timestamp: string
}

/** 分页包装。 */
export interface Page<T> {
  list: T[]
  total: number
  pageNum: number
  pageSize: number
  pages: number
}

const http = axios.create({ baseURL: '/api/v1', timeout: 20000 })

http.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const token = localStorage.getItem('pms_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

http.interceptors.response.use(
  (response) => {
    const body = response.data as ApiEnvelope<unknown>
    if (body && body.code !== 0) {
      // 登录接口的错误由页面内联展示，避免 toast 与表单提示重复
      if (!response.config.silent && !response.config.url?.includes('/auth/login')) {
        ElMessage.error(`${body.code} ${body.message}`)
      }
      return Promise.reject(new Error(body.message))
    }
    return response
  },
  (error: AxiosError<ApiEnvelope<unknown>>) => {
    const status = error.response?.status ?? 0
    const body = error.response?.data
    const isLogin = error.config?.url?.includes('/auth/login') ?? false
    const isSilent = error.config?.silent === true
    // 初始密码未修改：保留登录态，引导到改密页
    if (body?.code === 40303) {
      if (!location.hash.startsWith('#/change-password')) {
        ElMessage.warning(body.message || '请先修改初始密码')
        location.href = '#/change-password'
      }
      return Promise.reject(error)
    }
    // 只有「未认证 / 登录失效」才清理登录态。
    // 40301（缺少功能权限）与 40302（数据越权）属于业务权限不足：
    // 提示后必须保留会话，否则用户点一个无权按钮就会被强制登出。
    if (status === 401 || body?.code === 40101) {
      localStorage.removeItem('pms_token')
      if (!location.hash.startsWith('#/login')) {
        const current = location.hash.replace(/^#/, '') || '/home'
        ElMessage.warning(body?.message || '登录已失效，请重新登录')
        location.href = `#/login?redirect=${encodeURIComponent(current)}`
        return Promise.reject(error)
      }
    }
    if (!isLogin && !isSilent) {
      ElMessage.error(body?.message || error.message)
    }
    return Promise.reject(error)
  }
)

/** GET 并返回 `data`。 */
export async function get<T>(
  url: string,
  params?: Record<string, unknown>,
  config?: AxiosRequestConfig
): Promise<T> {
  const response = await http.get<ApiEnvelope<T>>(url, { ...config, params })
  return response.data.data
}

/** POST 并返回 `data`；`config` 可覆盖超时等请求配置（AI 类接口需要更长时间）。 */
export async function post<T>(
  url: string,
  data?: unknown,
  config?: AxiosRequestConfig
): Promise<T> {
  const response = await http.post<ApiEnvelope<T>>(url, data, config)
  return response.data.data
}

/** PUT 并返回 `data`。 */
export async function put<T>(url: string, data?: unknown): Promise<T> {
  const response = await http.put<ApiEnvelope<T>>(url, data)
  return response.data.data
}

/** DELETE 并返回 `data`（`params` 走查询串，用于删除原因等）。 */
export async function del<T>(url: string, params?: Record<string, unknown>): Promise<T> {
  const response = await http.delete<ApiEnvelope<T>>(url, { params })
  return response.data.data
}

/** 上传（multipart）并返回 `data`。 */
export async function upload<T>(url: string, form: FormData): Promise<T> {
  const response = await http.post<ApiEnvelope<T>>(url, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return response.data.data
}

/**
 * 带鉴权取文件：返回可直接给 `<img>` / `el-image` 用的 objectURL。
 *
 * 图片接口需要 Bearer token，`<img src>` 发不出自定义头，只能先用 fetch 取 blob。
 * `path` 传接口路径（如 `/issues/1/attachments/2/download`，自动补 `/api/v1`），
 * 也接受完整 `/api/...` 地址。调用方在组件卸载时记得 `URL.revokeObjectURL`。
 */
export async function fileObjectUrl(path: string): Promise<string> {
  const token = localStorage.getItem('pms_token')
  const url = path.startsWith('/api/') ? path : `/api/v1${path}`
  const response = await fetch(url, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  })
  if (!response.ok) {
    throw new Error('图片加载失败')
  }
  return URL.createObjectURL(await response.blob())
}

/** 带鉴权下载二进制文件并触发浏览器保存。 */
export async function download(url: string, fileName: string): Promise<void> {
  const token = localStorage.getItem('pms_token')
  const loadingState: { instance: ReturnType<typeof ElLoading.service> | null } = {
    instance: null
  }
  // 慢文件超过 300ms 才显示加载遮罩，避免小文件闪现
  const timer = window.setTimeout(() => {
    loadingState.instance = ElLoading.service({
      lock: true,
      text: '正在获取附件...',
      background: 'rgba(255, 255, 255, 0.35)'
    })
  }, 300)
  try {
    const response = await fetch(`/api/v1${url}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {}
    })
    if (!response.ok) {
      let message = ''
      try {
        const text = await response.text()
        if (text) {
          const payload = JSON.parse(text) as { message?: string }
          message = String(payload?.message || '')
        }
      } catch {
        /* 非 JSON 错误体按状态码兜底 */
      }
      ElMessage.error(message || `下载失败（${response.status}）`)
      return
    }
    const blob = await response.blob()
    const href = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = href
    anchor.download = fileName
    document.body.appendChild(anchor)
    anchor.click()
    document.body.removeChild(anchor)
    URL.revokeObjectURL(href)
  } catch {
    ElMessage.error('下载失败，请稍后重试')
  } finally {
    window.clearTimeout(timer)
    const instance = loadingState.instance as ReturnType<typeof ElLoading.service> | null
    instance?.close()
  }
}

export default http
