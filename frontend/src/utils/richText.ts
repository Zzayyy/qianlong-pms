/**
 * 问题描述富文本工具：净化 / 纯文本化 / 内嵌图片占位替换。
 *
 * 约定：内嵌图片只存 `data-file-id`（附件 ID），不存 URL——
 * 附件下载接口要鉴权，渲染时再换成 blob URL；新建态还没有问题 ID，
 * 先用 `data-pending="序号"` 占位，创建成功、上传完图片后再换成真实 ID。
 */

const ALLOWED_TAGS = new Set([
  'P',
  'BR',
  'DIV',
  'SPAN',
  'B',
  'STRONG',
  'I',
  'EM',
  'U',
  'UL',
  'OL',
  'LI',
  'BLOCKQUOTE',
  'CODE',
  'PRE',
  'IMG',
  'A'
])

const BLOCKED_TAGS = 'script,style,iframe,object,embed,meta,link,form,input,button,svg,math'

const escapeMap: Record<string, string> = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;'
}

export const escapeHtml = (text: string) =>
  String(text || '').replace(/[&<>"']/g, (char) => escapeMap[char] ?? char)

/** 内容里是否已经带标签（历史数据是纯文本，需要区分渲染方式）。 */
export const isHtml = (text: string) => /<\/?[a-z][a-z0-9]*[\s/>]/i.test(String(text || ''))

/** 校验并规范化文字颜色：只接受十六进制或 rgb/rgba()，其余一律丢弃。 */
const safeColorValue = (raw: string) => {
  const value = raw.trim()
  if (!value) return ''
  if (/^#(?:[0-9a-f]{3}|[0-9a-f]{6})$/i.test(value)) return value.toLowerCase()
  const match = /^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*(\d*\.?\d+))?\s*\)$/i.exec(
    value
  )
  if (!match) return ''
  const channels = [match[1], match[2], match[3]].map(Number)
  if (channels.some((item) => item < 0 || item > 255)) return ''
  if (match[4] === undefined) return `rgb(${channels.join(', ')})`
  const alpha = Number(match[4])
  if (!Number.isFinite(alpha) || alpha < 0 || alpha > 1) return ''
  return `rgba(${channels.join(', ')}, ${alpha})`
}

/** 校验字号：只接受 10–36px，其余单位/取值一律丢弃。 */
const safeFontSizeValue = (raw: string) => {
  const match = /^(\d{1,2}(?:\.\d{1,2})?)px$/i.exec(raw.trim())
  if (!match) return ''
  const size = Number(match[1])
  if (!Number.isFinite(size) || size < 10 || size > 36) return ''
  return `${Number(size.toFixed(2))}px`
}

/** 从内联 style 里只取合法的 color / font-size 声明，其余样式属性忽略。 */
const spanStyleFromStyle = (style: string) => {
  let color = ''
  let fontSize = ''
  for (const declaration of style.split(';')) {
    const index = declaration.indexOf(':')
    if (index < 0) continue
    const property = declaration.slice(0, index).trim().toLowerCase()
    const value = declaration.slice(index + 1)
    if (property === 'color') {
      const safe = safeColorValue(value)
      if (safe) color = safe
    } else if (property === 'font-size') {
      const safe = safeFontSizeValue(value)
      if (safe) fontSize = safe
    }
  }
  return [
    color ? `color: ${color}` : '',
    fontSize ? `font-size: ${fontSize}` : ''
  ]
    .filter(Boolean)
    .join('; ')
}

/** 递归移除注释节点：剪贴板富文本里常带 StartFragment / EndFragment 等注释标记。 */
const stripComments = (node: Node) => {
  Array.from(node.childNodes).forEach((child) => {
    if (child.nodeType === 8) child.remove()
    else if (child.hasChildNodes()) stripComments(child)
  })
}

/** 富文本 → 可安全 v-html 的片段：白名单标签 + 白名单属性。 */
export const sanitizeHtml = (raw: string) => {
  const source = String(raw || '')
  if (!source) return ''
  if (typeof DOMParser === 'undefined') return escapeHtml(source)
  const doc = new DOMParser().parseFromString(source, 'text/html')
  doc.querySelectorAll(BLOCKED_TAGS).forEach((node) => node.remove())
  doc.body.querySelectorAll('*').forEach((element) => {
    if (!ALLOWED_TAGS.has(element.tagName)) {
      // 不认识的标签（含 word / 网页粘贴里的样式表）拆掉标签保留文字
      element.replaceWith(...Array.from(element.childNodes))
      return
    }
    let spanStyle = ''
    Array.from(element.attributes).forEach((attr) => {
      const name = attr.name.toLowerCase()
      const value = attr.value || ''
      if (name === 'style') {
        spanStyle = spanStyleFromStyle(value)
        return
      }
      if (name === 'data-file-id') {
        if (!/^\d+$/.test(value)) element.removeAttribute(attr.name)
        return
      }
      if (name === 'data-pending') {
        if (!/^\d+$/.test(value)) element.removeAttribute(attr.name)
        return
      }
      if (name === 'href') {
        if (!/^(https?:|mailto:|\/)/i.test(value.trim())) element.removeAttribute(attr.name)
        else element.setAttribute('target', '_blank')
        element.setAttribute('rel', 'noopener')
        return
      }
      if (name === 'src') {
        // 只允许编辑器自己的本地预览地址；落库前会被移除
        if (!/^blob:/i.test(value)) element.removeAttribute(attr.name)
        return
      }
      if (name === 'alt') return
      element.removeAttribute(attr.name)
    })
    if (spanStyle) element.setAttribute('style', spanStyle)
    else element.removeAttribute('style')
    element.removeAttribute('class')
  })
  // 没有来源也没有附件 ID 的图片是废图，直接去掉
  doc.body.querySelectorAll('img').forEach((img) => {
    const fileId = img.getAttribute('data-file-id')
    const pending = img.getAttribute('data-pending')
    if (!fileId && pending === null) img.remove()
  })
  stripComments(doc.body)
  // 剪贴板 HTML 常带换行缩进，剪掉首尾空白避免每次粘贴都多出一个空格
  return doc.body.innerHTML.trim()
}

/** 纯文本 / 富文本统一转成单行文本（列表摘要、字数统计用）。 */
export const htmlToText = (raw: string) => {
  const text = String(raw || '')
  if (!text) return ''
  if (!isHtml(text)) return text.replace(/\s+/g, ' ').trim()
  if (typeof DOMParser === 'undefined') return text.replace(/<[^>]+>/g, ' ').trim()
  const doc = new DOMParser().parseFromString(text, 'text/html')
  // 块级元素之间补空格，避免「问题：xxx期望：yyy」粘在一起
  doc.body.querySelectorAll('p,div,li,blockquote,br,pre').forEach((node) => {
    node.append(' ')
  })
  return String(doc.body.textContent || '').replace(/\s+/g, ' ').trim()
}

/** 描述里内嵌的附件 ID 列表（详情页据此预取 blob URL）。 */
export const inlineImageIds = (raw: string) => {
  const ids: string[] = []
  const pattern = /data-file-id="(\d+)"/g
  let match = pattern.exec(String(raw || ''))
  while (match) {
    ids.push(match[1])
    match = pattern.exec(String(raw || ''))
  }
  return ids
}

/** 落库前整理：去掉本地预览地址、只保留附件 ID。 */
export const buildSaveHtml = (raw: string) => {
  const html = sanitizeHtml(raw)
  if (!html) return ''
  return html.replace(/<img\b[^>]*>/gi, (tag) => {
    const fileId = /data-file-id="(\d+)"/i.exec(tag)?.[1] || ''
    if (fileId) return `<img data-file-id="${fileId}">`
    const pending = /data-pending="(\d+)"/i.exec(tag)?.[1] || ''
    return pending ? `<img data-pending="${pending}">` : ''
  })
}

/** 新建态：上传完图片后把占位替换成真实附件 ID。 */
export const fillPendingImages = (raw: string, fileIds: string[]) => {
  const html = String(raw || '')
  if (!fileIds.length) return html
  return html.replace(/<img\b[^>]*>/gi, (tag) => {
    const pending = /data-pending="(\d+)"/i.exec(tag)?.[1]
    if (pending === undefined) return tag
    const fileId = fileIds[Number(pending)]
    return fileId ? `<img data-file-id="${fileId}">` : ''
  })
}

/** 渲染用：把附件 ID 换成已解析出的 blob 地址（解析不到的先留空占位）。 */
export const applyImageUrls = (raw: string, urls: Record<string, string>) => {
  const html = sanitizeHtml(raw)
  if (!html) return ''
  return html.replace(/<img\b([^>]*)>/gi, (tag) => {
    const fileId = /data-file-id="(\d+)"/i.exec(tag)?.[1]
    if (!fileId) return tag
    const url = urls[fileId]
    return url
      ? `<img src="${url}" data-file-id="${fileId}" alt="图片">`
      : `<img data-file-id="${fileId}" alt="图片加载中">`
  })
}

/** 历史纯文本描述 → 段落 HTML，交给编辑器/详情页按富文本显示。 */
export const plainToHtml = (raw: string) => {
  const text = String(raw || '')
  if (!text) return ''
  if (isHtml(text)) return sanitizeHtml(text)
  return text
    .split(/\n{2,}/)
    .map((line) => `<p>${escapeHtml(line).replace(/\n/g, '<br>')}</p>`)
    .join('')
}
