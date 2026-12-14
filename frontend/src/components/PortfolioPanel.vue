<template>
  <div class="portfolio-panel">
    <div class="pf-header">
      <div>
        <h2>投资组合</h2>
        <span class="pf-sub">流水记账 · 移动加权成本 · 人民币折算</span>
      </div>
      <div class="pf-actions">
        <button class="pf-btn" @click="loadAll" :disabled="loading">{{ loading ? '刷新中...' : '刷新' }}</button>
        <button class="pf-btn pf-btn--primary" @click="openAdd">+ 记一笔交易</button>
      </div>
    </div>

    <div v-if="error" class="pf-error">{{ error }}</div>

    <div class="pf-cards">
      <div class="pf-card">
        <span class="pf-card-label">总市值（CNY）</span>
        <strong>{{ fmtMoney(summary.total_market_value_cny) }}</strong>
      </div>
      <div class="pf-card">
        <span class="pf-card-label">浮动盈亏</span>
        <strong :class="cls(summary.unrealized_pnl_cny)">{{ fmtSigned(summary.unrealized_pnl_cny) }}</strong>
        <small :class="cls(summary.unrealized_pct)">{{ fmtPct(summary.unrealized_pct) }}</small>
      </div>
      <div class="pf-card">
        <span class="pf-card-label">当日盈亏</span>
        <strong :class="cls(summary.day_pnl_cny)">{{ fmtSigned(summary.day_pnl_cny) }}</strong>
      </div>
      <div class="pf-card">
        <span class="pf-card-label">已实现盈亏</span>
        <strong :class="cls(summary.realized_pnl_cny)">{{ fmtSigned(summary.realized_pnl_cny) }}</strong>
      </div>
      <div class="pf-card">
        <span class="pf-card-label">持仓数量</span>
        <strong>{{ summary.position_count || 0 }}</strong>
        <small>{{ overview.transactions_count || 0 }} 条流水</small>
      </div>
    </div>

    <div class="pf-section">
      <div class="pf-section-hdr">
        <h3>当前持仓</h3>
        <span class="pf-hint">汇率：USD {{ fx.USD }} / HKD {{ fx.HKD }}</span>
      </div>
      <div v-if="!positions.length" class="pf-empty">暂无持仓，点击“记一笔交易”开始记录。</div>
      <div v-else class="pf-table-wrap">
        <table class="pf-table">
          <thead>
            <tr>
              <th>股票</th>
              <th>市场</th>
              <th class="num">数量</th>
              <th class="num">成本</th>
              <th class="num">现价</th>
              <th class="num">市值(CNY)</th>
              <th class="num">浮动盈亏</th>
              <th class="num">当日盈亏</th>
              <th class="num">仓位</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="p in positions" :key="p.market + ':' + p.stock_code">
              <td>
                <div class="pf-name">{{ p.name }}</div>
                <div class="pf-code">{{ p.stock_code }}</div>
              </td>
              <td>{{ p.market }}</td>
              <td class="num">{{ fmtNum(p.quantity) }}</td>
              <td class="num">{{ fmtNum(p.avg_cost) }}</td>
              <td class="num">{{ p.price != null ? fmtNum(p.price) : '—' }}</td>
              <td class="num">{{ fmtMoney(p.market_value_cny) }}</td>
              <td class="num" :class="cls(p.unrealized_pnl_cny)">
                {{ fmtSigned(p.unrealized_pnl_cny) }}
                <div class="pf-mini" v-if="p.unrealized_pct != null">{{ fmtPct(p.unrealized_pct) }}</div>
              </td>
              <td class="num" :class="cls(p.day_pnl_cny)">{{ fmtSigned(p.day_pnl_cny) }}</td>
              <td class="num">
                <div>{{ fmtPct(p.weight) }}</div>
                <div class="pf-bar"><span :style="{ width: Math.min(100, p.weight || 0) + '%' }"></span></div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="pf-section">
      <div class="pf-section-hdr">
        <h3>交易流水</h3>
        <span class="pf-hint">编辑只能调整数量/价格/费用/日期，股票与方向不可改</span>
      </div>
      <div v-if="!transactions.length" class="pf-empty">暂无交易流水。</div>
      <div v-else class="pf-table-wrap">
        <table class="pf-table">
          <thead>
            <tr>
              <th>日期</th>
              <th>股票</th>
              <th>方向</th>
              <th class="num">数量</th>
              <th class="num">价格</th>
              <th class="num">费用</th>
              <th>备注</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="t in transactions" :key="t.id">
              <td>{{ t.trade_date }}</td>
              <td>{{ t.stock_code }} <small class="pf-muted">{{ t.market }}</small></td>
              <td :class="t.side === 'buy' ? 'up' : 'dn'">{{ t.side === 'buy' ? '买入' : '卖出' }}</td>
              <td class="num">{{ fmtNum(t.quantity) }}</td>
              <td class="num">{{ fmtNum(t.price) }}</td>
              <td class="num">{{ fmtNum(t.fee) }}</td>
              <td class="pf-note">{{ t.note || '—' }}</td>
              <td class="pf-ops">
                <button @click="openEdit(t)">编辑</button>
                <button class="danger" @click="removeTx(t)">删除</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div v-if="showModal" class="pf-modal-mask" @click.self="showModal = false">
      <div class="pf-modal">
        <div class="pf-modal-hdr">
          <h3>{{ editing ? '编辑交易' : '新增交易' }}</h3>
          <button @click="showModal = false">×</button>
        </div>
        <div class="pf-form">
          <label>股票代码
            <input v-model.trim="form.stock_code" :disabled="!!editing" placeholder="如 600519 / 00700 / AAPL" />
          </label>
          <label>市场
            <select v-model="form.market" :disabled="!!editing">
              <option value="A">A 股</option>
              <option value="HK">港股</option>
              <option value="US">美股</option>
            </select>
          </label>
          <label>方向
            <select v-model="form.side" :disabled="!!editing">
              <option value="buy">买入</option>
              <option value="sell">卖出</option>
            </select>
          </label>
          <label>数量
            <input v-model.number="form.quantity" type="number" min="0" step="any" />
          </label>
          <label>价格
            <input v-model.number="form.price" type="number" min="0" step="any" />
          </label>
          <label>费用
            <input v-model.number="form.fee" type="number" min="0" step="any" />
          </label>
          <label>交易日期
            <input v-model="form.trade_date" type="date" />
          </label>
          <label class="span2">备注
            <input v-model="form.note" placeholder="可选" />
          </label>
        </div>
        <div v-if="formError" class="pf-error">{{ formError }}</div>
        <div class="pf-modal-ft">
          <button class="pf-btn" @click="showModal = false">取消</button>
          <button class="pf-btn pf-btn--primary" @click="submit" :disabled="saving">{{ saving ? '保存中...' : '保存' }}</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import {
  fetchPortfolioOverview, fetchPortfolioTransactions,
  addPortfolioTransaction, updatePortfolioTransaction, deletePortfolioTransaction,
} from '../api/index.js'

