<template>
  <div class="ac-mask" @click.self="$emit('close')">
    <div class="ac-modal">
      <div class="ac-hdr">
        <div class="ac-title">提醒中心 <span v-if="unread" class="ac-unread">{{ unread }}</span></div>
        <button class="ac-x" @click="$emit('close')">×</button>
      </div>

      <div class="ac-tabs">
        <button :class="{ active: tab === 'events' }" @click="tab = 'events'; loadEvents()">提醒事件</button>
        <button :class="{ active: tab === 'rules' }" @click="tab = 'rules'; loadRules()">规则管理</button>
        <button v-if="isAdmin" :class="{ active: tab === 'channels' }" @click="tab = 'channels'; loadChannels()">通知渠道</button>
      </div>

      <div v-if="error" class="ac-error">{{ error }}</div>

      <!-- Events -->
      <div v-if="tab === 'events'" class="ac-pane">
        <div class="ac-bar">
          <span class="ac-hint">未读 {{ unread }} 条 · 每 60 秒自动评估（非交易时段 5 分钟）</span>
          <div class="ac-bar-actions">
            <button v-if="isAdmin" class="ac-btn" @click="scanNow" :disabled="scanning">{{ scanning ? '检查中...' : '立即检查' }}</button>
            <button class="ac-btn" @click="readAll" :disabled="!unread">全部标记已读</button>
          </div>
        </div>
        <div v-if="!events.length" class="ac-empty">暂无提醒事件</div>
        <div v-else class="ac-list">
          <div v-for="e in events" :key="e.id" class="ac-event" :class="{ unread: !e.read }" @click="readOne(e)">
            <div class="ac-event-top">
              <span class="ac-dot" v-if="!e.read"></span>
              <strong>{{ e.rule_name || ('规则 #' + e.rule_id) }}</strong>
              <span class="ac-time">{{ e.triggered_at }}</span>
            </div>
            <div class="ac-msg">{{ e.message }}</div>
            <div class="ac-meta">
              {{ e.stock_code }} · {{ e.market }}
              <span v-if="hasChannelSuccess(e.channel_status)" class="ac-status">已推送</span>
            </div>
          </div>
        </div>
      </div>

      <!-- Rules -->
      <div v-if="tab === 'rules'" class="ac-pane">
        <div class="ac-bar">
          <span class="ac-hint">仅在条件从“不满足”变为“满足”时触发，冷却期内不重复提醒</span>
          <button class="ac-btn ac-btn--primary" @click="openRuleModal">+ 新建规则</button>
        </div>
        <div v-if="!rules.length" class="ac-empty">暂无提醒规则</div>
        <div v-else class="ac-list">
          <div v-for="r in rules" :key="r.id" class="ac-rule">
            <div class="ac-rule-main">
              <div class="ac-rule-title">
                <strong>{{ r.name }}</strong>
                <span class="ac-tag">{{ r.stock_code }} · {{ r.market }}</span>
                <span class="ac-tag" :class="{ off: !r.enabled }">{{ r.enabled ? '启用' : '停用' }}</span>
              </div>
              <div class="ac-rule-desc">{{ describeRule(r) }} · 冷却 {{ Math.round(r.cooldown_secs / 60) }} 分钟</div>
              <div class="ac-meta" v-if="r.last_triggered_at">上次触发：{{ r.last_triggered_at }}</div>
            </div>
            <div class="ac-rule-ops">
              <button class="ac-btn" @click="toggleRule(r)">{{ r.enabled ? '停用' : '启用' }}</button>
              <button class="ac-btn danger" @click="removeRule(r)">删除</button>
            </div>
          </div>
        </div>
      </div>

      <!-- Channels -->
      <div v-if="tab === 'channels' && isAdmin" class="ac-pane">
        <div class="ac-bar">
          <span class="ac-hint">企业微信群机器人 Webhook（仅管理员配置）</span>
        </div>
        <div class="ac-add-channel">
          <input v-model.trim="channelName" placeholder="渠道名称，如：股票提醒群" />
          <input v-model.trim="channelUrl" placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=..." />
          <button class="ac-btn ac-btn--primary" @click="addChannel">添加</button>
        </div>
        <div v-if="!channels.length" class="ac-empty">尚未配置通知渠道</div>
        <div v-else class="ac-list">
          <div v-for="ch in channels" :key="ch.id" class="ac-rule">
            <div class="ac-rule-main">
              <div class="ac-rule-title">
                <strong>{{ ch.name }}</strong>
                <span class="ac-tag">企业微信</span>
                <span class="ac-tag" :class="{ off: !ch.enabled }">{{ ch.enabled ? '启用' : '停用' }}</span>
              </div>
              <div class="ac-meta">{{ ch.webhook_url_masked }}</div>
            </div>
            <div class="ac-rule-ops">
              <button class="ac-btn" @click="testChannel(ch)">测试</button>
              <button class="ac-btn" @click="toggleChannel(ch)">{{ ch.enabled ? '停用' : '启用' }}</button>
              <button class="ac-btn danger" @click="removeChannel(ch)">删除</button>
            </div>
          </div>
        </div>
      </div>

      <!-- Rule modal -->
      <div v-if="showRuleModal" class="ac-submask" @click.self="showRuleModal = false">
        <div class="ac-submodal">
          <div class="ac-subhdr">
            <h3>新建提醒规则</h3>
            <button @click="showRuleModal = false">×</button>
          </div>
          <div class="ac-form">
            <label>名称<input v-model.trim="ruleForm.name" placeholder="可选，默认自动生成" /></label>
            <label>股票代码<input v-model.trim="ruleForm.stock_code" placeholder="600519 / 00700 / AAPL" /></label>
            <label>市场
              <select v-model="ruleForm.market">
                <option value="A">A 股</option><option value="HK">港股</option><option value="US">美股</option>
              </select>
            </label>
            <label>提醒类型
              <select v-model="ruleForm.rule_type">
                <option v-for="t in RULE_OPTIONS" :key="t.value" :value="t.value">{{ t.label }}</option>
              </select>
            </label>
            <label v-if="needsThreshold">阈值<input v-model.number="ruleForm.threshold" type="number" step="any" /></label>
            <label v-if="ruleForm.rule_type === 'price_vs_ma'">均线
              <select v-model="ruleForm.ma">
                <option value="ma5">MA5</option><option value="ma20">MA20</option>
                <option value="ma60">MA60</option><option value="ma120">MA120</option>
              </select>
            </label>
            <label v-if="ruleForm.rule_type === 'price_vs_ma'">方向
              <select v-model="ruleForm.ma_direction">
                <option value="above">站上</option><option value="below">跌破</option>
              </select>
            </label>
            <label v-if="ruleForm.rule_type === 'score_above'">模型
              <select v-model="ruleForm.model">
                <option value="factor">全因子</option>
                <option value="factor_star50">科创50因子</option>
                <option value="theme_3chain">三链主题</option>
                <option value="lgbm_ai">LightGBM</option>
                <option value="gnn_ai">GNN</option>
              </select>
            </label>
            <label v-if="ruleForm.rule_type === 'hmm_signal'">信号
              <select v-model="ruleForm.hmm_signal">
                <option value="buy">买入</option><option value="sell">卖出</option><option value="hold">持有</option>
              </select>
            </label>
            <label>冷却（分钟）<input v-model.number="ruleForm.cooldown_min" type="number" min="0" /></label>
          </div>
          <div v-if="ruleError" class="ac-error">{{ ruleError }}</div>
          <div class="ac-subft">
            <button class="ac-btn" @click="showRuleModal = false">取消</button>
            <button class="ac-btn ac-btn--primary" @click="submitRule">保存</button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import {
  fetchAlertEvents, fetchAlertSummary, markAlertRead, markAllAlertsRead,
  fetchAlertRules, createAlertRule, updateAlertRule, deleteAlertRule, scanAlertsNow,
  fetchNotificationChannels, createNotificationChannel, updateNotificationChannel,
  deleteNotificationChannel, testNotificationChannel,
} from '../api/index.js'

