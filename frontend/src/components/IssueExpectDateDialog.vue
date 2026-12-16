<script setup lang="ts">
/**
 * 问题预计处理完成时间快捷弹窗（Bug / 生产问题共用）。
 *
 * 负责人 / 问题管理员在详情、列表或关闭为「已解决」前使用：
 * 常用日期一键选，也可以自定义日期；保存由父组件调接口完成。
 */
import { computed, ref, watch } from 'vue'

const props = defineProps<{
  modelValue: boolean
  /** 当前已填日期（YYYY-MM-DD），用于编辑回显 */
  date?: string
  title?: string
  hint?: string
  confirmText?: string
  loading?: boolean
}>()

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  confirm: [date: string]
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value)
})

const pad = (value: number) => String(value).padStart(2, '0')
const formatDate = (value: Date) =>
  `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`
const addDays = (base: Date, days: number) => {
  const next = new Date(base.getFullYear(), base.getMonth(), base.getDate())
  next.setDate(next.getDate() + days)
  return next
}

/** 常用日期：今天 / 明天 / 3 天后 / 本周五 / 下周一（周末自动顺延到下一个周五）。 */
const presets = computed(() => {
  const today = new Date()
  const weekDay = today.getDay()
  const fridayOffset = (5 - weekDay + 7) % 7
  const nextMondayOffset = (8 - weekDay) % 7 || 7
  return [
    { label: '今天', date: formatDate(today) },
    { label: '明天', date: formatDate(addDays(today, 1)) },
    { label: '3 天后', date: formatDate(addDays(today, 3)) },
    {
      label: weekDay === 0 || weekDay === 6 ? '下周五' : '本周五',
      date: formatDate(addDays(today, fridayOffset))
    },
    { label: '下周一', date: formatDate(addDays(today, nextMondayOffset)) }
  ]
})

const selected = ref('')

watch(visible, (value) => {
  if (!value) return
  selected.value = props.date ? String(props.date).slice(0, 10) : ''
})

const submit = () => {
  if (!selected.value) return
  emit('confirm', selected.value)
}
</script>

<template>
  <el-dialog
    v-model="visible"
    :title="title || '设置预计处理完成时间'"
    width="480px"
    append-to-body
    destroy-on-close
  >
    <p v-if="hint" class="expect-hint">{{ hint }}</p>
    <div class="preset-grid">
      <button
        v-for="item in presets"
        :key="`${item.label}-${item.date}`"
        type="button"
        class="preset-btn"
        :class="{ 'is-active': selected === item.date }"
        @click="selected = item.date"
      >
        <b>{{ item.label }}</b>
        <span>{{ item.date.slice(5) }}</span>
      </button>
    </div>
    <div class="custom-row">
      <label>自定义日期</label>
      <el-date-picker
        v-model="selected"
        type="date"
        value-format="YYYY-MM-DD"
        format="YYYY-MM-DD"
        placeholder="选择日期"
        clearable
      />
    </div>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button
        type="primary"
        :loading="loading"
        :disabled="!selected"
        @click="submit"
      >
        {{ confirmText || '保存' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.expect-hint {
  margin: 0 0 14px;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--pms-text-3);
}

.preset-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(86px, 1fr));
  gap: 8px;
}

.preset-btn {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  padding: 8px 6px;
  border: 1px solid var(--pms-line-soft);
  border-radius: 8px;
  background: #fff;
  color: var(--pms-text-2);
  cursor: pointer;
  transition: border-color 0.15s, background-color 0.15s, color 0.15s;
}

.preset-btn b {
  font-size: 13px;
  font-weight: 600;
}

.preset-btn span {
  font-size: 11.5px;
  font-variant-numeric: tabular-nums;
  color: var(--pms-text-3);
}

.preset-btn:hover {
  border-color: var(--pms-primary);
  color: var(--pms-primary-deep);
}

.preset-btn.is-active {
  border-color: var(--pms-primary);
  background: var(--pms-primary-weak);
  color: var(--pms-primary-deep);
}

.preset-btn.is-active span {
  color: var(--pms-primary-deep);
}

.custom-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 16px;
}

.custom-row label {
  flex: none;
  font-size: 12.5px;
  color: var(--pms-text-3);
}

.custom-row :deep(.el-date-editor) {
  flex: 1;
  width: auto;
}
</style>
