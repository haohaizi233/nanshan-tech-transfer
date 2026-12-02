<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../../../api/client'
import { useAbortable } from '../../../api/useAbortable'
import { alertDialog } from '../../../utils/appDialog.js'
import {
  formatCheckTime,
  formatDetailKey,
  formatDetailValue,
  formatMetricValue,
  resolveWechatCardState,
} from '../../../utils/opsLabels.js'

const services = {
  sendcloud_sms: { icon: 0, description: '短信发送与验证码服务' },
  sendcloud_email: { icon: 1, description: '企业级邮件发送服务' },
  wechat_auth: { icon: 2, description: '微信小程序登录与身份绑定' },
  ai_model_service: { icon: 3, description: '大模型与智能体服务' },
  redis: { icon: 4, description: '缓存加速与业务风控支持' },
  file_storage: { icon: 5, description: '媒体文件与业务附件存储' },
}

const symbols = {
  document: 'M5 3h9l3 3v11H5z M8 8h6 M8 11h6 M8 14h4',
  stack: 'M10 3l8 4-8 4-8-4z M2 10l8 4 8-4 M2 13l8 4 8-4',
  envelope: 'M3 4h14v12H3z M3 5l7 6 7-6',
  activity: 'M1 10h5l2-6 3 12 2-6h6',
  bars: 'M4 16V9 M10 16V6 M16 16V3',
  info: 'M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0z M10 9v5 M10 6h.01',
  shield: 'M10 2l7 3v5c0 4-4 6-7 8-3-2-7-4-7-8V5z M7 10l2 2 4-4',
  power: 'M10 2v7 M5 5a7 7 0 1 0 10 0',
}
const fieldSymbols = {
  acceptedToday: 'bars', failedToday: 'info', verifiedToday: 'shield',
  credentialsConfigured: 'stack', smtpHost: 'envelope', smtpPort: 'stack',
  tlsMode: 'stack', miniappConfigured: 'envelope', webConfigured: 'envelope',
  appidMasked: 'envelope', secretConfigured: 'shield', miniappEnabled: 'power',
  wechatHealthStatus: 'activity', loginToday: 'bars', loginSuccessToday: 'shield',
  loginFailedToday: 'info', boundUsers: 'stack',
  enabled: 'power', configured: 'stack', agentConfigured: 'shield', featureEnabled: 'bars',
}

const { run: runApi } = useAbortable()
const items = ref([])
const loading = ref(true)
const loadError = ref('')
const checking = ref({})
const checkResults = ref({})

const cards = computed(() => items.value.map(item => {
  const service = services[item.id] || {}
  if (item.id === 'wechat_auth') {
    const latestCheck = checkResults.value[item.id] || null
    const wxState = resolveWechatCardState(item, latestCheck, Boolean(checking.value[item.id]))
    const d = item.details || {}
    const m = item.metrics || {}
    const h = latestCheck || item.health || {}
    const configRows = [
      ['appidMasked', d.appidMasked || '未配置'],
      ['secretConfigured', d.secretConfigured ? '已安全配置' : '未配置'],
      ['miniappEnabled', !item.configured ? '未配置' : item.enabled ? '已启用' : '未启用'],
      ['webConfigured', d.webEnabled ? '已启用' : '暂未接入'],
      ['wechatHealthStatus', wxState.verifyLabel],
    ]
    const metricRows = [
      ['loginToday', formatMetricValue(m.loginToday)],
      ['loginSuccessToday', formatMetricValue(m.loginSuccessToday)],
      ['loginFailedToday', formatMetricValue(m.loginFailedToday)],
      ['boundUsers', formatMetricValue(m.boundUsers)],
    ]
    return {
      ...item,
      ...service,
      wxState,
      latestHealth: h,
      details: configRows,
      delivery: metricRows,
    }
  }
  const rows = Object.entries(item.details || {})
  if (item.id === 'sendcloud_sms') rows.unshift(['模板', item.summary?.replace(/^模板\s+/, '')])
  if (item.id === 'ai_model_service') rows.unshift(['内部 Agent 已配置', item.configured])
  if (item.id === 'redis') rows.push(['configured', item.configured])
  if (item.id === 'file_storage') rows.unshift([item.summary || '存储目录', item.details?.rootPath])
  const delivery = rows.filter(([key]) => ['acceptedToday', 'failedToday', 'verifiedToday'].includes(key))
  return {
    ...item,
    ...service,
    details: rows.filter(row => !delivery.includes(row)),
    delivery,
  }
}))

