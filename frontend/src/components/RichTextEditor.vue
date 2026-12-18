<script setup lang="ts">
import { nextTick, onMounted, ref, watch } from 'vue'
import {
  ALargeSmall,
  Baseline,
  Bold,
  Italic,
  ImagePlus,
  List,
  ListOrdered,
  Quote,
  RemoveFormatting,
  Underline
} from 'lucide-vue-next'
import { escapeHtml, sanitizeHtml } from '@/utils/richText'

defineOptions({ name: 'RichTextEditor' })

const props = withDefaults(
  defineProps<{
    modelValue: string
    placeholder?: string
    disabled?: boolean
    /** 编辑区最小高度（px） */
    minHeight?: number
  }>(),
  { placeholder: '', disabled: false, minHeight: 360 }
)

const emit = defineEmits<{
  (e: 'update:modelValue', value: string): void
  /** 用户粘贴 / 拖拽 / 点选了一张图片，由父级决定上传还是暂存 */
  (e: 'image', file: File): void
}>()

const editorRef = ref<HTMLDivElement>()
const imageInputRef = ref<HTMLInputElement>()
const colorPopoverRef = ref<{ hide: () => void } | null>(null)
const sizePopoverRef = ref<{ hide: () => void } | null>(null)
const activeMarks = ref<Record<string, boolean>>({})
/** 编辑器是否为空：空的时候在占位层显示提示（图片也算内容，不能只看文字） */
const isEmpty = ref(true)

/** 常用文字颜色：正文高亮用，避免自由取色导致整段描述花掉 */
const COLOR_PALETTE = [
  { label: '红色', value: '#d64545' },
  { label: '橙色', value: '#e67e22' },
  { label: '金色', value: '#c98a12' },
  { label: '绿色', value: '#2f9e62' },
  { label: '青色', value: '#0f9b8e' },
  { label: '蓝色', value: '#2f6fed' },
  { label: '紫色', value: '#7a5af8' },
  { label: '灰色', value: '#667085' }
]

/** 常用字号；默认字号与详情页正文一致（13px） */
const FONT_SIZE_PRESETS = [
  { label: '12px', value: '12px' },
  { label: '14px', value: '14px' },
  { label: '16px', value: '16px' },
  { label: '18px', value: '18px' },
  { label: '20px', value: '20px' },
  { label: '24px', value: '24px' }
]
const DEFAULT_FONT_SIZE = '13px'
const BLOCK_TAGS = new Set(['P', 'DIV', 'LI', 'UL', 'OL', 'BLOCKQUOTE'])

const refreshEmpty = () => {
  const editor = editorRef.value
  if (!editor) {
    isEmpty.value = true
    return
  }
  isEmpty.value = !editor.querySelector('img') && !(editor.innerText ?? '').trim()
}

const IMAGE_EXT = /\.(png|jpe?g|gif|webp|bmp|svg)$/i
const looksLikeImage = (file: File) =>
  String(file.type || '').startsWith('image/') || IMAGE_EXT.test(file.name || '')

const syncValue = () => {
  const html = sanitizeHtml(editorRef.value?.innerHTML ?? '')
  internalHtml = html
  refreshEmpty()
  emit('update:modelValue', html)
}

/** 上次向外发出的 HTML：外部回传同一个值时不重建 DOM，避免输入时光标被重置。 */
let internalHtml = ''
/** 异步上传期间焦点会跑到别处，插入前先记住选区。 */
let savedRange: Range | null = null

const saveRange = () => {
  const selection = window.getSelection()
  if (!selection || !selection.rangeCount) return
  const range = selection.getRangeAt(0)
  if (editorRef.value?.contains(range.commonAncestorContainer)) {
    savedRange = range.cloneRange()
  }
}

/** 工具栏按钮：mousedown 阻止默认行为，避免编辑区失去选区。 */
const exec = (command: string, value?: string) => {
  if (props.disabled) return
  editorRef.value?.focus()
  document.execCommand(command, false, value)
  refreshMarks()
  syncValue()
}