const overview = ref({ portfolio: {}, summary: {}, positions: [], fx_rates: {}, transactions_count: 0 })
const transactions = ref([])
const loading = ref(false)
const error = ref('')
const showModal = ref(false)
const editing = ref(null)
const saving = ref(false)
const formError = ref('')
const form = reactive({
  stock_code: '', market: 'A', side: 'buy', quantity: null, price: null,
  fee: 0, trade_date: new Date().toISOString().slice(0, 10), note: '',
})

const summary = computed(() => overview.value.summary || {})
const positions = computed(() => overview.value.positions || [])
const fx = computed(() => overview.value.fx_rates || { USD: '-', HKD: '-', CNY: 1 })

function fmtNum(v) { return v == null ? '—' : Number(v).toLocaleString('zh-CN', { maximumFractionDigits: 2 }) }
function fmtMoney(v) { return v == null ? '—' : '¥' + Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) }
function fmtSigned(v) { return v == null ? '—' : (Number(v) >= 0 ? '+' : '-') + '¥' + Math.abs(Number(v)).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) }
function fmtPct(v) { return v == null ? '—' : (Number(v) >= 0 ? '+' : '') + Number(v).toFixed(2) + '%' }
function cls(v) { if (v == null) return ''; return Number(v) > 0 ? 'up' : (Number(v) < 0 ? 'dn' : '') }

async function loadAll() {
  loading.value = true
  error.value = ''
  try {
    const [ov, tx] = await Promise.all([fetchPortfolioOverview(), fetchPortfolioTransactions()])
    overview.value = ov.data || {}
    transactions.value = tx.data || []
  } catch (e) {
    error.value = e.response?.data?.detail || '加载组合失败'
  } finally {
    loading.value = false
  }
}

function openAdd() {
  editing.value = null
  formError.value = ''
  Object.assign(form, {
    stock_code: '', market: 'A', side: 'buy', quantity: null, price: null,
    fee: 0, trade_date: new Date().toISOString().slice(0, 10), note: '',
  })
  showModal.value = true
}

function openEdit(t) {
  editing.value = t
  formError.value = ''
  Object.assign(form, {
    stock_code: t.stock_code, market: t.market, side: t.side,
    quantity: t.quantity, price: t.price, fee: t.fee, trade_date: t.trade_date, note: t.note || '',
  })
  showModal.value = true
}