async function loadList() {
  loading.value = true
  loadError.value = ''
  try {
    const data = await runApi('/admin/system/integrations')
    if (data !== null) items.value = data.list || []
  } catch (error) {
    loadError.value = error.message || '服务列表加载失败'
  } finally {
    loading.value = false
  }
}

async function runCheck(item) {
  if (checking.value[item.id]) return
  checking.value[item.id] = true
  try {
    checkResults.value[item.id] = await api(`/admin/system/integrations/${item.id}/check`, { method: 'POST' })
  } catch (error) {
    await alertDialog(error.message || '检测失败')
  } finally {
    delete checking.value[item.id]
  }
}

function showWechatSetup() {
  return alertDialog({
    title: '配置微信身份认证',
    message: '请联系部署管理员，在服务端配置小程序或网页授权的 AppID 和对应凭证。配置生效后，点击页面下方的「刷新」查看状态。',
  })
}

onMounted(loadList)
</script>

<template>
  <div class="integrations-page" :aria-busy="loading">
    <header class="integration-hero">
      <span class="hero-icon" aria-hidden="true"></span>
      <div>
        <h1>第三方服务</h1>
        <p>配置与管理系统所依赖的第三方服务，包括短信、邮件、身份认证、AI 服务、缓存与存储等。</p>
      </div>
    </header>

    <slot name="module-navigation" />

    <p v-if="loadError" class="page-message" role="alert">{{ loadError }}</p>
    <section v-if="cards.length" class="cards-grid" aria-label="第三方服务列表">
      <article v-for="item in cards" :key="item.id" class="service-card" :class="item.id" :style="{ '--art-index': item.icon ?? 0 }">
        <header class="service-header">
          <span class="service-icon" aria-hidden="true"></span>
          <div class="service-heading">
            <h2>{{ item.name }}</h2>
            <p>{{ item.provider }} <template v-if="item.description"><span aria-hidden="true">·</span> {{ item.description }}</template></p>
          </div>
          <span v-if="item.icon !== undefined" class="service-motif" aria-hidden="true"></span>
          <span v-if="item.id === 'wechat_auth'" class="status" :class="item.wxState.tone">
            <svg v-if="item.wxState.tone === 'success'" viewBox="0 0 16 16" aria-hidden="true">
              <circle cx="8" cy="8" r="8" fill="#08c552" />
              <path d="m4.2 8 2.5 2.4 5-5" fill="none" stroke="white" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
            <i v-else aria-hidden="true"></i>
            {{ item.wxState.label }}
          </span>
          <span v-else class="status" :class="{ active: item.enabled && item.configured }">
            <svg v-if="item.enabled && item.configured" viewBox="0 0 16 16" aria-hidden="true">
              <circle cx="8" cy="8" r="8" fill="#08c552" />
              <path d="m4.2 8 2.5 2.4 5-5" fill="none" stroke="white" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
            <i v-else aria-hidden="true"></i>
            {{ !item.configured ? '未配置' : item.enabled ? '已启用' : '未启用' }}
          </span>
        </header>

        <p v-if="item.id === 'wechat_auth' && !item.configured" class="service-notice">
          <svg viewBox="0 0 20 20" aria-hidden="true"><path :d="symbols.info" /></svg>
          {{ item.summary }}
        </p>

        <div class="service-data" :class="{ 'has-delivery': item.delivery.length }">
          <dl v-for="(rows, index) in (item.delivery.length ? [item.details, item.delivery] : [item.details])" :key="index" class="data-list">
            <div v-for="[key, value] in rows" :key="key" class="data-row" :class="{ 'is-muted-row': key === 'webConfigured' && value === '暂未接入' }">
              <dt>
                <svg viewBox="0 0 20 20" aria-hidden="true"><path :d="symbols[fieldSymbols[key] || 'document']" /></svg>
                {{ formatDetailKey(key) }}
              </dt>
              <dd>{{ formatDetailValue(value) }}</dd>
            </div>
          </dl>
        </div>

        <footer class="service-actions" :class="{ 'at-card-bottom': item.id !== 'wechat_auth' && !checkResults[item.id] }">
          <span v-if="item.id === 'wechat_auth'" class="check-result wx-meta" role="status">
            <span>最近检测：{{ formatCheckTime(item.latestHealth?.lastCheckedAt || item.latestHealth?.checkedAt) }}</span>
            <span>响应耗时：{{ item.latestHealth?.latencyMs != null ? `${item.latestHealth.latencyMs} ms` : '—' }}</span>
            <span v-if="checkResults[item.id]?.message" class="wx-check-msg">{{ checkResults[item.id].message }}</span>
          </span>
          <span v-else-if="checkResults[item.id]" class="check-result" role="status">{{ checkResults[item.id].message }}</span>
          <button v-if="item.id === 'wechat_auth' && !item.configured" type="button" class="service-button outline" @click="showWechatSetup">
            <span class="setup-icon" aria-hidden="true"></span>去配置
          </button>
          <button v-else type="button" class="service-button" :disabled="checking[item.id]" :title="`${item.name}连接检测`" @click="runCheck(item)">
            <svg viewBox="0 0 20 20" aria-hidden="true"><path :d="symbols.activity" /></svg>
            {{ checking[item.id] ? '检测中…' : '连接检测' }}
          </button>
        </footer>
      </article>
    </section>
    <p v-else-if="!loadError" class="page-message" role="status">
      {{ loading ? '正在加载服务配置…' : '暂无第三方服务配置' }}
    </p>

    <footer class="page-actions">
      <span>连接检测不会发送短信或邮件</span>
      <button type="button" :disabled="loading" @click="loadList">{{ loading ? '刷新中…' : '刷新' }}</button>
    </footer>
  </div>
