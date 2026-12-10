<script setup lang="ts">
/**
 * 问题驳回弹窗（Bug 与生产问题共用）。
 *
 * 驳回不是作废：问题退回「待处理」，负责人自测通过后重新提交。
 * Bug 只有「测试驳回」一种来源，用勾选项确认；生产问题区分券商 / 运维，用下拉框选择。
 */
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { rejectIssue } from '@/api'
import { ISSUE_REJECT_OPTIONS, ISSUE_REJECT_SOURCE } from '@/utils/dict'

const props = defineProps<{
  modelValue: boolean
  issueId: string
  issueType: string
  issueNo?: string
}>()

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  success: []
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value)
})

const isProd = computed(() => String(props.issueType || '').toUpperCase() === 'PROD')
const sources = computed(
  () => ISSUE_REJECT_OPTIONS[String(props.issueType || '').toUpperCase()] || []
)

const testReject = ref(true)
const source = ref('')
const reason = ref('')
const submitting = ref(false)

watch(visible, (value) => {
  if (!value) return
  testReject.value = true
  source.value = sources.value[0] || ''
  reason.value = ''
})

const submit = async () => {
  const value = isProd.value ? source.value : testReject.value ? 'TEST' : ''
  if (!value) {
    ElMessage.warning(isProd.value ? '请选择驳回类型' : '请勾选「测试驳回」')
    return
  }
  const text = reason.value.trim()
  if (!text) {
    ElMessage.warning('请填写驳回原因')
    return
  }
  submitting.value = true
  try {
    await rejectIssue(props.issueId, { source: value, reason: text })
    ElMessage.success(`已${ISSUE_REJECT_SOURCE[value]?.label || '驳回'}，问题退回待处理`)
    visible.value = false
    emit('success')
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <el-dialog v-model="visible" title="驳回问题" width="460px" append-to-body destroy-on-close>
    <p class="reject-hint">
      {{ issueNo ? `${issueNo} ` : '' }}驳回后问题退回「待处理」，由负责人重新自测通过后再提交。
    </p>
    <el-form label-width="84px" @submit.prevent>
      <el-form-item label="驳回类型" required>
        <el-checkbox v-if="!isProd" v-model="testReject">测试驳回</el-checkbox>
        <el-select v-else v-model="source" placeholder="请选择驳回类型" style="width: 100%">
          <el-option
            v-for="value in sources"
            :key="value"
            :label="ISSUE_REJECT_SOURCE[value]?.label || value"
            :value="value"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="驳回原因" required>
        <el-input
          v-model="reason"
          type="textarea"
          :rows="4"
          maxlength="500"
          show-word-limit
          placeholder="例如：未自测就提交，列表翻页仍有空白"
        />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="danger" :loading="submitting" @click="submit">驳回</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.reject-hint {
  margin: 0 0 14px;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--pms-text-3);
}
</style>
