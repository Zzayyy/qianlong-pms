<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Search } from 'lucide-vue-next'
import {
  createProduct,
  deleteProduct,
  listProducts,
  productDetail,
  productProjectSummary,
  updateProduct,
  type ProductItem
} from '@/api'
import ProjectSummaryDialog from '@/components/ProjectSummaryDialog.vue'
import { useUserStore } from '@/stores/user'
import { PROJECT_STATUS, dictOf } from '@/utils/dict'

defineOptions({ name: 'ProductsPage' })

const store = useUserStore()
const route = useRoute()
const router = useRouter()
const canManage = computed(() => store.has('crm:product:manage'))

/** 产品类别（与后端 `_PRODUCT_CATEGORIES` 对齐，按业务线划分）。 */
const CATEGORY: Record<string, string> = {
  TRADITIONAL: '传统',
  ONLINE_TRADE: '网上交易',
  DERIVATIVE: '衍生品',
  HK_STOCK: '港股',
  VOCATIONAL_EDU: '职教',
  INVESTOR_EDU: '投教',
  COOP_INNOVATION: '合作创新项目',
  GROUP: '集团',
  PERSONAL: '个人',
  HAISHUN: '海顺',
  MARKET: '市场',
  LOGISTICS: '后勤',
  ADMIN: '管理',
  OTHER: '其他'
}
/** 旧类别只做展示兼容，不再出现在下拉里。 */
const LEGACY_CATEGORY: Record<string, string> = {
  SOFTWARE: '软件产品',
  HARDWARE: '硬件设备',
  SERVICE: '技术服务',
  SOLUTION: '解决方案'
}
/** 产品状态。 */
const STATUS: Record<string, { label: string; type: 'success' | 'info' }> = {
  ACTIVE: { label: '在用', type: 'success' },
  INACTIVE: { label: '停用', type: 'info' }
}
const UNIT_OPTIONS = ['套', '个', '台', '人天', '年', '次']

const rows = ref<ProductItem[]>([])
const total = ref(0)
const page = ref({ pageNum: 1, pageSize: 10 })
const loading = ref(false)
const keyword = ref('')
const filterCategory = ref('')
const filterStatus = ref('')
/** 产品列表默认只看自建新品；打开后展示禅道迁移的历史产品。 */
const showLegacy = ref(false)

const isNarrow = ref(false)
const syncWidth = () => {
  isNarrow.value = window.innerWidth <= 768
}

const editVisible = ref(false)
const saving = ref(false)
/** 产品说明字数下限（与后端 `_PRODUCT_DESC_MIN` 对齐）。 */
const DESC_MIN = 500
const DESC_MAX = 5000
const editForm = ref<any>({
  id: '',
  productName: '',
  category: 'TRADITIONAL',
  spec: '',
  unit: '套',
  description: '',
  status: 'ACTIVE',
  remark: ''
})

/** 只读详情：产品说明较长，列表不展开，点击整行查看完整内容。 */
const detailVisible = ref(false)
const detailLoading = ref(false)
const detailRow = ref<any>({})
const detailProjects = ref<any[]>([])
const openDetail = async (row: any) => {
  detailRow.value = { ...row }
  detailProjects.value = []
  detailVisible.value = true
  detailLoading.value = true
  try {
    const data = (await productDetail(String(row.id))) as any
    detailRow.value = { ...row, ...data }
    detailProjects.value = data?.projects || []
  } catch {
    // 详情接口失败时保留列表行字段，关联项目按空展示
    detailProjects.value = []
  } finally {
    detailLoading.value = false
  }
}
const projectSummaryVisible = ref(false)
const projectSummaryLoading = ref(false)
const projectSummaryDetail = ref<any>(null)

const goProject = async (item: any) => {
  const productId = String(detailRow.value?.id || '')
  const projectId = String(item?.id || '')
  if (!productId || !projectId) return
  projectSummaryDetail.value = null
  projectSummaryVisible.value = true
  projectSummaryLoading.value = true
  try {
    projectSummaryDetail.value = await productProjectSummary(productId, projectId)
  } catch {
    projectSummaryVisible.value = false
  } finally {
    projectSummaryLoading.value = false
  }
}