const refreshMarks = () => {
  const marks: Record<string, boolean> = {}
  for (const command of ['bold', 'italic', 'underline']) {
    try {
      marks[command] = document.queryCommandState(command)
    } catch {
      marks[command] = false
    }
  }
  activeMarks.value = marks
}

/** 部分浏览器给文字上色会生成已废弃的 <font color>，统一改成 <span style="color:...">。 */
const normalizeColorTags = (root: HTMLElement) => {
  root.querySelectorAll('font').forEach((font) => {
    const color = font.getAttribute('color') || font.style.color
    const span = document.createElement('span')
    if (color) span.setAttribute('style', `color: ${color}`)
    span.innerHTML = font.innerHTML
    font.replaceWith(span)
  })
}

/** 给选中的文字上色；传空字符串恢复编辑器默认文字颜色。 */
const applyColor = (color: string) => {
  if (props.disabled) return
  const editor = editorRef.value
  if (!editor) return
  editor.focus()
  const target = color || window.getComputedStyle(editor).color
  document.execCommand('styleWithCSS', false, 'true')
  document.execCommand('foreColor', false, target)
  document.execCommand('styleWithCSS', false, 'false')
  normalizeColorTags(editor)
  refreshMarks()
  syncValue()
  colorPopoverRef.value?.hide()
}

/** 给选中的文字设置字号：重建选中片段，去掉旧字号后再统一套用新字号。 */
const applyFontSize = (size: string) => {
  if (props.disabled) return
  const editor = editorRef.value
  if (!editor) return
  editor.focus()
  const selection = window.getSelection()
  if (!selection || !selection.rangeCount) return
  const range = selection.getRangeAt(0)
  if (!editor.contains(range.commonAncestorContainer) || range.collapsed) {
    sizePopoverRef.value?.hide()
    return
  }
  const fragment = range.cloneContents()
  fragment.querySelectorAll<HTMLElement>('[style]').forEach((element) => {
    element.style.removeProperty('font-size')
    if (!element.getAttribute('style')?.trim()) element.removeAttribute('style')
  })
  const holder = document.createElement('div')
  const nodes = Array.from(fragment.childNodes)
  const hasBlock = nodes.some(
    (node) =>
      node.nodeType === Node.ELEMENT_NODE && BLOCK_TAGS.has((node as HTMLElement).tagName)
  )
  const wrapSpan = (node: Node) => {
    const span = document.createElement('span')
    span.style.fontSize = size
    span.appendChild(node)
    return span
  }
  if (hasBlock) {
    nodes.forEach((node) => {
      const isBlock =
        node.nodeType === Node.ELEMENT_NODE && BLOCK_TAGS.has((node as HTMLElement).tagName)
      if (isBlock) {
        ;(node as HTMLElement).style.fontSize = size
        holder.appendChild(node)
      } else if (node.nodeType === Node.TEXT_NODE || node.nodeType === Node.ELEMENT_NODE) {
        holder.appendChild(wrapSpan(node))
      }
    })
  } else {
    holder.appendChild(wrapSpan(fragment))
  }
  document.execCommand('insertHTML', false, holder.innerHTML)
  refreshMarks()
  syncValue()
  sizePopoverRef.value?.hide()
}

/** 在光标处插入一段 HTML（图片、净化后的粘贴内容都走这里）。 */
const insertHtml = (html: string) => {
  if (!html) return
  const editor = editorRef.value
  if (!editor) return
  editor.focus()
  // 异步上传后回来时焦点可能已经离开，先把之前记住的选区恢复回去
  if (savedRange) {
    const selection = window.getSelection()
    if (selection) {
      selection.removeAllRanges()
      selection.addRange(savedRange)
    }
  }
  const inserted = document.execCommand('insertHTML', false, html)
  if (!inserted) {
    // 极端情况（选区丢失）兜底追加到末尾
    editor.insertAdjacentHTML('beforeend', html)
  }
  syncValue()
  saveRange()
}

