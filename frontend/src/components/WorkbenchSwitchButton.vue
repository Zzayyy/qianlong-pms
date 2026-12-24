<script setup lang="ts">
/** 工作台切换胶囊按钮：横向互换双箭头图标 + 「切换到 XX 工作台」，点击直接切到另一视图。 */
import { computed } from 'vue'
import { ArrowRightLeft } from 'lucide-vue-next'

defineOptions({ name: 'WorkbenchSwitchButton' })

const props = withDefaults(
  defineProps<{
    modelValue: 'exec' | 'personal'
  }>(),
  { modelValue: 'personal' }
)
const emit = defineEmits<{
  'update:modelValue': [mode: 'exec' | 'personal']
}>()

const target = computed<'exec' | 'personal'>(() =>
  props.modelValue === 'exec' ? 'personal' : 'exec'
)
// 两句文案同为 7 个字，切换前后按钮宽度完全一致、位置不跳动
const label = computed(() =>
  target.value === 'exec' ? '切换到公司工作台' : '切换到个人工作台'
)
const tip = computed(() =>
  props.modelValue === 'exec'
    ? '当前为公司工作台（全公司统计口径），点击切回个人工作台'
    : '当前为个人工作台（与我相关），点击切换到全公司视角'
)

const onClick = () => emit('update:modelValue', target.value)
</script>

<template>
  <button
    type="button"
    class="wb-switch-btn"
    :title="tip"
    :aria-label="label"
    @click="onClick"
  >
    <ArrowRightLeft :size="14" :stroke-width="2" class="wb-switch-icon" />
    <span>{{ label }}</span>
  </button>
</template>

<style scoped>
.wb-switch-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  height: 30px;
  padding: 0 12px 0 10px;
  border: 1px solid #d8e5fd;
  border-radius: 15px;
  background: #f3f7ff;
  color: #2f63f0;
  font-family: inherit;
  font-size: 12px;
  font-weight: 500;
  line-height: 1;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color 0.15s ease, border-color 0.15s ease, box-shadow 0.15s ease;
}

.wb-switch-btn:hover {
  background: #eaf2ff;
  border-color: #b7cefc;
  box-shadow: 0 2px 8px rgba(59, 110, 246, 0.12);
}

.wb-switch-btn:active {
  background: #e2edff;
}

.wb-switch-btn:focus-visible {
  outline: 2px solid rgba(59, 110, 246, 0.35);
  outline-offset: 2px;
}

.wb-switch-icon {
  flex: none;
  opacity: 0.9;
  transition: transform 0.2s ease, opacity 0.2s ease;
}

.wb-switch-btn:hover .wb-switch-icon {
  opacity: 1;
  transform: scaleX(1.08);
}
</style>