const categoryText = (value: string) => CATEGORY[value] || LEGACY_CATEGORY[value] || value || '—'
const statusMeta = (value: string) => STATUS[value] || { label: value || '—', type: 'info' as const }
const projectStatusMeta = (value: string) => dictOf(PROJECT_STATUS, value)

const load = async () => {
  loading.value = true
  try {
    const data = await listProducts({
      pageNum: page.value.pageNum,
      pageSize: page.value.pageSize,
      keyword: keyword.value.trim() || undefined,
      category: filterCategory.value || undefined,
      status: filterStatus.value || undefined,
      source: showLegacy.value ? undefined : 'LOCAL'
    })
    rows.value = (data.list || []) as ProductItem[]
    total.value = Number(data.total || 0)
  } finally {
    loading.value = false
  }
}

/** 筛选条件变化后回到第一页（服务端筛选，避免分页与总数不一致）。 */
const onSearch = () => {
  page.value.pageNum = 1
  load()
}

const resetFilters = () => {
  keyword.value = ''
  filterCategory.value = ''
  filterStatus.value = ''
  showLegacy.value = false
  onSearch()
}

const onSizeChange = () => {
  page.value.pageNum = 1
  load()
}

const openCreate = () => {
  editForm.value = {
    id: '',
    productName: '',
    category: 'TRADITIONAL',
    spec: '',
    unit: '套',
    description: '',
    status: 'ACTIVE',
    remark: ''
  }
  editVisible.value = true
}

const openEdit = (row: any) => {
  editForm.value = { ...row, description: row.description || '' }
  editVisible.value = true
}

const save = async () => {
  if (!String(editForm.value.productName || '').trim()) {
    ElMessage.warning('请填写产品名称')
    return
  }
  const description = String(editForm.value.description || '').trim()
  if (description.length < DESC_MIN) {
    ElMessage.warning(`产品说明至少 ${DESC_MIN} 字（当前 ${description.length} 字）`)
    return
  }
  if (description.length > DESC_MAX) {
    ElMessage.warning(`产品说明不能超过 ${DESC_MAX} 字`)
    return
  }
  saving.value = true
  try {
    const payload = { ...editForm.value, description }
    delete payload.id
    if (editForm.value.id) {
      await updateProduct(String(editForm.value.id), payload)
      ElMessage.success('产品已更新')
    } else {
      await createProduct(payload)
      ElMessage.success('产品已新增')
    }
    editVisible.value = false
    await load()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  } finally {
    saving.value = false
  }
}