defineProps({ isAdmin: { type: Boolean, default: false } })
const emit = defineEmits(['close', 'refresh'])

const RULE_OPTIONS = [
  { value: 'price_above', label: '价格突破阈值' },
  { value: 'price_below', label: '价格跌破阈值' },
  { value: 'change_pct_above', label: '涨幅达到阈值' },
  { value: 'change_pct_below', label: '跌幅达到阈值' },
  { value: 'price_vs_ma', label: '价格站上/跌破均线' },
  { value: 'rsi_above', label: 'RSI 高于阈值' },
  { value: 'rsi_below', label: 'RSI 低于阈值' },
  { value: 'score_above', label: '量化评分高于阈值' },
  { value: 'hmm_signal', label: 'HMM 出现指定信号' },
  { value: 'risk_score_above', label: '市场风险分高于阈值' },
]
const THRESHOLD_TYPES = new Set(['price_above','price_below','change_pct_above','change_pct_below','rsi_above','rsi_below','score_above','risk_score_above'])

const tab = ref('events')
const error = ref('')
const unread = ref(0)
const events = ref([])
const rules = ref([])
const channels = ref([])
const scanning = ref(false)
const showRuleModal = ref(false)
const ruleError = ref('')
const channelName = ref('')
const channelUrl = ref('')
const ruleForm = reactive({
  name: '', stock_code: '', market: 'A', rule_type: 'price_above',
  threshold: null, ma: 'ma20', ma_direction: 'above', model: 'factor',
  hmm_signal: 'buy', cooldown_min: 30,
})
const needsThreshold = computed(() => THRESHOLD_TYPES.has(ruleForm.rule_type))

