<script setup lang="ts">
/**
 * 周报正文编辑器：详情页与「我的周总结」卡片共用。
 *
 * 只负责标题/正文输入与保存/取消按钮，脏数据判断和接口调用由父组件处理，
 * 避免详情页和卡片各写一套保存逻辑。
 */
import { ElInput } from 'element-plus'

defineProps<{
  title: string
  content: string
  saving?: boolean
}>()

const emit = defineEmits<{
  'update:title': [value: string]
  'update:content': [value: string]
  save: []
  cancel: []
}>()
</script>

<template>
  <div class="weekly-editor">
    <ElInput
      :model-value="title"
      maxlength="200"
      show-word-limit
      placeholder="周报标题"
      class="editor-title"
      @update:model-value="emit('update:title', $event)"
    />
    <ElInput
      :model-value="content"
      type="textarea"
      :rows="18"
      resize="vertical"
      maxlength="20000"
      show-word-limit
      placeholder="周报正文（支持 Markdown）"
      @update:model-value="emit('update:content', $event)"
    />
    <div class="editor-actions">
      <el-button :disabled="saving" @click="emit('cancel')">取消</el-button>
      <el-button type="primary" :loading="saving" @click="emit('save')">保存修改</el-button>
    </div>
  </div>
</template>

<style scoped>
.weekly-editor {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.editor-title {
  max-width: 520px;
}

.weekly-editor :deep(.el-textarea__inner) {
  font-family: inherit;
  font-size: 13.5px;
  line-height: 1.75;
}

.editor-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
