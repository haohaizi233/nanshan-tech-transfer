<script setup>
import { onMounted, ref } from 'vue'
import { useAbortable } from '../../../api/useAbortable'

const { run: runApi } = useAbortable()

const versions = ref(null)
const migrations = ref({ available: false, items: [] })
const loading = ref(false)
const errorMsg = ref('')

const fmtText = (v) => (!v || v === 'unreported' ? '未上报' : v === 'unverified' ? '未验证' : v)
const fmtTime = (v) => (v ? String(v).replace('T', ' ').slice(0, 19) : '-')

const loadData = async () => {
  loading.value = true
  errorMsg.value = ''
  try {
    const [v, m] = await Promise.all([
      runApi('/admin/system/versions'),
      runApi('/admin/system/migrations')
    ])
    if (v !== null) versions.value = v
    if (m !== null) migrations.value = m
  } catch (err) {
    errorMsg.value = err.message || '版本与迁移台账加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(loadData)
</script>

<template>
  <div class="maintenance-page">
    <div v-if="errorMsg" class="error-banner">
      <span>{{ errorMsg }}</span>
      <button type="button" @click="loadData">重试</button>
    </div>

    <section class="panel">
      <div class="panel-head">
        <h2>各端版本与 Schema 兼容性</h2>
        <button type="button" class="refresh-btn" :disabled="loading" @click="loadData">
          {{ loading ? '刷新中…' : '刷新' }}
        </button>
      </div>
      <div class="version-grid">
        <div class="v-item">
          <span class="v-label">业务后端版本</span>
          <strong class="v-val">{{ versions?.backend?.version || '未上报' }}</strong>
        </div>
        <div class="v-item">
          <span class="v-label">构建 Commit</span>
          <strong class="v-val">{{ fmtText(versions?.backend?.commit) }}</strong>
        </div>
        <div class="v-item">
          <span class="v-label">AI Agent 版本</span>
          <strong class="v-val">{{ fmtText(versions?.aiAgent) }}</strong>
        </div>
        <div class="v-item">
          <span class="v-label">Chat Worker 版本</span>
          <strong class="v-val">{{ fmtText(versions?.chatWorker) }}</strong>
        </div>
        <div class="v-item">
          <span class="v-label">Evaluation Worker 版本</span>
          <strong class="v-val">{{ fmtText(versions?.evalWorker) }}</strong>
        </div>
        <div class="v-item">
          <span class="v-label">管理端构建版本</span>
          <strong class="v-val">{{ fmtText(versions?.adminWeb) }}</strong>
        </div>
        <div class="v-item">
          <span class="v-label">H5 构建版本</span>
          <strong class="v-val">{{ fmtText(versions?.h5) }}</strong>
        </div>
        <div class="v-item">
          <span class="v-label">微信小程序版本</span>
          <strong class="v-val">{{ fmtText(versions?.miniapp) }}</strong>
        </div>
        <div class="v-item">
          <span class="v-label">数据库要求版本</span>
          <strong class="v-val">{{ versions?.requiredSchemaVersion || '未验证' }}</strong>
        </div>
        <div class="v-item">
          <span class="v-label">数据库实际版本</span>
          <strong class="v-val">{{ fmtText(versions?.actualSchemaVersion) }}</strong>
        </div>
        <div class="v-item">
          <span class="v-label">Schema 兼容状态</span>
          <strong class="v-val" :class="versions?.schemaCompatible ? 'ok' : 'warn'">
            {{ versions ? (versions.schemaCompatible ? '兼容' : '不兼容 / 未验证') : '未检测' }}
          </strong>
        </div>
        <div class="v-item">
          <span class="v-label">构建时间</span>
          <strong class="v-val">{{ fmtText(versions?.buildTime) }}</strong>
        </div>
      </div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <h2>数据库迁移台账（public.schema_migrations）</h2>
        <span class="note">共 {{ migrations.items?.length || 0 }} 条记录</span>
      </div>
      <SmartTable>
        <table>
          <thead>
            <tr>
              <th>迁移编号</th>
              <th>迁移名称</th>
              <th>执行状态</th>
              <th>执行时间</th>
              <th>校验和</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="loading && !migrations.items?.length">
              <td colspan="5" class="empty">加载中…</td>
            </tr>
            <tr v-else-if="!migrations.available">
              <td colspan="5" class="empty">当前数据库未初始化 schema_migrations 台账表</td>
            </tr>
            <tr v-else-if="!migrations.items?.length">
              <td colspan="5" class="empty">暂无迁移记录</td>
            </tr>
            <tr v-for="item in migrations.items" :key="item.version + item.name">
              <td>{{ item.version }}</td>
              <td>{{ item.name }}</td>
              <td>
                <span class="pill" :class="item.ok ? 'ok' : 'fail'">
                  {{ item.ok ? '成功' : '失败' }}
                </span>
              </td>
              <td>{{ fmtTime(item.appliedAt) }}</td>
              <td>{{ item.checksum || '-' }}</td>
            </tr>
          </tbody>
        </table>
      </SmartTable>
    </section>
  </div>
</template>

<style scoped>
.error-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
  padding: 10px 16px;
  border: 1px solid #fecdd3;
  border-radius: 8px;
  background: #fff1f2;
  color: #be123c;
  font-size: 13px;
}

.panel {
  margin-bottom: 16px;
  padding: 18px 0 10px;
  border: 1px solid #e5ebf3;
  border-radius: 10px;
  background: #ffffff;
}

.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 20px 14px;
}

.panel-head h2 {
  margin: 0;
  font-size: 15px;
  color: #1e293b;
}

.refresh-btn {
  padding: 6px 14px;
  border: 1px solid #dbe2ec;
  border-radius: 6px;
  background: #ffffff;
  color: #334155;
  font-size: 13px;
}

.note {
  color: #94a3b8;
  font-size: 12px;
}

.version-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  padding: 0 20px 10px;
}

.v-item {
  padding: 12px 14px;
  border: 1px solid #edf1f5;
  border-radius: 8px;
  background: #f8fafc;
}

.v-label {
  display: block;
  margin-bottom: 6px;
  color: #64748b;
  font-size: 12px;
}

.v-val {
  color: #0f172a;
  font-size: 14px;
}

.v-val.ok { color: #059669; }
.v-val.warn { color: #d97706; }

table th,
table td {
  height: 46px;
  padding: 0 12px;
  border-bottom: 1px solid #edf1f5;
  font-size: 13px;
  text-align: left;
  color: #334155;
}

table th {
  background: #f8fafc;
  color: #1e293b;
  font-weight: 600;
}

.empty {
  text-align: center !important;
  color: #94a3b8 !important;
  padding: 28px 0 !important;
}

.pill {
  display: inline-block;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
}

.pill.ok { background: #ecfdf5; color: #059669; }
.pill.fail { background: #fff1f2; color: #e11d48; }

@media (max-width: 1180px) {
  .version-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