async function loadSummary() {
  try {
    const res = await fetchAlertSummary()
    unread.value = res.data?.unread || 0
  } catch {}
}
async function loadEvents() {
  error.value = ''
  try {
    const res = await fetchAlertEvents({ limit: 100 })
    events.value = res.data || []
    await loadSummary()
  } catch (e) { error.value = e.response?.data?.detail || '加载提醒事件失败' }
}
async function loadRules() {
  error.value = ''
  try {
    const res = await fetchAlertRules()
    rules.value = res.data || []
  } catch (e) { error.value = e.response?.data?.detail || '加载规则失败' }
}
async function loadChannels() {
  error.value = ''
  try {
    const res = await fetchNotificationChannels()
    channels.value = res.data || []
  } catch (e) { error.value = e.response?.data?.detail || '加载渠道失败' }
}
async function readOne(e) {
  if (e.read) return
  try {
    await markAlertRead(e.id)
    e.read = true
    await loadSummary()
    emit('refresh')
  } catch {}
}
async function readAll() {
  try {
    await markAllAlertsRead()
    events.value.forEach(e => { e.read = true })
    unread.value = 0
    emit('refresh')
  } catch (e) { error.value = e.response?.data?.detail || '操作失败' }
}
async function scanNow() {
  scanning.value = true
  try {
    await scanAlertsNow()
    await loadEvents()
  } catch (e) { error.value = e.response?.data?.detail || '检查失败' }
  finally { scanning.value = false }
}

function hasChannelSuccess(raw) {
  try { return JSON.parse(raw || '[]').some(x => x.ok) } catch { return false }
}

function describeRule(r) {
  const p = r.params || {}
  const th = r.threshold != null ? r.threshold : '-'
  switch (r.rule_type) {
    case 'price_above': return `价格 ≥ ${th}`
    case 'price_below': return `价格 ≤ ${th}`
    case 'change_pct_above': return `涨跌幅 ≥ ${th}%`
    case 'change_pct_below': return `涨跌幅 ≤ ${th}%`
    case 'price_vs_ma': return `价格${p.direction === 'below' ? '跌破' : '站上'} ${(p.ma || 'ma20').toUpperCase()}`
    case 'rsi_above': return `RSI14 ≥ ${th}`
    case 'rsi_below': return `RSI14 ≤ ${th}`
    case 'score_above': return `${p.model || 'factor'} 百分位 ≥ ${th}`
    case 'hmm_signal': return `HMM 信号 = ${p.signal || 'buy'}`
    case 'risk_score_above': return `市场风险综合分 ≥ ${th}`
    default: return r.rule_type
  }
}

