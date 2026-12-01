<script setup lang="ts">
import { nextTick, onMounted, ref, watch } from 'vue'
import {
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
const activeMarks = ref<Record<string, boolean>>({})
/** 编辑区是否为空：空的时候在占位层显示提示（图片也算内容，不能只看文字） */
const isEmpty = ref(true)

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

defineExpose({ insertImage, focus, insertHtml })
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
      <span class="rich-tip">截图可直接 Ctrl+V 粘贴</span>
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

.rich-sep {
  width: 1px;
  height: 16px;
  margin: 0 4px;
  background: var(--pms-line);
}

.rich-tip {
  margin-left: auto;
  font-size: 11.5px;
  color: var(--pms-text-3);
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