const insertImage = (payload: { url: string; fileId?: string; pending?: number }) => {
  const attrs = payload.fileId
    ? `data-file-id="${payload.fileId}"`
    : `data-pending="${payload.pending ?? 0}"`
  insertHtml(`<img src="${payload.url}" ${attrs} alt="图片"><p><br></p>`)
}

const onPaste = (event: ClipboardEvent) => {
  if (props.disabled) return
  const data = event.clipboardData
  if (!data) return
  const images = Array.from(data.files || []).filter((file) => looksLikeImage(file))
  if (images.length) {
    event.preventDefault()
    // 上传是异步的：先记住此刻的选区，图片回来时插到粘贴位置
    saveRange()
    images.forEach((file) => emit('image', file))
    return
  }
  event.preventDefault()
  const rich = data.getData('text/html')
  if (rich) {
    document.execCommand('insertHTML', false, sanitizeHtml(rich))
  } else {
    const plain = data.getData('text/plain')
    if (plain) {
      document.execCommand('insertHTML', false, escapeHtml(plain).replace(/\n/g, '<br>'))
    }
  }
  syncValue()
}

const onDrop = (event: DragEvent) => {
  if (props.disabled) return
  const files = Array.from(event.dataTransfer?.files || []).filter((file) =>
    looksLikeImage(file)
  )
  if (!files.length) return
  event.preventDefault()
  files.forEach((file) => emit('image', file))
}

const onPickImage = () => {
  if (props.disabled) return
  imageInputRef.value?.click()
}

const onImagePicked = (event: Event) => {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files || []).filter((file) => looksLikeImage(file))
  files.forEach((file) => emit('image', file))
  input.value = ''
}

/** 粘贴板里的 HTML 可能带一堆字体样式，这里统一成纯段落。 */
const applyExternalValue = (value: string) => {
  const editor = editorRef.value
  if (!editor) return
  const next = sanitizeHtml(value)
  internalHtml = next
  if (editor.innerHTML !== next) editor.innerHTML = next
  refreshEmpty()
}

onMounted(() => applyExternalValue(props.modelValue))

watch(
  () => props.modelValue,
  (value) => {
    // 自己刚发出去的值不再回写 DOM，否则每次输入都会重置光标
    if (sanitizeHtml(value) === internalHtml) return
    applyExternalValue(value)
  }
)

const focus = () => nextTick(() => editorRef.value?.focus())

/** 把光标放到编辑区内容末尾（应用模板等整体替换内容后调用） */
const focusEnd = () => {
  nextTick(() => {
    const editor = editorRef.value
    if (!editor) return
    editor.focus()
    const selection = window.getSelection()
    if (!selection) return
    const range = document.createRange()
    range.selectNodeContents(editor)
    range.collapse(false)
    selection.removeAllRanges()
    selection.addRange(range)
  })
}

defineExpose({ insertImage, focus, focusEnd, insertHtml })
</script>

