<script setup lang="ts">
import { computed } from 'vue'
import { HEALTH_STATUS, PROJECT_STATUS, dictOf } from '@/utils/dict'

defineOptions({ name: 'ProjectSummaryDialog' })

const props = defineProps<{
  modelValue: boolean
  detail: any
  loading?: boolean
}>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value)
})

const projectStatusMeta = (value: string) => dictOf(PROJECT_STATUS, value)
const healthMeta = (value: string) => dictOf(HEALTH_STATUS, value)
const clampPercent = (value: unknown) => Math.min(Math.max(Number(value) || 0, 0), 100)
const fixed1 = (value: unknown) => {
  const num = Number(value)
  return Number.isFinite(num) ? num.toFixed(1) : '0.0'
}
</script>

<template>
  <el-dialog v-model="visible" title="项目摘要" width="min(640px, 94vw)" append-to-body>
    <div v-loading="loading" class="project-summary">
      <template v-if="detail">
        <div class="rps-head">
          <div class="rps-head-main">
            <h3>{{ detail.projectName || '未命名项目' }}</h3>
            <span class="rps-code">{{ detail.projectCode }}</span>
          </div>
          <div class="rps-tags">
            <el-tag size="small" :type="projectStatusMeta(detail.status).type">
              {{ projectStatusMeta(detail.status).label }}
            </el-tag>
            <el-tag size="small" :type="healthMeta(detail.health).type" effect="plain">
              {{ healthMeta(detail.health).label }}
            </el-tag>
          </div>
        </div>
        <div class="rps-meta">
          <span>负责人 {{ detail.pmName || '—' }}</span>
          <span>整体进度 {{ fixed1(detail.progress) }}%</span>
          <span v-if="detail.planStart || detail.planEnd">
            计划 {{ detail.planStart || '—' }} ~ {{ detail.planEnd || '—' }}
          </span>
        </div>
        <el-progress :percentage="clampPercent(detail.progress)" :stroke-width="8" :show-text="false" />

        <section class="rps-section">
          <h4>阶段进度（{{ detail.stages?.length || 0 }}）</h4>
          <div v-if="detail.stages?.length" class="rps-stages">
            <div v-for="stage in detail.stages" :key="String(stage.id)" class="rps-stage">
              <div class="rps-stage-top">
                <b :title="stage.stageName">{{ stage.stageName || '未命名阶段' }}</b>
                <span>
                  {{ stage.ownerName || '未指定负责人' }} · {{ fixed1(stage.progress) }}%
                </span>
              </div>
              <el-progress
                :percentage="clampPercent(stage.progress)"
                :stroke-width="6"
                :show-text="false"
              />
              <p class="rps-stage-date">
                {{ stage.planStart || '—' }} ~ {{ stage.planEnd || '—' }}
              </p>
            </div>
          </div>
          <el-empty v-else description="暂无阶段" :image-size="50" />
        </section>

        <section class="rps-section">
          <h4>项目成员（{{ detail.members?.length || 0 }}）</h4>
          <div v-if="detail.members?.length" class="rps-members">
            <span v-for="member in detail.members" :key="String(member.userId)" class="rps-member">
              <b :title="member.realName">{{ member.realName || '未知成员' }}</b>
              <small>{{ member.roleText || '成员' }}</small>
            </span>
          </div>
          <p v-else class="rps-empty">暂无项目成员</p>
        </section>
      </template>
    </div>
    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.project-summary {
  min-height: 120px;
  max-height: min(68vh, 640px);
  overflow-y: auto;
  padding-right: 4px;
}

.rps-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.rps-head-main {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}

.rps-head h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--pms-text);
}

.rps-code {
  flex: none;
  font-size: 11.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.rps-tags {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: none;
}

.rps-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  margin: 8px 0 10px;
  font-size: 12px;
  color: var(--pms-text-3);
}

.rps-section {
  margin-top: 16px;
}

.rps-section h4 {
  margin: 0 0 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--pms-text);
}

.rps-stages {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.rps-stage {
  padding: 9px 11px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
}

.rps-stage-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
  font-size: 12.5px;
}

.rps-stage-top b {
  overflow: hidden;
  font-weight: 600;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rps-stage-top span {
  flex: none;
  font-size: 12px;
  color: var(--pms-text-3);
}

.rps-stage-date {
  margin: 6px 0 0;
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.rps-members {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
  gap: 8px;
}

.rps-member {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 10px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
}

.rps-member b {
  overflow: hidden;
  font-size: 13px;
  font-weight: 500;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rps-member small {
  font-size: 11.5px;
  color: var(--pms-text-3);
}

.rps-empty {
  margin: 0;
  font-size: 13px;
  color: var(--pms-text-3);
}
</style>