function openRuleModal() {
  ruleError.value = ''
  Object.assign(ruleForm, {
    name: '', stock_code: '', market: 'A', rule_type: 'price_above',
    threshold: null, ma: 'ma20', ma_direction: 'above', model: 'factor',
    hmm_signal: 'buy', cooldown_min: 30,
  })
  showRuleModal.value = true
}
async function submitRule() {
  ruleError.value = ''
  if (!ruleForm.stock_code) { ruleError.value = '请填写股票代码'; return }
  if (needsThreshold.value && ruleForm.threshold == null) { ruleError.value = '请填写阈值'; return }
  const params = {}
  if (ruleForm.rule_type === 'price_vs_ma') {
    params.ma = ruleForm.ma
    params.direction = ruleForm.ma_direction
  }
  if (ruleForm.rule_type === 'score_above') params.model = ruleForm.model
  if (ruleForm.rule_type === 'hmm_signal') params.signal = ruleForm.hmm_signal
  try {
    await createAlertRule({
      name: ruleForm.name || `${ruleForm.stock_code} ${ruleForm.rule_type}`,
      stock_code: ruleForm.stock_code, market: ruleForm.market,
      rule_type: ruleForm.rule_type, threshold: needsThreshold.value ? ruleForm.threshold : null,
      params, cooldown_secs: Math.max(0, Math.round((ruleForm.cooldown_min || 0) * 60)),
    })
    showRuleModal.value = false
    await loadRules()
  } catch (e) { ruleError.value = e.response?.data?.detail || '保存失败' }
}
async function toggleRule(r) {
  try {
    await updateAlertRule(r.id, { enabled: !r.enabled })
    await loadRules()
  } catch (e) { error.value = e.response?.data?.detail || '操作失败' }
}
async function removeRule(r) {
  if (!confirm(`删除规则 ${r.name}？`)) return
  try { await deleteAlertRule(r.id); await loadRules() }
  catch (e) { error.value = e.response?.data?.detail || '删除失败' }
}

async function addChannel() {
  if (!channelName.value || !channelUrl.value) { error.value = '请填写渠道名称和 Webhook'; return }
  try {
    await createNotificationChannel({ name: channelName.value, webhook_url: channelUrl.value })
    channelName.value = ''
    channelUrl.value = ''
    await loadChannels()
  } catch (e) { error.value = e.response?.data?.detail || '添加失败' }
}
async function toggleChannel(ch) {
  try {
    await updateNotificationChannel(ch.id, { enabled: !ch.enabled })
    await loadChannels()
  } catch (e) { error.value = e.response?.data?.detail || '操作失败' }
}
async function removeChannel(ch) {
  if (!confirm(`删除通知渠道 ${ch.name}？`)) return
  try { await deleteNotificationChannel(ch.id); await loadChannels() }
  catch (e) { error.value = e.response?.data?.detail || '删除失败' }
}
async function testChannel(ch) {
  error.value = ''
  try { await testNotificationChannel(ch.id); alert('测试消息已发送') }
  catch (e) { error.value = e.response?.data?.detail || '测试失败' }
}

onMounted(async () => { await loadEvents() })
</script>