<template>
  <div class="rich-editor" :class="{ 'is-disabled': disabled }">
    <div class="rich-toolbar">
      <button
        type="button"
        class="rich-btn"
        :class="{ 'is-on': activeMarks.bold }"
        title="加粗"
        @mousedown.prevent="exec('bold')"
      >
        <Bold :size="15" :stroke-width="2" />
      </button>
      <button
        type="button"
        class="rich-btn"
        :class="{ 'is-on': activeMarks.italic }"
        title="斜体"
        @mousedown.prevent="exec('italic')"
      >
        <Italic :size="15" :stroke-width="2" />
      </button>
      <button
        type="button"
        class="rich-btn"
        :class="{ 'is-on': activeMarks.underline }"
        title="下划线"
        @mousedown.prevent="exec('underline')"
      >
        <Underline :size="15" :stroke-width="2" />
      </button>
      <span class="rich-sep" aria-hidden="true"></span>
      <el-popover
        ref="colorPopoverRef"
        trigger="click"
        placement="bottom-start"
        :width="176"
        :disabled="disabled"
      >
        <template #reference>
          <button
            type="button"
            class="rich-btn"
            title="字体颜色"
            :disabled="disabled"
            @mousedown.prevent
          >
            <Baseline :size="15" :stroke-width="2" />
          </button>
        </template>
        <div class="rich-colors">
          <button
            v-for="color in COLOR_PALETTE"
            :key="color.value"
            type="button"
            class="rich-color"
            :style="{ color: color.value }"
            :title="color.label"
            @mousedown.prevent
            @click="applyColor(color.value)"
          >
            A
          </button>
          <button
            type="button"
            class="rich-color-reset"
            title="恢复默认文字颜色"
            @mousedown.prevent
            @click="applyColor('')"
          >
            默认颜色
          </button>
        </div>
      </el-popover>
      <el-popover
        ref="sizePopoverRef"
        trigger="click"
        placement="bottom-start"
        :width="168"
        :disabled="disabled"
      >
        <template #reference>
          <button
            type="button"
            class="rich-btn"
            title="字体大小"
            :disabled="disabled"
            @mousedown.prevent
          >
            <ALargeSmall :size="15" :stroke-width="2" />
          </button>
        </template>
        <div class="rich-sizes">
          <button
            v-for="item in FONT_SIZE_PRESETS"
            :key="item.value"
            type="button"
            class="rich-size-btn"
            :title="`字号 ${item.value}`"
            @mousedown.prevent
            @click="applyFontSize(item.value)"
          >
            {{ item.label }}
          </button>
          <button
            type="button"
            class="rich-color-reset"
            title="恢复默认字号"
            @mousedown.prevent
            @click="applyFontSize(DEFAULT_FONT_SIZE)"
          >
            默认大小
          </button>
        </div>
      </el-popover>
      <span class="rich-sep" aria-hidden="true"></span>
      <button
        type="button"
        class="rich-btn"
        title="无序列表"
        @mousedown.prevent="exec('insertUnorderedList')"
      >
        <List :size="15" :stroke-width="2" />
      </button>
      <button
        type="button"
        class="rich-btn"
        title="有序列表"
        @mousedown.prevent="exec('insertOrderedList')"
      >
        <ListOrdered :size="15" :stroke-width="2" />
      </button>
      <button
        type="button"
        class="rich-btn"
        title="引用"
        @mousedown.prevent="exec('formatBlock', 'blockquote')"
      >
        <Quote :size="15" :stroke-width="2" />
      </button>
      <span class="rich-sep" aria-hidden="true"></span>
      <button type="button" class="rich-btn" title="插入图片" @mousedown.prevent="onPickImage">
        <ImagePlus :size="15" :stroke-width="2" />
      </button>
      <button
        type="button"
        class="rich-btn"
        title="清除格式"
        @mousedown.prevent="exec('removeFormat')"
      >
        <RemoveFormatting :size="15" :stroke-width="2" />
      </button>
      <slot name="toolbar-extra" :insert-html="insertHtml" :disabled="disabled" />
    </div>

    <div class="rich-body-wrap">
      <div
        ref="editorRef"
        class="rich-body"
        :style="{ minHeight: `${minHeight}px` }"
        :contenteditable="!disabled"
        spellcheck="false"
        @input="syncValue"
        @paste="onPaste"
        @drop="onDrop"
        @dragover.prevent
        @keyup="refreshMarks"
        @mouseup="refreshMarks"
        @blur="syncValue"
      ></div>
      <!-- 占位层铺在编辑区上面，padding 与 .rich-body 完全一致：
           既不参与编辑（光标不会被挤到文字后面），位置又和首行文字对齐 -->
      <div v-if="isEmpty && !disabled" class="rich-placeholder">
        {{ placeholder }}
      </div>
    </div>

    <input
      ref="imageInputRef"
      type="file"
      accept="image/*"
      multiple
      class="rich-file"
      @change="onImagePicked"
    />
  </div>