</template>

<style scoped>
.integrations-page {
  --service-ink: #101d3b;
  --service-muted: #3b5279;
  position: relative;
  padding: 0 22px 0 30px;
  color: var(--service-ink);
}

.integration-hero {
  display: flex;
  align-items: flex-start;
  gap: 19px;
  min-height: 129px;
  margin-right: -22px;
  padding: 30px min(27%, 400px) 26px 14px;
  background: url('../../../assets/integrations/server-hero.png') right 19px top -4px / 475px 167px no-repeat;
}

.integration-hero h1 {
  margin: 0 0 5px;
  color: #0a1c45;
  font-size: 29px;
  line-height: 1.22;
}

.integration-hero p {
  margin: 0;
  color: #3a5685;
  font-size: 15px;
  line-height: 1.6;
}

.hero-icon {
  flex: 0 0 58px;
  height: 58px;
  margin-top: 3px;
  border-radius: 14px;
  background: linear-gradient(150deg, #2b9dff, #0860f3);
  box-shadow: 0 6px 11px #3679eb37, inset 0 1px 1px #b9e1ff99;
}

.hero-icon::before,
.setup-icon::before {
  content: '';
  display: block;
  width: 35px;
  height: 35px;
  margin: auto;
  background: url('../../../assets/integrations/service-icons.png') -210px 0 / 245px 35px no-repeat;
}

.hero-icon::before {
  margin-top: 11px;
}

.cards-grid {
  display: grid;
  grid-template-columns: .955fr 1fr;
  gap: 15.5px 17px;
}

.service-card {
  position: relative;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 207px;
  padding: 8px 8px 16px;
  border: 1px solid #f7fbff;
  border-radius: 19px;
  background: linear-gradient(125deg, #ffffffd9, #f4f8fff7);
  box-shadow: 0 11px 21px -10px #82a9e676, inset 0 0 0 1px #fff9;
}

.sendcloud_sms,
.sendcloud_email {
  min-height: 254px;
}

.wechat_auth,
.ai_model_service {
  min-height: 233px;
}

.service-header {
  position: relative;
  display: flex;
  min-height: 75px;
  align-items: center;
  gap: 17px;
  padding: 4px 12px 8px 13px;
  overflow: hidden;
  border-bottom: 1px solid #dce8fc;
  border-radius: 18px 18px 21px 21px;
  background: linear-gradient(115deg, #f6faff62 23%, #dfebfee0 73%, #eff5ff5c 100%);
}

.service-icon {
  z-index: 1;
  display: grid;
  flex: 0 0 62px;
  height: 62px;
  place-items: center;
  border-radius: 17px;
  background: linear-gradient(140deg, #e4effe, #edf6ff);
  box-shadow: 0 5px 9px #2d79db21, inset 0 0 0 1px #dae9fa;
}

.service-icon::before {
  content: '';
  width: 50px;
  height: 50px;
  background: url('../../../assets/integrations/service-icons.png') calc(var(--art-index) * -50px) 0 / 350px 50px no-repeat;
}

.redis .service-icon {
  background: linear-gradient(140deg, #fdf4f4, #fae9eb);
}

.service-heading {
  z-index: 1;
  flex: 1;
  min-width: 0;
}

.service-heading h2 {
  margin: 0 0 3px;
  color: #0c1935;
  font-size: 18px;
  line-height: 1.35;
}

.service-heading p {
  margin: 0;
  color: #364e75;
  font-size: 13px;
  line-height: 1.4;
}

.service-heading p span {
  margin: 0 6px;
}

.service-motif {
  position: absolute;
  right: 23%;
  bottom: -3px;
  width: 84px;
  height: 72px;
  background: url('../../../assets/integrations/service-motifs.png') calc(var(--art-index) * -84px) 0 / 504px 72px no-repeat;
  opacity: .78;
}

.status {
  z-index: 1;
  display: inline-flex;
  flex: none;
  align-self: flex-start;
  align-items: center;
  gap: 6px;
  margin-top: 11px;
  padding: 4px 12px;
  border: 1px solid #c9d7ec;
  border-radius: 999px;
  background: linear-gradient(#f5f8fd, #e6ecf7);
  color: #3c4c69;
  font-size: 14px;
  font-weight: 700;
  line-height: 20px;
  white-space: nowrap;
}

.status i {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: #71809b;
}

.status svg {
  width: 16px;
  height: 16px;
}

.status.active,
.status.success {
  border-color: #a6efd2;
  background: linear-gradient(#e4fff4, #bcf4e0);
  color: #007b3c;
}

.status.info {
  border-color: #b7d3ff;
  background: linear-gradient(#edf5ff, #dbeaff);
  color: #1659c7;
}

.status.info i {
  background: #2563eb;
}

.status.warning {
  border-color: #fed7aa;
  background: linear-gradient(#fff7ed, #ffedd5);
  color: #c2410c;
}

.status.warning i {
  background: #ea580c;
}

.status.danger {
  border-color: #fecdd3;
  background: linear-gradient(#fff1f2, #ffe4e6);
  color: #be123c;
}

.status.danger i {
  background: #e11d48;
}

.is-muted-row dd {
  color: #64748b;
  font-weight: 500;
}

.wx-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  color: #4f668b;
}

.wx-check-msg {
  color: #1659c7;
  font-weight: 600;
}

.service-notice {
  display: flex;
  align-items: center;
  gap: 15px;
  min-height: 38px;
  margin: 5px 18px 3px 16px;
  padding: 6px 16px;
  border-radius: 9px;
  background: #eaf1fd;
  color: #3c577f;
  font-size: 13px;
}

.service-data {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  padding: 5px 26px 0 24px;
}

.service-data.has-delivery {
  grid-template-columns: 1fr 1fr;
  padding-top: 14px;
}

.data-list {
  max-width: 50%;
  min-width: 0;
  margin: 0;
}

.has-delivery .data-list {
  max-width: none;
}

.has-delivery .data-list + .data-list {
  padding-left: 30px;
  border-left: 1px solid #dce7f8;
}

.sendcloud_email .service-data.has-delivery {
  grid-template-columns: 52% 48%;
}

.sendcloud_email .data-list:first-child .data-row {
  grid-template-columns: 132px minmax(0, 1fr);
  padding-block: 2px;
}

.ai_model_service .data-row,
.file_storage .data-row {
  grid-template-columns: minmax(0, 1fr) 40px;
}

.file_storage .data-list {
  max-width: 290px;
}

.file_storage .data-row {
  grid-template-columns: minmax(0, 1fr) 71px;
}

.data-row {
  display: grid;
  grid-template-columns: minmax(115px, 2fr) minmax(0, 1fr);
  align-items: baseline;
  gap: 8px;
  min-height: 29px;
  padding: 4px 0;
  border-bottom: 1px solid #eaf0fa;
  font-size: 13px;
  line-height: 1.38;
}

.has-delivery .data-row {
  grid-template-columns: minmax(96px, 112px) minmax(0, 1fr);
  min-height: 0;
  border: 0;
}

.has-delivery .data-row,
.ai_model_service .data-row {
  padding-bottom: 2px;
}

.has-delivery .data-list + .data-list .data-row {
  grid-template-columns: 1fr auto;
}

.has-delivery .data-list + .data-list dd {
  text-align: right;
}

.data-row dt {
  display: flex;
  align-items: center;
  gap: 12px;
  color: #354766;
}

.data-row dd {
  min-width: 0;
  margin: 0;
  overflow-wrap: anywhere;
  font-weight: 600;
}

.service-notice svg,
.data-row svg,
.service-button svg {
  flex: 0 0 17px;
  width: 17px;
  height: 17px;
  fill: none;
  stroke: #4674c4;
  stroke-width: 1.65;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.service-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  margin-top: auto;
  padding: 0 11px 0 24px;
}

.at-card-bottom {
  position: absolute;
  right: 8px;
  bottom: 16px;
}

.service-button {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  gap: 9px;
  min-width: 136px;
  min-height: 36px;
  padding: 4px 14px;
  border: 1px solid #1878fd;
  border-radius: 10px;
  background: linear-gradient(150deg, #21a5ff -12%, #056bfc 55%, #0041f5);
  box-shadow: 0 7px 14px #3576e72c, inset 0 1px 1px #99d1ff60;
  color: #fff;
  font-size: 14px;
  font-weight: 700;
}

.service-button:hover {
  filter: brightness(1.07);
}

.service-button:disabled {
  opacity: .65;
  cursor: wait;
}

.service-button svg {
  flex-basis: 20px;
  width: 20px;
  height: 20px;
  stroke: currentColor;
}

.service-button.outline {
  min-width: 126px;
  border-color: #8cb9ff;
  background: linear-gradient(#f8fcff, #e4eeff);
  color: #0762f5;
}

.setup-icon {
  display: block;
  background: #0865fc;
  mask: url('../../../assets/integrations/service-icons.png') -120px 0 / 140px 20px no-repeat;
}

.setup-icon::before {
  width: 20px;
  height: 20px;
  background: none;
}

.check-result {
  margin-right: auto;
  color: #244979;
  font-size: 12px;
}

.page-message {
  padding: 18px 22px;
  border-radius: 14px;
  background: #f7faff;
  color: var(--service-muted);
}

.page-actions {
  display: flex;
  min-height: 32px;
  align-items: center;
  justify-content: space-between;
  padding: 0 5px;
  color: #4f668b;
  font-size: 11px;
}

.page-actions button {
  border: 0;
  background: none;
  color: #235ead;
}

@media (max-width: 1350px) {
  .service-motif { opacity: .35; }
  .service-header { gap: 10px; }
  .service-data { padding-inline: 15px; }
  .has-delivery .data-list + .data-list { padding-left: 12px; }
  .data-list { max-width: 75%; }
  .data-row dt { gap: 7px; }
  .service-actions.at-card-bottom { position: static; padding-top: 8px; }
}

@media (max-width: 1170px) {
  .cards-grid { grid-template-columns: 1fr; }
  .integration-hero { background-size: 360px auto; }
  .integration-hero p { max-width: 500px; }
}
</style>
