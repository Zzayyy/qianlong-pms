<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import PersonProfilePanel from '@/components/PersonProfilePanel.vue'

const props = defineProps<{
  modelValue: boolean
  userId: string
  dateFrom: string
  dateTo: string
}>()

const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()

const router = useRouter()
const personName = ref('')

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value)
})

const title = computed(() =>
  personName.value ? `${personName.value} · 工作画像` : '工作画像'
)

watch(
  () => props.userId,
  () => {
    personName.value = ''
  }
)

const onLoaded = (name: string) => {
  personName.value = name
}

const openFull = () => {
  if (!props.userId) return
  visible.value = false
  router.push({
    name: 'person-profile',
    params: { userId: props.userId },
    query: { dateFrom: props.dateFrom, dateTo: props.dateTo }
  })
}
</script>

<template>
  <el-drawer v-model="visible" :title="title" size="min(760px, 94vw)">
    <div class="drawer-body">
      <PersonProfilePanel
        compact
        :user-id="userId"
        :date-from="dateFrom"
        :date-to="dateTo"
        @loaded="onLoaded"
      />
    </div>
    <template #footer>
      <el-button type="primary" plain @click="openFull">打开完整画像</el-button>
      <el-button @click="visible = false">关闭</el-button>
    </template>
  </el-drawer>
</template>

<style scoped>
.drawer-body {
  padding: 4px 20px 24px;
}

@media (max-width: 768px) {
  .drawer-body {
    padding: 4px 14px 20px;
  }
}
</style>