<style scoped>
.ac-mask { position: fixed; inset: 0; background: rgba(0,0,0,.35); z-index: 1300; display: flex; align-items: center; justify-content: center; padding: 16px; }
.ac-modal { background: #fff; border-radius: 10px; width: 860px; max-width: 100%; max-height: 88vh; display: flex; flex-direction: column; box-shadow: 0 20px 50px rgba(0,0,0,.25); }
.ac-hdr { display: flex; justify-content: space-between; align-items: center; padding: 12px 16px; border-bottom: 1px solid #e5e7eb; }
.ac-title { font-size: 16px; font-weight: 700; display: flex; align-items: center; gap: 8px; }
.ac-unread { background: #dc2626; color: #fff; border-radius: 10px; font-size: 11px; padding: 1px 7px; }
.ac-x { border: none; background: none; font-size: 24px; color: #9ca3af; cursor: pointer; }
.ac-tabs { display: flex; gap: 4px; padding: 8px 16px 0; border-bottom: 1px solid #e5e7eb; }
.ac-tabs button { border: none; background: none; padding: 8px 12px; cursor: pointer; color: #6b7280; border-bottom: 2px solid transparent; font-size: 13px; }
.ac-tabs button.active { color: #2563eb; border-bottom-color: #2563eb; font-weight: 600; }
.ac-pane { padding: 12px 16px; overflow-y: auto; }
.ac-bar { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 10px; flex-wrap: wrap; }
.ac-hint { font-size: 12px; color: #6b7280; }
.ac-bar-actions { display: flex; gap: 6px; }
.ac-btn { border: 1px solid #d1d5db; background: #fff; color: #374151; border-radius: 6px; padding: 5px 10px; cursor: pointer; font-size: 12px; }
.ac-btn:hover:not(:disabled) { border-color: #3b82f6; color: #2563eb; }
.ac-btn:disabled { opacity: .5; cursor: default; }
.ac-btn--primary { background: #2563eb; border-color: #2563eb; color: #fff; }
.ac-btn--primary:hover:not(:disabled) { background: #1d4ed8; color: #fff; }
.ac-btn.danger { color: #dc2626; border-color: #fecaca; }
.ac-error { background: #fef2f2; border: 1px solid #fecaca; color: #b91c1c; padding: 7px 10px; border-radius: 6px; font-size: 12px; margin: 8px 16px; }
.ac-empty { padding: 28px; text-align: center; color: #9ca3af; font-size: 13px; }
.ac-list { display: flex; flex-direction: column; gap: 8px; }
.ac-event, .ac-rule { border: 1px solid #e5e7eb; border-radius: 8px; padding: 9px 11px; }
.ac-event { cursor: pointer; }
.ac-event.unread { background: #eff6ff; border-color: #bfdbfe; }
.ac-event-top { display: flex; align-items: center; gap: 6px; font-size: 13px; }
.ac-dot { width: 7px; height: 7px; border-radius: 50%; background: #2563eb; display: inline-block; }
.ac-time { margin-left: auto; font-size: 11px; color: #9ca3af; }
.ac-msg { font-size: 13px; color: #374151; margin-top: 4px; }
.ac-meta { font-size: 11px; color: #9ca3af; margin-top: 4px; }
.ac-status { color: #16a34a; margin-left: 6px; }
.ac-rule { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
.ac-rule-title { display: flex; align-items: center; gap: 6px; font-size: 13px; flex-wrap: wrap; }
.ac-rule-desc { font-size: 12px; color: #6b7280; margin-top: 4px; }
.ac-rule-ops { display: flex; gap: 6px; flex-shrink: 0; }
.ac-tag { background: #f3f4f6; color: #6b7280; border-radius: 4px; padding: 1px 5px; font-size: 11px; }
.ac-tag.off { background: #fef2f2; color: #b91c1c; }
.ac-add-channel { display: grid; grid-template-columns: 1fr 2fr auto; gap: 8px; margin-bottom: 10px; }
.ac-add-channel input, .ac-form input, .ac-form select { border: 1px solid #d1d5db; border-radius: 6px; padding: 6px 8px; font-size: 12px; }
.ac-submask { position: fixed; inset: 0; background: rgba(0,0,0,.4); z-index: 1350; display: flex; align-items: center; justify-content: center; padding: 16px; }
.ac-submodal { background: #fff; border-radius: 10px; width: 560px; max-width: 100%; padding: 14px 16px; }
.ac-subhdr { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.ac-subhdr h3 { margin: 0; font-size: 15px; }
.ac-subhdr button { border: none; background: none; font-size: 22px; color: #9ca3af; cursor: pointer; }
.ac-form { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.ac-form label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: #6b7280; }
.ac-subft { display: flex; justify-content: flex-end; gap: 8px; margin-top: 12px; }
@media (max-width: 600px) { .ac-form, .ac-add-channel { grid-template-columns: 1fr; } }
</style>