async function submit() {
  formError.value = ''
  if (!form.stock_code || !form.quantity || !form.price) {
    formError.value = '请填写股票代码、数量和价格'
    return
  }
  saving.value = true
  try {
    if (editing.value) {
      await updatePortfolioTransaction(editing.value.id, {
        quantity: form.quantity, price: form.price, fee: form.fee || 0,
        trade_date: form.trade_date, note: form.note,
      })
    } else {
      await addPortfolioTransaction({ ...form, market: form.market.toUpperCase(), fee: form.fee || 0 })
    }
    showModal.value = false
    await loadAll()
  } catch (e) {
    formError.value = e.response?.data?.detail || '保存失败'
  } finally {
    saving.value = false
  }
}

async function removeTx(t) {
  if (!confirm(`删除 ${t.stock_code} ${t.side} ${t.quantity} @ ${t.price}？`)) return
  try {
    await deletePortfolioTransaction(t.id)
    await loadAll()
  } catch (e) {
    error.value = e.response?.data?.detail || '删除失败'
  }
}

onMounted(loadAll)
</script>

<style scoped>
.portfolio-panel { padding: 16px; }
.pf-header { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 14px; }
.pf-header h2 { margin: 0; font-size: 18px; }
.pf-sub { font-size: 12px; color: #6b7280; }
.pf-actions { display: flex; gap: 8px; }
.pf-btn { border: 1px solid #d1d5db; background: #fff; color: #374151; border-radius: 6px; padding: 6px 12px; cursor: pointer; font-size: 13px; }
.pf-btn:hover:not(:disabled) { border-color: #3b82f6; color: #2563eb; }
.pf-btn:disabled { opacity: .5; cursor: default; }
.pf-btn--primary { background: #2563eb; border-color: #2563eb; color: #fff; }
.pf-btn--primary:hover:not(:disabled) { background: #1d4ed8; color: #fff; }
.pf-error { background: #fef2f2; border: 1px solid #fecaca; color: #b91c1c; padding: 8px 10px; border-radius: 6px; font-size: 13px; margin-bottom: 10px; }
.pf-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin-bottom: 16px; }
.pf-card { background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; padding: 10px 12px; display: flex; flex-direction: column; gap: 4px; }
.pf-card-label { font-size: 12px; color: #6b7280; }
.pf-card strong { font-size: 18px; color: #111827; }
.pf-card small { font-size: 12px; color: #6b7280; }
.pf-section { background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; padding: 12px; margin-bottom: 14px; }
.pf-section-hdr { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; margin-bottom: 8px; }
.pf-section-hdr h3 { margin: 0; font-size: 15px; }
.pf-hint { font-size: 12px; color: #9ca3af; }
.pf-empty { padding: 24px; text-align: center; color: #9ca3af; font-size: 13px; }
.pf-table-wrap { overflow-x: auto; }
.pf-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.pf-table th, .pf-table td { padding: 8px 6px; border-bottom: 1px solid #f3f4f6; text-align: left; white-space: nowrap; }
.pf-table th { color: #6b7280; font-weight: 600; font-size: 12px; }
.pf-table .num { text-align: right; font-variant-numeric: tabular-nums; }
.pf-name { font-weight: 600; color: #111827; }
.pf-code, .pf-muted { color: #9ca3af; font-size: 11px; }
.pf-mini { font-size: 11px; color: #9ca3af; }
.pf-note { max-width: 160px; overflow: hidden; text-overflow: ellipsis; color: #6b7280; }
.pf-ops { display: flex; gap: 6px; }
.pf-ops button { border: none; background: none; color: #2563eb; cursor: pointer; font-size: 12px; padding: 0; }
.pf-ops button.danger { color: #dc2626; }
.up { color: #dc2626; }
.dn { color: #16a34a; }
.pf-bar { height: 4px; background: #f3f4f6; border-radius: 2px; margin-top: 4px; min-width: 60px; }
.pf-bar span { display: block; height: 100%; background: #3b82f6; border-radius: 2px; }
.pf-modal-mask { position: fixed; inset: 0; background: rgba(0,0,0,.35); z-index: 1200; display: flex; align-items: center; justify-content: center; padding: 16px; }
.pf-modal { background: #fff; border-radius: 10px; width: 520px; max-width: 100%; padding: 16px; box-shadow: 0 20px 50px rgba(0,0,0,.2); }
.pf-modal-hdr { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.pf-modal-hdr h3 { margin: 0; font-size: 16px; }
.pf-modal-hdr button { border: none; background: none; font-size: 22px; cursor: pointer; color: #9ca3af; }
.pf-form { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.pf-form label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: #6b7280; }
.pf-form input, .pf-form select { border: 1px solid #d1d5db; border-radius: 6px; padding: 7px 8px; font-size: 13px; color: #111827; }
.pf-form .span2 { grid-column: span 2; }
.pf-modal-ft { display: flex; justify-content: flex-end; gap: 8px; margin-top: 14px; }
</style>