const remove = async (row: any) => {
  try {
    await ElMessageBox.confirm(`确认删除产品「${row.productName}」？`, '删除产品', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await deleteProduct(String(row.id))
    ElMessage.success('产品已删除')
    await load()
  } catch {
    /* 错误提示由请求拦截器统一弹出 */
  }
}

onMounted(() => {
  syncWidth()
  window.addEventListener('resize', syncWidth)
  void load()
  // 工作台「新增产品」快捷入口：?create=1 直接打开新增弹窗
  if (String(route.query.create || '') === '1') {
    if (canManage.value) openCreate()
    const { create: _create, ...rest } = route.query
    void router.replace({ query: rest })
  }
})

onUnmounted(() => window.removeEventListener('resize', syncWidth))
</script>

<template>
  <div v-loading="loading" class="pms-page">
    <div class="pms-card">
      <div class="toolbar">
        <div class="toolbar-filters">
          <el-select
            v-model="filterCategory"
            class="filter-category"
            placeholder="全部类别"
            clearable
            @change="onSearch"
          >
            <el-option
              v-for="(label, value) in CATEGORY"
              :key="value"
              :label="label"
              :value="value"
            />
          </el-select>
          <el-select
            v-model="filterStatus"
            class="filter-status"
            placeholder="全部状态"
            clearable
            @change="onSearch"
          >
            <el-option
              v-for="(item, value) in STATUS"
              :key="value"
              :label="item.label"
              :value="value"
            />
          </el-select>
          <el-input
            v-model="keyword"
            class="filter-keyword"
            placeholder="按产品名称 / 编码 / 版本搜索"
            :prefix-icon="Search"
            clearable
            @keyup.enter="onSearch"
            @clear="onSearch"
          />
          <div class="filter-actions">
            <el-button type="primary" @click="onSearch">查询</el-button>
            <el-button @click="resetFilters">重置</el-button>
          </div>
        </div>
        <div class="toolbar-actions">
          <div class="legacy-switch">
            <el-switch v-model="showLegacy" @change="onSearch" />
            <span>显示禅道迁移</span>
          </div>
          <el-button
            v-if="canManage"
            type="primary"
            :icon="Plus"
            class="pms-create-btn"
            @click="openCreate"
          >
            新增产品
          </el-button>
        </div>
      </div>

      <el-table
        :data="rows"
        row-key="id"
        size="small"
        class="product-table"
        empty-text="暂无自建产品，打开「显示禅道迁移」可查看历史产品"
        @row-click="openDetail"
      >
        <el-table-column label="产品" min-width="220">
          <template #default="{ row }">
            <div class="product-cell">
              <span class="cell-main" :title="row.productName">{{ row.productName }}</span>
              <el-tag v-if="row.source === 'ZENTAO'" size="small" type="info" effect="plain">
                禅道迁移
              </el-tag>
            </div>
            <div class="cell-sub">{{ row.productCode }}</div>
          </template>
        </el-table-column>
        <el-table-column label="类别" width="110">
          <template #default="{ row }">
            <el-tag size="small" effect="plain">{{ categoryText(row.category) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="当前版本" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">{{ row.spec || '—' }}</template>
        </el-table-column>
        <el-table-column label="单位" width="80">
          <template #default="{ row }">{{ row.unit || '—' }}</template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="statusMeta(row.status).type">
              {{ statusMeta(row.status).label }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="关联项目" width="96" align="center">
          <template #default="{ row }">
            <el-button
              v-if="Number(row.projectCount || 0) > 0"
              link
              type="primary"
              size="small"
              @click.stop="openDetail(row)"
            >
              {{ row.projectCount }} 个
            </el-button>
            <span v-else class="muted-cell">—</span>
          </template>
        </el-table-column>
        <el-table-column
          label="备注"
          min-width="180"
          show-overflow-tooltip
          class-name="pms-mobile-hide"
        >
          <template #default="{ row }">{{ row.remark || '—' }}</template>
        </el-table-column>
        <el-table-column v-if="canManage" label="操作" width="130">
          <template #default="{ row }">
            <div class="row-actions" @click.stop>
              <el-button link type="primary" @click.stop="openEdit(row)">编辑</el-button>
              <el-button link type="danger" @click.stop="remove(row)">删除</el-button>
            </div>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination
        v-model:current-page="page.pageNum"
        v-model:page-size="page.pageSize"
        :total="total"
        :page-sizes="[10, 20, 50]"
        :layout="isNarrow ? 'prev, pager, next' : 'total, sizes, prev, pager, next'"
        @current-change="load"
        @size-change="onSizeChange"
      />
    </div>

    <el-dialog
      v-model="editVisible"
      :title="editForm.id ? '编辑产品' : '新增产品'"
      width="min(760px, 92vw)"
      class="product-dialog"
      :close-on-click-modal="false"
    >
      <el-form :model="editForm" label-width="84px" class="form-grid">
        <el-form-item label="产品名称" class="span-2">
          <el-input
            v-model="editForm.productName"
            maxlength="200"
            show-word-limit
            placeholder="如 网上交易终端"
          />
        </el-form-item>
        <el-form-item label="类别">
          <el-select v-model="editForm.category">
            <el-option
              v-for="(label, value) in CATEGORY"
              :key="value"
              :label="label"
              :value="value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="editForm.status">
            <el-option
              v-for="(item, value) in STATUS"
              :key="value"
              :label="item.label"
              :value="value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="当前版本">
          <el-input v-model="editForm.spec" maxlength="200" placeholder="如 V3.2 / 标准版" />
        </el-form-item>
        <el-form-item label="单位">
          <el-select
            v-model="editForm.unit"
            filterable
            allow-create
            default-first-option
            placeholder="选择或输入单位"
          >
            <el-option v-for="unit in UNIT_OPTIONS" :key="unit" :label="unit" :value="unit" />
          </el-select>
        </el-form-item>
        <el-form-item label="产品说明" class="span-2" required>
          <el-input
            v-model="editForm.description"
            type="textarea"
            :rows="12"
            resize="vertical"
            :maxlength="DESC_MAX"
            show-word-limit
            :placeholder="`产品定位、功能范围、适用场景、交付形态等，至少 ${DESC_MIN} 字`"
          />
          <p class="desc-tip">至少 {{ DESC_MIN }} 字，用于报价与方案时快速说明产品能力</p>
        </el-form-item>
        <el-form-item label="备注" class="span-2">
          <el-input
            v-model="editForm.remark"
            type="textarea"
            :rows="3"
            maxlength="2000"
            show-word-limit
            placeholder="适用范围 / 报价说明"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <!-- 只读详情：右侧抽屉，长说明与关联项目纵向滚动，列表保留在左侧便于连续对比 -->
    <el-drawer v-model="detailVisible" title="产品详情" size="min(720px, 94vw)" class="pms-drawer-flush">
      <div v-loading="detailLoading" class="product-detail">
        <div class="detail-head">
          <div>
            <h3>{{ detailRow.productName || '未命名产品' }}</h3>
            <p class="detail-meta">{{ detailRow.productCode }}</p>
          </div>
          <div class="detail-tags">
            <el-tag size="small" effect="plain">{{ categoryText(detailRow.category) }}</el-tag>
            <el-tag size="small" :type="statusMeta(detailRow.status).type">
              {{ statusMeta(detailRow.status).label }}
            </el-tag>
            <el-tag v-if="detailRow.source === 'ZENTAO'" size="small" type="info" effect="plain">
              禅道迁移
            </el-tag>
          </div>
        </div>
        <p class="detail-meta">
          当前版本 {{ detailRow.spec || '—' }} · 单位 {{ detailRow.unit || '—' }}
        </p>
        <h4 class="detail-title">产品说明</h4>
        <p class="detail-text">{{ detailRow.description || '暂无产品说明' }}</p>
        <template v-if="detailRow.remark">
          <h4 class="detail-title">备注</h4>
          <p class="detail-text">{{ detailRow.remark }}</p>
        </template>
        <h4 class="detail-title">关联项目（{{ detailProjects.length }}）</h4>
        <div v-if="detailProjects.length" class="product-projects">
          <div
            v-for="item in detailProjects"
            :key="String(item.id)"
            class="product-project-row"
            @click="goProject(item)"
          >
            <div class="project-row-main">
              <span class="project-row-name">{{ item.projectName || '未命名项目' }}</span>
              <span class="project-row-code">{{ item.projectCode }}</span>
            </div>
            <div class="project-row-meta">
              <el-tag size="small" :type="projectStatusMeta(item.status).type">
                {{ projectStatusMeta(item.status).label }}
              </el-tag>
              <span class="project-row-pm">负责人 {{ item.pmName || '—' }}</span>
            </div>
          </div>
        </div>
        <p v-else class="detail-empty">暂无关联项目</p>
      </div>
      <template #footer>
        <el-button @click="detailVisible = false">关闭</el-button>
      </template>
    </el-drawer>

    <!-- 关联项目摘要（只读弹窗：阶段 + 成员） -->
    <ProjectSummaryDialog
      v-model="projectSummaryVisible"
      :detail="projectSummaryDetail"
      :loading="projectSummaryLoading"
    />
  </div>
</template>

<style scoped>
.toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 12px;
}

.toolbar-filters {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  flex: 1 1 460px;
  min-width: 0;
}

.filter-keyword {
  flex: 1 1 240px;
  min-width: 180px;
  max-width: 360px;
}

.filter-category,
.filter-status {
  flex: 0 0 140px;
  width: 140px;
}

.legacy-switch {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex: 0 0 auto;
  font-size: 12.5px;
  color: var(--pms-text-2);
  white-space: nowrap;
  cursor: pointer;
}

.filter-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  white-space: nowrap;
}

.toolbar-actions {
  margin-left: auto;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.product-cell {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.product-cell .cell-main {
  min-width: 0;
}

.cell-main {
  overflow: hidden;
  font-weight: 500;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 整行可点进产品详情：光标 + 悬停高亮，替代单独的「查看」按钮 */
.product-table :deep(.el-table__row) {
  cursor: pointer;
}

.product-table .cell-main {
  transition: color 0.15s ease;
}

.product-table :deep(.el-table__body tr:hover) .cell-main {
  color: var(--pms-primary-deep);
}

.row-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.cell-sub {
  margin-top: 2px;
  font-size: 11.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 16px;
}

.form-grid .span-2 {
  grid-column: span 2;
}

.form-grid :deep(.el-form-item) {
  margin-bottom: 14px;
}

/* 只让弹窗表单内的控件占满栅格，避免把工具栏的筛选下拉也撑成整行 */
.form-grid :deep(.el-select),
.form-grid :deep(.el-input-number) {
  width: 100%;
}

.desc-tip {
  margin: 4px 0 0;
  font-size: 11.5px;
  color: var(--pms-text-3);
}

/* ---------------- 产品详情（右侧抽屉，全局把 drawer body 内边距归零，这里补回来） ---------------- */
.product-detail {
  padding: 16px 24px 24px;
}

.product-detail .detail-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.product-detail h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--pms-text);
}

.product-detail .detail-meta {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--pms-text-3);
}

.product-detail .detail-tags {
  flex: none;
  display: flex;
  align-items: center;
  gap: 6px;
}

.detail-title {
  margin: 16px 0 6px;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--pms-text);
}

.detail-text {
  margin: 0;
  font-size: 13px;
  line-height: 1.75;
  color: var(--pms-text-2);
  white-space: pre-wrap;
  word-break: break-word;
}

.detail-empty {
  margin: 0;
  font-size: 12.5px;
  color: var(--pms-text-3);
}

.muted-cell {
  font-size: 12px;
  color: var(--pms-text-3);
}

.product-projects {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.product-project-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid var(--pms-line);
  border-radius: 8px;
  background: #fafbfe;
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.product-project-row:hover {
  border-color: var(--pms-primary);
  background: #f7faff;
}

.project-row-main {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.project-row-name {
  overflow: hidden;
  font-size: 13px;
  font-weight: 500;
  color: var(--pms-text);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.project-row-code {
  flex: none;
  font-size: 11.5px;
  color: var(--pms-text-3);
  font-variant-numeric: tabular-nums;
}

.project-row-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: none;
}

.project-row-pm {
  font-size: 12px;
  color: var(--pms-text-2);
}

:deep(.el-pagination) {
  margin-top: 16px;
  justify-content: flex-end;
  flex-wrap: wrap;
  row-gap: 8px;
}

@media (max-width: 768px) {
  .product-detail {
    padding: 12px 16px 20px;
  }

  .toolbar-filters {
    flex: 1 1 100%;
  }

  .filter-keyword,
  .filter-category,
  .filter-status {
    flex: 1 1 100%;
    width: 100%;
    max-width: none;
  }

  .legacy-switch {
    flex: 1 1 100%;
  }

  .filter-actions {
    width: 100%;
    margin-left: 0;
    justify-content: flex-end;
  }

  .toolbar-actions {
    width: 100%;
    margin-left: 0;
  }

  .toolbar-actions :deep(.el-button) {
    width: 100%;
  }

  .form-grid {
    grid-template-columns: 1fr;
  }

  .form-grid .span-2 {
    grid-column: auto;
  }
}
</style>

<style>
/* 说明框加高后，矮屏上让弹窗内容内部滚动，避免底部按钮被挤出视口 */
.product-dialog .el-dialog__body {
  max-height: 66vh;
  overflow-y: auto;
}
</style>