</template>

<style scoped>
.rich-editor {
  position: relative;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: var(--pms-surface);
  transition: box-shadow 0.16s ease, border-color 0.16s ease;
}

.rich-editor:focus-within {
  border-color: var(--pms-primary);
  box-shadow: 0 0 0 3px rgba(53, 109, 243, 0.12);
}

.rich-editor.is-disabled {
  background: var(--pms-bg-soft);
}

.rich-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 2px;
  padding: 6px 8px;
  border-bottom: 1px solid var(--pms-line-soft);
  background: var(--pms-bg-soft);
  border-radius: 8px 8px 0 0;
}

.rich-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 26px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--pms-text-2);
  cursor: pointer;
  transition: background-color 0.16s ease, color 0.16s ease;
}

.rich-btn:hover {
  background: #e9eef8;
  color: var(--pms-text);
}

.rich-btn.is-on {
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.rich-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.rich-colors {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 6px;
}

.rich-sizes {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 6px;
}

.rich-size-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 28px;
  border: 1px solid var(--pms-line);
  border-radius: 6px;
  background: var(--pms-surface);
  color: var(--pms-text-2);
  font-size: 12px;
  cursor: pointer;
  transition: border-color 0.16s ease, color 0.16s ease, background-color 0.16s ease;
}

.rich-size-btn:hover {
  border-color: var(--pms-primary);
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.rich-color {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 30px;
  border: 1px solid var(--pms-line);
  border-radius: 6px;
  background: var(--pms-surface);
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.16s ease, border-color 0.16s ease;
}

.rich-color:hover {
  border-color: currentColor;
  background: var(--pms-bg-soft);
}

.rich-color-reset {
  grid-column: 1 / -1;
  height: 28px;
  border: 1px solid var(--pms-line);
  border-radius: 6px;
  background: var(--pms-surface);
  color: var(--pms-text-2);
  font-size: 12px;
  cursor: pointer;
  transition: border-color 0.16s ease, color 0.16s ease, background-color 0.16s ease;
}

.rich-color-reset:hover {
  border-color: var(--pms-primary);
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.rich-sep {
  width: 1px;
  height: 16px;
  margin: 0 4px;
  background: var(--pms-line);
}

.rich-body-wrap {
  position: relative;
}

.rich-body {
  padding: 12px 14px;
  font-size: 13.5px;
  line-height: 1.75;
  color: var(--pms-text);
  outline: none;
  overflow-y: auto;
  max-height: 60vh;
  word-break: break-word;
}

/* 占位层：内边距、字号、行高与 .rich-body 一致，首字和光标严格对齐 */
.rich-placeholder {
  position: absolute;
  inset: 0;
  padding: 12px 14px;
  font-size: 13.5px;
  line-height: 1.75;
  color: var(--pms-text-3);
  white-space: pre-line;
  pointer-events: none;
  user-select: none;
  overflow: hidden;
}

.rich-body :deep(img) {
  display: block;
  max-width: 100%;
  margin: 8px 0;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
}

.rich-body :deep(p) {
  margin: 0 0 8px;
}

.rich-body :deep(ul),
.rich-body :deep(ol) {
  margin: 0 0 8px;
  padding-left: 22px;
}

.rich-body :deep(blockquote) {
  margin: 0 0 8px;
  padding: 4px 10px;
  border-left: 3px solid var(--pms-line);
  color: var(--pms-text-2);
}

.rich-body :deep(a) {
  color: var(--pms-primary-deep);
}

.rich-file {
  display: none;
}
</style>
